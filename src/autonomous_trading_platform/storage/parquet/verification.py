"""Checks of a dataset version on disk against what was stored when it was written.

Two independent checks:

* **Table checksum** (``verify_table_checksum``): the rows of the whole version, read
  back from its files, against ``_metadata.json``'s ``checksum``. Possible for versions
  written with the canonical algorithm (``checksum_algorithm`` =
  ``sha256-arrow-ipc-canonical-v2``); it holds across compaction, because it does not
  depend on how the rows are split over files.
* **File checksums** (``check_files_against_checksums``): each file's sha256 against
  the value registered for it. The caller supplies the registered values (they live in
  the ``checksums`` table; this module does no database I/O).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

import pyarrow as pa
import pyarrow.parquet as pq

from .compute_checksum import (
    TABLE_CHECKSUM_V1,
    TABLE_CHECKSUM_V2,
    compute_file_checksum,
    compute_table_checksum,
    table_checksum_matches,
)
from .datasets import ParquetDataset
from .paths import dataset_version_root

METADATA_FILE = "_metadata.json"
_HIVE_NULL = "__HIVE_DEFAULT_PARTITION__"

MATCH = "match"
MISMATCH = "mismatch"
# A legacy (v1) value that could not be reproduced: says nothing either way, because v1
# depends on how the table was held in memory when it was written.
LEGACY_UNVERIFIABLE = "legacy_unverifiable"
# No _metadata.json, no checksum in it, or a checksum that is not of the table's rows
# (a staged build's own value, an appended version's running value).
NO_TABLE_CHECKSUM = "no_table_checksum"


def list_data_files(
    dataset: ParquetDataset, base_path: str | Path, dataset_version: str
) -> list[Path]:
    """Every Parquet data file of the version, in path order. Names that start with an
    underscore are not data (a file being written, a plan, a seal)."""
    root = dataset_version_root(base_path, dataset, dataset_version)
    if not root.is_dir():
        return []
    return sorted(
        path for path in root.rglob("*.parquet") if path.is_file() and not path.name.startswith("_")
    )


def read_artifact_metadata(
    dataset: ParquetDataset, base_path: str | Path, dataset_version: str
) -> dict[str, object] | None:
    path = dataset_version_root(base_path, dataset, dataset_version) / METADATA_FILE
    if not path.is_file():
        return None
    loaded = json.loads(path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else None


def _partition_values(path: Path, root: Path) -> dict[str, str | None]:
    values: dict[str, str | None] = {}
    for part in path.relative_to(root).parts[:-1]:
        if "=" in part:
            name, raw = part.split("=", 1)
            values[name] = None if raw == _HIVE_NULL else unquote(raw)
    return values


def read_version_rows(
    dataset: ParquetDataset, base_path: str | Path, dataset_version: str
) -> pa.Table:
    """Every row of the version in the dataset's own schema, whatever files hold them.

    Each file is read by itself; a column the file does not store is taken from its
    ``name=value`` folders (as text, cast to the schema's type: ``month=03`` stays
    ``"03"``). Raises ValueError when a schema column is in neither place.
    """
    root = dataset_version_root(base_path, dataset, dataset_version)
    tables: list[pa.Table] = []
    for path in list_data_files(dataset, base_path, dataset_version):
        table = pq.ParquetFile(str(path)).read()
        from_folders = _partition_values(path, root)
        for schema_field in dataset.schema:
            if schema_field.name in table.column_names:
                continue
            if schema_field.name not in from_folders:
                raise ValueError(
                    f"{path}: column {schema_field.name!r} is neither stored in the file "
                    "nor a partition folder"
                )
            column = pa.array([from_folders[schema_field.name]] * table.num_rows, type=pa.string())
            table = table.append_column(schema_field.name, column.cast(schema_field.type))
        tables.append(table.select(dataset.schema.names).cast(dataset.schema))
    if not tables:
        return dataset.schema.empty_table()
    return pa.concat_tables(tables)


@dataclass(frozen=True)
class TableChecksumCheck:
    status: str
    algorithm: str | None = None
    expected: str | None = None
    actual: str | None = None
    expected_row_count: int | None = None
    actual_row_count: int | None = None
    detail: str | None = None

    @property
    def ok(self) -> bool:
        """False only for a real mismatch."""
        return self.status != MISMATCH


def verify_table_checksum(
    dataset: ParquetDataset, base_path: str | Path, dataset_version: str
) -> TableChecksumCheck:
    """Recomputes the version's table checksum from its files and compares it with
    ``_metadata.json``."""
    metadata = read_artifact_metadata(dataset, base_path, dataset_version)
    expected = metadata.get("checksum") if metadata else None
    if not isinstance(expected, str) or not expected:
        return TableChecksumCheck(status=NO_TABLE_CHECKSUM, detail="no checksum in _metadata.json")
    assert metadata is not None
    raw_algorithm = metadata.get("checksum_algorithm")
    algorithm = raw_algorithm if isinstance(raw_algorithm, str) else None
    raw_rows = metadata.get("row_count")
    expected_rows = raw_rows if isinstance(raw_rows, int) else None

    if algorithm not in (None, TABLE_CHECKSUM_V1, TABLE_CHECKSUM_V2):
        return TableChecksumCheck(
            status=NO_TABLE_CHECKSUM,
            algorithm=algorithm,
            expected=expected,
            expected_row_count=expected_rows,
            detail="the stored checksum is not a checksum of the version's rows",
        )

    try:
        table = read_version_rows(dataset, base_path, dataset_version)
    except ValueError as exc:
        if algorithm == TABLE_CHECKSUM_V2:
            raise
        return TableChecksumCheck(
            status=LEGACY_UNVERIFIABLE, algorithm=algorithm, expected=expected, detail=str(exc)
        )

    if algorithm == TABLE_CHECKSUM_V2:
        actual = compute_table_checksum(table)
        same = actual == expected and expected_rows in (None, table.num_rows)
        return TableChecksumCheck(
            status=MATCH if same else MISMATCH,
            algorithm=algorithm,
            expected=expected,
            actual=actual,
            expected_row_count=expected_rows,
            actual_row_count=table.num_rows,
        )

    matches = table_checksum_matches(table, expected, algorithm=None)
    return TableChecksumCheck(
        status=MATCH if matches else LEGACY_UNVERIFIABLE,
        algorithm=TABLE_CHECKSUM_V1,
        expected=expected,
        expected_row_count=expected_rows,
        actual_row_count=table.num_rows,
        detail=None
        if matches
        else "a legacy checksum depends on the in-memory layout at write time; "
        "use the file checksums for this version",
    )


@dataclass(frozen=True)
class FileChecksumReport:
    """Files of one version against their registered sha256."""

    dataset_version: str
    verified: tuple[Path, ...] = ()
    # On disk with no registered checksum.
    unregistered: tuple[Path, ...] = ()
    # (file, registered value, value found)
    mismatched: tuple[tuple[Path, str, str], ...] = ()
    # Registered paths with no file on disk.
    missing: tuple[str, ...] = field(default=())

    @property
    def ok(self) -> bool:
        return not self.problems()

    def problems(self) -> list[str]:
        """What makes the version corrupt; empty when nothing does.

        A registered file that does not match always counts. A registered file that is
        gone counts only when other files of the version were found under their
        registered paths: rows that match no file at all were registered under another
        DATA_ROOT (or the version is not on this box), which is not corruption.
        """
        found = [
            f"checksum mismatch for {path}: expected {expected}, got {actual}"
            for path, expected, actual in self.mismatched
        ]
        if self.missing and (self.verified or self.mismatched):
            found.extend(f"registered file is missing: {path}" for path in self.missing)
        return found

    def summary(self) -> dict[str, object]:
        return {
            "dataset_version": self.dataset_version,
            "verified": len(self.verified),
            "unregistered": len(self.unregistered),
            "mismatched": [str(path) for path, _expected, _actual in self.mismatched],
            "missing": list(self.missing),
        }


def check_files_against_checksums(
    *, dataset_version: str, files: list[Path], registered: Mapping[str, str]
) -> FileChecksumReport:
    """``registered``: object path (as it was registered, ``str(path)``) -> sha256."""
    verified: list[Path] = []
    unregistered: list[Path] = []
    mismatched: list[tuple[Path, str, str]] = []
    on_disk = {str(path) for path in files}
    for path in files:
        expected = registered.get(str(path))
        if expected is None:
            unregistered.append(path)
            continue
        actual = compute_file_checksum(path)
        if actual == expected:
            verified.append(path)
        else:
            mismatched.append((path, expected, actual))
    missing = sorted(
        object_path
        for object_path in registered
        if object_path not in on_disk and not Path(object_path).exists()
    )
    return FileChecksumReport(
        dataset_version=dataset_version,
        verified=tuple(verified),
        unregistered=tuple(unregistered),
        mismatched=tuple(mismatched),
        missing=tuple(missing),
    )
