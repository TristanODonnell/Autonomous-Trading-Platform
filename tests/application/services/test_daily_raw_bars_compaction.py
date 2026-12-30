"""Backlog [6.4]: the day's raw-bars version is compacted at end of day.

Live ingestion writes one small file per symbol per 5-minute cycle: 78 files a day per
symbol, kept for ever, read on every later bench-window build. At end of day the day's
version is compacted to one ``data.parquet`` per symbol-month, its ``_metadata.json``
is rewritten with the real row count and a checksum of the rows, and its files are
registered in ``checksums``.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.raw_bars_maintenance_service import (
    EOD_COMPACTION_ENV,
    RawBarsMaintenanceService,
)
from autonomous_trading_platform.application.services.rolling_raw_bars_service import (
    DAILY_LIFECYCLE,
    ROLLING_LIFECYCLE,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.runtime.clock import FakeMarketCalendar
from autonomous_trading_platform.scheduler.orchestration.eod_chain_runner import ChainContext
from autonomous_trading_platform.scheduler.orchestration.paper_trading_golden_path_orchestrator import (
    PaperTradingGoldenPathOrchestrator,
)
from autonomous_trading_platform.storage.parquet import verification
from autonomous_trading_platform.storage.parquet.compute_checksum import (
    TABLE_CHECKSUM_V2,
    compute_file_checksum,
)
from autonomous_trading_platform.storage.parquet.datasets import RAW_BARS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root
from autonomous_trading_platform.storage.parquet.reader import HistoricalBarDatasetReader
from autonomous_trading_platform.storage.parquet.writer import write_table
from autonomous_trading_platform.storage.sor.models.checksums import Checksums
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from tests.application.services.test_rolling_raw_bars_service import _bars

DAY = date(2026, 10, 26)
_NOW = datetime(2026, 10, 26, 22, 0, tzinfo=UTC)
VERSION = "raw_bars_20261026T133000Z_daily000"


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


def _cycle(symbol: str, cycle: int, close: float) -> pa.Table:
    """One 5-minute bar, as one ingestion cycle appends it."""
    table = _bars(symbol, DAY, [close])
    ts = datetime(DAY.year, DAY.month, DAY.day, 14, 30, tzinfo=UTC) + timedelta(minutes=5 * cycle)
    stamps = pa.array([ts], type=pa.timestamp("us", tz="UTC"))
    for name, column in (
        ("bar_id", pa.array([f"{symbol}-{ts.isoformat()}"], type=pa.string())),
        ("timestamp", stamps),
        ("end_timestamp", pa.array([ts + timedelta(minutes=5)], type=pa.timestamp("us", tz="UTC"))),
    ):
        table = table.set_column(table.schema.get_field_index(name), name, column)
    return table


def _seed_day(
    session: Session,
    base_path: Path,
    *,
    cycles: int = 4,
    version: str = VERSION,
    lifecycle: str = DAILY_LIFECYCLE,
) -> str:
    """A daily version as live ingestion leaves it: one append per cycle."""
    for cycle in range(cycles):
        write_table(
            pa.concat_tables(
                [_cycle("AAPL", cycle, 100.0 + cycle), _cycle("MSFT", cycle, 300.0 + cycle)]
            ),
            RAW_BARS_DATASET,
            base_path,
            version,
            allow_existing=True,
        )
    session.add(
        DatasetVersions(
            dataset_version_id=version,
            dataset_name="raw_bars",
            created_at=_NOW,
            source="alpaca",
            price_basis=PriceBasis.RAW,
            interval=BarInterval.FIVE_MIN,
            schema_version="1.0.0",
            symbol_coverage=2,
            date_coverage_start=DAY,
            date_coverage_end=DAY,
            validation_status="validated",
            checksum=None,
            source_manifest={"symbols": ["AAPL", "MSFT"]},
            metadata_json={"dataset_lifecycle": lifecycle},
        )
    )
    session.flush()
    return version


def _files(base_path: Path, version: str = VERSION) -> list[Path]:
    root = dataset_version_root(base_path, RAW_BARS_DATASET, version)
    return sorted(path for path in root.rglob("*.parquet") if path.is_file())


def _closes(session: Session, base_path: Path, symbol: str, version: str = VERSION) -> list[float]:
    table = HistoricalBarDatasetReader(session, base_path=base_path).read(
        dataset=RAW_BARS_DATASET,
        dataset_version=version,
        symbol=symbol,
        start_date=DAY,
        end_date=DAY,
    )
    closes: list[float] = table.column("close").to_pylist()
    return closes


def _metadata(base_path: Path, version: str = VERSION) -> dict:
    path = dataset_version_root(base_path, RAW_BARS_DATASET, version) / "_metadata.json"
    metadata: dict = json.loads(path.read_text(encoding="utf-8"))
    return metadata


def _step(session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch, version: str | None):
    monkeypatch.setenv("DATA_ROOT", str(base_path))
    orchestrator = PaperTradingGoldenPathOrchestrator(session, calendar=FakeMarketCalendar())
    ctx = ChainContext(
        chain_name="eod", trading_date=DAY, now_utc=_NOW, session=session, parent_job_run_id="job"
    )
    if version is not None:
        ctx.values["dataset_version_id"] = version
    return orchestrator._step_rolling_raw_bars(ctx)


# -- the end-of-day step ------------------------------------------------------------------


def test_the_eod_step_compacts_the_days_version_to_one_file_per_symbol(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_day(db_session, base_path, cycles=4)
    assert len(_files(base_path)) == 8, "one fragment per symbol per cycle"
    before = {symbol: _closes(db_session, base_path, symbol) for symbol in ("AAPL", "MSFT")}

    output = _step(db_session, base_path, monkeypatch, VERSION)

    files = _files(base_path)
    assert [p.name for p in files] == ["data.parquet", "data.parquet"]
    assert {symbol: _closes(db_session, base_path, symbol) for symbol in ("AAPL", "MSFT")} == before
    assert before["AAPL"] == [100.0, 101.0, 102.0, 103.0]
    assert output["daily_compaction"] == {
        "status": "compacted",
        "dataset_version_id": VERSION,
        "partitions_compacted": 2,
        "fragments_merged": 8,
        "rows": 8,
        "problems": [],
    }
    # The rolling build that follows in the same step reads the compacted version.
    assert output["status"] == "created" and output["rows"] == 8


def test_after_compaction_the_metadata_describes_the_rows_on_disk(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_day(db_session, base_path, cycles=4)
    appended = _metadata(base_path)
    assert appended["append_count"] == 4

    _step(db_session, base_path, monkeypatch, VERSION)

    metadata = _metadata(base_path)
    assert metadata["checksum_algorithm"] == TABLE_CHECKSUM_V2
    assert (metadata["row_count"], metadata["file_count"]) == (8, 2)
    assert metadata["append_count"] == 4
    assert metadata["first_ingestion_timestamp"] == appended["first_ingestion_timestamp"]
    assert metadata["compacted_at"] == _NOW.isoformat()
    check = verification.verify_table_checksum(RAW_BARS_DATASET, base_path, VERSION)
    assert (check.status, check.actual_row_count) == (verification.MATCH, 8)


def test_after_compaction_the_days_files_are_registered_and_verified(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_day(db_session, base_path)

    output = _step(db_session, base_path, monkeypatch, VERSION)

    rows = {
        row.object_path: row.checksum_value
        for row in db_session.query(Checksums).filter(Checksums.dataset_version == VERSION)
    }
    assert rows == {str(path): compute_file_checksum(path) for path in _files(base_path)}
    assert VERSION not in output["checksum_verification"]["versions_without_checksums"]
    assert output["checksum_verification"]["files_verified"] == 2


def test_a_bar_ingested_twice_is_one_row_after_compaction(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_day(db_session, base_path, cycles=2)
    write_table(_cycle("AAPL", 1, 101.0), RAW_BARS_DATASET, base_path, VERSION, allow_existing=True)
    assert _metadata(base_path)["row_count"] == 5

    output = _step(db_session, base_path, monkeypatch, VERSION)

    assert output["daily_compaction"]["rows"] == 4
    assert _metadata(base_path)["row_count"] == 4
    assert _closes(db_session, base_path, "AAPL") == [100.0, 101.0]


def test_bars_appended_after_the_compaction_are_read_and_compacted_next_time(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_day(db_session, base_path, cycles=2)
    service = RawBarsMaintenanceService(db_session, base_path=base_path)
    service.compact_daily_version(VERSION, now_utc=_NOW)

    write_table(_cycle("AAPL", 2, 102.0), RAW_BARS_DATASET, base_path, VERSION, allow_existing=True)
    assert _closes(db_session, base_path, "AAPL") == [100.0, 101.0, 102.0]
    again = service.compact_daily_version(VERSION, now_utc=_NOW + timedelta(hours=1))

    assert (again.status, again.fragments_merged, again.rows) == ("compacted", 1, 5)
    assert [p.name for p in _files(base_path)] == ["data.parquet", "data.parquet"]
    assert verification.verify_table_checksum(RAW_BARS_DATASET, base_path, VERSION).status == (
        verification.MATCH
    )
    assert service.verify_file_checksums([VERSION]).files_verified == 2


# -- what it must never touch ----------------------------------------------------------------


def test_only_a_daily_version_is_ever_compacted(db_session: Session, base_path: Path) -> None:
    """Rolling, backfill and research versions are immutable and published as written."""
    _seed_day(db_session, base_path, version="raw_bars_rolling_x", lifecycle=ROLLING_LIFECYCLE)
    before = [(p, p.read_bytes()) for p in _files(base_path, "raw_bars_rolling_x")]

    result = RawBarsMaintenanceService(db_session, base_path=base_path).compact_daily_version(
        "raw_bars_rolling_x", now_utc=_NOW
    )

    assert result.status == "skipped_not_a_daily_version"
    assert [(p, p.read_bytes()) for p in _files(base_path, "raw_bars_rolling_x")] == before


def test_an_unknown_or_missing_version_is_skipped(db_session: Session, base_path: Path) -> None:
    service = RawBarsMaintenanceService(db_session, base_path=base_path)

    assert service.compact_daily_version(None, now_utc=_NOW).status == "skipped_no_daily_version"
    assert service.compact_daily_version("nope", now_utc=_NOW).status == (
        "skipped_not_a_daily_version"
    )


def test_the_switch_turns_it_off(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_day(db_session, base_path)
    monkeypatch.setenv(EOD_COMPACTION_ENV, "off")

    output = _step(db_session, base_path, monkeypatch, VERSION)

    assert output["daily_compaction"]["status"] == "disabled"
    assert len(_files(base_path)) == 8
    assert output["status"] == "created", "the rolling build goes on from the fragments"


def test_without_a_resolved_daily_version_the_step_still_builds(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_day(db_session, base_path)

    output = _step(db_session, base_path, monkeypatch, None)

    assert output["daily_compaction"]["status"] == "skipped_no_daily_version"
    assert len(_files(base_path)) == 8
    assert output["status"] == "created"


# -- when it goes wrong ----------------------------------------------------------------------


def test_an_unreadable_fragment_is_kept_reported_and_the_metadata_left_alone(
    db_session: Session, base_path: Path
) -> None:
    _seed_day(db_session, base_path, cycles=2)
    partition = next(p.parent for p in _files(base_path) if "symbol=AAPL" in str(p))
    torn = partition / "part-torn.parquet"
    torn.write_bytes(b"PAR1 torn")
    before = _metadata(base_path)

    result = RawBarsMaintenanceService(db_session, base_path=base_path).compact_daily_version(
        VERSION, now_utc=_NOW
    )

    assert result.status == "compacted_with_problems"
    assert torn.exists()
    assert any("part-torn.parquet" in problem for problem in result.problems)
    assert _metadata(base_path) == before, "no row count is claimed for rows that were not read"


def test_a_compaction_that_raises_does_not_fail_the_step(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Compaction is housekeeping: the fragments are still there and readable, so the
    bench window is still built."""
    _seed_day(db_session, base_path)

    def boom(self, *args, **kwargs):
        raise OSError("disk went away")

    monkeypatch.setattr(RawBarsMaintenanceService, "compact_keeping_checksums_true", boom)
    output = _step(db_session, base_path, monkeypatch, VERSION)

    assert output["daily_compaction"]["status"] == "failed"
    assert "disk went away" in output["daily_compaction"]["problems"][0]
    assert output["status"] == "created"
