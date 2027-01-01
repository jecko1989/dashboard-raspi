"""Notifiche Telegram degli alert (facoltative).

Attive solo se token del bot e chat id sono impostati (Impostazioni o `.env`).
Gli alert vengono accodati dopo il commit e inviati a fine ciclo di monitoraggio:
se Telegram non risponde restano in coda per il ciclo successivo.
"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections import deque

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.services.settings_service import telegram_credentials

logger = get_logger(__name__)

_TIMEOUT = 5.0
_BATCH = 6  # righe per messaggio: ognuna sta sotto i 650 caratteri, Telegram ne accetta 4096
# shortcut: coda in memoria, un riavvio perde le notifiche non inviate (gli alert
# restano nel DB); passare a una colonna "notificato" se servisse la garanzia.
_queue: deque[str] = deque(maxlen=50)
_flush_lock = threading.Lock()


class NotificationError(Exception):
    """Invio della notifica non riuscito (messaggio privo del token)."""


def is_enabled(db: Session) -> bool:
    return all(telegram_credentials(db))


def send(db: Session, text: str) -> None:
    """Invia subito un messaggio. Solleva NotificationError se non riesce."""
    token, chat_id = telegram_credentials(db)
    if not (token and chat_id):
        raise NotificationError(
            "Notifiche Telegram non configurate: salva token del bot e chat id nelle Impostazioni."
        )
    try:
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=json.dumps({"chat_id": chat_id, "text": text}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=_TIMEOUT):
            pass
    except urllib.error.HTTPError as exc:
        raise NotificationError(f"Telegram ha risposto HTTP {exc.code}") from None
    except Exception as exc:  # noqa: BLE001 - una notifica non deve fermare il monitoraggio
        # Solo il tipo: il testo di alcuni errori contiene l'URL, quindi il token.
        raise NotificationError(f"Telegram non raggiungibile ({type(exc).__name__})") from None


def enqueue(db: Session, messages: list[str]) -> None:
    """Accoda i messaggi da inviare al prossimo `flush`."""
    if messages and is_enabled(db):
        _queue.extend(messages)


def flush(db: Session) -> None:
    """Invia i messaggi in coda; al primo errore si ferma e riprova al ciclo dopo."""
    with _flush_lock:
        if _queue and not is_enabled(db):
            _queue.clear()  # disattivate con messaggi in coda: non vanno inviati piu' tardi
        while _queue:
            batch = list(_queue)[:_BATCH]
            try:
                send(db, "\n".join(batch))
            except NotificationError as exc:
                logger.warning("Notifiche in attesa (%d): %s", len(_queue), exc)
                return
            for _ in batch:
                _queue.popleft()
