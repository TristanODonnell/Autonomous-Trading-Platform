"""Whole-file writes: a file under its own name is complete, or it is the old one.

A Parquet file or a ``_metadata.json`` rewritten in place is, for the length of the
write, a truncated file under its real name: a crash or a reader in that window sees
garbage. Everything here writes under another name in the same folder and renames
(``os.replace`` is atomic on one filesystem).

The temporary name starts with an underscore and does not end in ``.parquet``: PyArrow's
dataset discovery skips names that start with ``_``, and every ``*.parquet`` glob in this
codebase (checksums, publishing, file counts) skips the rest, so a file left by a process
that died mid-write is never read as data, checksummed or published as data.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

WRITING_PREFIX = "_writing-"
WRITING_SUFFIX = ".tmp"


def _temporary_path(path: Path) -> Path:
    return path.with_name(f"{WRITING_PREFIX}{uuid.uuid4().hex}{WRITING_SUFFIX}")


def write_parquet_atomically(table: pa.Table, path: str | Path) -> None:
    """Writes ``table`` to ``path`` so that ``path`` is never a half-written file."""
    final = Path(path)
    writing = _temporary_path(final)
    try:
        pq.write_table(table, writing)
        os.replace(writing, final)
    finally:
        writing.unlink(missing_ok=True)


def write_bytes_atomically(path: str | Path, content: bytes) -> None:
    final = Path(path)
    writing = _temporary_path(final)
    try:
        writing.write_bytes(content)
        os.replace(writing, final)
    finally:
        writing.unlink(missing_ok=True)


def write_text_atomically(path: str | Path, text: str) -> None:
    write_bytes_atomically(path, text.encode("utf-8"))


def clear_unfinished_writes(folder: str | Path) -> int:
    """Removes what a process that died mid-write left in ``folder`` (not recursive).
    Returns how many files."""
    root = Path(folder)
    if not root.is_dir():
        return 0
    left = list(root.glob(f"{WRITING_PREFIX}*{WRITING_SUFFIX}"))
    for path in left:
        path.unlink(missing_ok=True)
    return len(left)
