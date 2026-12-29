"""Backlog [6.5 #1]: the reader must return fragments that sit beside a data.parquet.

Once a partition had a compacted ``data.parquet`` the reader returned that file alone,
so every bar appended afterwards (the next ingestion cycle of the same month) was
invisible until the next compaction.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from autonomous_trading_platform.storage.parquet.compaction import compact_bar_dataset_version
from autonomous_trading_platform.storage.parquet.datasets import RAW_BARS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root
from autonomous_trading_platform.storage.parquet.reader import (
    HistoricalBarDatasetReader,
    list_partition_files,
)
from autonomous_trading_platform.storage.parquet.writer import write_table

VERSION = "raw_bars_mixed_partition"
DAY_ONE = date(2025, 3, 13)
DAY_TWO = date(2025, 3, 14)
_STORED = [f.name for f in RAW_BARS_DATASET.schema if f.name not in ("date", "year", "month")]


def _bars(symbol: str, day: date, minutes: list[int], *, close: float = 100.0) -> pa.Table:
    rows = []
    for minute in minutes:
        ts = datetime(day.year, day.month, day.day, 14, 30, tzinfo=UTC) + timedelta(minutes=minute)
        rows.append(
            {
                "bar_id": f"{symbol}-{ts.isoformat()}",
                "timestamp": ts,
                "end_timestamp": ts + timedelta(minutes=5),
                "interval": "5Min",
                "symbol": symbol,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": 1000,
                "vwap": close,
                "trade_count": 10,
                "price_basis": "raw",
                "adjustment_factor": 1.0,
                "source": "test",
                "ingested_at": ts,
                "quality_flags": [],
            }
        )
    schema = pa.schema([RAW_BARS_DATASET.schema.field(name) for name in _STORED])
    return pa.table({name: [row[name] for row in rows] for name in _STORED}, schema=schema)


def _append(root: Path, table: pa.Table) -> None:
    write_table(table, RAW_BARS_DATASET, root, VERSION, allow_existing=True)


def _read(db_session, root: Path, symbol: str = "AAPL", engine: str = "pyarrow") -> pa.Table:
    return HistoricalBarDatasetReader(db_session, base_path=root).read(
        dataset=RAW_BARS_DATASET,
        dataset_version=VERSION,
        symbol=symbol,
        start_date=DAY_ONE,
        end_date=DAY_TWO,
        engine=engine,
    )


def _partition(root: Path, symbol: str = "AAPL") -> Path:
    return (
        dataset_version_root(root, RAW_BARS_DATASET, VERSION)
        / f"symbol={symbol}"
        / "year=2025"
        / "month=03"
    )


@pytest.mark.parametrize("engine", ["pyarrow", "duckdb"])
def test_bars_appended_after_a_compaction_are_read(db_session, tmp_path: Path, engine: str) -> None:
    _append(tmp_path, _bars("AAPL", DAY_ONE, [0, 5]))
    compact_bar_dataset_version(RAW_BARS_DATASET, tmp_path, VERSION)
    _append(tmp_path, _bars("AAPL", DAY_TWO, [0, 5, 10]))
    partition = _partition(tmp_path)
    assert (partition / "data.parquet").exists()
    assert len(list(partition.glob("part-*.parquet"))) == 1

    table = _read(db_session, tmp_path, engine=engine)

    assert table.num_rows == 5, "the fragment written after the compaction must be read"
    timestamps = table.column("timestamp").to_pylist()
    assert timestamps == sorted(timestamps)
    assert {ts.date() for ts in timestamps} == {DAY_ONE, DAY_TWO}
    assert set(table.column("symbol").to_pylist()) == {"AAPL"}
    assert set(table.column("year").to_pylist()) == {"2025"}
    assert set(table.column("month").to_pylist()) == {"03"}


def test_the_partition_listing_names_the_data_file_and_its_fragments(tmp_path: Path) -> None:
    _append(tmp_path, _bars("AAPL", DAY_ONE, [0]))
    compact_bar_dataset_version(RAW_BARS_DATASET, tmp_path, VERSION)
    _append(tmp_path, _bars("AAPL", DAY_TWO, [0]))

    files = list_partition_files(
        dataset=RAW_BARS_DATASET,
        base_path=tmp_path,
        dataset_version=VERSION,
        symbol="AAPL",
        start_date=DAY_ONE,
        end_date=DAY_TWO,
    )

    names = [path.name for path in files]
    assert names[0] == "data.parquet"
    assert len(names) == 2 and names[1].startswith("part-")


@pytest.mark.parametrize("engine", ["pyarrow", "duckdb"])
def test_a_fragment_left_beside_the_data_file_that_holds_its_rows_is_not_read_twice(
    db_session, tmp_path: Path, engine: str
) -> None:
    """A compaction that died between writing data.parquet and deleting the fragments
    leaves both. The read must equal what the next compaction will produce: one row per
    bar_id, the fragment's (newest) values."""
    _append(tmp_path, _bars("AAPL", DAY_ONE, [0, 5], close=100.0))
    partition = _partition(tmp_path)
    kept = {path: path.read_bytes() for path in partition.glob("part-*.parquet")}
    compact_bar_dataset_version(RAW_BARS_DATASET, tmp_path, VERSION)
    for path, content in kept.items():
        path.write_bytes(content)  # the fragments the crashed compaction did not delete
    _append(tmp_path, _bars("AAPL", DAY_ONE, [5], close=222.0))  # a re-ingested bar

    table = _read(db_session, tmp_path, engine=engine)

    assert table.num_rows == 2
    assert len(set(table.column("bar_id").to_pylist())) == 2
    before = table
    compact_bar_dataset_version(RAW_BARS_DATASET, tmp_path, VERSION)
    after = _read(db_session, tmp_path, engine=engine)
    assert after.column("bar_id").to_pylist() == before.column("bar_id").to_pylist()
    assert after.column("close").to_pylist() == before.column("close").to_pylist()


def test_reading_fragments_alone_and_a_data_file_alone_is_unchanged(
    db_session, tmp_path: Path
) -> None:
    _append(tmp_path, _bars("AAPL", DAY_ONE, [0, 5]))
    _append(tmp_path, _bars("AAPL", DAY_TWO, [0]))
    fragments_only = _read(db_session, tmp_path)
    compact_bar_dataset_version(RAW_BARS_DATASET, tmp_path, VERSION)
    data_file_only = _read(db_session, tmp_path)

    assert fragments_only.num_rows == data_file_only.num_rows == 3
    assert (
        fragments_only.column("bar_id").to_pylist() == data_file_only.column("bar_id").to_pylist()
    )
    assert set(fragments_only.column_names) == set(data_file_only.column_names)


def test_a_data_file_written_by_the_backfill_writer_reads_with_later_fragments(
    db_session, tmp_path: Path
) -> None:
    """The backfill chunk writer's data.parquet stores ``symbol`` and no ``date``; the
    fragments store ``date`` and no ``symbol``. Read together they are one table."""
    partition = _partition(tmp_path)
    partition.mkdir(parents=True)
    pq.write_table(_bars("AAPL", DAY_ONE, [0, 5]), partition / "data.parquet")
    _append(tmp_path, _bars("AAPL", DAY_TWO, [0]))

    table = _read(db_session, tmp_path)

    assert table.num_rows == 3
    assert set(table.column("symbol").to_pylist()) == {"AAPL"}
    assert table.column("timestamp").null_count == 0
    assert table.column("date").to_pylist() == [DAY_ONE, DAY_ONE, DAY_TWO]
    assert set(table.column("year").to_pylist()) == {"2025"}
    assert set(table.column("month").to_pylist()) == {"03"}
