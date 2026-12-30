from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from autonomous_trading_platform.storage.parquet.compute_checksum import (
    TABLE_CHECKSUM_ALGORITHM,
    compute_table_checksum,
)

from .atomic import write_text_atomically
from .datasets import (
    ADJUSTED_BARS_DATASET,
    CORPORATE_ACTIONS_DATASET,
    RAW_BARS_DATASET,
    ParquetDataset,
)
from .fragments import fragment_file_name_template
from .metadata import (
    attach_metadata,
    build_dataset_artifact_metadata,
    build_metadata,
)
from .paths import dataset_version_root, exchange_date

# What _metadata.json's checksum is once a version has been appended to more than once:
# sha256 over the previous value, a newline and the appended table's own checksum. It
# covers every append in order; it is not a checksum of the version's rows (that would
# mean reading the whole version on every 5-minute append). The end-of-day compaction
# replaces it with the table checksum of the rows on disk.
APPEND_CHAIN_CHECKSUM = "sha256-chain-of-append-checksums-v1"


def _has_column(table: pa.Table, column_name: str) -> bool:
    return column_name in table.schema.names


def bar_partition_dates(timestamps: Sequence[datetime | None]) -> list[date | None]:
    """The partition date of each bar timestamp: the date the ``date`` column and the
    ``year=``/``month=`` folders are derived from. It is the exchange date
    (``paths.exchange_date``), not the UTC date."""
    dates: list[date | None] = []
    for value in timestamps:
        if value is None:
            dates.append(None)
            continue

        if isinstance(value, datetime):
            dates.append(exchange_date(value))
            continue

        raise TypeError(f"Unsupported timestamp value type for partitioning: {type(value)!r}")
    return dates


def add_bar_partition_columns(table: pa.Table) -> pa.Table:
    result = table

    date_values: list[date | None]

    if _has_column(result, "date"):
        date_values = result["date"].to_pylist()
    else:
        date_values = bar_partition_dates(result["timestamp"].to_pylist())
        result = result.append_column("date", pa.array(date_values, type=pa.date32()))

    if not _has_column(result, "year"):
        years = [str(value.year) if value is not None else None for value in date_values]
        result = result.append_column("year", pa.array(years, type=pa.string()))

    if not _has_column(result, "month"):
        months = [f"{value.month:02d}" if value is not None else None for value in date_values]
        result = result.append_column("month", pa.array(months, type=pa.string()))

    return result


def add_corporate_action_partition_columns(table: pa.Table) -> pa.Table:
    result = table
    effective_dates = result["effective_date"]

    if not _has_column(result, "date"):
        result = result.append_column("date", effective_dates)

    if not _has_column(result, "year"):
        years = pc.strftime(effective_dates, format="%Y")
        result = result.append_column("year", years)

    if not _has_column(result, "month"):
        months = pc.strftime(effective_dates, format="%m")
        result = result.append_column("month", months)

    return result


def prepare_partition_columns(
    table: pa.Table,
    dataset: ParquetDataset,
) -> pa.Table:
    if dataset in (RAW_BARS_DATASET, ADJUSTED_BARS_DATASET):
        return add_bar_partition_columns(table)

    if dataset == CORPORATE_ACTIONS_DATASET:
        return add_corporate_action_partition_columns(table)

    return table


def _list_parquet_files(root: Path) -> list[Path]:
    if not root.exists():
        return []
    return sorted(path for path in root.rglob("*.parquet") if path.is_file())


def _write_artifact_metadata_file(root: Path, metadata: dict) -> None:
    write_text_atomically(root / "_metadata.json", json.dumps(metadata, indent=2))


def _read_artifact_metadata_file(root: Path) -> dict | None:
    """The version's _metadata.json; None when there is none or it does not parse (the
    old writer rewrote it in place, so a crash could leave half a file)."""
    path = root / "_metadata.json"
    if not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return loaded if isinstance(loaded, dict) else None


def _rows_on_disk(root: Path) -> int:
    return sum(pq.read_metadata(path).num_rows for path in _list_parquet_files(root))


