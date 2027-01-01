"""Notifiche Telegram degli alert (facoltative).

Attive solo se sono impostati sia `telegram_bot_token` sia `telegram_chat_id`.
Gli alert vengono accodati dopo il commit e inviati a fine ciclo di monitoraggio:
se Telegram non risponde restano in coda per il ciclo successivo.
"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections import deque

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_TIMEOUT = 5.0
_BATCH = 6  # righe per messaggio: ognuna sta sotto i 650 caratteri, Telegram ne accetta 4096
# shortcut: coda in memoria, un riavvio perde le notifiche non inviate (gli alert
# restano nel DB); passare a una colonna "notificato" se servisse la garanzia.
_queue: deque[str] = deque(maxlen=50)
_flush_lock = threading.Lock()


class NotificationError(Exception):
    """Invio della notifica non riuscito (messaggio privo del token)."""


def is_enabled() -> bool:
    settings = get_settings()
    return bool(settings.telegram_bot_token and settings.telegram_chat_id)


def send(text: str) -> None:
    """Invia subito un messaggio. Solleva NotificationError se non riesce."""
    if not is_enabled():
        raise NotificationError(
            "Notifiche Telegram non configurate: imposta TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID."
        )
    settings = get_settings()
    try:
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
            data=json.dumps({"chat_id": settings.telegram_chat_id, "text": text}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=_TIMEOUT):
            pass
    except urllib.error.HTTPError as exc:
        raise NotificationError(f"Telegram ha risposto HTTP {exc.code}") from None
    except Exception as exc:  # noqa: BLE001 - una notifica non deve fermare il monitoraggio
        # Solo il tipo: il testo di alcuni errori contiene l'URL, quindi il token.
        raise NotificationError(f"Telegram non raggiungibile ({type(exc).__name__})") from None


def enqueue(messages: list[str]) -> None:
    """Accoda i messaggi da inviare al prossimo `flush`."""
    if is_enabled():
        _queue.extend(messages)


def flush() -> None:
    """Invia i messaggi in coda; al primo errore si ferma e riprova al ciclo dopo."""
    with _flush_lock:
        while _queue:
            batch = list(_queue)[:_BATCH]
            try:
                send("\n".join(batch))
            except NotificationError as exc:
                logger.warning("Notifiche in attesa (%d): %s", len(_queue), exc)
                return
            for _ in batch:
                _queue.popleft()
