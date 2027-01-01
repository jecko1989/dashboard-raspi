"""Servizio di monitoraggio: reachability TCP e raccolta metriche via SSH.

FASE 2 (MVP): verifica lo stato online/offline via check TCP sulla porta SSH,
misura la latenza, e raccoglie metriche base via SSH usando l'allowlist.
"""
from __future__ import annotations

import socket
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.device import Device
from app.models.event import Event
from app.models.metric import Metric
from app.schemas.metric import MetricTrendPoint
from app.services import alerts_service, notification_service
from app.services import metric_parsers as parsers
from app.services.config_loader import (
    DevicesConfig,
    load_devices_config,
    resolve_thresholds,
)
from app.ssh import allowlist
from app.ssh.client import SSHClient, SSHError, SSHResult, SSHTarget

logger = get_logger(__name__)

# Comandi dell'allowlist che producono metriche: gli altri read-only (servizi,
# route di rete) servono solo su richiesta e non vanno eseguiti a ogni ciclo.
_METRIC_COMMANDS = {
    key: allowlist.READONLY_COMMANDS[key]
    for key in (
        "cpu",
        "memory",
        "disk",
        "temperature",
        "uptime",
        "loadavg",
        "fan_rpm",
        "fan_mode",
        "os_version",
        "kernel",
    )
}

# Le metriche piu' vecchie vengono eliminate.
_RETENTION = timedelta(days=365)

# Punti massimi per grafico nello storico: oltre non sarebbero distinguibili.
_TREND_POINTS = 300

# Scheduler, "Aggiorna tutto" e "Verifica ora" possono sovrapporsi: senza lock lo
# stesso device genererebbe alert ed eventi doppi.
_device_locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)


def check_reachability(device: Device) -> tuple[bool, float | None]:
    """Verifica la raggiungibilita' via check TCP sulla porta SSH.

    Ritorna (raggiungibile, latenza_ms). La latenza e' None se non raggiungibile.
    """
    timeout = get_settings().ssh_connect_timeout
    start = time.perf_counter()
    try:
        with socket.create_connection((device.ip_vpn, device.ssh_port), timeout=timeout):
            latency_ms = round((time.perf_counter() - start) * 1000.0, 1)
            return True, latency_ms
    except OSError:
        return False, None


def _build_target(device: Device) -> SSHTarget:
    return SSHTarget(
        host=device.ip_vpn,
        port=device.ssh_port,
        username=device.ssh_username,
        key_path=device.ssh_key_path,
    )


def _text(results: dict[str, SSHResult], key: str) -> str:
    result = results.get(key)
    return result.stdout if result else ""


def collect_metrics(db: Session, device: Device) -> Metric:
    """Raccoglie le metriche base via SSH, le salva nel DB e le ritorna.

    Solleva SSHError se il device non risponde via SSH.
    """
    results = SSHClient(_build_target(device)).run_many(_METRIC_COMMANDS)

    metric = Metric(
        device_id=device.id,
        cpu_percent=parsers.parse_cpu_percent(_text(results, "cpu")),
        ram_percent=parsers.parse_ram_percent(_text(results, "memory")),
        disk_percent=parsers.parse_disk_percent(_text(results, "disk")),
        temperature_celsius=parsers.parse_temperature(_text(results, "temperature")),
        uptime_seconds=parsers.parse_uptime_seconds(_text(results, "uptime")),
        load_average_1m=parsers.parse_load_average_1m(_text(results, "loadavg")),
        fan_rpm=parsers.parse_fan_rpm(_text(results, "fan_rpm")),
        fan_mode=parsers.parse_fan_mode(_text(results, "fan_mode")),
        os_version=parsers.parse_os_version(_text(results, "os_version")),
        kernel=parsers.parse_kernel(_text(results, "kernel")),
    )
    db.add(metric)
    device.last_metric_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(metric)
    # Rileva eventuali reboot confrontando con la metrica precedente.
    alerts_service.detect_reboot(db, device, metric)
    db.commit()
    logger.info("Metriche raccolte per %s.", device.id)
    return metric


def check_and_collect(db: Session, device: Device, config: DevicesConfig) -> None:
    """Esegue check reachability + (se online) raccolta metriche per un device.

    Aggiorna stato online/offline, latenza, contatore fallimenti, registra un
    evento sul cambio di stato e valuta gli alert (offline, SSH, soglie metriche).
    """
    with _device_locks[device.id]:
        db.refresh(device)  # un altro thread puo' averlo aggiornato durante l'attesa
        db.info.pop("notifications", None)  # alert annullati da un rollback
        _check_and_collect(db, device, config)


