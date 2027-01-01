"""Endpoint di monitoraggio: trigger manuali di check/raccolta.

Azioni sicure e idempotenti (non modificano lo stato dei Raspberry): sono
separate sia dagli endpoint read-only sia dagli endpoint di comando.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.db.session import get_db
from app.models.user import User
from app.schemas.device import DeviceRead
from app.schemas.settings import (
    HistorySettings,
    TelegramSettingsRead,
    TelegramSettingsUpdate,
    ThresholdsRead,
    ThresholdsUpdate,
)
from app.services import device_service, metrics_service, notification_service, settings_service
from app.services.config_loader import load_devices_config, update_thresholds_in_config

router = APIRouter(tags=["monitoring"])


def _device_read(db: Session, device) -> DeviceRead:
    data = DeviceRead.model_validate(device)
    data.ssh_command = device_service.build_ssh_command(device)
    return data


@router.post("/monitoring/refresh")
def refresh_all(db: Session = Depends(get_db)) -> dict[str, str]:
    """Esegue subito un ciclo di monitoraggio su tutti i device."""
    metrics_service.run_collection_cycle(db)
    return {"status": "ok"}


@router.post("/devices/{device_id}/check", response_model=DeviceRead)
def check_device(device_id: str, db: Session = Depends(get_db)) -> DeviceRead:
    """Esegue subito check reachability + raccolta metriche per un device."""
    device = device_service.get_device(db, device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Device non trovato")

    config = load_devices_config()
    metrics_service.check_and_collect(db, device, config)
    db.refresh(device)
    return _device_read(db, device)


@router.post("/devices/{device_id}/alerts/mute", response_model=DeviceRead)
def mute_alerts(device_id: str, db: Session = Depends(get_db)) -> DeviceRead:
    """Silenzia temporaneamente gli alert di un device."""
    device = device_service.get_device(db, device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Device non trovato")
    device.alerts_muted = True
    db.commit()
    db.refresh(device)
    return _device_read(db, device)


@router.post("/devices/{device_id}/alerts/unmute", response_model=DeviceRead)
def unmute_alerts(device_id: str, db: Session = Depends(get_db)) -> DeviceRead:
    """Riattiva gli alert di un device."""
    device = device_service.get_device(db, device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Device non trovato")
    device.alerts_muted = False
    db.commit()
    db.refresh(device)
    return _device_read(db, device)


@router.get("/settings/thresholds", response_model=ThresholdsRead)
def get_thresholds() -> ThresholdsRead:
    """Ritorna le soglie globali configurate per gli alert."""
    config = load_devices_config()
    return ThresholdsRead.model_validate(config.thresholds.model_dump())


@router.put("/settings/thresholds", response_model=ThresholdsRead)
def update_thresholds(
    body: ThresholdsUpdate,
    current_user: User = Depends(get_current_user),
) -> ThresholdsRead:
    """Aggiorna le soglie globali configurate per gli alert (solo admin)."""
    if not current_user.is_admin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Operazione riservata agli amministratori",
        )
    update_thresholds_in_config(body.model_dump())
    config = load_devices_config()
    return ThresholdsRead.model_validate(config.thresholds.model_dump())


@router.get("/settings/history", response_model=HistorySettings)
def get_history_settings(db: Session = Depends(get_db)) -> HistorySettings:
    """Indica se mostrare la sezione "Storico" nel dettaglio device."""
    return HistorySettings(enabled=settings_service.history_enabled(db))


@router.put(
    "/settings/history", response_model=HistorySettings, dependencies=[Depends(require_admin)]
)
def update_history_settings(
    body: HistorySettings, db: Session = Depends(get_db)
) -> HistorySettings:
    """Mostra o nasconde lo storico per tutti gli utenti (solo admin)."""
    settings_service.set_history_enabled(db, body.enabled)
    return body


@router.get(
    "/settings/notifications",
    response_model=TelegramSettingsRead,
    dependencies=[Depends(require_admin)],
)
def get_telegram_settings(db: Session = Depends(get_db)) -> TelegramSettingsRead:
    """Stato delle notifiche Telegram, senza il token (solo admin)."""
    token, chat_id = settings_service.telegram_credentials(db)
    return TelegramSettingsRead(token_set=bool(token), chat_id=chat_id)


@router.put(
    "/settings/notifications",
    response_model=TelegramSettingsRead,
    dependencies=[Depends(require_admin)],
)
def update_telegram_settings(
    body: TelegramSettingsUpdate, db: Session = Depends(get_db)
) -> TelegramSettingsRead:
    """Salva token del bot e chat id (solo admin)."""
    try:
        settings_service.set_telegram_credentials(db, body.bot_token, body.chat_id)
    except settings_service.SettingsError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return get_telegram_settings(db)


@router.post("/settings/notifications/test", dependencies=[Depends(require_admin)])
def test_notification(db: Session = Depends(get_db)) -> dict[str, str]:
    """Invia una notifica Telegram di prova (solo admin)."""
    try:
        notification_service.send(db, "✅ Notifica di prova da Raspberry Dashboard")
    except notification_service.NotificationError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return {"status": "ok"}