def _accumulate_append(
    artifact_metadata: dict,
    *,
    previous: dict | None,
    rows_before: int | None,
) -> dict:
    """Folds one append into what _metadata.json already says (backlog [6.5 #3]).

    ``artifact_metadata`` describes the table just appended. ``previous`` is the file as
    it was before; ``rows_before`` is given when ``previous`` cannot be trusted for the
    totals (written by the old writer, which kept the last append only, or unreadable)
    and is then the row count taken from the files themselves.
    """
    appended_rows = artifact_metadata["row_count"]
    appended_checksum = artifact_metadata["checksum"]
    metadata = {
        **artifact_metadata,
        "first_ingestion_timestamp": artifact_metadata["ingestion_timestamp"],
        "append_count": 1,
        "last_append_checksum": appended_checksum,
        "last_append_row_count": appended_rows,
    }
    if previous is None and rows_before is None:
        return metadata

    tracked = previous is not None and isinstance(previous.get("append_count"), int)
    previous = previous or {}
    if tracked:
        metadata["row_count"] = int(previous.get("row_count", 0)) + appended_rows
        metadata["append_count"] = previous["append_count"] + 1
        if previous.get("accumulated_from_legacy_metadata"):
            metadata["accumulated_from_legacy_metadata"] = True
    else:
        metadata["row_count"] = int(rows_before or 0) + appended_rows
        metadata["append_count"] = 2  # everything that was there counts as one
        metadata["accumulated_from_legacy_metadata"] = True
    metadata["first_ingestion_timestamp"] = previous.get(
        "first_ingestion_timestamp",
        previous.get("ingestion_timestamp", artifact_metadata["ingestion_timestamp"]),
    )
    chained = f"{previous.get('checksum', '')}\n{appended_checksum}"
    metadata["checksum"] = hashlib.sha256(chained.encode("utf-8")).hexdigest()
    metadata["checksum_algorithm"] = APPEND_CHAIN_CHECKSUM
    return metadata


def _ensure_dataset_version_is_new(root: Path) -> None:
    if not root.exists():
        return

    existing_parquet_files = list(root.rglob("*.parquet"))
    metadata_file = root / "_metadata.json"

    if existing_parquet_files or metadata_file.exists():
        raise FileExistsError(f"Dataset version already exists and is immutable: {root}")


def write_table(
    table: pa.Table,
    dataset: ParquetDataset,
    base_path: str | Path,
    dataset_version: str,
    *,
    allow_existing: bool = False,
) -> None:
    ingestion_timestamp = datetime.now(UTC).isoformat()

    table = prepare_partition_columns(table, dataset)
    row_count = table.num_rows
    # The checksum is of the rows as they are stored (the dataset's own column types),
    # so it can be recomputed from the files: read the version, cast to dataset.schema,
    # compute_table_checksum (backlog [6.5 #5]).
    table = table.cast(dataset.schema)
    checksum = compute_table_checksum(table)

    metadata = build_metadata(
        dataset=dataset,
        dataset_version=dataset_version,
        ingestion_timestamp=ingestion_timestamp,
        checksum=checksum,
        checksum_algorithm=TABLE_CHECKSUM_ALGORITHM,
    )

    schema_with_meta = attach_metadata(dataset.schema, metadata)
    table = table.cast(schema_with_meta)

    root = dataset_version_root(base_path, dataset, dataset_version)

    previous_metadata: dict | None = None
    rows_before: int | None = None
    if not allow_existing:
        _ensure_dataset_version_is_new(root)
    else:
        previous_metadata = _read_artifact_metadata_file(root)
        untracked = previous_metadata is None or not isinstance(
            previous_metadata.get("append_count"), int
        )
        if untracked and _list_parquet_files(root):
            # Files with no usable totals beside them: count what is really there,
            # once; from the next append on the totals are carried in the file.
            rows_before = _rows_on_disk(root)

    partition_fields = [dataset.schema.field(col) for col in dataset.partition_cols]
    hive_partitioning = ds.partitioning(pa.schema(partition_fields), flavor="hive")

    ds.write_dataset(
        table,
        base_dir=str(root),
        format="parquet",
        partitioning=hive_partitioning,
        existing_data_behavior="overwrite_or_ignore" if allow_existing else "error",
        # The name carries the write time: when a bar is in two fragments, the newer
        # write wins in the reader and in compaction (see fragments.py).
        basename_template=fragment_file_name_template(),
    )

    parquet_files = _list_parquet_files(root)
    file_count = len(parquet_files)
    total_file_size_bytes = sum(path.stat().st_size for path in parquet_files)

    artifact_metadata = build_dataset_artifact_metadata(
        dataset=dataset,
        dataset_version=dataset_version,
        ingestion_timestamp=ingestion_timestamp,
        checksum=checksum,
        row_count=row_count,
        file_count=file_count,
        total_file_size_bytes=total_file_size_bytes,
        partition_columns=dataset.partition_cols,
        checksum_algorithm=TABLE_CHECKSUM_ALGORITHM,
    )
    artifact_metadata = _accumulate_append(
        artifact_metadata, previous=previous_metadata, rows_before=rows_before
    )

    _write_artifact_metadata_file(root, artifact_metadata)
