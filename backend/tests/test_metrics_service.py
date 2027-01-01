"""Ciclo di monitoraggio: alert, export CSV e protezione dalla perdita di dati."""
from __future__ import annotations

import contextlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import sessionmaker

from app import models  # noqa: F401 - registra i modelli su Base.metadata
from app.api.routes.read import export_metrics_csv
from app.core.config import get_settings
from app.db import init_db as init_db_module
from app.db.base import Base
from app.models.alert import Alert
from app.models.app_setting import AppSetting
from app.models.device import Device
from app.models.luogo import Luogo
from app.models.metric import Metric
from app.services import (
    config_loader,
    device_service,
    metrics_service,
    notification_service,
    settings_service,
)
from app.services.config_loader import DevicesConfig
from app.ssh.client import SSHError, SSHResult

NOW = datetime.now(timezone.utc)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        session.add(Luogo(id="casa", name="Casa"))
        session.add(
            Device(
                id="pi1",
                name="Pi 1",
                hostname="pi1",
                ip_vpn="100.64.0.1",
                luogo_id="casa",
                ssh_username="pi",
                ssh_key_path="/k",
                is_online=True,
                last_metric_at=NOW - timedelta(hours=1),
            )
        )
        session.commit()
        yield session


def _run(db, monkeypatch, *, reachable: bool = True, ssh=None) -> set[str]:
    """Esegue un ciclo con rete simulata. Ritorna i tipi di alert attivi."""

    def run_many(self, commands):
        if ssh is not None:
            raise ssh
        return {key: SSHResult(0, "", "") for key in commands}

    monkeypatch.setattr(
        metrics_service, "check_reachability", lambda d: (reachable, 1.0 if reachable else None)
    )
    monkeypatch.setattr(metrics_service.SSHClient, "run_many", run_many)
    metrics_service.check_and_collect(db, db.get(Device, "pi1"), DevicesConfig())
    return set(db.scalars(select(Alert.type).where(Alert.is_resolved.is_(False))))


def test_ssh_failure_on_reachable_device_raises_alert_then_resolves(db, monkeypatch):
    assert _run(db, monkeypatch, ssh=SSHError("host key cambiata")) == {"ssh"}
    assert "host key cambiata" in db.scalars(select(Alert.message)).one()
    assert _run(db, monkeypatch) == set()


def test_ssh_alert_ignores_brief_failures(db, monkeypatch):
    db.get(Device, "pi1").last_metric_at = datetime.now(timezone.utc)
    db.commit()
    assert _run(db, monkeypatch, ssh=SSHError("timeout")) == set()


def test_ssh_alert_waits_one_cycle_after_coming_back_online(db, monkeypatch):
    db.get(Device, "pi1").is_online = False
    db.commit()
    assert _run(db, monkeypatch, ssh=SSHError("in avvio")) == set()
    assert _run(db, monkeypatch, ssh=SSHError("in avvio")) == {"ssh"}


def test_offline_alert_only_after_configured_failures(db, monkeypatch):
    db.get(Device, "pi1").is_online = False  # device appena creato
    db.commit()
    assert [_run(db, monkeypatch, reachable=False) for _ in range(3)] == [set(), set(), {"offline"}]


def test_csv_export_keeps_most_recent_rows_in_order(db):
    db.add_all(
        Metric(device_id="pi1", collected_at=NOW + timedelta(minutes=i), cpu_percent=i)
        for i in range(5)
    )
    db.commit()
    rows = export_metrics_csv("pi1", limit=2, db=db).body.decode().splitlines()[1:]
    assert [r.split(",")[1] for r in rows] == ["3.0", "4.0"]


@pytest.mark.parametrize("content", [None, "", "thresholds: {cpu_percent: 80}\n"])
def test_missing_or_empty_config_never_deletes_devices(db, monkeypatch, tmp_path, content):
    path = tmp_path / "devices.yaml"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    monkeypatch.setattr(get_settings(), "devices_config_path", str(path))
    device_service.sync_config_to_db(db)
    assert db.get(Device, "pi1") is not None


