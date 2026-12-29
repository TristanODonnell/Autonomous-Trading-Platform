"""Upkeep of the raw-bars Parquet versions on the trading box (Box A), run at end of day.

* **File checksum verification** (backlog [6.5 #6]): the files of the versions the
  bench window is built from, and of the rolling version in use, are compared with
  the sha256 registered for them in ``checksums``. A file that changed on disk stops
  the caller (``DatasetCorruptionError``) before anything is built from it.
* **End-of-day compaction** (backlog [6.4]): live ingestion appends one small file per
  symbol per 5-minute cycle; the day's version is compacted to one ``data.parquet``
  per symbol-month, and its ``_metadata.json`` then states the rows on disk.
* **Checksum rows across a compaction** ([6.5 #6]): compaction deletes fragments and
  writes ``data.parquet``; the rows of the deleted fragments are removed and the new
  file is registered, so the table never points at a file that is gone.

Parquet access is in ``storage.parquet`` (compaction, verification, reader); the
``checksums`` table is reached through the unit of work.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.rolling_raw_bars_service import (
    DAILY_LIFECYCLE,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.storage.errors.errors import DatasetCorruptionError
from autonomous_trading_platform.storage.parquet.compaction import (
    COMPACTED,
    PartitionCompactionResult,
    compact_bar_partition,
    fragment_partition_dirs,
    write_compacted_version_metadata,
)
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import RAW_BARS_DATASET
from autonomous_trading_platform.storage.parquet.paths import get_data_root
from autonomous_trading_platform.storage.parquet.reader import HistoricalBarDatasetReader
from autonomous_trading_platform.storage.parquet.verification import list_data_files
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

logger = get_logger(__name__)

# The switch for the end-of-day compaction of the day's version (default on).
EOD_COMPACTION_ENV = "RAW_BARS_EOD_COMPACTION"


@dataclass
class ChecksumVerificationResult:
    versions_checked: int = 0
    files_verified: int = 0
    # On disk beside verified files, with no registered checksum (appended later).
    files_unregistered: int = 0
    # No row in ``checksums`` at all (daily versions written before this was in place).
    versions_without_checksums: list[str] = field(default_factory=list)
    # Rows exist but match no file on disk: registered under another DATA_ROOT, or the
    # version is not on this box. Nothing can be said about them here.
    versions_not_verifiable: list[str] = field(default_factory=list)
    mismatched: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "versions_checked": self.versions_checked,
            "files_verified": self.files_verified,
            "files_unregistered": self.files_unregistered,
            "versions_without_checksums": list(self.versions_without_checksums),
            "versions_not_verifiable": list(self.versions_not_verifiable),
            "mismatched": list(self.mismatched),
            "missing": list(self.missing),
        }


@dataclass
class DailyCompactionResult:
    # disabled | skipped_no_daily_version | skipped_not_a_daily_version |
    # nothing_to_compact | compacted | compacted_with_problems | failed
    status: str
    dataset_version_id: str | None = None
    partitions_compacted: int = 0
    fragments_merged: int = 0
    # Rows in the version after compaction (in the compacted partitions when there
    # were problems).
    rows: int = 0
    problems: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "dataset_version_id": self.dataset_version_id,
            "partitions_compacted": self.partitions_compacted,
            "fragments_merged": self.fragments_merged,
            "rows": self.rows,
            "problems": list(self.problems),
        }


def eod_compaction_enabled() -> bool:
    """On unless ``RAW_BARS_EOD_COMPACTION`` is set to off / false / 0 / no."""
    return os.environ.get(EOD_COMPACTION_ENV, "on").strip().lower() not in (
        "off",
        "false",
        "0",
        "no",
    )


class RawBarsMaintenanceService:
    def __init__(
        self,
        session: Session,
        *,
        base_path: str | Path | None = None,
        reader: HistoricalBarDatasetReader | None = None,
    ) -> None:
        self._session = session
        self._base_path = Path(base_path) if base_path is not None else get_data_root()
        self._reader = reader or HistoricalBarDatasetReader(session, base_path=self._base_path)

    # ------------------------------------------------------------- verification

    def verify_file_checksums(
        self, dataset_version_ids: Sequence[str]
    ) -> ChecksumVerificationResult:
        """Verifies the registered file checksums of each raw-bars version.

        Every version is checked before anything is raised, so one run names every
        damaged file. Raises DatasetCorruptionError when any registered file does not
        match or is gone; otherwise returns what was and was not verifiable.
        """
        result = ChecksumVerificationResult()
        failures: list[str] = []
        for version_id in dict.fromkeys(dataset_version_ids):
            result.versions_checked += 1
            report = self._reader.check_file_checksums(
                dataset_version=version_id,
                files=list_data_files(RAW_BARS_DATASET, self._base_path, version_id),
            )
            result.files_verified += len(report.verified)
            problems = report.problems()
            if problems:
                failures.append(f"dataset_version={version_id}: " + "; ".join(problems))
                result.mismatched.extend(str(path) for path, _e, _a in report.mismatched)
                result.missing.extend(report.missing)
                result.files_unregistered += len(report.unregistered)
            elif report.verified:
                result.files_unregistered += len(report.unregistered)
            elif report.missing:
                result.versions_not_verifiable.append(version_id)
            else:
                result.versions_without_checksums.append(version_id)

        if failures:
            logger.error(
                "raw_bars_maintenance.checksum_verification_failed",
                extra={"mismatched": result.mismatched, "missing": result.missing},
            )
            raise DatasetCorruptionError(
                "raw-bars file checksum verification failed: " + " | ".join(failures)
            )
        if result.versions_not_verifiable:
            logger.warning(
                "raw_bars_maintenance.versions_not_verifiable",
                extra={"dataset_versions": result.versions_not_verifiable},
            )
        logger.info("raw_bars_maintenance.checksums_verified", extra=result.summary())
        return result

    # ------------------------------------------------------ end-of-day compaction

    def compact_daily_version(
        self, dataset_version_id: str | None, *, now_utc: datetime
    ) -> DailyCompactionResult:
        """Compacts the day's live raw-bars version (backlog [6.4]).

        Only a version registered as ``active_daily_incremental`` is touched: rolling,
        backfill and research versions are written once and published as written.
        Never raises: compaction is housekeeping, the fragments stay readable when it
        does not happen, and the caller goes on. What went wrong is in ``problems``
        and in the log.
        """
        if not eod_compaction_enabled():
            return DailyCompactionResult(status="disabled", dataset_version_id=dataset_version_id)
        if not dataset_version_id:
            return DailyCompactionResult(status="skipped_no_daily_version")
        result = DailyCompactionResult(status="failed", dataset_version_id=dataset_version_id)
        try:
            if not self._is_daily_raw_bars_version(dataset_version_id):
                result.status = "skipped_not_a_daily_version"
                return result
            partitions, _synced = self.compact_keeping_checksums_true(dataset_version_id)
            if not partitions:
                result.status = "nothing_to_compact"
                return result
            compacted = [p for p in partitions if p.status == COMPACTED]
            result.partitions_compacted = len(compacted)
            result.fragments_merged = sum(len(p.fragments_merged) for p in compacted)
            result.rows = sum(p.rows for p in compacted)
            result.problems = [problem for p in partitions for problem in p.problems()]
            if result.problems:
                # A fragment is still on disk beside the compacted files: the totals of
                # the version are not known, so _metadata.json is left as the appends
                # wrote it.
                result.status = "compacted_with_problems"
            else:
                metadata = write_compacted_version_metadata(
                    RAW_BARS_DATASET, self._base_path, dataset_version_id, compacted_at=now_utc
                )
                result.rows = int(metadata["row_count"])
                result.status = "compacted"
        except Exception as exc:
            logger.error(
                "raw_bars_maintenance.daily_compaction_failed",
                extra={"dataset_version_id": dataset_version_id, "error": str(exc)},
                exc_info=True,
            )
            result.status = "failed"
            result.problems.append(f"{type(exc).__name__}: {exc}")
            return result
        log = logger.warning if result.problems else logger.info
        log("raw_bars_maintenance.daily_compaction", extra=result.summary())
        return result

    def _is_daily_raw_bars_version(self, dataset_version_id: str) -> bool:
        with SorUnitOfWork(self._session) as uow:
            row = uow.dataset_versions.get_by_dataset_version_id(dataset_version_id)
            if row is None or row.dataset_name != RAW_BARS_DATASET.dataset_key:
                return False
            lifecycle = (row.metadata_json or {}).get("dataset_lifecycle")
        return bool(lifecycle == DAILY_LIFECYCLE)

    # ---------------------------------------------------- checksums and compaction

    def compact_keeping_checksums_true(
        self, dataset_version_id: str
    ) -> tuple[list[PartitionCompactionResult], dict[str, int]]:
        """Compacts every partition of the version that has fragments, and keeps
        ``checksums`` true while doing it.

        The files and the table cannot change in one transaction, so the order is
        chosen to fail safe: the rows of every file the compaction may rewrite or
        delete are removed and committed first, then the files are compacted, then
        the result is registered. A process that dies in between leaves files with no
        registered checksum (reported, never an error), not rows that contradict the
        files (which the verification would call corruption).

        After it: no row points at a deleted fragment; each new ``data.parquet`` is
        registered with its sha256; a fragment the compaction kept (unreadable or not
        deleted) and a partition it did not compact keep the rows they had.
        """
        partitions = fragment_partition_dirs(RAW_BARS_DATASET, self._base_path, dataset_version_id)
        held = self._unregister_partition_files(dataset_version_id, partitions)
        results = [compact_bar_partition(partition) for partition in partitions]
        synced = self._register_after_compaction(dataset_version_id, results, held)
        synced["rows_removed"] = len(held) - synced.pop("rows_restored")
        return results, synced

    def _unregister_partition_files(
        self, dataset_version_id: str, partitions: Sequence[Path]
    ) -> dict[str, str]:
        """Removes (and commits) the rows of every Parquet file directly in
        ``partitions``. Returns what they said: object path -> sha256."""
        at_risk = {
            str(path)
            for partition in partitions
            for path in partition.glob("*.parquet")
            if path.is_file()
        }
        with SorUnitOfWork(self._session) as uow:
            held = {
                row.object_path: row.checksum_value
                for row in uow.checksums.list_by_dataset_version(dataset_version_id)
                if row.object_path in at_risk
            }
            uow.checksums.delete_by_dataset_version_and_object_paths(
                dataset_version=dataset_version_id, object_paths=list(held)
            )
        return held

    def _register_after_compaction(
        self,
        dataset_version_id: str,
        results: Sequence[PartitionCompactionResult],
        held: dict[str, str],
    ) -> dict[str, int]:
        written = 0
        restored = 0
        with SorUnitOfWork(self._session) as uow:

            def register(path: Path, value: str) -> None:
                uow.checksums.upsert(
                    uow.checksums.build_row(
                        dataset_version=dataset_version_id,
                        object_type="parquet_file",
                        object_path=str(path),
                        checksum_algorithm="sha256",
                        checksum_value=value,
                    )
                )

            for result in results:
                if result.status == COMPACTED:
                    register(result.data_file, compute_file_checksum(result.data_file))
                    written += 1
                    kept = [path for path, _error in result.fragments_unreadable]
                    kept.extend(result.fragments_not_deleted)
                else:
                    # Nothing on disk changed: every file keeps the row it had.
                    kept = [p for p in result.partition_dir.glob("*.parquet") if p.is_file()]
                for path in kept:
                    if str(path) in held and path.exists():
                        register(path, held[str(path)])
                        restored += 1
        return {"rows_written": written, "rows_restored": restored}
