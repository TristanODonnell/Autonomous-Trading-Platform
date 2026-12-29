from __future__ import annotations

import os
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .datasets import ParquetDataset

# The exchange whose calendar a bar's partition date follows (US equities).
EXCHANGE_TIMEZONE = ZoneInfo("America/New_York")


def exchange_date(timestamp: datetime) -> date:
    """The exchange's calendar date of a bar timestamp: the session the bar belongs to.

    It is what the ``date`` column and the ``year=``/``month=`` folders of a bars dataset
    are derived from (backlog [6.5 #8]). A timestamp without a zone is taken as UTC, as
    everywhere in the bar schema. For any time inside the regular session (09:30 to
    16:00 New York, 13:30 to 21:00 UTC at the widest) this is also the UTC date; the
    two differ only from 19:00 or 20:00 New York until midnight.
    """
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    return timestamp.astimezone(EXCHANGE_TIMEZONE).date()


def get_data_root() -> Path:
    return Path(os.environ.get("DATA_ROOT", "data"))


def format_partition_value(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()

    if isinstance(value, date):
        return value.isoformat()

    if isinstance(value, str):
        return value.upper() if value.isalpha() and len(value) <= 10 else value

    return str(value)


def dataset_version_root(
    base_path: str | Path,
    dataset: ParquetDataset,
    dataset_version: str,
) -> Path:
    root = Path(base_path)
    for part in dataset.root_parts:
        root = root / part
    return root / f"dataset_version={dataset_version}"


def partition_path(
    base_path: str | Path,
    dataset: ParquetDataset,
    dataset_version: str,
    partitions: dict[str, Any],
) -> Path:
    path = dataset_version_root(base_path, dataset, dataset_version)

    for col in dataset.partition_cols:
        if col not in partitions:
            raise ValueError(f"Missing partition value for column: {col}")
        path = path / f"{col}={format_partition_value(partitions[col])}"

    return path


def partition_file_path(
    base_path: str | Path,
    dataset: ParquetDataset,
    dataset_version: str,
    partitions: dict[str, Any],
    filename: str = "data.parquet",
) -> Path:
    return partition_path(base_path, dataset, dataset_version, partitions) / filename
