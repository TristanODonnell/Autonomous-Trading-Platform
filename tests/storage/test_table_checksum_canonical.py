"""Backlog [6.5 #5]: the table checksum must depend on the rows, not on how they are held.

The checksum was the sha256 of the table's Arrow IPC stream as it happened to be laid
out in memory: the same rows in two chunk layouts, or read back from a different number
of files, hashed differently, and so a stored checksum could not be checked against the
dataset it describes.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from autonomous_trading_platform.storage.parquet import compute_checksum, verification
from autonomous_trading_platform.storage.parquet.compaction import compact_bar_dataset_version
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_table_checksum
from autonomous_trading_platform.storage.parquet.datasets import RAW_BARS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root
from autonomous_trading_platform.storage.parquet.writer import (
    prepare_partition_columns,
    write_table,
)


def _table(n: int = 10) -> pa.Table:
    start = datetime(2025, 3, 14, 14, 30, tzinfo=UTC)
    return pa.table(
        {
            "bar_id": pa.array([f"b{i:03d}" for i in range(n)], type=pa.string()),
            "timestamp": pa.array(
                [start + timedelta(minutes=5 * i) for i in range(n)],
                type=pa.timestamp("us", tz="UTC"),
            ),
            "close": pa.array([100.0 + i for i in range(n)], type=pa.float64()),
            "vwap": pa.array(
                [None if i % 3 == 0 else 50.0 + i for i in range(n)], type=pa.float64()
            ),
            "flags": pa.array([["late"] if i % 4 == 0 else [] for i in range(n)]),
        }
    )


def test_the_same_rows_in_two_chunk_layouts_hash_the_same() -> None:
    table = _table()
    one_chunk = table.combine_chunks()
    three_chunks = pa.concat_tables([table.slice(0, 3), table.slice(3, 5), table.slice(8)])
    assert three_chunks.column("bar_id").num_chunks == 3

    assert compute_table_checksum(one_chunk) == compute_table_checksum(three_chunks)


def test_the_same_rows_in_another_order_hash_the_same() -> None:
    table = _table()
    reordered = table.take(pa.array([7, 2, 9, 0, 4, 1, 8, 3, 6, 5]))

    assert compute_table_checksum(table) == compute_table_checksum(reordered)


def test_a_changed_value_a_missing_row_and_a_renamed_column_each_change_the_hash() -> None:
    table = _table()
    base = compute_table_checksum(table)

    changed = table.set_column(
        2, "close", pa.array([100.0 + i if i != 4 else 999.0 for i in range(10)])
    )
    assert compute_table_checksum(changed) != base
    assert compute_table_checksum(table.slice(0, 9)) != base
    assert (
        compute_table_checksum(table.rename_columns(["bar_id", "timestamp", "c", "vwap", "flags"]))
        != base
    )
    with_null = table.set_column(
        2, "close", pa.array([None if i == 4 else 100.0 + i for i in range(10)], type=pa.float64())
    )
    assert compute_table_checksum(with_null) != base


def test_rows_differing_only_in_an_unsortable_column_still_change_the_hash() -> None:
    table = _table()
    flags = [["late"] if i % 4 == 0 else [] for i in range(10)]
    flags[5] = ["gap"]
    other = table.set_column(4, "flags", pa.array(flags, type=pa.list_(pa.string())))

    assert compute_table_checksum(other) != compute_table_checksum(table)


def test_schema_metadata_nullability_and_dictionary_encoding_do_not_change_the_hash() -> None:
    table = _table()
    base = compute_table_checksum(table)

    with_metadata = table.replace_schema_metadata({"checksum": "x", "ingestion_timestamp": "y"})
    not_null = table.cast(
        pa.schema(
            [
                pa.field(f.name, f.type, nullable=f.name not in ("bar_id", "timestamp"))
                for f in table.schema
            ]
        )
    )
    encoded = table.set_column(0, "bar_id", table.column("bar_id").dictionary_encode())

    assert compute_table_checksum(with_metadata) == base
    assert compute_table_checksum(not_null) == base
    assert compute_table_checksum(encoded) == base


def test_values_hidden_under_nulls_do_not_change_the_hash() -> None:
    """Two arrays that are equal value for value can hold different bytes in the slots
    their null bitmap hides; the checksum is of the values."""
    validity = pa.py_buffer(bytes([0b00000101]))
    clean = pa.Array.from_buffers(
        pa.int64(), 3, [validity, pa.array([1, 0, 3], type=pa.int64()).buffers()[1]]
    )
    dirty = pa.Array.from_buffers(
        pa.int64(), 3, [validity, pa.array([1, 777, 3], type=pa.int64()).buffers()[1]]
    )
    assert clean.equals(dirty) and clean.to_pylist() == [1, None, 3]
    keys = pa.array(["a", "b", "c"])

    assert compute_table_checksum(pa.table({"k": keys, "v": clean})) == compute_table_checksum(
        pa.table({"k": keys, "v": dirty})
    )
    assert compute_table_checksum(
        pa.table({"k": keys, "v": clean}), sort_rows=False
    ) == compute_table_checksum(pa.table({"k": keys, "v": dirty}), sort_rows=False)


def test_sort_rows_false_keeps_row_order_significant_but_not_the_chunk_layout() -> None:
    table = _table()
    reordered = table.take(pa.array([7, 2, 9, 0, 4, 1, 8, 3, 6, 5]))
    three_chunks = pa.concat_tables([table.slice(0, 3), table.slice(3, 5), table.slice(8)])

    ordered = compute_table_checksum(table, sort_rows=False)
    assert compute_table_checksum(three_chunks, sort_rows=False) == ordered
    assert compute_table_checksum(reordered, sort_rows=False) != ordered


def test_a_table_larger_than_one_hashing_slice_is_layout_independent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(compute_checksum, "_ROWS_PER_SLICE", 4)
    table = _table(23)
    chunked = pa.concat_tables([table.slice(i, 5) for i in range(0, 23, 5)])

    assert compute_table_checksum(table) == compute_table_checksum(chunked)
    assert compute_table_checksum(table) != compute_table_checksum(table.slice(0, 22))


def test_an_empty_table_hashes_whatever_its_chunks() -> None:
    schema = _table().schema
    assert compute_table_checksum(schema.empty_table()) == compute_table_checksum(
        pa.Table.from_batches([], schema=schema)
    )


def test_the_legacy_checksum_is_still_computable_for_datasets_written_before() -> None:
    """Old files and old _metadata.json carry the first algorithm's value. It is kept,
    byte for byte, so a value stored before the change can still be recomputed."""
    import hashlib

    import pyarrow.ipc as ipc

    table = _table()
    sink = pa.BufferOutputStream()
    with ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)
    as_it_was = hashlib.sha256(sink.getvalue().to_pybytes()).hexdigest()

    assert compute_checksum.compute_table_checksum_v1(table) == as_it_was
    assert compute_checksum.table_checksum_matches(table, as_it_was, algorithm=None)
    assert compute_checksum.table_checksum_matches(
        table, as_it_was, algorithm=compute_checksum.TABLE_CHECKSUM_V1
    )
    assert not compute_checksum.table_checksum_matches(
        table, as_it_was, algorithm=compute_checksum.TABLE_CHECKSUM_V2
    )
    assert compute_checksum.table_checksum_matches(
        table, compute_table_checksum(table), algorithm=compute_checksum.TABLE_CHECKSUM_V2
    )
    with pytest.raises(ValueError, match="Unknown table checksum algorithm"):
        compute_checksum.table_checksum_matches(table, as_it_was, algorithm="md5")


# -- what the writer stores ---------------------------------------------------------------


def _bars(symbols: list[str], day: date, n: int = 4) -> pa.Table:
    stored = [f.name for f in RAW_BARS_DATASET.schema if f.name not in ("date", "year", "month")]
    rows = []
    for symbol in symbols:
        for i in range(n):
            ts = datetime(day.year, day.month, day.day, 14, 30, tzinfo=UTC) + timedelta(
                minutes=5 * i
            )
            rows.append(
                {
                    "bar_id": f"{symbol}-{ts.isoformat()}",
                    "timestamp": ts,
                    "end_timestamp": ts + timedelta(minutes=5),
                    "interval": "5Min",
                    "symbol": symbol,
                    "open": 1.0,
                    "high": 2.0,
                    "low": 0.5,
                    "close": 1.5 + i,
                    "volume": 100,
                    "vwap": None,
                    "trade_count": 3,
                    "price_basis": "raw",
                    "adjustment_factor": 1.0,
                    "source": "test",
                    "ingested_at": ts,
                    "quality_flags": [],
                }
            )
    schema = pa.schema([RAW_BARS_DATASET.schema.field(name) for name in stored])
    return pa.table({name: [row[name] for row in rows] for name in stored}, schema=schema)


def test_the_stored_checksum_can_be_recomputed_from_the_files(tmp_path: Path) -> None:
    """The point of the item: write, read back from disk (other files, other order,
    other chunks) and get the stored value."""
    table = _bars(["MSFT", "AAPL", "TLT"], date(2025, 3, 14))
    write_table(table, RAW_BARS_DATASET, tmp_path, "v_checksum")
    root = dataset_version_root(tmp_path, RAW_BARS_DATASET, "v_checksum")

    stored = json.loads((root / "_metadata.json").read_text())
    assert stored["checksum_algorithm"] == compute_checksum.TABLE_CHECKSUM_V2
    read_back = verification.read_version_rows(RAW_BARS_DATASET, tmp_path, "v_checksum")
    assert read_back.num_rows == 12
    assert compute_table_checksum(read_back) == stored["checksum"]
    for path in root.rglob("*.parquet"):
        footer = pq.read_schema(path).metadata
        assert footer[b"checksum"].decode() == stored["checksum"]
        assert footer[b"checksum_algorithm"].decode() == compute_checksum.TABLE_CHECKSUM_V2

    check = verification.verify_table_checksum(RAW_BARS_DATASET, tmp_path, "v_checksum")
    assert (check.status, check.ok, check.actual_row_count) == (verification.MATCH, True, 12)


def test_the_stored_checksum_still_matches_after_the_version_is_compacted(tmp_path: Path) -> None:
    """A file checksum cannot survive compaction; the table checksum does."""
    write_table(
        _bars(["MSFT", "AAPL"], date(2025, 3, 14)), RAW_BARS_DATASET, tmp_path, "v_compacted"
    )
    results = compact_bar_dataset_version(RAW_BARS_DATASET, tmp_path, "v_compacted")
    assert [r.status for r in results] == ["compacted", "compacted"]

    check = verification.verify_table_checksum(RAW_BARS_DATASET, tmp_path, "v_compacted")
    assert check.status == verification.MATCH


def test_a_changed_row_on_disk_is_a_mismatch(tmp_path: Path) -> None:
    write_table(_bars(["AAPL"], date(2025, 3, 14)), RAW_BARS_DATASET, tmp_path, "v_tampered")
    root = dataset_version_root(tmp_path, RAW_BARS_DATASET, "v_tampered")
    (path,) = list(root.rglob("*.parquet"))
    table = pq.ParquetFile(str(path)).read()
    closes = table.column("close").to_pylist()
    closes[0] += 1.0
    pq.write_table(
        table.set_column(table.schema.get_field_index("close"), "close", pa.array(closes)), path
    )

    check = verification.verify_table_checksum(RAW_BARS_DATASET, tmp_path, "v_tampered")
    assert (check.status, check.ok) == (verification.MISMATCH, False)
    assert check.actual != check.expected


def test_a_version_written_before_the_change_is_never_called_a_mismatch(tmp_path: Path) -> None:
    """Its _metadata.json has no checksum_algorithm and holds the legacy value of a
    multi-partition table, which cannot be rebuilt from the files. That is reported as
    unverifiable (use the file checksums), not as corruption."""
    table = _bars(["MSFT", "AAPL", "TLT"], date(2025, 3, 14))
    write_table(table, RAW_BARS_DATASET, tmp_path, "v_legacy")
    metadata_path = dataset_version_root(tmp_path, RAW_BARS_DATASET, "v_legacy") / "_metadata.json"
    metadata = json.loads(metadata_path.read_text())
    del metadata["checksum_algorithm"]
    metadata["checksum"] = compute_checksum.compute_table_checksum_v1(
        prepare_partition_columns(table, RAW_BARS_DATASET)
    )
    metadata_path.write_text(json.dumps(metadata))

    check = verification.verify_table_checksum(RAW_BARS_DATASET, tmp_path, "v_legacy")
    assert (check.status, check.ok) == (verification.LEGACY_UNVERIFIABLE, True)
    assert check.algorithm == compute_checksum.TABLE_CHECKSUM_V1


def test_a_version_without_a_table_checksum_says_so(tmp_path: Path) -> None:
    assert (
        verification.verify_table_checksum(RAW_BARS_DATASET, tmp_path, "v_absent").status
        == verification.NO_TABLE_CHECKSUM
    )


def test_two_writes_of_the_same_rows_in_other_layouts_store_the_same_checksum(
    tmp_path: Path,
) -> None:
    table = _bars(["MSFT", "AAPL"], date(2025, 3, 14))
    shuffled = pa.concat_tables([table.slice(5), table.slice(0, 5)])
    write_table(table, RAW_BARS_DATASET, tmp_path, "v_one")
    write_table(shuffled, RAW_BARS_DATASET, tmp_path, "v_two")

    def stored(version: str) -> str:
        path = dataset_version_root(tmp_path, RAW_BARS_DATASET, version) / "_metadata.json"
        checksum: str = json.loads(path.read_text())["checksum"]
        return checksum

    assert stored("v_one") == stored("v_two")
