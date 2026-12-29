"""Backlog [6.5 #4]: the backfill chunk writer must not rewrite data.parquet in place.

Each chunk of a month is merged into the month's ``data.parquet`` and the file is
written again. Written in place, a crash (or a full disk) mid-write leaves a truncated
file under the real name and every earlier day of the month is gone.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from autonomous_trading_platform.contracts.common.enums import (
    BarInterval,
    MarketSession,
    PriceBasis,
)
from autonomous_trading_platform.contracts.market.market_bar import MarketBar
from autonomous_trading_platform.storage.parquet.datasets import RAW_BARS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root
from autonomous_trading_platform.storage.parquet.services.bar_chunk_writer_service import (
    BarChunkWriterService,
)

VERSION = "raw_bars_backfill_atomic"


def _bars(day: date, count: int = 3, close: str = "100.00") -> list[MarketBar]:
    bars = []
    for i in range(count):
        ts = datetime(day.year, day.month, day.day, 14, 30, tzinfo=UTC) + timedelta(minutes=5 * i)
        bars.append(
            MarketBar(
                bar_id=f"AAPL-{ts.isoformat()}",
                timestamp=ts,
                end_timestamp=ts + timedelta(minutes=5),
                interval=BarInterval.FIVE_MIN,
                symbol="AAPL",
                open=Decimal(close),
                high=Decimal(close),
                low=Decimal(close),
                close=Decimal(close),
                volume=1000,
                price_basis=PriceBasis.RAW,
                adjustment_factor=Decimal("1"),
                source="test",
                ingested_at=ts,
                session=MarketSession.REGULAR,
            )
        )
    return bars


def _write(root: Path, day: date, **kwargs) -> None:
    BarChunkWriterService(base_path=str(root)).write_backfill_chunk(
        bars=_bars(day, **kwargs), dataset_version=VERSION, symbol="AAPL", bar_date=day
    )


def _data_file(root: Path) -> Path:
    return (
        dataset_version_root(root, RAW_BARS_DATASET, VERSION)
        / "symbol=AAPL"
        / "year=2025"
        / "month=03"
        / "data.parquet"
    )


def test_a_write_that_dies_leaves_the_month_file_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path, date(2025, 3, 13))
    data_file = _data_file(tmp_path)
    before = data_file.read_bytes()

    def torn_write(table, where, *args, **kwargs):
        Path(where).write_bytes(b"PAR1 half a file")
        raise OSError("No space left on device")

    monkeypatch.setattr(pq, "write_table", torn_write)
    with pytest.raises(OSError, match="No space left"):
        _write(tmp_path, date(2025, 3, 14))

    assert data_file.read_bytes() == before, "the earlier days must survive a failed rewrite"
    assert pq.ParquetFile(str(data_file)).read().num_rows == 3
    assert [p.name for p in data_file.parent.iterdir()] == ["data.parquet"], (
        "no half-written file may be left beside the data file"
    )


def test_the_file_being_written_never_matches_a_parquet_glob(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Finalization checksums every ``*.parquet`` under the version and the publish step
    uploads them: a half-written file must not be one of them."""
    _write(tmp_path, date(2025, 3, 13))
    root = dataset_version_root(tmp_path, RAW_BARS_DATASET, VERSION)
    seen: list[list[str]] = []
    real_write = pq.write_table

    def watching_write(table, where, *args, **kwargs):
        real_write(table, where, *args, **kwargs)
        seen.append(sorted(p.name for p in root.rglob("*.parquet")))

    monkeypatch.setattr(pq, "write_table", watching_write)
    _write(tmp_path, date(2025, 3, 14))

    assert seen == [["data.parquet"]]


def test_chunks_of_a_month_accumulate_and_a_rewritten_day_replaces_its_bars(
    tmp_path: Path,
) -> None:
    _write(tmp_path, date(2025, 3, 13))
    _write(tmp_path, date(2025, 3, 14))
    _write(tmp_path, date(2025, 3, 14), close="250.00")  # the same day ingested again

    table = pq.ParquetFile(str(_data_file(tmp_path))).read()

    assert table.num_rows == 6
    by_day: dict[date, set[float]] = {}
    for ts, close in zip(
        table.column("timestamp").to_pylist(), table.column("close").to_pylist(), strict=True
    ):
        by_day.setdefault(ts.date(), set()).add(close)
    assert by_day == {date(2025, 3, 13): {100.0}, date(2025, 3, 14): {250.0}}


def test_the_metadata_file_is_replaced_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path, date(2025, 3, 13))
    metadata_path = dataset_version_root(tmp_path, RAW_BARS_DATASET, VERSION) / "_metadata.json"
    before = metadata_path.read_text(encoding="utf-8")
    real_write_bytes = Path.write_bytes

    def torn_write_bytes(self: Path, data: bytes) -> int:
        real_write_bytes(self, data[: len(data) // 2])
        raise OSError("No space left on device")

    monkeypatch.setattr(Path, "write_bytes", torn_write_bytes)
    monkeypatch.setattr(
        Path, "write_text", lambda self, text, **kw: torn_write_bytes(self, text.encode())
    )
    with pytest.raises(OSError, match="No space left"):
        _write(tmp_path, date(2025, 3, 14))

    assert metadata_path.read_text(encoding="utf-8") == before
    assert json.loads(before)["dataset_version"] == VERSION
