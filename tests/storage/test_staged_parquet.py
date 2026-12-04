"""A dataset version written in named parts (``storage/parquet/staged.py``): a part is
whole or absent, a plan and no seal is an unfinished version, a sealed one is immutable."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq
import pytest

from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.datasets import BAR_LOOKUPS_DATASET as DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root
from autonomous_trading_platform.storage.parquet.schemas import BAR_LOOKUPS_SCHEMA

VERSION = "bar_lookups_20261203T000000Z_aaaaaaaa"


def _table(symbol: str = "AAA", rows: int = 2) -> pa.Table:
    return pa.table(
        {
            "symbol": [symbol] * rows,
            "asof": [date(2020, 5, 4)] * rows,
            "session": [date(2020, 1, 2 + i) for i in range(rows)],
            "close": [10.0 + i for i in range(rows)],
            "volume": [100.0] * rows,
            "trade_count": [5] * rows,
        },
        schema=BAR_LOOKUPS_SCHEMA,
    )


def _root(base: Path, version: str = VERSION) -> Path:
    return dataset_version_root(base, DATASET, version)


def _read(path: Path) -> pa.Table:
    # The file alone: ``pq.read_table`` would add a column from the folder's name.
    with pq.ParquetFile(path) as file:
        return file.read()


def _started(base: Path, version: str = VERSION) -> Path:
    staged.write_plan(DATASET, base, version, '{"what": "a plan"}')
    return _root(base, version)


# --------------------------------------------------------------------- the plan


def test_a_plan_starts_a_version_and_is_given_back_as_written(tmp_path: Path):
    assert staged.read_plan(DATASET, tmp_path, VERSION) is None
    path = staged.write_plan(DATASET, tmp_path, VERSION, '{"what": "a plan"}')
    assert path == _root(tmp_path) / "_plan.json"
    assert staged.read_plan(DATASET, tmp_path, VERSION) == '{"what": "a plan"}'
    # Nothing is left of the writing but the plan.
    assert [p.name for p in _root(tmp_path).iterdir()] == ["_plan.json"]


def test_a_version_is_started_once(tmp_path: Path):
    _started(tmp_path)
    with pytest.raises(FileExistsError, match="already exists"):
        staged.write_plan(DATASET, tmp_path, VERSION, "another")
    assert staged.read_plan(DATASET, tmp_path, VERSION) == '{"what": "a plan"}'


# --------------------------------------------------------------------- a part


def test_a_part_is_one_file_under_its_name_with_the_datasets_schema(tmp_path: Path):
    root = _started(tmp_path)
    path = staged.write_part(_table(), DATASET, tmp_path, VERSION, "lookups-2020-05-04-000")
    assert path == root / "lookups-2020-05-04-000.parquet"
    back = _read(path)
    assert back.schema.remove_metadata() == BAR_LOOKUPS_SCHEMA
    assert back.equals(_table().cast(back.schema))
    # The file says which version it is of, as a file ``write_table`` writes does.
    said = {key.decode(): value.decode() for key, value in back.schema.metadata.items()}
    assert said["dataset_name"] == "bar_lookups" and said["dataset_version"] == VERSION
    assert staged.part_names(DATASET, tmp_path, VERSION) == ["lookups-2020-05-04-000"]
    # Nothing half-written is left beside it.
    assert sorted(p.name for p in root.iterdir()) == [
        "_plan.json",
        "lookups-2020-05-04-000.parquet",
    ]


def test_a_part_with_no_rows_is_still_a_part(tmp_path: Path):
    _started(tmp_path)
    staged.write_part(_table(rows=0), DATASET, tmp_path, VERSION, "empty")
    assert staged.part_names(DATASET, tmp_path, VERSION) == ["empty"]
    assert _read(staged.part_path(DATASET, tmp_path, VERSION, "empty")).num_rows == 0


def test_a_part_is_written_once(tmp_path: Path):
    _started(tmp_path)
    staged.write_part(_table("AAA"), DATASET, tmp_path, VERSION, "one")
    with pytest.raises(FileExistsError, match="already written"):
        staged.write_part(_table("BBB"), DATASET, tmp_path, VERSION, "one")
    kept = _read(staged.part_path(DATASET, tmp_path, VERSION, "one"))
    assert kept["symbol"].to_pylist() == ["AAA", "AAA"]


def test_no_part_is_written_to_a_version_without_a_plan(tmp_path: Path):
    with pytest.raises(FileNotFoundError, match="no plan"):
        staged.write_part(_table(), DATASET, tmp_path, VERSION, "one")
    assert not _root(tmp_path).exists()


@pytest.mark.parametrize("name", ["_hidden", "../outside", "a/b", "a\\b", "", "has space", ".dot"])
def test_a_name_that_could_leave_the_folder_or_hide_is_refused(tmp_path: Path, name: str):
    _started(tmp_path)
    with pytest.raises(ValueError, match="not a part's name"):
        staged.write_part(_table(), DATASET, tmp_path, VERSION, name)
    assert staged.part_names(DATASET, tmp_path, VERSION) == []


def test_a_part_that_cannot_be_written_leaves_nothing_under_its_name(tmp_path: Path):
    root = _started(tmp_path)
    wrong = pa.table({"symbol": ["AAA"]})
    with pytest.raises((ValueError, pa.ArrowInvalid)):
        staged.write_part(wrong, DATASET, tmp_path, VERSION, "one")
    assert staged.part_names(DATASET, tmp_path, VERSION) == []
    assert [p.name for p in root.iterdir()] == ["_plan.json"]


def test_what_a_dead_build_left_half_written_is_not_a_part_and_is_cleared(tmp_path: Path):
    root = _started(tmp_path)
    staged.write_part(_table(), DATASET, tmp_path, VERSION, "one")
    (root / "_writing-abc.parquet").write_bytes(b"half a file")
    (root / "_writing-def").write_bytes(b"half a plan")
    assert staged.part_names(DATASET, tmp_path, VERSION) == ["one"]
    # A reader of the folder as a dataset skips it too.
    assert ds.dataset(str(root), format="parquet").to_table().num_rows == 2
    assert staged.clear_unfinished_writes(DATASET, tmp_path, VERSION) == 2
    assert sorted(p.name for p in root.iterdir()) == ["_plan.json", "one.parquet"]
    assert staged.clear_unfinished_writes(DATASET, tmp_path, VERSION) == 0
    assert staged.clear_unfinished_writes(DATASET, tmp_path, "no_such_version") == 0


# --------------------------------------------------------------------- the seal


def test_a_version_with_a_plan_and_no_seal_is_unfinished(tmp_path: Path):
    assert staged.unfinished_versions(DATASET, tmp_path) == []
    older = "bar_lookups_20261201T000000Z_bbbbbbbb"
    _started(tmp_path)
    _started(tmp_path, older)
    assert staged.unfinished_versions(DATASET, tmp_path) == [older, VERSION]
    staged.write_part(_table(), DATASET, tmp_path, older, "one")
    staged.seal(DATASET, tmp_path, older, row_count=2, checksum="abc")
    assert staged.is_sealed(DATASET, tmp_path, older)
    assert not staged.is_sealed(DATASET, tmp_path, VERSION)
    assert staged.unfinished_versions(DATASET, tmp_path) == [VERSION]


def test_a_folder_that_is_not_a_started_version_is_not_unfinished(tmp_path: Path):
    parent = _root(tmp_path).parent
    (parent / "dataset_version=no_plan").mkdir(parents=True)
    (parent / "something_else").mkdir()
    (parent / "dataset_version=a_file").write_text("x", encoding="utf-8")
    assert staged.unfinished_versions(DATASET, tmp_path) == []


def test_the_seal_says_what_the_version_holds(tmp_path: Path):
    root = _started(tmp_path)
    first = staged.write_part(_table("AAA", 2), DATASET, tmp_path, VERSION, "one")
    second = staged.write_part(_table("BBB", 3), DATASET, tmp_path, VERSION, "two")
    staged.seal(DATASET, tmp_path, VERSION, row_count=5, checksum="the-builds-own")
    said = json.loads((root / "_metadata.json").read_text(encoding="utf-8"))
    assert said["dataset_name"] == "bar_lookups" and said["dataset_version"] == VERSION
    assert said["schema_version"] == DATASET.schema_version
    assert (said["row_count"], said["file_count"], said["checksum"]) == (5, 2, "the-builds-own")
    assert said["total_file_size_bytes"] == first.stat().st_size + second.stat().st_size
    assert said["partition_columns"] == []


def test_a_sealed_version_takes_no_part(tmp_path: Path):
    _started(tmp_path)
    staged.write_part(_table(), DATASET, tmp_path, VERSION, "one")
    staged.seal(DATASET, tmp_path, VERSION, row_count=2, checksum="abc")
    with pytest.raises(FileExistsError, match="whole and immutable"):
        staged.write_part(_table("BBB"), DATASET, tmp_path, VERSION, "two")
    assert staged.part_names(DATASET, tmp_path, VERSION) == ["one"]


def test_a_seal_taken_off_makes_the_version_unfinished_again_and_keeps_its_parts(tmp_path: Path):
    _started(tmp_path)
    staged.write_part(_table(), DATASET, tmp_path, VERSION, "one")
    staged.seal(DATASET, tmp_path, VERSION, row_count=2, checksum="abc")
    staged.unseal(DATASET, tmp_path, VERSION)
    assert not staged.is_sealed(DATASET, tmp_path, VERSION)
    assert staged.unfinished_versions(DATASET, tmp_path) == [VERSION]
    assert staged.part_names(DATASET, tmp_path, VERSION) == ["one"]
    # Taking off a seal that is not there is nothing.
    staged.unseal(DATASET, tmp_path, VERSION)
    staged.unseal(DATASET, tmp_path, "no_such_version")


def test_one_checksum_of_a_versions_files_is_of_their_names_and_checksums_in_order(
    tmp_path: Path,
):
    one, two = tmp_path / "a" / "part-1.parquet", tmp_path / "b" / "part-2.parquet"
    whole = staged.aggregate_checksum([(one, "11"), (two, "22")])

    assert whole == hashlib.sha256(b"part-1.parquet|11\npart-2.parquet|22\n").hexdigest()
    # The folder a file is in is not part of it: a version moved to another data root
    # keeps its checksum. The order is.
    assert staged.aggregate_checksum([(tmp_path / "part-1.parquet", "11"), (two, "22")]) == whole
    assert staged.aggregate_checksum([(two, "22"), (one, "11")]) != whole
    assert staged.aggregate_checksum([(one, "11"), (two, "23")]) != whole
