"""Modello ORM: impostazioni della dashboard modificabili da UI."""
from __future__ import annotations

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AppSetting(Base):
    """Coppia chiave/valore. Sta nel DB e non in `devices.yaml`, che non ammette segreti."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False)
