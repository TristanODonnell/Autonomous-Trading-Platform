"""Ingestion domain replay hook."""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.runtime.platform_replay import (
    IngestionReplayResult,
    IngestionSummary,
    PlatformReplayContext,
)
from autonomous_trading_platform.scheduler.cycles.run_market_ingestion_cycle import (
    run_market_ingestion_cycle,
)
from autonomous_trading_platform.storage.parquet.compaction import (
    NOTHING_TO_COMPACT,
    PartitionCompactionResult,
    compact_bar_partition,
)
from autonomous_trading_platform.storage.parquet.datasets import RAW_BARS_DATASET
from autonomous_trading_platform.storage.parquet.paths import (
    exchange_date,
    get_data_root,
    partition_path,
)
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.missing_bar_incidents_repository import (
    MissingBarIncidentsRepository,
)
from autonomous_trading_platform.universe.services.market_calendar_service import (
    MarketCalendarService,
)

logger = logging.getLogger(__name__)


def _compact_day_partitions(
    dataset_version_id: str,
    tick_date: date,
    symbols: list[str],
) -> list[PartitionCompactionResult]:
    """Merge all per-bar part-*.parquet fragments into a single data.parquet
    per symbol-month partition after each day's ingestion.

    The ingest writer creates one UUID-named file per 5-min cycle call
    (78 files/day per symbol). Compacting into one file per month partition
    keeps subsequent reads O(1) regardless of how many days have been ingested,
    and allows the universe candidate scorer to read bar history efficiently.
    Only called in backtest mode (when dataset_version_id_override is set).

    The merge itself is ``storage.parquet.compaction.compact_bar_partition``: a fragment
    is deleted only after it was read and merged, and an unreadable ``data.parquet`` is
    never replaced. Returns one result per partition that had fragments; what was left
    behind and why is in ``result.problems()`` (and already logged at ERROR).
    """
    base_path = get_data_root()
    year = f"{tick_date.year:04d}"
    month = f"{tick_date.month:02d}"

    results: list[PartitionCompactionResult] = []
    for symbol in symbols:
        part_dir = partition_path(
            base_path=base_path,
            dataset=RAW_BARS_DATASET,
            dataset_version=dataset_version_id,
            partitions={"symbol": symbol.upper(), "year": year, "month": month},
        )
        result = compact_bar_partition(part_dir)
        if result.status != NOTHING_TO_COMPACT:
            results.append(result)
    return results


def run_ingestion_at_timestamp(
    *,
    session: Session,
    timestamp: datetime,
    replay_context: PlatformReplayContext,
    dry_run: bool = False,
    full_day: bool = False,
    backtest_dataset_version_id: str | None = None,
) -> IngestionReplayResult:
    """Run market ingestion cycle for the given timestamp.

    Wraps run_market_ingestion_cycle so the platform runner never calls
    CLI commands directly.
    """
    base: dict[str, Any] = {
        "domain": "ingestion",
        "timestamp": timestamp,
        "run_id": str(replay_context.run_id),
    }

    if dry_run or replay_context.dry_run:
        return IngestionReplayResult(
            **base,
            status="dry_run",
            summary={"dry_run": True, "timestamp": timestamp.isoformat()},
        )

    warnings: list[str] = []

    cycle_start_override: datetime | None = None
    cycle_end_override: datetime | None = None
    if full_day:
        # The day's regular session in exchange time (DST and early closes respected).
        cycle_start_override, cycle_end_override = MarketCalendarService().regular_session_utc(
            timestamp.date()
        )

    try:
        summary = run_market_ingestion_cycle(
            now_utc=timestamp,
            symbols_override=replay_context.symbols if replay_context.symbols else None,
            enforce_lateness=False,  # historical replay — bars for past dates are never "late"
            trigger_type="platform_replay",
            actor=replay_context.actor,
            cycle_start_override=cycle_start_override,
            cycle_end_override=cycle_end_override,
            dataset_version_id_override=backtest_dataset_version_id,
        )
    except Exception as exc:
        return IngestionReplayResult(
            **base,
            status="failed",
            errors=[str(exc)],
        )

    dataset_version_id: str | None = summary.get("dataset_version_id") or None  # type: ignore[assignment]
    raw_row_count = summary.get("row_count")
    if raw_row_count is None:
        rows_written = 0
    elif isinstance(raw_row_count, int):
        rows_written = raw_row_count
    elif isinstance(raw_row_count, str):
        rows_written = int(raw_row_count)
    else:
        rows_written = 0

    # Count incidents for this run
    incident_count = 0
    try:
        if dataset_version_id:
            incidents = MissingBarIncidentsRepository(session).list_by_dataset_version(
                dataset_version=dataset_version_id
            )
            incident_count = len(incidents)
            if incident_count:
                warnings.append(f"{incident_count} missing/late bar incidents recorded")
    except Exception:
        pass

    result_summary = {
        "dataset_version_id": dataset_version_id,
        "rows_written": rows_written,
        "missing_bar_incident_count": incident_count,
        "timestamp": timestamp.isoformat(),
        **{k: v for k, v in summary.items() if k not in ("dataset_version_id", "row_count")},
    }

    # Compact fragment files into one data.parquet per symbol-month.
    # Only in backtest mode (dataset_version_id_override set) — live/paper
    # bars are written in real-time and compacted by a separate nightly job.
    if backtest_dataset_version_id and replay_context.symbols:
        try:
            compaction = _compact_day_partitions(
                dataset_version_id=backtest_dataset_version_id,
                # The partition a bar is in follows its exchange date ([6.5 #8]).
                tick_date=exchange_date(timestamp),
                symbols=replay_context.symbols,
            )
        except Exception as exc:
            # Compaction is an optimisation: the fragments are still there and readable.
            logger.error("compaction failed at %s: %s", timestamp.isoformat(), exc, exc_info=True)
            warnings.append(f"compaction failed, fragments kept: {exc}")
        else:
            for result in compaction:
                warnings.extend(f"compaction: {problem}" for problem in result.problems())

    return IngestionReplayResult(
        **base,
        status="ok",
        warnings=warnings,
        dataset_version_id=dataset_version_id,
        symbols_ingested=len(replay_context.symbols),
        missing_bar_incident_count=incident_count,
        rows_written=rows_written,
        summary=result_summary,
    )