def _commit(db: Session) -> None:
    """Salva e solo dopo accoda le notifiche degli alert appena salvati."""
    db.commit()
    notification_service.enqueue(db, db.info.pop("notifications", []))


def _check_and_collect(db: Session, device: Device, config: DevicesConfig) -> None:
    thresholds = resolve_thresholds(config, device.id)
    reachable, latency_ms = check_reachability(device)
    now = datetime.now(timezone.utc)
    previous_online = device.is_online

    device.last_checked_at = now
    device.last_latency_ms = latency_ms

    if reachable:
        device.consecutive_failures = 0
        device.is_online = True
    else:
        device.consecutive_failures += 1
        # Diventa offline solo dopo N fallimenti consecutivi.
        if device.consecutive_failures >= thresholds.offline_after_failures:
            device.is_online = False

    # Registra il cambio di stato come evento.
    if device.is_online != previous_online:
        state = "online" if device.is_online else "offline"
        db.add(Event(device_id=device.id, type="status_change", message=f"Device {state}"))

    # Alert offline/online (non prima dei fallimenti consecutivi configurati).
    if reachable or device.consecutive_failures >= thresholds.offline_after_failures:
        alerts_service.evaluate_offline_alert(db, device)
    _commit(db)

    if not reachable:
        return
    try:
        metric = collect_metrics(db, device)
    except SSHError as exc:
        logger.warning("Raccolta metriche fallita per %s: %s", device.id, exc)
        # Al rientro da offline si concede un ciclo: SSH puo' essere ancora in avvio.
        if previous_online:
            max_age = thresholds.offline_after_failures * get_settings().metrics_interval_seconds
            alerts_service.evaluate_stale_metrics_alert(db, device, max_age, str(exc))
            _commit(db)
        return
    alerts_service.resolve_alert(db, device, "ssh")
    alerts_service.evaluate_metric_alerts(db, device, metric, thresholds)
    _commit(db)


def run_collection_cycle(db: Session) -> None:
    """Esegue un ciclo completo di monitoraggio su tutti i device."""
    config = load_devices_config()
    devices = list(db.scalars(select(Device)).all())
    logger.info("Ciclo di monitoraggio su %d device.", len(devices))
    # Id letti subito: dopo un errore rileggerli dal DB potrebbe fallire di nuovo
    # (device eliminato a ciclo in corso) e fermare anche i device successivi.
    for device_id, device in [(d.id, d) for d in devices]:
        try:
            check_and_collect(db, device, config)
        except Exception:  # pragma: no cover - difensivo per singolo device
            logger.exception("Errore nel monitoraggio del device %s.", device_id)
            db.rollback()
    notification_service.flush(db)


def purge_old_metrics(db: Session) -> None:
    """Elimina le metriche piu' vecchie di 12 mesi."""
    cutoff = datetime.now(timezone.utc) - _RETENTION
    deleted = db.execute(delete(Metric).where(Metric.collected_at < cutoff)).rowcount
    db.commit()
    if deleted:
        logger.info("Eliminate %d metriche piu' vecchie di 12 mesi.", deleted)


def metric_trend(db: Session, device_id: str, hours: int) -> list[MetricTrendPoint]:
    """Medie delle metriche in intervalli regolari sulle ultime `hours` ore.

    Gli intervalli senza raccolte (device offline) hanno valori None, cosi' nel
    grafico restano dei buchi invece di una linea che li attraversa.
    """
    fields = [name for name in MetricTrendPoint.model_fields if name != "collected_at"]
    now = datetime.now(timezone.utc)
    rows = db.execute(
        select(Metric.collected_at, *(getattr(Metric, name) for name in fields))
        .where(Metric.device_id == device_id, Metric.collected_at >= now - timedelta(hours=hours))
        .order_by(Metric.collected_at)
    ).all()
    if not rows:
        return []

    # Almeno due raccolte per intervallo: altrimenti ci sarebbero buchi fittizi.
    size = max(hours * 3600 / _TREND_POINTS, 2 * get_settings().metrics_interval_seconds)
    buckets: defaultdict[int, list] = defaultdict(list)
    for row in rows:
        at = row[0] if row[0].tzinfo else row[0].replace(tzinfo=timezone.utc)
        buckets[int(at.timestamp() // size)].append(row[1:])

    points = []
    for index in range(min(buckets), max(buckets) + 1):
        averages = {}
        for position, name in enumerate(fields):
            values = [r[position] for r in buckets.get(index, []) if r[position] is not None]
            averages[name] = round(sum(values) / len(values), 2) if values else None
        at = datetime.fromtimestamp((index + 0.5) * size, timezone.utc)
        points.append(MetricTrendPoint(collected_at=at, **averages))
    return points
