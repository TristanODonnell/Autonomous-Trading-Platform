# autonomous_trading_platform/storage/sor/models/fill_quality_metrics.py
from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Float, Index, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, synonym

from autonomous_trading_platform.contracts.common.types import UTCDateTime

from .base import Base
from .helpers.sa_types import UTCDateTimeType


class FillQualityMetrics(Base):
    __tablename__ = "fill_quality_metrics"
    # Declared to match the migrated schema (same names as the migrations created).
    __table_args__ = (
        Index("ix_fqm_intent_id", "intent_id", unique=True),
        Index("ix_fqm_run_id", "run_id"),
        Index("ix_fqm_strategy_id", "strategy_id"),
        Index("ix_fqm_strategy_symbol", "strategy_id", "symbol"),
        Index("ix_fqm_symbol", "symbol"),
    )

    record_id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True)
    run_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    intent_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    fill_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    strategy_id: Mapped[str] = mapped_column(String(128), nullable=False)
    symbol: Mapped[str] = mapped_column(String(16), nullable=False)

    signal_timestamp: Mapped[UTCDateTime] = mapped_column(UTCDateTimeType(), nullable=False)
    submission_timestamp: Mapped[UTCDateTime] = mapped_column(UTCDateTimeType(), nullable=False)
    fill_timestamp: Mapped[UTCDateTime | None] = mapped_column(UTCDateTimeType(), nullable=True)
    submission_latency_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    fill_latency_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)

    reference_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    fill_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    expected_fill_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    slippage_per_share: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    slippage_notional: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    slippage_bps: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    fill_vs_expected_bps: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)

    commission_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    spread_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    slippage_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    total_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)

    policy_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    is_adverse_fill: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    policy_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    policy_metadata_json = synonym("policy_metadata")
