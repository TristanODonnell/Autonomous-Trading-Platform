"""Fragment files of a bars partition: how they are named and in what order they count.

A partition (``symbol=/year=/month=``) holds an optional compacted ``data.parquet`` and
any number of ``part-*.parquet`` fragments, one per append. The same ``bar_id`` can be
in more than one of them (a bar ingested again after a provider correction), and then
the newest write is the one that counts.

Fragments used to be named ``part-<random uuid>-<i>.parquet`` and ordered by name, so
which write won was decided by a random number. A fragment's name now starts with the
time it was written::

    part-20261229T130502123456Z-<uuid>-0.parquet

and ``sort_fragments`` is the one order the reader and compaction both use:

1. fragments with no time in their name (written before this change), by name. Every
   one of them is older than any timed fragment. Among themselves their order is the
   old name order: nothing in the file says when it was written, and a file's
   modification time is not used because it changes when a dataset is copied to
   another box, and one version must read the same everywhere.
2. timed fragments, by write time, then by name.

Later in that order means written later, and the last occurrence of a ``bar_id`` wins.
"""

from __future__ import annotations

import re
import threading
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path

FRAGMENT_GLOB = "part-*.parquet"

_STAMP_FORMAT = "%Y%m%dT%H%M%S%fZ"
_TIMED_NAME = re.compile(r"^part-(\d{8}T\d{12}Z)-")

_stamp_lock = threading.Lock()
_last_stamp_time: datetime | None = None


def _utc_now() -> datetime:
    return datetime.now(UTC)


def next_fragment_write_stamp() -> str:
    """The write time for the next fragment name: UTC to the microsecond, fixed width
    (so text order is time order), and strictly later than the one before it in this
    process even when the clock has not moved or has stepped back."""
    global _last_stamp_time
    with _stamp_lock:
        now = _utc_now()
        if _last_stamp_time is not None and now <= _last_stamp_time:
            now = _last_stamp_time + timedelta(microseconds=1)
        _last_stamp_time = now
        return now.strftime(_STAMP_FORMAT)


def _unique_name_part() -> str:
    return uuid.uuid4().hex


def fragment_file_name_template(*, stamp: str | None = None, unique: str | None = None) -> str:
    """The ``basename_template`` for one append: ``{i}`` is the file's number within it."""
    stamp = stamp or next_fragment_write_stamp()
    unique = unique or _unique_name_part()
    return f"part-{stamp}-{unique}-{{i}}.parquet"


def fragment_write_stamp(path: str | Path) -> str | None:
    """The write time in a fragment's name, or None for a name from before names had one."""
    match = _TIMED_NAME.match(Path(path).name)
    return match.group(1) if match else None


def _order_key(path: Path) -> tuple[int, str, str]:
    stamp = fragment_write_stamp(path)
    if stamp is None:
        return (0, "", path.name)
    return (1, stamp, path.name)


def sort_fragments(paths: Iterable[Path]) -> list[Path]:
    """Oldest write first. See the module docstring for the rule."""
    return sorted(paths, key=_order_key)


def list_fragments(partition_dir: Path) -> list[Path]:
    """The fragments of one partition directory, oldest write first."""
    return sort_fragments(partition_dir.glob(FRAGMENT_GLOB))


__all__ = [
    "FRAGMENT_GLOB",
    "fragment_file_name_template",
    "fragment_write_stamp",
    "list_fragments",
    "next_fragment_write_stamp",
    "sort_fragments",
]
