"""Backlog [6.5 #2]: compaction must never delete a fragment it could not read.

The compaction used to swallow every read error and then delete every fragment, read
or not: one unreadable fragment (a torn write, a disk error, a file still being
written) silently lost its bars. It also replaced an unreadable ``data.parquet`` with
the fragments alone, losing every bar compacted earlier.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from autonomous_trading_platform.application.services.platform_replay.ingestion_hooks import (
    _compact_day_partitions,
)

VERSION = "v-unreadable"
TICK_DATE = date(2025, 3, 14)


def _ts(hour: int, minute: int) -> datetime:
    return datetime(2025, 3, 14, hour, minute, tzinfo=UTC)


def _bars(bar_ids: list[str], timestamps: list[datetime]) -> pa.Table:
    n = len(bar_ids)
    return pa.table(
        {
            "bar_id": pa.array(bar_ids, type=pa.string()),
            "timestamp": pa.array(timestamps, type=pa.timestamp("us", tz="UTC")),
            "close": pa.array([100.0 + i for i in range(n)], type=pa.float64()),
        }
    )


def _part_dir(root: Path, symbol: str = "AAPL") -> Path:
    path = (
        root
        / "bars"
        / "raw"
        / f"dataset_version={VERSION}"
        / f"symbol={symbol}"
        / "year=2025"
        / "month=03"
    )
    path.mkdir(parents=True, exist_ok=True)
    return path


def _compact(root: Path, monkeypatch: pytest.MonkeyPatch, symbols: list[str] | None = None):
    monkeypatch.setenv("DATA_ROOT", str(root))
    return _compact_day_partitions(
        dataset_version_id=VERSION, tick_date=TICK_DATE, symbols=symbols or ["AAPL"]
    )


def test_an_unreadable_fragment_is_kept_and_the_readable_ones_are_compacted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    part_dir = _part_dir(tmp_path)
    pq.write_table(_bars(["b1"], [_ts(14, 35)]), part_dir / "part-aaa.parquet")
    torn = part_dir / "part-bbb.parquet"
    torn.write_bytes(b"PAR1 this is not a whole parquet file")
    pq.write_table(_bars(["b3"], [_ts(14, 45)]), part_dir / "part-ccc.parquet")

    with caplog.at_level(logging.ERROR):
        _compact(tmp_path, monkeypatch)

    assert torn.exists(), "a fragment that could not be read must not be deleted"
    assert torn.read_bytes() == b"PAR1 this is not a whole parquet file"
    compacted = pq.ParquetFile(str(part_dir / "data.parquet")).read()
    assert compacted.column("bar_id").to_pylist() == ["b1", "b3"]
    assert sorted(p.name for p in part_dir.glob("part-*.parquet")) == ["part-bbb.parquet"]
    assert any("part-bbb.parquet" in record.getMessage() for record in caplog.records), (
        "the read error must be logged with the file's name"
    )


def test_the_unreadable_fragments_are_reported_to_the_caller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    part_dir = _part_dir(tmp_path)
    pq.write_table(_bars(["b1"], [_ts(14, 35)]), part_dir / "part-aaa.parquet")
    (part_dir / "part-bbb.parquet").write_bytes(b"torn")

    results = _compact(tmp_path, monkeypatch)

    assert results is not None and len(results) == 1
    assert [path.name for path, _error in results[0].fragments_unreadable] == ["part-bbb.parquet"]
    assert [path.name for path in results[0].fragments_merged] == ["part-aaa.parquet"]


def test_an_unreadable_data_file_is_never_replaced_by_the_fragments_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The earlier days' bars are in data.parquet. If it cannot be read now, writing a new
    one from the fragments would drop them all; leave the partition as it is."""
    part_dir = _part_dir(tmp_path)
    data_file = part_dir / "data.parquet"
    data_file.write_bytes(b"PAR1 unreadable for now")
    fragment = part_dir / "part-new.parquet"
    pq.write_table(_bars(["b9"], [_ts(15, 0)]), fragment)

    with caplog.at_level(logging.ERROR):
        results = _compact(tmp_path, monkeypatch)

    assert data_file.read_bytes() == b"PAR1 unreadable for now"
    assert fragment.exists(), "nothing is deleted when nothing was compacted"
    assert results[0].status == "skipped_unreadable_data_file"
    assert any("data.parquet" in record.getMessage() for record in caplog.records)


def test_only_unreadable_fragments_leaves_the_partition_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    part_dir = _part_dir(tmp_path)
    torn = part_dir / "part-only.parquet"
    torn.write_bytes(b"torn")

    _compact(tmp_path, monkeypatch)

    assert torn.exists()
    assert not (part_dir / "data.parquet").exists()


def test_one_bad_partition_does_not_stop_the_other_symbols(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = _part_dir(tmp_path, "AAPL")
    (bad / "data.parquet").write_bytes(b"unreadable")
    pq.write_table(_bars(["a1"], [_ts(14, 35)]), bad / "part-a.parquet")
    good = _part_dir(tmp_path, "MSFT")
    pq.write_table(_bars(["m1"], [_ts(14, 35)]), good / "part-m.parquet")

    _compact(tmp_path, monkeypatch, symbols=["AAPL", "MSFT"])

    assert (bad / "part-a.parquet").exists()
    assert pq.ParquetFile(str(good / "data.parquet")).read().num_rows == 1
    assert list(good.glob("part-*.parquet")) == []


def test_a_crashed_compaction_leaves_no_file_a_parquet_glob_would_pick_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The temporary file must not match ``*.parquet``: checksums, publishing and file
    counts all glob for it, and a half-written file would be taken for data."""
    part_dir = _part_dir(tmp_path)
    pq.write_table(_bars(["b1"], [_ts(14, 35)]), part_dir / "part-aaa.parquet")
    seen: list[str] = []
    real_write = pq.write_table

    def dying_write(table, where, *args, **kwargs):
        real_write(table, where, *args, **kwargs)
        seen.extend(p.name for p in part_dir.rglob("*.parquet"))
        raise OSError("disk full")

    monkeypatch.setattr(pq, "write_table", dying_write)
    monkeypatch.setenv("DATA_ROOT", str(tmp_path))
    results = _compact_day_partitions(
        dataset_version_id=VERSION, tick_date=TICK_DATE, symbols=["AAPL"]
    )

    assert seen == ["part-aaa.parquet"], "the file being written must not look like data"
    assert sorted(p.name for p in part_dir.iterdir()) == ["part-aaa.parquet"]
    assert results[0].status == "failed"
