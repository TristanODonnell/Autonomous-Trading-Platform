"""The same bar written twice: the newest write wins, in the reader and in compaction.

Fragment files were named ``part-<random uuid>-<i>.parquet`` and read in name order,
with the last occurrence of a ``bar_id`` kept. When a bar was ingested twice with
different values (a provider correction) the winner was whichever file's random name
sorted last, and it could differ between two partitions of one dataset. With fragments
only (no ``data.parquet`` yet) the reader did not resolve duplicates at all: the bar
came back twice.

Fragment names now carry their write time, fragments are ordered by it, and the reader
keeps one row per ``bar_id`` whatever mix of files a partition holds.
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
from autonomous_trading_platform.storage.parquet.reader import HistoricalBarDatasetReader
from autonomous_trading_platform.storage.parquet.writer import write_table

VERSION = "raw_bars_corrected_bar"
DAY = date(2025, 3, 13)
_STORED = [f.name for f in RAW_BARS_DATASET.schema if f.name not in ("date", "year", "month")]


def _bars(minutes: list[int], *, close: float, symbol: str = "AAPL") -> pa.Table:
    rows = []
    for minute in minutes:
        ts = datetime(DAY.year, DAY.month, DAY.day, 14, 30, tzinfo=UTC) + timedelta(minutes=minute)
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


def _partition(root: Path) -> Path:
    return (
        dataset_version_root(root, RAW_BARS_DATASET, VERSION)
        / "symbol=AAPL"
        / "year=2025"
        / "month=03"
    )


def _read(db_session, root: Path, engine: str) -> pa.Table:
    return HistoricalBarDatasetReader(db_session, base_path=root).read(
        dataset=RAW_BARS_DATASET,
        dataset_version=VERSION,
        symbol="AAPL",
        start_date=DAY,
        end_date=DAY,
        engine=engine,
    )


def _closes(table: pa.Table) -> dict[str, float]:
    bar_ids = table.column("bar_id").to_pylist()
    return dict(zip(bar_ids, table.column("close").to_pylist(), strict=True))


class _Names:
    """Hands the writer the random part of its file names in a chosen order, so a test
    does not pass or fail by the luck of a random name."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, hexes: list[str]) -> None:
        from autonomous_trading_platform.storage.parquet import fragments

        self._hexes = list(hexes)
        monkeypatch.setattr(fragments, "_unique_name_part", self._next)

    def _next(self) -> str:
        return self._hexes.pop(0)


_LATE_NAME = "f" * 32  # sorts after every other name
_EARLY_NAME = "0" * 32  # sorts before every other name


@pytest.mark.parametrize("engine", ["pyarrow", "duckdb"])
@pytest.mark.parametrize(
    "names",
    [[_LATE_NAME, _EARLY_NAME], [_EARLY_NAME, _LATE_NAME]],
    ids=["older-file-named-later", "older-file-named-earlier"],
)
def test_a_corrected_bar_reads_once_with_the_corrected_values(
    db_session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, engine: str, names: list[str]
) -> None:
    _Names(monkeypatch, names)
    write_table(
        _bars([0, 5], close=100.0), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True
    )
    # The provider corrects the 14:35 bar and it is ingested again.
    write_table(_bars([5], close=101.0), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True)
    assert len(list(_partition(tmp_path).glob("part-*.parquet"))) == 2

    table = _read(db_session, tmp_path, engine)

    assert table.num_rows == 2, "one row per bar, not one per time it was written"
    closes = _closes(table)
    assert closes["AAPL-2025-03-13T14:30:00+00:00"] == 100.0
    assert closes["AAPL-2025-03-13T14:35:00+00:00"] == 101.0, "the newest write must win"


@pytest.mark.parametrize(
    "names",
    [[_LATE_NAME, _EARLY_NAME], [_EARLY_NAME, _LATE_NAME]],
    ids=["older-file-named-later", "older-file-named-earlier"],
)
def test_compaction_keeps_the_corrected_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, names: list[str]
) -> None:
    _Names(monkeypatch, names)
    write_table(
        _bars([0, 5], close=100.0), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True
    )
    write_table(_bars([5], close=101.0), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True)

    compact_bar_dataset_version(RAW_BARS_DATASET, tmp_path, VERSION)

    compacted = pq.ParquetFile(str(_partition(tmp_path) / "data.parquet")).read()
    assert compacted.num_rows == 2
    assert _closes(compacted)["AAPL-2025-03-13T14:35:00+00:00"] == 101.0


@pytest.mark.parametrize("engine", ["pyarrow", "duckdb"])
def test_three_writes_of_one_bar_keep_the_last_whatever_the_names(
    db_session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, engine: str
) -> None:
    _Names(monkeypatch, ["8" * 32, _LATE_NAME, _EARLY_NAME])
    for close in (100.0, 101.0, 102.0):
        write_table(
            _bars([0], close=close), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True
        )

    table = _read(db_session, tmp_path, engine)

    assert table.num_rows == 1
    assert _closes(table) == {"AAPL-2025-03-13T14:30:00+00:00": 102.0}


@pytest.mark.parametrize("engine", ["pyarrow", "duckdb"])
def test_a_fragment_written_before_names_carried_a_time_loses_to_any_written_since(
    db_session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, engine: str
) -> None:
    """Files already on disk keep their old names. Every one of them was written before
    any file with a time in its name, so the timed file is the newer write."""
    _Names(monkeypatch, [_EARLY_NAME, _EARLY_NAME])
    write_table(_bars([0], close=100.0), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True)
    partition = _partition(tmp_path)
    (written,) = partition.glob("part-*.parquet")
    old_style = partition / f"part-{_LATE_NAME}-0.parquet"
    written.rename(old_style)
    write_table(_bars([0], close=101.0), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True)

    table = _read(db_session, tmp_path, engine)

    assert table.num_rows == 1
    assert _closes(table) == {"AAPL-2025-03-13T14:30:00+00:00": 101.0}


def test_fragment_names_sort_by_write_time_even_when_the_clock_stands_still(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from autonomous_trading_platform.storage.parquet import fragments

    frozen = datetime(2026, 12, 29, 13, 0, 0, 123456, tzinfo=UTC)
    monkeypatch.setattr(fragments, "_utc_now", lambda: frozen)

    stamps = [fragments.next_fragment_write_stamp() for _ in range(4)]

    assert stamps == sorted(stamps)
    assert len(set(stamps)) == 4, "two writes never share a stamp"
    assert all(len(stamp) == len(stamps[0]) for stamp in stamps), (
        "fixed width, so text order is time order"
    )


def test_the_fragment_order_puts_untimed_names_first_then_write_time() -> None:
    from autonomous_trading_platform.storage.parquet.fragments import (
        fragment_file_name_template,
        sort_fragments,
    )

    first = fragment_file_name_template(stamp="20261229T130000000001Z", unique=_LATE_NAME)
    second = fragment_file_name_template(stamp="20261229T130000000002Z", unique=_EARLY_NAME)
    names = [
        second.format(i=0),
        f"part-{_LATE_NAME}-0.parquet",
        first.format(i=1),
        first.format(i=0),
        f"part-{_EARLY_NAME}-0.parquet",
    ]

    ordered = [path.name for path in sort_fragments(Path("p") / name for name in names)]

    assert ordered == [
        f"part-{_EARLY_NAME}-0.parquet",
        f"part-{_LATE_NAME}-0.parquet",
        first.format(i=0),
        first.format(i=1),
        second.format(i=0),
    ]
