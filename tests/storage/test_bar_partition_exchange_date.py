"""Backlog [6.5 #8]: a bar's partition date is its exchange date, not its UTC date.

A bar at 19:30 New York time in winter is at 00:30 UTC the next day. Its ``date`` column
and its ``year=``/``month=`` folders said the next day (and, on a month's last day, the
next month). The session it belongs to is the exchange date.

Two things are pinned here beside the fix:

* for every regular-session bar (09:30 to 16:00 New York, which is all the ingestion
  keeps) the exchange date and the UTC date are the same day, so the fix moves no
  existing file and changes no existing ``date`` value;
* the reader finds a bar wherever either rule put it.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from autonomous_trading_platform.application.services.platform_replay.ingestion_hooks import (
    _compact_day_partitions,
)
from autonomous_trading_platform.contracts.common.enums import (
    BarInterval,
    MarketSession,
    PriceBasis,
)
from autonomous_trading_platform.contracts.market.market_bar import MarketBar
from autonomous_trading_platform.storage.parquet.datasets import RAW_BARS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, exchange_date
from autonomous_trading_platform.storage.parquet.reader import HistoricalBarDatasetReader
from autonomous_trading_platform.storage.parquet.services.bar_chunk_writer_service import (
    BarChunkWriterService,
)
from autonomous_trading_platform.storage.parquet.writer import bar_partition_dates, write_table

NEW_YORK = ZoneInfo("America/New_York")
# 19:30 New York on the last day of January: 00:30 UTC on the first of February.
EVENING = datetime(2025, 1, 31, 19, 30, tzinfo=NEW_YORK).astimezone(UTC)
_STORED = [f.name for f in RAW_BARS_DATASET.schema if f.name not in ("date", "year", "month")]


def _row(symbol: str, ts: datetime) -> dict:
    return {
        "bar_id": f"{symbol}-{ts.isoformat()}",
        "timestamp": ts,
        "end_timestamp": ts + timedelta(minutes=5),
        "interval": "5Min",
        "symbol": symbol,
        "open": 1.0,
        "high": 2.0,
        "low": 0.5,
        "close": 1.5,
        "volume": 100,
        "vwap": 1.2,
        "trade_count": 3,
        "price_basis": "raw",
        "adjustment_factor": 1.0,
        "source": "test",
        "ingested_at": ts,
        "quality_flags": [],
    }


def _table(rows: list[dict], *, with_partition_columns: bool = False) -> pa.Table:
    names = RAW_BARS_DATASET.schema.names if with_partition_columns else _STORED
    schema = pa.schema([RAW_BARS_DATASET.schema.field(name) for name in names])
    return pa.table({name: [row[name] for row in rows] for name in names}, schema=schema)


def _folders(root: Path, version: str) -> list[str]:
    version_root = dataset_version_root(root, RAW_BARS_DATASET, version)
    return sorted(
        path.parent.relative_to(version_root).as_posix() for path in version_root.rglob("*.parquet")
    )


def test_the_evening_bar_is_utc_tomorrow_and_new_york_today() -> None:
    assert datetime(2025, 2, 1, 0, 30, tzinfo=UTC) == EVENING
    assert exchange_date(EVENING) == date(2025, 1, 31)
    assert bar_partition_dates([EVENING, None]) == [date(2025, 1, 31), None]
    # A timestamp without a zone is UTC, as everywhere in the bar schema.
    assert exchange_date(EVENING.replace(tzinfo=None)) == date(2025, 1, 31)


def test_the_writer_partitions_a_bar_by_its_exchange_date(tmp_path: Path) -> None:
    write_table(_table([_row("AAPL", EVENING)]), RAW_BARS_DATASET, tmp_path, "v_evening")

    assert _folders(tmp_path, "v_evening") == ["symbol=AAPL/year=2025/month=01"]
    (path,) = dataset_version_root(tmp_path, RAW_BARS_DATASET, "v_evening").rglob("*.parquet")
    assert pq.ParquetFile(str(path)).read().column("date").to_pylist() == [date(2025, 1, 31)]


def _regular_session_bar_starts(first: date, last: date) -> list[datetime]:
    """Every 5-minute bar start of the regular session, 09:30 to 15:55 New York, on every
    weekday of the range: both clock changes of each year are inside it."""
    starts: list[datetime] = []
    day = first
    while day <= last:
        if day.weekday() < 5:
            opening = datetime.combine(day, time(9, 30), tzinfo=NEW_YORK)
            starts.extend((opening + timedelta(minutes=5 * i)).astimezone(UTC) for i in range(78))
        day += timedelta(days=1)
    return starts


def test_no_regular_session_bar_changes_its_date_or_its_folder() -> None:
    """Why the switch orphans nothing: the ingestion keeps regular-session bars only
    (BarIngestionService drops the rest), and for those the two rules agree."""
    starts = _regular_session_bar_starts(date(2024, 1, 1), date(2026, 12, 31))
    assert len(starts) == 784 * 78  # every weekday of three years

    utc_dates = [ts.date() for ts in starts]
    assert bar_partition_dates(starts) == utc_dates
    # The daily bar stamp (midnight New York) too.
    midnights = [datetime(2025, m, 1, tzinfo=NEW_YORK).astimezone(UTC) for m in range(1, 13)]
    assert bar_partition_dates(midnights) == [ts.date() for ts in midnights]


def test_regular_session_bars_are_written_where_they_always_were(tmp_path: Path) -> None:
    last_bar_of_january = datetime(2025, 1, 31, 15, 55, tzinfo=NEW_YORK).astimezone(UTC)
    first_bar_of_february = datetime(2025, 2, 3, 9, 30, tzinfo=NEW_YORK).astimezone(UTC)
    write_table(
        _table([_row("AAPL", last_bar_of_january), _row("AAPL", first_bar_of_february)]),
        RAW_BARS_DATASET,
        tmp_path,
        "v_regular",
    )

    assert _folders(tmp_path, "v_regular") == [
        "symbol=AAPL/year=2025/month=01",
        "symbol=AAPL/year=2025/month=02",
    ]


def test_a_date_column_the_caller_supplies_is_kept(tmp_path: Path) -> None:
    row = {**_row("AAPL", EVENING), "date": date(2025, 2, 1), "year": "2025", "month": "02"}
    write_table(_table([row], with_partition_columns=True), RAW_BARS_DATASET, tmp_path, "v_given")

    assert _folders(tmp_path, "v_given") == ["symbol=AAPL/year=2025/month=02"]


# -- the reader finds a bar under either rule ----------------------------------------------


def _read(db_session, root: Path, version: str, start: date, end: date) -> list[datetime]:
    table = HistoricalBarDatasetReader(db_session, base_path=root).read(
        dataset=RAW_BARS_DATASET,
        dataset_version=version,
        symbol="AAPL",
        start_date=start,
        end_date=end,
    )
    return table.column("timestamp").to_pylist() if table.num_rows else []


def test_a_bar_stored_under_the_old_rule_is_still_read(db_session, tmp_path: Path) -> None:
    """A version written before the change: the evening bar sits in February's folder."""
    row = {**_row("AAPL", EVENING), "date": date(2025, 2, 1), "year": "2025", "month": "02"}
    write_table(_table([row], with_partition_columns=True), RAW_BARS_DATASET, tmp_path, "v_old")

    assert _read(db_session, tmp_path, "v_old", date(2025, 2, 1), date(2025, 2, 28)) == [EVENING]
    assert _read(db_session, tmp_path, "v_old", date(2025, 1, 1), date(2025, 1, 31)) == []


