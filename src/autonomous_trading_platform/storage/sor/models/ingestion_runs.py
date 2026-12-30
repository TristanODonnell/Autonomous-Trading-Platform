from __future__ import annotations

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKeyConstraint, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from autonomous_trading_platform.contracts.common.enums import RunType
from autonomous_trading_platform.contracts.common.types import UTCDateTime

from .base import Base
from .helpers.sa_types import UTCDateTimeType


def _enum_values(enum_cls):
    return [member.value if member is RunType.GOVERNANCE else member.name for member in enum_cls]


class IngestionRuns(Base):
    __tablename__ = "ingestion_runs"
    # Declared to match the migrated schema (same names as the migrations created).
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_version"],
            ["dataset_versions.dataset_version_id"],
            name="fk_ingestion_runs_dataset_version",
        ),
        Index("ix_ingestion_runs_dataset_version", "dataset_version"),
        Index("ix_ingestion_runs_started_at", "started_at"),
        Index("ix_ingestion_runs_status", "status"),
        Index("ix_ingestion_runs_status_started_at", "status", "started_at"),
    )

    ingestion_run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[UTCDateTime] = mapped_column(UTCDateTimeType(), nullable=False)
    run_timestamp: Mapped[UTCDateTime] = mapped_column(UTCDateTimeType(), nullable=False)
    run_type: Mapped[RunType] = mapped_column(
        SAEnum(RunType, name="run_type_enum", values_callable=_enum_values),
        nullable=False,
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    started_at: Mapped[UTCDateTime] = mapped_column(UTCDateTimeType(), nullable=False)
    completed_at: Mapped[UTCDateTime | None] = mapped_column(
        UTCDateTimeType(),
        nullable=True,
    )
    error_message: Mapped[str | None] = mapped_column(String, nullable=True)

    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    file_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
