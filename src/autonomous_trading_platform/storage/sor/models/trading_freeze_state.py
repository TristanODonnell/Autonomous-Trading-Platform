from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from autonomous_trading_platform.storage.sor.models.base import Base

TRADING_FREEZE_SINGLETON_ID = "current"


class TradingFreezeStateRow(Base):
    """
    The trading freeze (safety doctrine 7 and 9: freeze until a person resets).

    One row. It is written by the process that trades when it cannot vouch for its
    books or its safety, and cleared by the operator's process, which is a different
    process: so it lives in the system of record, not in memory.
    """

    __tablename__ = "trading_freeze_state"

    id: Mapped[str] = mapped_column(
        String,
        primary_key=True,
        default=TRADING_FREEZE_SINGLETON_ID,
    )

    is_frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Set by the first freeze since the last reset.
    reason: Mapped[str | None] = mapped_column(String, nullable=True)
    source: Mapped[str | None] = mapped_column(String, nullable=True)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Set when a person clears the freeze.
    cleared_by: Mapped[str | None] = mapped_column(String, nullable=True)
    cleared_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
