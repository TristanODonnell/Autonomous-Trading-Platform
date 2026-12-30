from __future__ import annotations

import contextlib
import os
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.quality_based_reallocation_service import (
    QualityBasedReallocationService,
    QualityReallocationResult,
)
from autonomous_trading_platform.db import get_session
from autonomous_trading_platform.execution.services.portfolio_drawdown_governance_service import (
    DRAWDOWN_EQUITY_UNAVAILABLE,
    DRAWDOWN_GUARD_ERROR,
    DRAWDOWN_GUARD_PAUSED,
    PortfolioDrawdownConfig,
    PortfolioDrawdownGovernanceService,
    broker_reports_equity,
    fetch_broker_equity,
)
from autonomous_trading_platform.observability.enums import SpanTimespan
from autonomous_trading_platform.observability.lifecycle import (
    CycleMetricSet,
    record_cycle_completed,
    record_cycle_failed,
    record_cycle_started,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.observability.metrics import (
    allocation_cycle_duration,
    allocation_cycle_failures,
    allocation_cycle_runs,
    rebalance_allocation_changes,
    rebalance_duration_seconds,
    rebalance_failed,
    rebalance_lock_acquired,
    rebalance_lock_contention,
    rebalance_noop,
    rebalance_runs,
    rebalance_skipped,
    rebalance_skipped_concurrent,
    rebalance_turnover_pct,
)
from autonomous_trading_platform.observability.runtime_context import runtime_context
from autonomous_trading_platform.observability.tracing import start_span
from autonomous_trading_platform.runtime.services.pipeline_failure_notification_service import (
    PipelineFailureNotificationService,
)
from autonomous_trading_platform.runtime.services.runtime_job_runner import RuntimeJobRunner
from autonomous_trading_platform.scheduler.cycles.governance_automation_common import (
    complete_governance_manifest,
    create_governance_manifest,
    fail_governance_manifest,
)
from autonomous_trading_platform.storage.sor.repositories.core.audit_logs_repository import (
    AuditLogRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.cash_snapshot_repository import (
    CashSnapshotRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.operator_settings_repository import (
    OperatorSettingsRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.portfolio_drawdown_governance_repository import (
    PortfolioDrawdownGovernanceRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.runtime_job_run_repository import (
    RuntimeJobRunRepository,
)

JOB_NAME = "strategy_allocation_rebalance_cycle"
COMPONENT = "scheduler.run_strategy_allocation_rebalance_cycle"
ALLOCATION_CYCLE_METRICS = CycleMetricSet(
    runs=allocation_cycle_runs,
    failures=allocation_cycle_failures,
    duration=allocation_cycle_duration,
)
logger = get_logger(__name__)


def run_allocation_rebalance_cycle(
    now_utc: datetime | None = None,
    trigger_source: str = "scheduler",
    session: Session | None = None,
    broker_client: object | None = None,
) -> dict:
    return run_strategy_allocation_rebalance_cycle(
        now_utc=now_utc,
        trigger_source=trigger_source,
        session=session,
        broker_client=broker_client,
    )


def run_strategy_allocation_rebalance_cycle(
    now_utc: datetime | None = None,
    trigger_source: str = "scheduler",
    session: Session | None = None,
    broker_client: object | None = None,
) -> dict:
    """Re-weight the active strategies when the interval guard and operator switch allow.

    ``session``: run inside this session (the end-of-day chain passes its own so the step
    shares the chain's transaction); when omitted the cycle opens and closes one of its own.
    ``broker_client``: the drawdown guard reads live account equity from it; without one
    (or when the broker does not answer) the guard uses the ledger's latest cash snapshot.
    """
    if now_utc is None:
        now_utc = datetime.now(UTC)

    owns_session = session is None
    if session is None:
        session = get_session()
    run_id = uuid4()
    cycle_wall_start = perf_counter()
    settings = OperatorSettingsRepository(session).get_or_create_default()
    manifest = create_governance_manifest(
        session=session,
        run_id=run_id,
        job_name=JOB_NAME,
        governance_action="allocation_rebalance",
        input_settings={
            "auto_rebalance_enabled": bool(settings.auto_rebalance_enabled),
            "rebalance_frequency": settings.rebalance_frequency,
            "min_rebalance_interval_hours": float(
                getattr(settings, "min_rebalance_interval_hours", 24.0) or 24.0
            ),
            "min_allocation_change_pct": float(
                getattr(settings, "min_allocation_change_pct", 0.01) or 0.01
            ),
            "allocation_targets_source": "capital_allocation_policies + allocation_overrides",
            "now_utc": now_utc.isoformat(),
        },
    )
    session.commit()

    runner = RuntimeJobRunner(
        repository=RuntimeJobRunRepository(session),
        failure_notifier=PipelineFailureNotificationService(session),
    )

    def job() -> dict:
        try:
            # Portfolio drawdown governance guard: skip rebalance if breach
            # has paused rebalancing.  Evaluated here (inside the job) so it
            # runs under the existing run-manifest and lock infrastructure.
            portfolio_skip = _evaluate_portfolio_governance_for_rebalance(
                session=session,
                settings=settings,
                logger=logger,
                broker_client=broker_client,
            )
            if portfolio_skip is not None:
                payload = {"status": "skipped", "skip_reason": portfolio_skip}
                complete_governance_manifest(
                    session=session,
                    manifest=manifest,
                    output_decisions=payload,
                )
                session.commit()
                return payload

            result = QualityBasedReallocationService(session=session).rebalance(
                run_id=str(run_id),
                # The history row is keyed by this run, so a second call for the same
                # run is recognised as a retry instead of rebalancing again.
                rebalance_run_id=str(run_id),
                actor=trigger_source,
                trigger_source=trigger_source,
            )
            _emit_rebalance_stability_metrics(result)
            payload = QualityBasedReallocationService.result_to_jsonable(result)
            complete_governance_manifest(
                session=session,
                manifest=manifest,
                output_decisions=payload,
            )
            session.commit()
            return payload
        except Exception as exc:
            session.rollback()
            fail_governance_manifest(session=session, manifest=manifest, error=exc)
            session.commit()
            raise

    try:
        record_cycle_started(
            logger=logger,
            metrics=ALLOCATION_CYCLE_METRICS,
            component=COMPONENT,
            run_id=str(run_id),
        )

        with (
            runtime_context(
                correlation_id=str(run_id),
                run_id=str(run_id),
                environment=manifest.environment,
                strategy_id=manifest.strategy_id,
            ),
            start_span(f"{JOB_NAME}.run", timespan=SpanTimespan.CYCLE) as cycle_span,
        ):
            cycle_span.set_attribute("ratp.component", COMPONENT)
            cycle_span.set_attribute("ratp.run_id", str(run_id))
            cycle_span.set_attribute("ratp.governance_action", "allocation_rebalance")
            try:
                result = runner.run(
                    job_name=JOB_NAME,
                    trigger_type=trigger_source,
                    correlation_id=str(run_id),
                    input_summary_json={
                        "component": COMPONENT,
                        "run_manifest_id": str(run_id),
                    },
                    job=job,
                    output_summary_json=lambda payload: payload,
                )
                record_cycle_completed(
                    logger=logger,
                    metrics=ALLOCATION_CYCLE_METRICS,
                    component=COMPONENT,
                    run_id=str(run_id),
                    duration_seconds=perf_counter() - cycle_wall_start,
                )
                session.commit()
                return result or {}
            except Exception as exc:
                environment = os.getenv("APP_ENV") or os.getenv("TRADING_ENVIRONMENT") or "unknown"
                rebalance_failed.add(1, {"environment": environment, "component": COMPONENT})
                record_cycle_failed(
                    logger=logger,
                    metrics=ALLOCATION_CYCLE_METRICS,
                    component=COMPONENT,
                    run_id=str(run_id),
                    exc=exc,
                    duration_seconds=perf_counter() - cycle_wall_start,
                    failure_class=type(exc).__name__,
                )
                session.commit()
                raise
    finally:
        if owns_session:
            session.close()


def _emit_rebalance_stability_metrics(result: QualityReallocationResult) -> None:
    environment = os.getenv("APP_ENV") or os.getenv("TRADING_ENVIRONMENT") or "unknown"
    attrs = {"environment": environment, "component": COMPONENT}

    if result.skipped_reason is not None and not result.noop:
        skip_reason = result.skipped_reason
        rebalance_skipped.add(1, {**attrs, "skip_reason": skip_reason})
        if skip_reason == "concurrent_lock":
            rebalance_skipped_concurrent.add(1, attrs)
            rebalance_lock_contention.add(1, attrs)
        return

    if result.lock_acquired:
        rebalance_lock_acquired.add(1, attrs)

    rebalance_runs.add(1, attrs)

    if result.noop:
        rebalance_noop.add(1, attrs)
        return

    if result.allocation_changes_count > 0:
        rebalance_allocation_changes.add(result.allocation_changes_count, attrs)

    churn = result.turnover_metrics.get("churn_pct")
    if churn is not None:
        rebalance_turnover_pct.record(float(churn), attrs)

    duration = result.turnover_metrics.get("duration_seconds")
    if duration is not None:
        rebalance_duration_seconds.record(float(duration), attrs)


def _evaluate_portfolio_governance_for_rebalance(
    *, session, settings, logger, broker_client: object | None = None
) -> str | None:
    """
    Evaluate portfolio drawdown governance and return a skip_reason string if
    rebalancing should be blocked, or None if it may proceed.

    Equity is the broker's live account equity (the ledger drifts, Findings 21 / 25).
    The ledger's latest cash snapshot is used only when the broker client has no
    account to ask. A broker account that cannot be read skips the rebalance.

    Fails closed: if the guard cannot be evaluated, the rebalance is skipped.
    """
    try:
        config = PortfolioDrawdownConfig.from_settings(settings)
        if not config.enabled:
            return None

        equity = fetch_broker_equity(broker_client)
        equity_source = "broker"
        if equity is None and broker_reports_equity(broker_client):
            # The account exists and did not answer (or answered nothing usable). The
            # ledger is not a stand-in: it drifts, and the peak only goes up. Skip.
            logger.error(
                "portfolio_governance.broker_equity_unavailable_cycle_skipped",
                extra={"skip_reason": DRAWDOWN_EQUITY_UNAVAILABLE},
            )
            return DRAWDOWN_EQUITY_UNAVAILABLE
        if equity is None:
            snap = CashSnapshotRepository(session).get_latest()
            if snap is not None and snap.equity is not None:
                equity = float(snap.equity)
                equity_source = "ledger"
        governance_svc = PortfolioDrawdownGovernanceService(
            governance_repo=PortfolioDrawdownGovernanceRepository(session),
            audit_repo=AuditLogRepository(session),
        )

        if equity is not None:
            evaluation = governance_svc.evaluate(
                current_equity=equity,
                config=config,
            )
            if evaluation.rebalancing_blocked:
                logger.warning(
                    "rebalance_skipped_portfolio_drawdown_governance",
                    extra={
                        "equity_source": equity_source,
                        "drawdown_pct": round(evaluation.drawdown_pct, 6),
                        "threshold_pct": evaluation.threshold_pct,
                        "triggered_action": evaluation.triggered_action,
                    },
                )
                return DRAWDOWN_GUARD_PAUSED
        else:
            # No equity data available — check persisted block state only.
            if governance_svc.is_rebalancing_blocked():
                logger.warning("rebalance_skipped_portfolio_drawdown_governance_persisted_state")
                return DRAWDOWN_GUARD_PAUSED

        return None

    except Exception as exc:
        logger.error(
            "portfolio_governance.rebalance_check_error_rebalance_skipped",
            extra={
                "error": str(exc),
                "error_type": type(exc).__name__,
                "skip_reason": DRAWDOWN_GUARD_ERROR,
            },
        )
        with contextlib.suppress(Exception):
            session.rollback()
        return DRAWDOWN_GUARD_ERROR


if __name__ == "__main__":
    run_strategy_allocation_rebalance_cycle()
