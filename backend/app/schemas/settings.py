"""Schemi Pydantic per le impostazioni (soglie, storico, notifiche)."""
from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints


class ThresholdsBase(BaseModel):
    temperature_celsius: float = Field(ge=1, le=120)
    disk_percent: float = Field(ge=1, le=100)
    ram_percent: float = Field(ge=1, le=100)
    cpu_percent: float = Field(ge=1, le=100)
    offline_after_failures: int = Field(ge=1)


class ThresholdsRead(ThresholdsBase):
    pass


class ThresholdsUpdate(ThresholdsBase):
    pass


class HistorySettings(BaseModel):
    """Visibilita' della sezione "Storico" nel dettaglio device."""

    enabled: bool


class TelegramSettingsRead(BaseModel):
    """Il token non viene mai restituito: si sa solo se e' impostato."""

    token_set: bool
    chat_id: str


class TelegramSettingsUpdate(BaseModel):
    # None = lascia il token attuale, "" = rimuovilo.
    bot_token: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, max_length=255, pattern=r"^([0-9]+:[A-Za-z0-9_-]{30,})?$"
        ),
    ] | None = None
    chat_id: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, max_length=64, pattern=r"^(-?[0-9]+|@[A-Za-z0-9_]{5,})?$"
        ),
    ]
