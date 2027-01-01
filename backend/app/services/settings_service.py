"""Impostazioni della dashboard modificabili da UI, salvate nel DB."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.app_setting import AppSetting

logger = get_logger(__name__)


def _get(db: Session, key: str) -> str | None:
    row = db.get(AppSetting, key)
    return row.value if row else None


def _save(db: Session, values: dict[str, str]) -> None:
    for key, value in values.items():
        db.merge(AppSetting(key=key, value=value))
    db.commit()
    logger.info("Impostazioni aggiornate: %s", ", ".join(values))  # mai i valori: c'e' il token


def history_enabled(db: Session) -> bool:
    return _get(db, "history_enabled") == "true"


def set_history_enabled(db: Session, enabled: bool) -> None:
    _save(db, {"history_enabled": "true" if enabled else "false"})


def telegram_credentials(db: Session) -> tuple[str, str]:
    """Ritorna (token, chat id): vale il DB, anche se vuoto; altrimenti il `.env`."""
    settings = get_settings()
    token = _get(db, "telegram_bot_token")
    chat_id = _get(db, "telegram_chat_id")
    return (
        settings.telegram_bot_token if token is None else token,
        settings.telegram_chat_id if chat_id is None else chat_id,
    )


def set_telegram_credentials(db: Session, token: str | None, chat_id: str) -> None:
    """Salva le credenziali. `token=None` lascia quello attuale, "" lo rimuove."""
    values = {"telegram_chat_id": chat_id}
    if token is not None:
        values["telegram_bot_token"] = token
    _save(db, values)
