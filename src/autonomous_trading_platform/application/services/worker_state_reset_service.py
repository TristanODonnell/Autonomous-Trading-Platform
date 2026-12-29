"""Reset the backtest state of a database so a fixture run starts clean.

Lifted from ``scripts/reset_backtest_state.py`` (which now calls this). Used by the worker's
job runner before every run. Child tables come first so FK constraints hold; a table that
does not exist in this database is skipped.

A reset keeps two kinds of ``dataset_versions`` rows. Pulled datasets: rows that
``DatasetPullService`` registered (``metadata_json.pulled_from``) survive unless
``keep_pulled_datasets=False``; they can be pulled again. Research datasets built on the
worker (``BUILT_RESEARCH_LIFECYCLES``), with the versions they were merged from
(``metadata_json.source_versions``): always kept, because nothing can fetch them again
and a rebuild is many provider calls. That is the research window's bars, an exported
universe timeline and a daily history. The Parquet files themselves are never touched.

Refuses to run against a paper or live environment: this wipes shared system-of-record
tables such as ``audit_logs`` and ``governance_audit_events``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.runtime.bar_lookups import BAR_LOOKUPS_LIFECYCLE
from autonomous_trading_platform.contracts.runtime.corporate_action_records import (
    CORPORATE_ACTION_RECORDS_LIFECYCLE,
)
from autonomous_trading_platform.contracts.runtime.daily_history import DAILY_HISTORY_LIFECYCLE
from autonomous_trading_platform.contracts.runtime.dividend_dates import DIVIDEND_DATES_LIFECYCLE
from autonomous_trading_platform.contracts.runtime.earnings_dates import EARNINGS_DATES_LIFECYCLE
from autonomous_trading_platform.contracts.runtime.listed_companies import (
    LISTED_COMPANIES_LIFECYCLE,
)
from autonomous_trading_platform.contracts.runtime.research_window_dataset import (
    RESEARCH_WINDOW_LIFECYCLE,
)
from autonomous_trading_platform.contracts.runtime.securities import SECURITIES_LIFECYCLE
from autonomous_trading_platform.contracts.runtime.security_adjusted_bars import (
    SECURITY_ADJUSTED_BARS_LIFECYCLE,
)
from autonomous_trading_platform.contracts.runtime.security_dividends import (
    SECURITY_DIVIDENDS_LIFECYCLE,
)
from autonomous_trading_platform.contracts.runtime.security_ranks import (
    SECURITY_RANKS_LIFECYCLE,
)
from autonomous_trading_platform.contracts.runtime.universe_timeline import (
    UNIVERSE_TIMELINE_LIFECYCLE,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions

logger = get_logger(__name__)

# Environments where wiping state is acceptable. APP_ENV on Box A is paper (later live).
RESETTABLE_APP_ENVS = frozenset({"backtest", "dev", "test"})

# ``metadata_json.dataset_lifecycle`` values of datasets a worker builds for research
# and no run produces. A row with one of these, and each version it names as a source,
# is kept by every reset. Anything else that is not pulled is run state and is deleted.
#
# An exported universe timeline is one of them: a reset deletes the universe versions and
# rotation records it was exported from, so the export is the only copy left.
#
# A daily history is another: years of daily bars of every index member, asked of the
# provider once (hundreds of requests), and adjusted prices move with every later
# dividend, so a second build would not give the bars a screen was run on.
#
# A dividend dates table is another: an event test names the dates it ran on by version
# id, and the provider's records can be amended, so a second build is not promised to
# give the same dates.
#
# An earnings dates table is another, for the same reason: the SEC's list of tickers is
# of the day it is asked for, and hundreds of requests are made of a public service.
#
# A list of companies is another: some gigabytes are read from that public service to
# make one, and a wider daily history names the list it was built from by version id.
#
# The bar lookups of a wider daily history are another: some tens of millions of bars
# asked of the provider, an hour of requests. The securities made of them are kept
# with them: a wider daily history names its securities by version id. So are the
# ranks made of the securities: a bench names the ranks it was cut from.
#
# The corporate-action records are another: hundreds of requests of the provider,
# and it can amend a record, so a second pull is not promised to give the records
# an adjusted history or a table of dividend dates was made from. The dividends
# sorted to securities are kept with them: the adjusted prices repaired from them
# name them by version id. So are those adjusted bars: a bench names the bars it was
# cut from.
BUILT_RESEARCH_LIFECYCLES = frozenset(
    {
        RESEARCH_WINDOW_LIFECYCLE,
        UNIVERSE_TIMELINE_LIFECYCLE,
        DAILY_HISTORY_LIFECYCLE,
        DIVIDEND_DATES_LIFECYCLE,
        EARNINGS_DATES_LIFECYCLE,
        LISTED_COMPANIES_LIFECYCLE,
        BAR_LOOKUPS_LIFECYCLE,
        SECURITIES_LIFECYCLE,
        SECURITY_RANKS_LIFECYCLE,
        CORPORATE_ACTION_RECORDS_LIFECYCLE,
        SECURITY_DIVIDENDS_LIFECYCLE,
        SECURITY_ADJUSTED_BARS_LIFECYCLE,
    }
)

# Order matters: children before parents.
BACKTEST_STATE_TABLES: tuple[str, ...] = (
    # Child tables first (FK constraints).
    # ingestion_runs must come before missing_bar_incidents because
    # missing_bar_incidents.ingestion_run_id → ingestion_runs (FK).
    # dataset_versions must come after simulation_runs for the same reason.
    "missing_bar_incidents",
    "runtime_job_run_steps",
    "runtime_soak_reports",
    "shadow_divergences",
    "shadow_comparison_snapshots",
    "shadow_runs",
    "position_snapshot_items",
    "portfolio_signal_batch_items",
    "portfolio_signal_intents",
    "portfolio_netted_signals",
    "drawdown_governance_ladder_transitions",
    "strategy_health_transitions",
    "strategy_quality_score_history",
    "strategy_live_performance_snapshots",
    "strategy_shadow_performance_snapshots",
    "strategy_runtime_states",
    "strategy_control_states",
    "strategy_factor_exposures",
    "factor_exposure_snapshots",
    "factor_neutralization_runs",
    "portfolio_factor_exposures",
    "allocation_rebalance_history",
    "governance_audit_events",
    "audit_logs",
    "fill_quality_metrics",
    # Portfolio mode: per-strategy sleeves and active-set membership
    "corporate_action_applications",
    "strategy_sleeve_ledger",
    "strategy_sleeve_snapshots",
    "strategy_sleeve_positions",
    "shadow_sleeve_ledger",
    "shadow_sleeve_snapshots",
    "shadow_sleeve_positions",
    "portfolio_review_decisions",
    "portfolio_scorecards",
    "portfolio_reviews",
    "bench_evaluations",
    "portfolio_membership_transitions",
    "portfolio_memberships",
    # Core state tables
    "fills",
    "signals",
    "order_intents",
    "tracked_orders",
    "broker_orders",
    "position_snapshots",
    "cash_snapshots",
    "broker_account_snapshots",
    "reconciliation_snapshots",
    "risk_snapshots",
    "run_manifests",
    "strategy_governance",
    "allocation_overrides",
    "runtime_control_state",
    "kill_switch_state",
    "runtime_gate_state",
    "strategy_health_states",
    "portfolio_drawdown_governance_state",
    "drawdown_governance_ladder_states",
    "blended_metrics_snapshots",
    "portfolio_construction_runs",
    "correlation_snapshots",
    "covariance_snapshots",
    "risk_budget_snapshots",
    "optimizer_runs",
    "metrics_summary",
    "black_litterman_research_runs",
    "simulation_runs",
    "experiments",
    "universe_members",
    "universe_rebalance_runs",
    "universe_rotation_records",
    "universe_snapshots",
    "universe_versions",
    "ingestion_checkpoints",
    "ingestion_runs",
    "symbol_date_coverages",  # references dataset_versions — must come before it
    "feature_dataset_versions",  # feature outputs of the run (no FK; stale rows otherwise outlive resets)
    "dataset_versions",
    "runtime_job_runs",
    "operational_alerts",
)


class ResetRefusedError(RuntimeError):
    """The current APP_ENV is not one whose state may be wiped."""


@dataclass
class ResetResult:
    deleted: dict[str, int] = field(default_factory=dict)
    skipped_missing: list[str] = field(default_factory=list)
    kept_pulled_dataset_versions: int = 0
    # Built research datasets and the versions they were merged from.
    kept_built_dataset_versions: int = 0

    @property
    def rows_deleted(self) -> int:
        return sum(self.deleted.values())

    def summary(self) -> dict[str, Any]:
        return {
            "rows_deleted": self.rows_deleted,
            "tables_cleared": sum(1 for n in self.deleted.values() if n),
            "tables_missing": len(self.skipped_missing),
            "kept_pulled_dataset_versions": self.kept_pulled_dataset_versions,
            "kept_built_dataset_versions": self.kept_built_dataset_versions,
        }


class WorkerStateResetService:
    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def check_environment(app_env: str | None = None) -> None:
        env = (app_env or os.getenv("APP_ENV") or "").strip().lower()
        if env not in RESETTABLE_APP_ENVS:
            raise ResetRefusedError(
                f"refusing to reset backtest state with APP_ENV={env!r}; "
                f"allowed: {sorted(RESETTABLE_APP_ENVS)}"
            )

    def reset(
        self, *, keep_pulled_datasets: bool = True, app_env: str | None = None
    ) -> ResetResult:
        self.check_environment(app_env)
        bind = self._session.get_bind()
        existing = set(inspect(bind).get_table_names())
        result = ResetResult()
        for table in BACKTEST_STATE_TABLES:
            if table not in existing:
                result.skipped_missing.append(table)
                continue
            if table == "dataset_versions":
                (
                    result.deleted[table],
                    result.kept_pulled_dataset_versions,
                    result.kept_built_dataset_versions,
                ) = self._delete_run_dataset_versions(keep_pulled=keep_pulled_datasets)
                continue
            result.deleted[table] = self._session.execute(text(f"DELETE FROM {table}")).rowcount
        self._session.flush()
        logger.info("worker_state_reset.finished", extra=result.summary())
        return result

    def _delete_run_dataset_versions(self, *, keep_pulled: bool) -> tuple[int, int, int]:
        """Delete the dataset rows a run left behind. Returns (deleted, kept pulled, kept built).

        A pulled version that a kept research dataset was merged from counts as built, and
        stays even when pulled datasets are dropped.
        """
        rows = list(self._session.query(DatasetVersions))
        built = [row for row in rows if _lifecycle(row) in BUILT_RESEARCH_LIFECYCLES]
        keep_as_built = {row.dataset_version_id for row in built}
        for row in built:
            keep_as_built.update(_source_versions(row))

        deleted = kept_pulled = kept_built = 0
        for row in rows:
            if row.dataset_version_id in keep_as_built:
                kept_built += 1
            elif keep_pulled and "pulled_from" in _metadata(row):
                kept_pulled += 1
            else:
                self._session.delete(row)
                deleted += 1
        self._session.flush()
        return deleted, kept_pulled, kept_built


def _metadata(row: DatasetVersions) -> dict[str, Any]:
    return row.metadata_json if isinstance(row.metadata_json, dict) else {}


def _lifecycle(row: DatasetVersions) -> str | None:
    value = _metadata(row).get("dataset_lifecycle")
    return value if isinstance(value, str) else None


def _source_versions(row: DatasetVersions) -> list[str]:
    versions = _metadata(row).get("source_versions")
    return [str(v) for v in versions] if isinstance(versions, list) else []
