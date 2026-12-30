"""A dataset version written in named parts, so a build that stops goes on where it stopped.

``write_table`` writes a version in one go and refuses to touch it again, which is right
for a table held in memory. A version of tens of millions of rows, asked of a provider
over an hour, is written a request at a time, and a build that dies at request three
thousand must not ask the first three thousand again. So a version here has three kinds
of file under its root:

- **A part**: one Parquet file, named by the build. It is written under another name
  and renamed, so a file under its own name is whole (a rename happens or does not).
- **The plan** (``_plan.json``): what the build means to write, put there before the
  first part. Its text is the build's own; this module keeps it and gives it back.
- **The seal** (``_metadata.json``, the file ``write_table`` leaves): written when every
  part is there. A version with a plan and no seal is unfinished: it is registered
  nowhere, nothing reads it, and a build that finds it goes on from it.

A name that starts with an underscore is skipped by every reader of a Parquet dataset
here, so neither the plan nor a half-written part is ever read as data.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from autonomous_trading_platform.storage.parquet.compute_checksum import (
    TABLE_CHECKSUM_ALGORITHM,
    compute_table_checksum,
)

from .datasets import ParquetDataset
from .metadata import attach_metadata, build_dataset_artifact_metadata, build_metadata
from .paths import dataset_version_root

PLAN_FILE = "_plan.json"
SEAL_FILE = "_metadata.json"
_WRITING = "_writing-"
_VERSION_FOLDER = "dataset_version="
# A part's name: letters, digits, dots, dashes and equals signs; no folder, and no
# leading underscore (that is how a file that is not data is told apart).
_PART_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.=-]*$")


def _root(dataset: ParquetDataset, base_path: str | Path, dataset_version: str) -> Path:
    return dataset_version_root(base_path, dataset, dataset_version)


def is_sealed(dataset: ParquetDataset, base_path: str | Path, dataset_version: str) -> bool:
    return (_root(dataset, base_path, dataset_version) / SEAL_FILE).is_file()


def write_plan(
    dataset: ParquetDataset, base_path: str | Path, dataset_version: str, text: str
) -> Path:
    """Starts a version: its folder and its plan. Raises FileExistsError when the
    version is there already, with a plan, a part or a seal."""
    root = _root(dataset, base_path, dataset_version)
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"Dataset version already exists: {root}")
    root.mkdir(parents=True, exist_ok=True)
    path = root / PLAN_FILE
    _write_whole(path, text.encode("utf-8"))
    return path


def read_plan(dataset: ParquetDataset, base_path: str | Path, dataset_version: str) -> str | None:
    path = _root(dataset, base_path, dataset_version) / PLAN_FILE
    return path.read_text(encoding="utf-8") if path.is_file() else None


def unfinished_versions(dataset: ParquetDataset, base_path: str | Path) -> list[str]:
    """Versions of ``dataset`` under ``base_path`` with a plan and no seal, oldest first
    (a version id starts with the time it was made)."""
    parent = _root(dataset, base_path, "any").parent
    if not parent.is_dir():
        return []
    return sorted(
        folder.name[len(_VERSION_FOLDER) :]
        for folder in parent.iterdir()
        if folder.is_dir()
        and folder.name.startswith(_VERSION_FOLDER)
        and (folder / PLAN_FILE).is_file()
        and not (folder / SEAL_FILE).is_file()
    )


def part_path(
    dataset: ParquetDataset, base_path: str | Path, dataset_version: str, name: str
) -> Path:
    if not _PART_NAME.match(name):
        raise ValueError(f"not a part's name: {name!r}")
    return _root(dataset, base_path, dataset_version) / f"{name}.parquet"


def part_names(dataset: ParquetDataset, base_path: str | Path, dataset_version: str) -> list[str]:
    """The parts on disk, by name. A file being written is not one."""
    root = _root(dataset, base_path, dataset_version)
    if not root.is_dir():
        return []
    return sorted(
        path.stem
        for path in root.glob("*.parquet")
        if path.is_file() and not path.name.startswith("_")
    )


def write_part(
    table: pa.Table,
    dataset: ParquetDataset,
    base_path: str | Path,
    dataset_version: str,
    name: str,
) -> Path:
    """Writes one part of a version that has a plan and no seal. A part is written once:
    FileExistsError when it is there, or when the version is sealed."""
    root = _root(dataset, base_path, dataset_version)
    final = part_path(dataset, base_path, dataset_version, name)
    if not (root / PLAN_FILE).is_file():
        raise FileNotFoundError(f"Dataset version has no plan, so no part is written: {root}")
    if (root / SEAL_FILE).is_file():
        raise FileExistsError(f"Dataset version is whole and immutable: {root}")
    if final.exists():
        raise FileExistsError(f"Part already written: {final}")
    # Of the rows as stored, so the part can be checked against its own footer.
    table = table.cast(dataset.schema)
    metadata = build_metadata(
        dataset=dataset,
        dataset_version=dataset_version,
        ingestion_timestamp=datetime.now(UTC).isoformat(),
        checksum=compute_table_checksum(table),
        checksum_algorithm=TABLE_CHECKSUM_ALGORITHM,
    )
    writing = root / f"{_WRITING}{uuid.uuid4().hex}.parquet"
    try:
        pq.write_table(table.cast(attach_metadata(dataset.schema, metadata)), writing)
        os.replace(writing, final)
    finally:
        writing.unlink(missing_ok=True)
    return final


def clear_unfinished_writes(
    dataset: ParquetDataset, base_path: str | Path, dataset_version: str
) -> int:
    """Removes what a build that died left half-written. Returns how many files."""
    root = _root(dataset, base_path, dataset_version)
    left = list(root.glob(f"{_WRITING}*")) if root.is_dir() else []
    for path in left:
        path.unlink(missing_ok=True)
    return len(left)


def seal(
    dataset: ParquetDataset,
    base_path: str | Path,
    dataset_version: str,
    *,
    row_count: int,
    checksum: str,
) -> None:
    """Says the version is whole: from here no part is written. ``checksum``: the
    build's own value for the rows of every part."""
    root = _root(dataset, base_path, dataset_version)
    files = [
        part_path(dataset, base_path, dataset_version, name)
        for name in part_names(dataset, base_path, dataset_version)
    ]
    metadata = build_dataset_artifact_metadata(
        dataset=dataset,
        dataset_version=dataset_version,
        ingestion_timestamp=datetime.now(UTC).isoformat(),
        checksum=checksum,
        row_count=row_count,
        file_count=len(files),
        total_file_size_bytes=sum(path.stat().st_size for path in files),
        partition_columns=dataset.partition_cols,
    )
    _write_whole(root / SEAL_FILE, json.dumps(metadata, indent=2).encode("utf-8"))


def unseal(dataset: ParquetDataset, base_path: str | Path, dataset_version: str) -> None:
    """Takes the seal off a version that could not be registered: its parts stay, and
    the next build seals it again without asking for anything."""
    (_root(dataset, base_path, dataset_version) / SEAL_FILE).unlink(missing_ok=True)


def aggregate_checksum(files: Sequence[tuple[Path, str]]) -> str:
    """One checksum of a version's files: sha256 over each file's name and its own
    checksum, in the order given. It is what the version is registered with."""
    aggregate = hashlib.sha256()
    for path, value in files:
        aggregate.update(f"{path.name}|{value}\n".encode())
    return aggregate.hexdigest()


def _write_whole(path: Path, content: bytes) -> None:
    writing = path.with_name(f"{_WRITING}{uuid.uuid4().hex}")
    try:
        writing.write_bytes(content)
        os.replace(writing, path)
    finally:
        writing.unlink(missing_ok=True)
