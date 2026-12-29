from __future__ import annotations

from datetime import date

from sqlalchemy import Date, ForeignKeyConstraint, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from autonomous_trading_platform.contracts.common.types import UTCDateTime

from .base import Base
from .helpers.sa_types import UTCDateTimeType


class SymbolDateCoverage(Base):
    __tablename__ = "symbol_date_coverages"
    # Declared to match the migrated schema (same names as the migrations created).
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_version"],
            ["dataset_versions.dataset_version_id"],
            name="fk_symbol_date_coverages_dataset_version",
        ),
        UniqueConstraint(
            "dataset_version",
            "symbol",
            "date",
            name="uq_symbol_date_coverages_dataset_version_symbol_date",
        ),
        Index("ix_symbol_date_coverages_dataset_symbol_date", "dataset_version", "symbol", "date"),
        Index("ix_symbol_date_coverages_dataset_version", "dataset_version"),
        Index("ix_symbol_date_coverages_symbol", "symbol"),
    )
    coverage_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(64), nullable=False)
    expected_bar_count: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_bar_count: Mapped[int] = mapped_column(Integer, nullable=False)
    completeness_status: Mapped[str] = mapped_column(String(32), nullable=False)
    gap_summary: Mapped[str | None] = mapped_column(String, nullable=True)
    updated_at: Mapped[UTCDateTime] = mapped_column(UTCDateTimeType(), nullable=False)
