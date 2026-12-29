from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from autonomous_trading_platform.storage.sor.models.base import Base


class UnappliedFillRow(Base):
    """
    A fill that is saved in ``fills`` and not yet applied to positions and cash.

    Written in the transaction that saves the fill, deleted in the transaction that
    applies it. Deleting the row is how one application claims the fill, so a fill
    cannot be applied twice: the second claim finds no row.
    """

    __tablename__ = "unapplied_fills"

    fill_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    strategy_id: Mapped[str | None] = mapped_column(String, nullable=True)
    fill_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(String, nullable=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
