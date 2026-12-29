from __future__ import annotations

from sqlalchemy import ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from autonomous_trading_platform.contracts.common.types import UTCDateTime

from .base import Base
from .helpers.sa_types import UTCDateTimeType


class Checksums(Base):
    __tablename__ = "checksums"
    # Declared to match the migrated schema (same names as the migrations created).
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_version"],
            ["dataset_versions.dataset_version_id"],
            name="fk_checksums_dataset_version",
        ),
        UniqueConstraint(
            "dataset_version", "object_path", name="uq_checksums_dataset_version_object_path"
        ),
        Index("ix_checksums_dataset_version", "dataset_version"),
    )
    checksum_id: Mapped[str] = mapped_column(String(64), primary_key=True)

    dataset_version: Mapped[str] = mapped_column(String(64), nullable=False)
    object_type: Mapped[str] = mapped_column(String(64), nullable=False)
    object_path: Mapped[str] = mapped_column(String(255), nullable=False)
    checksum_algorithm: Mapped[str] = mapped_column(String(32), nullable=False)
    checksum_value: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[UTCDateTime] = mapped_column(UTCDateTimeType(), nullable=False)
