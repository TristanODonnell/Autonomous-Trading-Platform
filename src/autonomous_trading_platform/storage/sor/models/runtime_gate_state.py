from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from autonomous_trading_platform.storage.sor.models.base import Base

RUNTIME_GATE_SINGLETON_ID = "current"


class RuntimeGateState(Base):
    """
    The live-trading runtime arm (safety doctrine 3, the runtime approval gate).

    One row. It is written by the operator's process (``atp safety arm-live``)
    and read by the process that trades, which is a different process.
    """

    __tablename__ = "runtime_gate_state"

    id: Mapped[str] = mapped_column(
        String,
        primary_key=True,
        default=RUNTIME_GATE_SINGLETON_ID,
    )

    is_armed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    armed_by: Mapped[str | None] = mapped_column(String, nullable=True)
    reason: Mapped[str | None] = mapped_column(String, nullable=True)
    armed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    disarmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
    )