def test_a_bar_stored_under_the_new_rule_is_read_by_the_same_window(
    db_session, tmp_path: Path
) -> None:
    """Reads select by bar timestamp in UTC days, before and after: the window that
    returned the evening bar still returns it from January's folder, and no other
    window starts returning it."""
    write_table(_table([_row("AAPL", EVENING)]), RAW_BARS_DATASET, tmp_path, "v_new")
    assert _folders(tmp_path, "v_new") == ["symbol=AAPL/year=2025/month=01"]

    assert _read(db_session, tmp_path, "v_new", date(2025, 2, 1), date(2025, 2, 28)) == [EVENING]
    assert _read(db_session, tmp_path, "v_new", date(2025, 1, 1), date(2025, 1, 31)) == []


@pytest.mark.parametrize("engine", ["pyarrow", "duckdb"])
def test_the_extra_folder_the_reader_looks_in_adds_no_rows(
    db_session, tmp_path: Path, engine: str
) -> None:
    """A window starting on the 1st also opens the month before (where the new rule may
    have put an evening bar). January's regular-session bars must not leak into it."""
    january = datetime(2025, 1, 31, 15, 55, tzinfo=NEW_YORK).astimezone(UTC)
    february = datetime(2025, 2, 3, 9, 30, tzinfo=NEW_YORK).astimezone(UTC)
    write_table(
        _table([_row("AAPL", january), _row("AAPL", february)]), RAW_BARS_DATASET, tmp_path, "v"
    )

    table = HistoricalBarDatasetReader(db_session, base_path=tmp_path).read(
        dataset=RAW_BARS_DATASET,
        dataset_version="v",
        symbol="AAPL",
        start_date=date(2025, 2, 1),
        end_date=date(2025, 2, 28),
        engine=engine,
    )

    assert [ts.astimezone(UTC) for ts in table.column("timestamp").to_pylist()] == [february]


