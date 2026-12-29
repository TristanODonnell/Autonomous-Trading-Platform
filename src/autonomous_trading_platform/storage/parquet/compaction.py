"""Compaction of bar partitions: many ``part-*.parquet`` fragments into one ``data.parquet``.

Live and replay ingestion append one fragment per symbol per 5-minute cycle. Compaction
merges a partition's fragments (and its ``data.parquet``, when an earlier compaction left
one) into a single ``data.parquet``, deduplicated by ``bar_id`` (the newest write wins)
and sorted by timestamp.

The rules that keep it from losing bars (backlog [6.5 #2]):

* a fragment is deleted only after it was read and its rows are in the new
  ``data.parquet``; a fragment that could not be read stays where it is and is logged;
* an existing ``data.parquet`` that cannot be read is never replaced: the partition is
  left exactly as it was (a new file from the fragments alone would drop every bar
  compacted before);
* the new file is written under a temporary name, read back and compared with what was
  meant to be written, and only then renamed over ``data.parquet``; fragments are
  deleted after the rename.

A crash at any point therefore leaves either the old partition, or the new
``data.parquet`` plus some fragments whose rows it already holds; readers deduplicate
that overlap by ``bar_id`` (see ``reader.py``) and the next compaction removes it.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from .atomic import WRITING_PREFIX, WRITING_SUFFIX, _temporary_path, write_text_atomically
from .compute_checksum import TABLE_CHECKSUM_ALGORITHM, compute_table_checksum
from .datasets import ParquetDataset
from .fragments import FRAGMENT_GLOB, list_fragments
from .metadata import build_dataset_artifact_metadata
from .paths import dataset_version_root
from .verification import (
    METADATA_FILE,
    list_data_files,
    read_artifact_metadata,
    read_version_rows,
)

logger = logging.getLogger(__name__)

DATA_FILE_NAME = "data.parquet"

COMPACTED = "compacted"
NOTHING_TO_COMPACT = "nothing_to_compact"
NO_READABLE_FRAGMENT = "no_readable_fragment"
SKIPPED_UNREADABLE_DATA_FILE = "skipped_unreadable_data_file"
FAILED = "failed"


@dataclass(frozen=True)
class PartitionCompactionResult:
    partition_dir: Path
    status: str
    rows: int = 0
    # Read, merged into data.parquet and deleted.
    fragments_merged: tuple[Path, ...] = ()
    # Could not be read: left in place, with the error.
    fragments_unreadable: tuple[tuple[Path, str], ...] = ()
    # Merged, but the delete failed: left in place (their rows are in data.parquet).
    fragments_not_deleted: tuple[Path, ...] = ()
    error: str | None = None

    @property
    def data_file(self) -> Path:
        return self.partition_dir / DATA_FILE_NAME

    @property
    def clean(self) -> bool:
        """True when nothing was left behind or skipped."""
        return (
            self.status in (COMPACTED, NOTHING_TO_COMPACT)
            and not self.fragments_unreadable
            and not self.fragments_not_deleted
        )

    def problems(self) -> list[str]:
        """One line per thing an operator should look at; empty when ``clean``."""
        found: list[str] = []
        if self.status == SKIPPED_UNREADABLE_DATA_FILE:
            found.append(f"{self.data_file}: unreadable, partition not compacted ({self.error})")
        elif self.status == FAILED:
            found.append(f"{self.partition_dir}: compaction failed, nothing deleted ({self.error})")
        for path, error in self.fragments_unreadable:
            found.append(f"{path}: unreadable fragment kept ({error})")
        for path in self.fragments_not_deleted:
            found.append(f"{path}: merged fragment could not be deleted")
        return found


def _read_single_file(path: Path) -> pa.Table:
    # ParquetFile.read(), not pq.read_table(): read_table on a file inside a hive tree
    # runs the dataset scanner over the partition and fails on mixed column encodings.
    return pq.ParquetFile(str(path)).read()


def _dedupe_and_sort(combined: pa.Table) -> pa.Table:
    """Keep the last occurrence per bar_id (the newest write wins), ascending by timestamp."""
    seen: dict[str, int] = {}
    for index, bar_id in enumerate(combined.column("bar_id").to_pylist()):
        seen[bar_id] = index
    table = combined.take(pa.array(sorted(seen.values()), type=pa.int64()))
    return table.sort_by([("timestamp", "ascending")])


def compact_bar_partition(partition_dir: str | Path) -> PartitionCompactionResult:
    """Compacts one ``symbol=/year=/month=`` directory of a bars dataset version.

    Never raises for a file it cannot read or write: the outcome, with every file left
    behind and why, is in the result and in the log (level ERROR).
    """
    part_dir = Path(partition_dir)
    # Oldest write first, so the last occurrence of a bar_id is the newest write.
    fragments = list_fragments(part_dir) if part_dir.is_dir() else []
    if not fragments:
        return PartitionCompactionResult(partition_dir=part_dir, status=NOTHING_TO_COMPACT)

    data_file = part_dir / DATA_FILE_NAME
    tables: list[pa.Table] = []
    if data_file.exists():
        try:
            tables.append(_read_single_file(data_file))
        except Exception as exc:
            logger.error(
                "parquet_compaction.unreadable_data_file: %s could not be read, so the "
                "partition is left as it is (%d fragment(s) not compacted): %s",
                data_file,
                len(fragments),
                exc,
            )
            return PartitionCompactionResult(
                partition_dir=part_dir,
                status=SKIPPED_UNREADABLE_DATA_FILE,
                error=f"{type(exc).__name__}: {exc}",
            )

    readable: list[Path] = []
    unreadable: list[tuple[Path, str]] = []
    for fragment in fragments:
        try:
            tables.append(_read_single_file(fragment))
        except Exception as exc:
            logger.error(
                "parquet_compaction.unreadable_fragment: %s could not be read and is "
                "kept (not compacted, not deleted): %s",
                fragment,
                exc,
            )
            unreadable.append((fragment, f"{type(exc).__name__}: {exc}"))
        else:
            readable.append(fragment)

    if not readable:
        return PartitionCompactionResult(
            partition_dir=part_dir,
            status=NO_READABLE_FRAGMENT,
            fragments_unreadable=tuple(unreadable),
        )

    writing = _temporary_path(data_file)
    try:
        table = _dedupe_and_sort(pa.concat_tables(tables, promote_options="default"))
        pq.write_table(table, writing)
        written = _read_single_file(writing)
        if written.num_rows != table.num_rows or set(written.column("bar_id").to_pylist()) != set(
            table.column("bar_id").to_pylist()
        ):
            raise OSError(
                f"compacted file does not read back as written "
                f"({written.num_rows} rows on disk, {table.num_rows} expected)"
            )
        os.replace(writing, data_file)
    except Exception as exc:
        logger.error(
            "parquet_compaction.failed: %s was not compacted and nothing was deleted: %s",
            part_dir,
            exc,
        )
        return PartitionCompactionResult(
            partition_dir=part_dir,
            status=FAILED,
            fragments_unreadable=tuple(unreadable),
            error=f"{type(exc).__name__}: {exc}",
        )
    finally:
        writing.unlink(missing_ok=True)

    not_deleted: list[Path] = []
    merged: list[Path] = []
    for fragment in readable:
        try:
            fragment.unlink()
        except FileNotFoundError:
            merged.append(fragment)
        except OSError as exc:
            logger.error(
                "parquet_compaction.fragment_not_deleted: %s is merged into %s but could "
                "not be deleted: %s",
                fragment,
                data_file,
                exc,
            )
            not_deleted.append(fragment)
        else:
            merged.append(fragment)

    return PartitionCompactionResult(
        partition_dir=part_dir,
        status=COMPACTED,
        rows=table.num_rows,
        fragments_merged=tuple(merged),
        fragments_unreadable=tuple(unreadable),
        fragments_not_deleted=tuple(not_deleted),
    )


def fragment_partition_dirs(
    dataset: ParquetDataset, base_path: str | Path, dataset_version: str
) -> list[Path]:
    """Every directory of the version that holds at least one fragment, in path order."""
    root = dataset_version_root(base_path, dataset, dataset_version)
    if not root.is_dir():
        return []
    return sorted({path.parent for path in root.rglob(FRAGMENT_GLOB) if path.is_file()})


def compact_bar_dataset_version(
    dataset: ParquetDataset, base_path: str | Path, dataset_version: str
) -> list[PartitionCompactionResult]:
    """Compacts every partition of a bars dataset version that has fragments."""
    return [
        compact_bar_partition(part_dir)
        for part_dir in fragment_partition_dirs(dataset, base_path, dataset_version)
    ]


def write_compacted_version_metadata(
    dataset: ParquetDataset,
    base_path: str | Path,
    dataset_version: str,
    *,
    compacted_at: datetime,
) -> dict[str, Any]:
    """Rewrites ``_metadata.json`` to describe the rows on disk after a compaction.

    While a version is appended to, the file carries running totals: every appended
    row counted (a bar ingested twice counts twice) and a chain over the appends'
    checksums. Once the version is compacted the real numbers are cheap to state: the
    row count on disk and the table checksum of those rows, which
    ``verification.verify_table_checksum`` can then recompute at any time. What the
    appends recorded (first and last append time, how many, rows appended) is kept.

    Call it only when no fragment was left behind: it reads every file of the version.
    """
    root = dataset_version_root(base_path, dataset, dataset_version)
    try:
        previous = read_artifact_metadata(dataset, base_path, dataset_version) or {}
    except ValueError:
        previous = {}
    rows = read_version_rows(dataset, base_path, dataset_version)
    files = list_data_files(dataset, base_path, dataset_version)
    stamp = compacted_at.isoformat()
    metadata: dict[str, Any] = {
        **previous,
        **build_dataset_artifact_metadata(
            dataset=dataset,
            dataset_version=dataset_version,
            ingestion_timestamp=str(previous.get("ingestion_timestamp", stamp)),
            checksum=compute_table_checksum(rows),
            row_count=rows.num_rows,
            file_count=len(files),
            total_file_size_bytes=sum(path.stat().st_size for path in files),
            partition_columns=dataset.partition_cols,
            checksum_algorithm=TABLE_CHECKSUM_ALGORITHM,
        ),
        "compacted_at": stamp,
    }
    if "row_count" in previous:
        metadata["appended_row_count"] = previous.get("appended_row_count", previous["row_count"])
    write_text_atomically(root / METADATA_FILE, json.dumps(metadata, indent=2))
    return metadata


__all__ = [
    "COMPACTED",
    "DATA_FILE_NAME",
    "FAILED",
    "FRAGMENT_GLOB",
    "NOTHING_TO_COMPACT",
    "NO_READABLE_FRAGMENT",
    "SKIPPED_UNREADABLE_DATA_FILE",
    "WRITING_PREFIX",
    "WRITING_SUFFIX",
    "PartitionCompactionResult",
    "compact_bar_dataset_version",
    "compact_bar_partition",
    "fragment_partition_dirs",
    "write_compacted_version_metadata",
]