def run_corporate_actions_at_timestamp(
    *,
    session: Session,
    timestamp: datetime,
    replay_context: PlatformReplayContext,
    source_dataset_version_id: str | None = None,
) -> IngestionReplayResult:
    """Run the corporate action ingestion cycle for the replayed tick date.

    Should be called after market ingestion so the source raw bars dataset
    version is available. Uses its own internal session via
    run_corporate_action_ingestion_cycle. Actions are fetched for the replay
    symbols around ``timestamp.date()`` (the cycle's as-of window), so a backtest
    stores the real historical actions, not whatever is current at wall-clock time.
    """
    base: dict[str, Any] = {
        "domain": "corporate_actions",
        "timestamp": timestamp,
        "run_id": str(replay_context.run_id),
    }

    if replay_context.dry_run:
        return IngestionReplayResult(
            **base,
            status="dry_run",
            summary={"dry_run": True, "timestamp": timestamp.isoformat()},
        )

    try:
        from autonomous_trading_platform.scheduler.cycles.run_corporate_action_ingestion_cycle import (
            run_corporate_action_ingestion_cycle,
        )

        result = run_corporate_action_ingestion_cycle(
            source_raw_bars_dataset_version_id=source_dataset_version_id,
            trigger_type="platform_replay",
            actor=replay_context.actor,
            as_of=timestamp.date(),
            fetch_symbols=list(replay_context.symbols),
        )
    except Exception as exc:
        return IngestionReplayResult(
            **base,
            status="failed",
            errors=[str(exc)],
        )

    # Actions live in the SOR; strategy history is split-adjusted on read, so there
    # is no adjusted-bars dataset to hand to the feature pipeline any more.
    ca_events_id = str(result.get("dataset_version_id", "")) or None
    counts = result.get("counts") or {}
    return IngestionReplayResult(
        **base,
        status="ok",
        dataset_version_id=ca_events_id,
        summary={
            "corporate_actions_dataset_version_id": ca_events_id,
            "source_raw_bars_dataset_version_id": source_dataset_version_id,
            "timestamp": timestamp.isoformat(),
            "actions_created": counts.get("created", 0) if isinstance(counts, dict) else 0,
            **{k: v for k, v in result.items() if k != "dataset_version_id"},
        },
    )


def build_ingestion_summary(*, session: Session) -> IngestionSummary:
    """Read latest ingestion state for the platform artifact bundle."""
    from autonomous_trading_platform.contracts.common.enums import PriceBasis

    repo = DatasetVersionsRepository(session)
    raw = repo.get_latest_validated(dataset_name="raw_bars", price_basis=PriceBasis.RAW)
    adj = repo.get_latest_validated(dataset_name="adjusted_bars", price_basis=PriceBasis.ADJUSTED)

    latest_id = raw.dataset_version_id if raw else None
    symbol_coverage = raw.symbol_coverage if raw else 0
    date_range = None
    if raw and raw.date_coverage_start and raw.date_coverage_end:
        date_range = (
            str(raw.date_coverage_start),
            str(raw.date_coverage_end),
        )

    corp_count = 0
    if adj and adj.source_dataset_version:
        corp_count = 1  # corporate actions produced adjusted dataset

    return IngestionSummary(
        latest_raw_dataset_version_id=latest_id,
        symbols_covered=symbol_coverage or 0,
        missing_bar_incident_count=0,
        corporate_actions_ingested=corp_count,
        date_range=date_range,
    )


def detect_delistings_at_timestamp(
    *,
    session: Session,
    tick_date: date,
    symbols: list[str],
    dataset_version_id: str,
) -> list[dict[str, Any]]:
    """Record DELISTING lifecycle events for replay symbols whose bars stopped.

    Returns the newly detected delistings (empty on repeat calls). Never raises:
    detection failure must not abort the replay tick.
    """
    try:
        from autonomous_trading_platform.storage.sor.repositories.core.symbol_date_coverage_repository import (
            SymbolDateCoverageRepository,
        )
        from autonomous_trading_platform.storage.sor.repositories.core.ticker_lifecycle_repository import (
            TickerLifecycleRepository,
        )
        from autonomous_trading_platform.universe.services.delisting_detection_service import (
            DelistingDetectionService,
        )

        service = DelistingDetectionService(
            coverage_repository=SymbolDateCoverageRepository(session),
            lifecycle_repository=TickerLifecycleRepository(session),
        )
        found = service.detect_and_record(
            dataset_version=dataset_version_id, symbols=symbols, today=tick_date
        )
    except Exception:
        logger.warning("delisting detection failed at %s", tick_date, exc_info=True)
        return []
    return [
        {
            "symbol": d.symbol,
            "last_bar_date": d.last_bar_date.isoformat(),
            "missing_market_days": d.missing_market_days,
        }
        for d in found
    ]
