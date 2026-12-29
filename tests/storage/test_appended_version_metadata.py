"""Backlog [6.5 #3]: appends must not leave _metadata.json describing only the last one.

Live ingestion appends to the day's version once per 5-minute cycle
(``write_table(..., allow_existing=True)``). Each append rewrote ``_metadata.json`` with
its own row count and checksum, so after 78 cycles the file said the version held one
cycle's rows.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pytest

from autonomous_trading_platform.storage.parquet import verification
from autonomous_trading_platform.storage.parquet.compute_checksum import (
    TABLE_CHECKSUM_V2,
    compute_table_checksum,
)
from autonomous_trading_platform.storage.parquet.datasets import RAW_BARS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root
from autonomous_trading_platform.storage.parquet.writer import (
    APPEND_CHAIN_CHECKSUM,
    prepare_partition_columns,
    write_table,
)

VERSION = "raw_bars_appended"
DAY = date(2025, 3, 14)
_STORED = [f.name for f in RAW_BARS_DATASET.schema if f.name not in ("date", "year", "month")]


def _cycle(symbols: list[str], cycle: int) -> pa.Table:
    ts = datetime(DAY.year, DAY.month, DAY.day, 14, 30, tzinfo=UTC) + timedelta(minutes=5 * cycle)
    rows = [
        {
            "bar_id": f"{symbol}-{ts.isoformat()}",
            "timestamp": ts,
            "end_timestamp": ts + timedelta(minutes=5),
            "interval": "5Min",
            "symbol": symbol,
            "open": 1.0,
            "high": 2.0,
            "low": 0.5,
            "close": 1.5 + cycle,
            "volume": 100,
            "vwap": 1.2,
            "trade_count": 3,
            "price_basis": "raw",
            "adjustment_factor": 1.0,
            "source": "test",
            "ingested_at": ts,
            "quality_flags": [],
        }
        for symbol in symbols
    ]
    schema = pa.schema([RAW_BARS_DATASET.schema.field(name) for name in _STORED])
    return pa.table({name: [row[name] for row in rows] for name in _STORED}, schema=schema)


def _metadata(root: Path, version: str = VERSION) -> dict:
    path = dataset_version_root(root, RAW_BARS_DATASET, version) / "_metadata.json"
    metadata: dict = json.loads(path.read_text(encoding="utf-8"))
    return metadata


def _stored_checksum(table: pa.Table) -> str:
    return compute_table_checksum(
        prepare_partition_columns(table, RAW_BARS_DATASET).cast(RAW_BARS_DATASET.schema)
    )


def test_the_row_count_is_of_every_append_not_the_last(tmp_path: Path) -> None:
    write_table(
        _cycle(["AAPL", "MSFT", "TLT"], 0), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True
    )
    write_table(
        _cycle(["AAPL", "MSFT", "TLT"], 1), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True
    )
    write_table(
        _cycle(["AAPL", "MSFT"], 2), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True
    )

    metadata = _metadata(tmp_path)

    assert metadata["row_count"] == 8, "3 + 3 + 2 rows were appended"
    assert metadata["append_count"] == 3
    assert metadata["file_count"] == 8
    assert metadata["last_append_row_count"] == 2
    rows_on_disk = verification.read_version_rows(RAW_BARS_DATASET, tmp_path, VERSION).num_rows
    assert metadata["row_count"] == rows_on_disk


def test_the_checksum_covers_every_append_and_says_what_it_is(tmp_path: Path) -> None:
    cycles = [_cycle(["AAPL", "MSFT"], i) for i in range(3)]
    for table in cycles:
        write_table(table, RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True)

    metadata = _metadata(tmp_path)

    expected = _stored_checksum(cycles[0])
    for table in cycles[1:]:
        expected = hashlib.sha256(f"{expected}\n{_stored_checksum(table)}".encode()).hexdigest()
    assert metadata["checksum"] == expected
    assert metadata["checksum_algorithm"] == APPEND_CHAIN_CHECKSUM
    assert metadata["last_append_checksum"] == _stored_checksum(cycles[-1])
    assert metadata["checksum"] != metadata["last_append_checksum"]
    # Not a checksum of the version's rows, and never taken for one.
    check = verification.verify_table_checksum(RAW_BARS_DATASET, tmp_path, VERSION)
    assert check.status == verification.NO_TABLE_CHECKSUM


def test_the_first_and_the_last_append_times_are_both_kept(tmp_path: Path) -> None:
    write_table(_cycle(["AAPL"], 0), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True)
    first = _metadata(tmp_path)
    write_table(_cycle(["AAPL"], 1), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True)
    second = _metadata(tmp_path)

    assert first["first_ingestion_timestamp"] == first["ingestion_timestamp"]
    assert second["first_ingestion_timestamp"] == first["ingestion_timestamp"]
    assert second["ingestion_timestamp"] > first["ingestion_timestamp"]


def test_a_version_written_once_keeps_a_checksum_of_its_rows(tmp_path: Path) -> None:
    """One write, with or without allow_existing, is a whole table: the stored value is
    the table checksum and can be verified from the files."""
    table = _cycle(["AAPL", "MSFT"], 0)
    write_table(table, RAW_BARS_DATASET, tmp_path, "once_strict")
    write_table(table, RAW_BARS_DATASET, tmp_path, "once_lenient", allow_existing=True)

    for version in ("once_strict", "once_lenient"):
        metadata = _metadata(tmp_path, version)
        assert metadata["checksum_algorithm"] == TABLE_CHECKSUM_V2
        assert metadata["checksum"] == _stored_checksum(table)
        assert (metadata["row_count"], metadata["append_count"]) == (2, 1)
        check = verification.verify_table_checksum(RAW_BARS_DATASET, tmp_path, version)
        assert check.status == verification.MATCH


def test_metadata_left_by_the_old_writer_is_taken_over_with_the_rows_on_disk(
    tmp_path: Path,
) -> None:
    """Deployed mid-day: the file on disk describes the last cycle only. The next append
    counts the rows that are really there instead of trusting it."""
    for i in range(3):
        write_table(
            _cycle(["AAPL", "MSFT"], i), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True
        )
    path = dataset_version_root(tmp_path, RAW_BARS_DATASET, VERSION) / "_metadata.json"
    old_style = {
        key: value
        for key, value in _metadata(tmp_path).items()
        if key
        in (
            "dataset_name",
            "schema_version",
            "dataset_version",
            "ingestion_timestamp",
            "file_count",
            "total_file_size_bytes",
            "partition_columns",
        )
    }
    old_style.update({"checksum": "the-last-cycle-only", "row_count": 2})
    path.write_text(json.dumps(old_style), encoding="utf-8")

    write_table(
        _cycle(["AAPL", "MSFT"], 3), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True
    )

    metadata = _metadata(tmp_path)
    assert metadata["row_count"] == 8
    assert metadata["checksum_algorithm"] == APPEND_CHAIN_CHECKSUM
    assert metadata["accumulated_from_legacy_metadata"] is True


def test_a_torn_metadata_file_does_not_stop_the_append(tmp_path: Path) -> None:
    write_table(_cycle(["AAPL"], 0), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True)
    path = dataset_version_root(tmp_path, RAW_BARS_DATASET, VERSION) / "_metadata.json"
    path.write_text('{"dataset_name": "raw_ba', encoding="utf-8")

    write_table(_cycle(["AAPL"], 1), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True)

    assert _metadata(tmp_path)["row_count"] == 2


def test_the_metadata_file_is_replaced_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_table(_cycle(["AAPL"], 0), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True)
    path = dataset_version_root(tmp_path, RAW_BARS_DATASET, VERSION) / "_metadata.json"
    before = path.read_text(encoding="utf-8")
    real_write_bytes = Path.write_bytes

    def torn(self: Path, data: bytes) -> int:
        real_write_bytes(self, data[:10])
        raise OSError("No space left on device")

    monkeypatch.setattr(Path, "write_bytes", torn)
    monkeypatch.setattr(Path, "write_text", lambda self, text, **kw: torn(self, text.encode()))
    with pytest.raises(OSError, match="No space left"):
        write_table(_cycle(["AAPL"], 1), RAW_BARS_DATASET, tmp_path, VERSION, allow_existing=True)

    assert path.read_text(encoding="utf-8") == before
