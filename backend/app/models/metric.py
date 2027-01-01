"""Modello ORM: metriche raccolte dai dispositivi."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Metric(Base):
    """Snapshot delle metriche di un device in un dato istante."""

    __tablename__ = "metrics"
    # Ultima metrica e storico di un device: evita di ordinare tutte le sue righe.
    __table_args__ = (Index("ix_metrics_device_time", "device_id", "collected_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(
        ForeignKey("devices.id"), index=True, nullable=False
    )
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True, nullable=False
    )

    cpu_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    ram_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    disk_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature_celsius: Mapped[float | None] = mapped_column(Float, nullable=True)
    load_average_1m: Mapped[float | None] = mapped_column(Float, nullable=True)
    uptime_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    fan_rpm: Mapped[float | None] = mapped_column(Float, nullable=True)
    fan_mode: Mapped[str | None] = mapped_column(String(32), nullable=True)

    os_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    kernel: Mapped[str | None] = mapped_column(String(128), nullable=True)
