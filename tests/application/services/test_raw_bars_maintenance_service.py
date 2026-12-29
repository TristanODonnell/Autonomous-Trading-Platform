"""Backlog [6.5 #6]: file checksums are verified on Box A, and compaction keeps the
``checksums`` table true.

``_verify_file_checksums`` existed and nothing called it, so a registered file could
change on disk and every reader, the rolling build included, would go on using it.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.raw_bars_maintenance_service import (
    RawBarsMaintenanceService,
)
from autonomous_trading_platform.application.services.rolling_raw_bars_service import (
    RollingRawBarsService,
)
from autonomous_trading_platform.runtime.clock import FakeMarketCalendar
from autonomous_trading_platform.scheduler.orchestration.eod_chain_runner import ChainContext
from autonomous_trading_platform.scheduler.orchestration.paper_trading_golden_path_orchestrator import (
    PaperTradingGoldenPathOrchestrator,
)
from autonomous_trading_platform.storage.errors.errors import DatasetCorruptionError
from autonomous_trading_platform.storage.parquet.compaction import compact_bar_partition
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import RAW_BARS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root
from autonomous_trading_platform.storage.parquet.reader import HistoricalBarDatasetReader
from autonomous_trading_platform.storage.sor.models.checksums import Checksums
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork
from tests.application.services.test_rolling_raw_bars_service import (
    _bars,
    seed_backfill_version,
    seed_daily_version,
)

_NOW = datetime(2026, 10, 27, 1, 0, tzinfo=UTC)
D1, D2, D3 = date(2026, 10, 22), date(2026, 10, 23), date(2026, 10, 26)


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


def _files(base_path: Path, version_id: str) -> list[Path]:
    root = dataset_version_root(base_path, RAW_BARS_DATASET, version_id)
    return sorted(path for path in root.rglob("*.parquet") if path.is_file())


def _register(session: Session, base_path: Path, version_id: str) -> None:
    """File checksums as the backfill finalization and the rolling build register them."""
    with SorUnitOfWork(session) as uow:
        for path in _files(base_path, version_id):
            uow.checksums.upsert(
                uow.checksums.build_row(
                    dataset_version=version_id,
                    object_type="parquet_file",
                    object_path=str(path),
                    checksum_algorithm="sha256",
                    checksum_value=compute_file_checksum(path),
                )
            )


def _flip_a_byte(path: Path) -> None:
    content = bytearray(path.read_bytes())
    content[len(content) // 2] ^= 0xFF
    path.write_bytes(bytes(content))


def _seed_window(session: Session, base_path: Path) -> tuple[str, str]:
    """A registered backfill and two daily versions; returns (backfill id, daily id)."""
    backfill = seed_backfill_version(
        session,
        base_path,
        start=date(2026, 10, 1),
        end=D1,
        tables=[_bars("AAPL", D1, [1.0, 2.0], bar_prefix="bf-"), _bars("MSFT", D1, [9.0])],
        version_id="raw_bars_backfill_oct",
    )
    _register(session, base_path, backfill)
    seed_daily_version(session, base_path, day=D2, tables=[_bars("AAPL", D2, [3.0])])
    daily = seed_daily_version(session, base_path, day=D3, tables=[_bars("AAPL", D3, [4.0])])
    return backfill, daily


# -- the verification ------------------------------------------------------------------


def test_registered_files_that_match_are_verified(db_session: Session, base_path: Path) -> None:
    backfill, daily = _seed_window(db_session, base_path)

    result = RawBarsMaintenanceService(db_session, base_path=base_path).verify_file_checksums(
        [backfill, daily]
    )

    assert result.files_verified == 2
    assert result.versions_without_checksums == [daily], "a version nobody registered is named"
    assert result.mismatched == [] and result.missing == []


def test_a_registered_file_that_changed_on_disk_raises_and_is_named(
    db_session: Session, base_path: Path
) -> None:
    backfill, _daily = _seed_window(db_session, base_path)
    damaged = _files(base_path, backfill)[0]
    _flip_a_byte(damaged)

    with pytest.raises(DatasetCorruptionError) as raised:
        RawBarsMaintenanceService(db_session, base_path=base_path).verify_file_checksums([backfill])

    assert str(damaged) in str(raised.value)
    assert backfill in str(raised.value)


def test_every_damaged_file_is_reported_not_only_the_first(
    db_session: Session, base_path: Path
) -> None:
    backfill, _daily = _seed_window(db_session, base_path)
    for path in _files(base_path, backfill):
        _flip_a_byte(path)

    with pytest.raises(DatasetCorruptionError) as raised:
        RawBarsMaintenanceService(db_session, base_path=base_path).verify_file_checksums([backfill])

    for path in _files(base_path, backfill):
        assert str(path) in str(raised.value)


def test_a_registered_file_that_is_gone_while_its_siblings_match_raises(
    db_session: Session, base_path: Path
) -> None:
    backfill, _daily = _seed_window(db_session, base_path)
    gone = _files(base_path, backfill)[0]
    gone.unlink()

    with pytest.raises(DatasetCorruptionError, match="missing"):
        RawBarsMaintenanceService(db_session, base_path=base_path).verify_file_checksums([backfill])


def test_a_version_registered_under_other_paths_is_reported_not_failed(
    db_session: Session, base_path: Path
) -> None:
    """Rows registered when DATA_ROOT was spelled differently match no file on disk.
    That is a version this box cannot verify, not a corrupt one."""
    backfill, _daily = _seed_window(db_session, base_path)
    for row in db_session.query(Checksums).filter(Checksums.dataset_version == backfill):
        row.object_path = row.object_path.replace(str(base_path), "/somewhere/else")
    db_session.flush()

    result = RawBarsMaintenanceService(db_session, base_path=base_path).verify_file_checksums(
        [backfill]
    )

    assert result.files_verified == 0
    assert result.versions_not_verifiable == [backfill]


def test_the_strict_reader_check_still_demands_a_row_for_every_file(
    db_session: Session, base_path: Path
) -> None:
    backfill, daily = _seed_window(db_session, base_path)
    reader = HistoricalBarDatasetReader(db_session, base_path=base_path)

    reader._verify_file_checksums(dataset_version=backfill, files=_files(base_path, backfill))
    with pytest.raises(DatasetCorruptionError, match="Missing checksum record"):
        reader._verify_file_checksums(dataset_version=daily, files=_files(base_path, daily))
    _flip_a_byte(_files(base_path, backfill)[0])
    with pytest.raises(DatasetCorruptionError, match="Checksum mismatch"):
        reader._verify_file_checksums(dataset_version=backfill, files=_files(base_path, backfill))


# -- where Box A calls it ----------------------------------------------------------------


def _rolling_step(session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATA_ROOT", str(base_path))
    orchestrator = PaperTradingGoldenPathOrchestrator(session, calendar=FakeMarketCalendar())
    ctx = ChainContext(
        chain_name="eod",
        trading_date=D3,
        now_utc=_NOW,
        session=session,
        parent_job_run_id="job-1",
    )
    return lambda: orchestrator._step_rolling_raw_bars(ctx)


def test_the_eod_rolling_step_verifies_its_sources_and_reports_it(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backfill, daily = _seed_window(db_session, base_path)

    output = _rolling_step(db_session, base_path, monkeypatch)()

    assert output["status"] == "created"
    assert output["checksum_verification"]["files_verified"] == 2
    assert output["checksum_verification"]["versions_checked"] == 3
    assert daily in output["checksum_verification"]["versions_without_checksums"]


def test_the_eod_rolling_step_refuses_to_build_from_a_damaged_source(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backfill, _daily = _seed_window(db_session, base_path)
    _flip_a_byte(_files(base_path, backfill)[0])

    with pytest.raises(DatasetCorruptionError):
        _rolling_step(db_session, base_path, monkeypatch)()

    assert RollingRawBarsService(db_session, base_path=base_path).latest_rolling() is None, (
        "no rolling version may be built from a source that fails its checksum"
    )


def test_the_eod_rolling_step_verifies_the_rolling_version_in_use(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_window(db_session, base_path)
    step = _rolling_step(db_session, base_path, monkeypatch)
    created = step()["dataset_version_id"]
    again = step()
    assert again["status"] == "up_to_date"
    assert again["checksum_verification"]["versions_checked"] == 4

    _flip_a_byte(_files(base_path, created)[0])
    with pytest.raises(DatasetCorruptionError) as raised:
        step()
    assert created in str(raised.value)


# -- the checksums table across a compaction -----------------------------------------------


def _rows(session: Session, version: str) -> dict[str, str]:
    return {
        row.object_path: row.checksum_value
        for row in session.query(Checksums).filter(Checksums.dataset_version == version)
    }


def test_compaction_leaves_no_checksum_row_for_a_deleted_fragment(
    db_session: Session, base_path: Path
) -> None:
    version = seed_daily_version(
        db_session,
        base_path,
        day=D3,
        tables=[_bars("AAPL", D3, [4.0, 5.0]), _bars("MSFT", D3, [7.0])],
    )
    _register(db_session, base_path, version)
    fragments = _files(base_path, version)
    assert len(fragments) == 2 and all(p.name.startswith("part-") for p in fragments)

    service = RawBarsMaintenanceService(db_session, base_path=base_path)
    results, synced = service.compact_keeping_checksums_true(version)

    data_files = _files(base_path, version)
    assert [r.status for r in results] == ["compacted", "compacted"]
    assert [p.name for p in data_files] == ["data.parquet", "data.parquet"]
    assert _rows(db_session, version) == {str(p): compute_file_checksum(p) for p in data_files}
    assert synced == {"rows_removed": 2, "rows_written": 2}
    # And the version verifies clean afterwards.
    result = service.verify_file_checksums([version])
    assert (result.files_verified, result.mismatched, result.missing) == (2, [], [])


def test_rows_left_pointing_at_deleted_fragments_fail_verification(
    db_session: Session, base_path: Path
) -> None:
    """Why the cleanup is needed: compacting the files alone (all there was before this
    item) leaves the rows of the deleted fragments pointing at nothing."""
    version = seed_daily_version(
        db_session,
        base_path,
        day=D3,
        tables=[_bars("AAPL", D3, [4.0, 5.0]), _bars("MSFT", D3, [7.0])],
    )
    _register(db_session, base_path, version)
    aapl = next(p.parent for p in _files(base_path, version) if "symbol=AAPL" in str(p))

    compact_bar_partition(aapl)

    with pytest.raises(DatasetCorruptionError, match="registered file is missing"):
        RawBarsMaintenanceService(db_session, base_path=base_path).verify_file_checksums([version])


def test_a_fragment_kept_by_compaction_keeps_its_checksum_row(
    db_session: Session, base_path: Path
) -> None:
    version = seed_daily_version(
        db_session, base_path, day=D3, tables=[_bars("AAPL", D3, [4.0, 5.0])]
    )
    partition = _files(base_path, version)[0].parent
    torn = partition / "part-torn.parquet"
    torn.write_bytes(b"PAR1 torn")
    _register(db_session, base_path, version)
    torn_checksum = compute_file_checksum(torn)

    service = RawBarsMaintenanceService(db_session, base_path=base_path)
    results, synced = service.compact_keeping_checksums_true(version)

    assert [path.name for path, _e in results[0].fragments_unreadable] == ["part-torn.parquet"]
    assert _rows(db_session, version) == {
        str(partition / "data.parquet"): compute_file_checksum(partition / "data.parquet"),
        str(torn): torn_checksum,
    }
    assert synced == {"rows_removed": 1, "rows_written": 1}


def test_a_partition_that_could_not_be_compacted_keeps_every_row(
    db_session: Session, base_path: Path
) -> None:
    version = seed_daily_version(
        db_session, base_path, day=D3, tables=[_bars("AAPL", D3, [4.0, 5.0])]
    )
    partition = _files(base_path, version)[0].parent
    (partition / "data.parquet").write_bytes(b"PAR1 unreadable")
    _register(db_session, base_path, version)
    before = _rows(db_session, version)

    results, synced = RawBarsMaintenanceService(
        db_session, base_path=base_path
    ).compact_keeping_checksums_true(version)

    assert results[0].status == "skipped_unreadable_data_file"
    assert _rows(db_session, version) == before
    assert synced == {"rows_removed": 0, "rows_written": 0}


def test_a_compaction_that_dies_part_way_leaves_nothing_the_verification_calls_corrupt(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Files and rows cannot change together. The rows go first, so a process killed
    after the fragments are deleted leaves unregistered files, not rows for files that
    are gone (which would fail the next end-of-day verification for no real damage)."""
    import autonomous_trading_platform.application.services.raw_bars_maintenance_service as module

    version = seed_daily_version(
        db_session,
        base_path,
        day=D3,
        tables=[_bars("AAPL", D3, [4.0, 5.0]), _bars("MSFT", D3, [7.0])],
    )
    _register(db_session, base_path, version)
    real_compact = module.compact_bar_partition
    calls: list[Path] = []

    def dies_after_the_first(partition: Path):
        if calls:
            raise KeyboardInterrupt("killed")
        calls.append(partition)
        return real_compact(partition)

    monkeypatch.setattr(module, "compact_bar_partition", dies_after_the_first)
    service = RawBarsMaintenanceService(db_session, base_path=base_path)
    with pytest.raises(KeyboardInterrupt):
        service.compact_keeping_checksums_true(version)

    result = service.verify_file_checksums([version])
    assert result.mismatched == [] and result.missing == []
    assert all(Path(path).exists() for path in _rows(db_session, version))
