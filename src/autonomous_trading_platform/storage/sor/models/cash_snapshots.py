# autonomous_trading_platform/storage/sor/models/cash_snapshots.py

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Enum as SAEnum
from sqlalchemy import Index, String
from sqlalchemy.orm import Mapped, mapped_column

from autonomous_trading_platform.contracts.common.enums import OrderSource
from autonomous_trading_platform.contracts.common.types import Money, UTCDateTime

from .base import Base
from .helpers.sa_types import UUID_PK, MoneyType, UTCDateTimeType, WideMoneyType


class CashSnapshot(Base):
    __tablename__ = "cash_snapshots"
    # The trading cycle reads the latest snapshot every tick.
    __table_args__ = (Index("ix_cash_snapshots_timestamp", "timestamp"),)

    snapshot_id: Mapped[UUID] = mapped_column(UUID_PK, nullable=False, primary_key=True)

    run_id: Mapped[UUID] = mapped_column(UUID_PK, nullable=False)
    timestamp: Mapped[UTCDateTime] = mapped_column(UTCDateTimeType(), nullable=False)
    currency: Mapped[str] = mapped_column(String, nullable=False)
    cash: Mapped[Money] = mapped_column(MoneyType(), nullable=False)
    buying_power: Mapped[Money] = mapped_column(MoneyType(), nullable=False)
    reserved_cash: Mapped[Money] = mapped_column(MoneyType(), nullable=False)
    equity: Mapped[Money | None] = mapped_column(MoneyType(), nullable=True)
    source: Mapped[OrderSource] = mapped_column(
        SAEnum(OrderSource, name="order_source_enum"), nullable=False
    )
    capital_bucket: Mapped[Money | None] = mapped_column(MoneyType(), nullable=True)
    # Settlement-aware fields (F-06). Null → legacy: all cash is settled.
    # NUMERIC(20, 6) in the database, hence WideMoneyType.
    settled_cash: Mapped[Money | None] = mapped_column(WideMoneyType(), nullable=True)
    unsettled_cash: Mapped[Money | None] = mapped_column(WideMoneyType(), nullable=True)
    # When the row was written. Several snapshots share one `timestamp` within a tick
    # (one per fill); the latest written is the current one. Null = written before
    # this column existed (its `timestamp` is used instead).
    recorded_at: Mapped[UTCDateTime | None] = mapped_column(
        UTCDateTimeType(), nullable=True, default=lambda: datetime.now(UTC)
    )