def test_explicitly_empty_luoghi_still_prunes(db, monkeypatch, tmp_path):
    path = tmp_path / "devices.yaml"
    path.write_text("luoghi: []\n", encoding="utf-8")
    monkeypatch.setattr(get_settings(), "devices_config_path", str(path))
    device_service.sync_config_to_db(db)
    assert db.get(Device, "pi1") is None


def test_interrupted_config_write_leaves_original_intact(monkeypatch, tmp_path):
    path = tmp_path / "devices.yaml"
    path.write_text("luoghi: []\n", encoding="utf-8")

    def crash(*args):
        raise OSError("corrente saltata")

    monkeypatch.setattr(config_loader.os, "replace", crash)
    with pytest.raises(OSError):
        config_loader.add_luogo_to_config({"id": "x", "name": "X"}, str(path))
    assert path.read_text(encoding="utf-8") == "luoghi: []\n"


def test_init_db_adds_metrics_index_to_existing_database(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    Base.metadata.create_all(engine)
    with engine.begin() as conn:  # riporta il DB allo schema precedente
        conn.execute(text("DROP INDEX ix_metrics_device_time"))
    monkeypatch.setattr(init_db_module, "engine", engine)
    init_db_module.init_db()
    init_db_module.init_db()  # idempotente
    assert "ix_metrics_device_time" in {i["name"] for i in inspect(engine).get_indexes("metrics")}
    engine.dispose()


# --- Storico aggregato ---------------------------------------------------------


def test_metric_trend_averages_and_leaves_gaps_when_offline(db):
    minutes_ago = [*range(600, 500, -1), *range(100, 0, -1)]  # buco di ~400 minuti
    db.add_all(
        Metric(device_id="pi1", collected_at=NOW - timedelta(minutes=m), cpu_percent=m % 2 * 100)
        for m in minutes_ago
    )
    db.commit()
    points = metrics_service.metric_trend(db, "pi1", 24)
    assert 100 < len(points) <= 301
    values = [p.cpu_percent for p in points]
    assert values[0] is not None and values[-1] is not None
    assert values[len(values) // 2] is None
    assert any(0 < v < 100 for v in values if v is not None)  # media, non campione
    assert all(p.ram_percent is None for p in points)
    assert metrics_service.metric_trend(db, "pi1", 1)[0].collected_at > NOW - timedelta(hours=1.1)
    assert metrics_service.metric_trend(db, "assente", 24) == []


# --- Notifiche Telegram --------------------------------------------------------


@pytest.fixture()
def telegram(monkeypatch):
    """Abilita le notifiche. Ritorna (testi inviati, interruttore del guasto)."""
    monkeypatch.setattr(get_settings(), "telegram_bot_token", "123:SEGRETO")
    monkeypatch.setattr(get_settings(), "telegram_chat_id", "42")
    notification_service._queue.clear()
    sent: list[str] = []
    broken: list[bool] = []

    def urlopen(request, timeout):
        if broken:
            raise OSError(f"guasto su {request.full_url}")
        sent.append(json.loads(request.data)["text"])
        return contextlib.nullcontext()

    monkeypatch.setattr(notification_service.urllib.request, "urlopen", urlopen)
    yield sent, broken
    notification_service._queue.clear()


def test_notifies_alert_once_and_its_resolution(db, monkeypatch, telegram):
    sent, _ = telegram
    for error in (SSHError("chiave rifiutata"), SSHError("chiave rifiutata"), None):
        _run(db, monkeypatch, ssh=error)
        notification_service.flush(db)
    assert sent == [
        "🔴 Metriche ferme: chiave rifiutata — Pi 1",
        "✅ Risolto: Metriche ferme: chiave rifiutata — Pi 1",
    ]


def test_muted_device_does_not_notify(db, monkeypatch, telegram):
    _run(db, monkeypatch, ssh=SSHError("x"))
    notification_service._queue.clear()
    db.get(Device, "pi1").alerts_muted = True
    db.commit()
    _run(db, monkeypatch)
    assert not notification_service._queue


def test_failed_send_is_retried_and_never_leaks_the_token(db, telegram, caplog):
    sent, broken = telegram
    notification_service.enqueue(db, ["primo", "secondo"])
    broken.append(True)
    notification_service.flush(db)
    assert sent == [] and "SEGRETO" not in caplog.text
    broken.clear()
    notification_service.flush(db)
    notification_service.flush(db)
    assert sent == ["primo\nsecondo"]


def test_notifications_are_off_by_default(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "telegram_bot_token", "")
    notification_service.enqueue(db, ["x"])
    assert not notification_service._queue
    with pytest.raises(notification_service.NotificationError, match="non configurate"):
        notification_service.send(db, "x")


def test_saved_credentials_override_env_and_disabling_drops_the_queue(db, telegram):
    sent, _ = telegram
    settings_service.set_telegram_credentials(db, "999:NUOVO", "7")
    settings_service.set_telegram_credentials(db, None, "8")  # token invariato
    assert settings_service.telegram_credentials(db) == ("999:NUOVO", "8")
    notification_service.enqueue(db, ["vecchio"])
    settings_service.set_telegram_credentials(db, "", "")  # vince sul .env, ancora impostato
    notification_service.flush(db)
    assert sent == [] and not notification_service._queue


def test_token_is_encrypted_and_unreadable_with_another_key(db, monkeypatch, caplog):
    token = "123456:" + "A" * 93  # il massimo accettato dall'API
    settings_service.set_telegram_credentials(db, token, "42")
    stored = db.get(AppSetting, "telegram_bot_token").value
    assert token not in stored and len(stored) <= 255  # larghezza della colonna
    assert settings_service.telegram_credentials(db) == (token, "42")

    monkeypatch.setattr(get_settings(), "settings_encryption_key", Fernet.generate_key().decode())
    assert settings_service.telegram_credentials(db) == ("", "42")
    assert "non leggibile" in caplog.text and token not in caplog.text


def test_saved_alert_is_notified_even_if_collection_then_crashes(db, monkeypatch, telegram):
    for _ in range(3):
        _run(db, monkeypatch, reachable=False)
    notification_service._queue.clear()
    with pytest.raises(RuntimeError):
        _run(db, monkeypatch, ssh=RuntimeError("imprevisto"))
    assert list(notification_service._queue) == ["✅ Risolto: Device offline — Pi 1"]


def test_cycle_continues_after_a_device_deleted_meanwhile(db, monkeypatch):
    template = db.get(Device, "pi1")
    db.add(
        Device(
            id="pi2", name="Pi 2", hostname="pi2", ip_vpn="100.64.0.2", luogo_id="casa",
            ssh_username="pi", ssh_key_path="/k",
        )
    )
    db.commit()
    checked: list[str] = []

    def check(session, device, config):
        checked.append(device.id)
        if device is template:
            session.execute(text("DELETE FROM devices WHERE id = 'pi1'"))
            session.commit()
            session.refresh(device)

    monkeypatch.setattr(metrics_service, "load_devices_config", DevicesConfig)
    monkeypatch.setattr(metrics_service, "check_and_collect", check)
    metrics_service.run_collection_cycle(db)
    assert checked == ["pi1", "pi2"]


def test_purge_deletes_only_metrics_older_than_12_months(db):
    for days in (366, 364, 0):
        db.add(Metric(device_id="pi1", collected_at=NOW - timedelta(days=days), cpu_percent=days))
    db.commit()
    metrics_service.purge_old_metrics(db)
    assert sorted(db.scalars(select(Metric.cpu_percent))) == [0, 364]