# -- the other two places that pick a bar partition ------------------------------------------


def _market_bar(ts: datetime) -> MarketBar:
    return MarketBar(
        bar_id=f"AAPL-{ts.isoformat()}",
        timestamp=ts,
        end_timestamp=ts + timedelta(minutes=5),
        interval=BarInterval.FIVE_MIN,
        symbol="AAPL",
        open=Decimal("1"),
        high=Decimal("1"),
        low=Decimal("1"),
        close=Decimal("1"),
        volume=1,
        price_basis=PriceBasis.RAW,
        adjustment_factor=Decimal("1"),
        source="test",
        ingested_at=ts,
        session=MarketSession.POSTMARKET,
    )


def test_the_backfill_chunk_writer_files_each_bar_under_its_exchange_month(
    tmp_path: Path,
) -> None:
    """The backfill groups bars by UTC date and hands that date over; the folder comes
    from the bars themselves."""
    regular = datetime(2025, 2, 3, 9, 30, tzinfo=NEW_YORK).astimezone(UTC)
    writer = BarChunkWriterService(base_path=str(tmp_path))
    writer.write_backfill_chunk(
        bars=[_market_bar(EVENING)],
        dataset_version="v_backfill",
        symbol="AAPL",
        bar_date=EVENING.date(),  # 2025-02-01, the UTC date
    )
    writer.write_backfill_chunk(
        bars=[_market_bar(regular)],
        dataset_version="v_backfill",
        symbol="AAPL",
        bar_date=regular.date(),
    )

    assert _folders(tmp_path, "v_backfill") == [
        "symbol=AAPL/year=2025/month=01",
        "symbol=AAPL/year=2025/month=02",
    ]


def test_the_replay_compaction_looks_in_the_ticks_exchange_month(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_ROOT", str(tmp_path))
    write_table(
        _table([_row("AAPL", EVENING)]), RAW_BARS_DATASET, tmp_path, "v_tick", allow_existing=True
    )

    results = _compact_day_partitions(
        dataset_version_id="v_tick", tick_date=exchange_date(EVENING), symbols=["AAPL"]
    )

    assert [r.status for r in results] == ["compacted"]
