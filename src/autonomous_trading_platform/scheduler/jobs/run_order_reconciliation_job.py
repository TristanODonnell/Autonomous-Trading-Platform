from __future__ import annotations

from datetime import UTC, datetime
from time import perf_counter

from autonomous_trading_platform.common.errors import TransientInfrastructureError
from autonomous_trading_platform.observability.enums import SpanTimespan
from autonomous_trading_platform.observability.lifecycle import (
    JobMetricSet,
    record_job_completed,
    record_job_failed,
    record_job_started,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.observability.metrics import (
    order_reconciliation_job_duration,
    order_reconciliation_job_failures,
    order_reconciliation_job_runs,
    order_reconciliation_mismatches,
)
from autonomous_trading_platform.observability.tracing import start_span
from autonomous_trading_platform.runtime.services.audit_logging_service import AuditLoggingService
from autonomous_trading_platform.scheduler.common.trading_cycle_common import (
    build_trading_cycle_dependencies,
)
from autonomous_trading_platform.scheduler.jobs.run_order_submission_job import (
    apply_fill_to_sleeve,
)
from autonomous_trading_platform.storage.sor.repositories.core.operator_settings_repository import (
    OperatorSettingsRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

logger = get_logger(__name__)

ORDER_RECONCILIATION_JOB_METRICS = JobMetricSet(
    runs=order_reconciliation_job_runs,
    failures=order_reconciliation_job_failures,
    duration=order_reconciliation_job_duration,
)


def run_order_reconciliation_job(
    *,
    run_id: str,
    now_utc: datetime | None = None,
    broker_client: object | None = None,
) -> None:
    resolved_now = now_utc or datetime.now(UTC)
    component = "scheduler.jobs.order_reconciliation_job"
    job = "order_reconciliation_job"
    job_start = perf_counter()

    dependencies = build_trading_cycle_dependencies(
        broker_client=broker_client, resolve_strategies=False
    )
    session = dependencies.session
    execution_context = dependencies.execution_context
    audit_logger = AuditLoggingService(session)
    portfolio_mode = bool(
        OperatorSettingsRepository(session).get_or_create_default().portfolio_mode_enabled
    )

    record_job_started(
        logger=logger,
        metrics=ORDER_RECONCILIATION_JOB_METRICS,
        job=job,
        component=component,
        run_id=run_id,
    )

    try:
        with start_span(
            "order_reconciliation_job.run",
            timespan=SpanTimespan.JOB,
        ) as job_span:
            job_span.set_attribute("ratp.run_id", run_id)
            job_span.set_attribute("ratp.component", component)
            job_span.set_attribute("ratp.job", job)
            job_span.set_attribute("ratp.now_utc", resolved_now.isoformat())

            with SorUnitOfWork(session) as uow:
                tracked_orders = (
                    execution_context.order_runtime_state_service.list_reconciliation_inputs(
                        uow=uow,
                    )
                )

            mismatch_count = 0

            def _reconcile(tracked_order) -> None:
                nonlocal mismatch_count
                try:
                    result = execution_context.order_reconciliation_service.reconcile_order(
                        tracked_order,
                        now=resolved_now,
                    )
                    if result.event_applied is not None:
                        mismatch_count += 1
                        order_reconciliation_mismatches.add(
                            1,
                            {
                                "component": component,
                                "job": job,
                            },
                        )
                    if result.fill is not None:
                        try:
                            execution_context.realised_slippage_service.record_fill_actuals(
                                fill=result.fill,
                                now_utc=resolved_now,
                            )
                        except Exception as exc:
                            logger.warning(
                                "fill_quality.record_fill_actuals_failed",
                                extra={"fill_id": result.fill.fill_id, "error": str(exc)},
                            )
                except TimeoutError as exc:
                    raise TransientInfrastructureError(f"reconciliation timeout: {exc}") from exc
                except ConnectionError as exc:
                    raise TransientInfrastructureError(
                        f"reconciliation connection error: {exc}"
                    ) from exc

                with SorUnitOfWork(session) as uow:
                    if result.broker_order is not None:
                        uow.broker_orders.upsert(
                            execution_context.broker_order_mapper.to_orm_row(result.broker_order)
                        )

                    if result.fill is not None:
                        uow.fills.upsert(
                            execution_context.broker_order_mapper.to_fill_orm_row(result.fill)
                        )

                    execution_context.order_runtime_state_service.apply_reconciliation_result(
                        uow=uow,
                        result=result,
                        now_utc=resolved_now,
                    )

                if result.fill is not None:
                    try:
                        with SorUnitOfWork(session) as uow:
                            execution_context.post_fill_accounting_service.apply_fill(
                                uow=uow,
                                fill=result.fill,
                                now_utc=resolved_now,
                            )
                    except Exception as exc:
                        logger.warning(
                            "post_fill_accounting.failed",
                            extra={"fill_id": result.fill.fill_id, "error": str(exc)},
                        )
                    if portfolio_mode:
                        with SorUnitOfWork(session) as uow:
                            intent_row = uow.order_intents.get_by_intent_id(result.fill.intent_id)
                            if intent_row is None:
                                logger.error(
                                    "sleeve_ledger.fill_intent_missing",
                                    extra={"fill_id": result.fill.fill_id},
                                )
                            else:
                                apply_fill_to_sleeve(
                                    uow=uow, fill=result.fill, strategy_id=intent_row.strategy_id
                                )

            for tracked_order in tracked_orders:
                _reconcile(tracked_order)

            # Orders sent without the broker's answer (a submit and its lookup both
            # failed, or the process died around the submit): ask the broker by client
            # order id. One it has becomes an ordinary tracked order and is reconciled
            # at once, so its fills are booked; one it never took is closed. A lookup
            # that fails fails this job like any other failed order read, and the order
            # stays unconfirmed (open, its symbol held back) for the next tick.
            with SorUnitOfWork(session) as uow:
                unconfirmed = (
                    execution_context.order_runtime_state_service.list_unconfirmed_submissions(
                        uow=uow
                    )
                )
            for pending in unconfirmed:
                try:
                    resolution = (
                        execution_context.order_reconciliation_service
                    ).resolve_unconfirmed_submission(pending, now=resolved_now)
                except TimeoutError as exc:
                    raise TransientInfrastructureError(f"reconciliation timeout: {exc}") from exc
                except ConnectionError as exc:
                    raise TransientInfrastructureError(
                        f"reconciliation connection error: {exc}"
                    ) from exc
                if resolution.outcome == "waiting":
                    continue
                mismatch_count += 1
                with SorUnitOfWork(session) as uow:
                    if resolution.broker_order is not None:
                        uow.broker_orders.upsert(
                            execution_context.broker_order_mapper.to_orm_row(
                                resolution.broker_order
                            )
                        )
                    adopted = (
                        execution_context.order_runtime_state_service
                    ).apply_unconfirmed_resolution(
                        uow=uow, resolution=resolution, now_utc=resolved_now
                    )
                audit_logger.record_event(
                    run_id=run_id,
                    event_type=(
                        "UNCONFIRMED_ORDER_FOUND_AT_BROKER"
                        if resolution.broker_order is not None
                        else "UNCONFIRMED_ORDER_NOT_AT_BROKER"
                    ),
                    component=component,
                    message=(
                        f"Unconfirmed order for {pending.symbol} "
                        + (
                            "found at the broker and adopted"
                            if resolution.broker_order is not None
                            else "is not at the broker; closed as rejected"
                        )
                    ),
                    metadata={
                        "intent_id": str(pending.intent_id),
                        "client_order_id": pending.client_order_id,
                        "symbol": pending.symbol,
                        "broker_order_id": (
                            resolution.broker_order.broker_order_id
                            if resolution.broker_order is not None
                            else None
                        ),
                        "severity": "warning",
                    },
                )
                if adopted is not None:
                    _reconcile(adopted)

            job_span.set_attribute("ratp.reconciliation.mismatch_count", mismatch_count)
            audit_logger.record_event(
                run_id=run_id,
                event_type="RECONCILIATION_COMPLETED",
                component=component,
                message="Order reconciliation completed",
                metadata={
                    "mismatch_count": mismatch_count,
                    "severity": "info",
                },
            )
        duration = perf_counter() - job_start
        record_job_completed(
            logger=logger,
            metrics=ORDER_RECONCILIATION_JOB_METRICS,
            job=job,
            component=component,
            run_id=run_id,
            duration_seconds=duration,
        )

    except Exception as exc:
        duration = perf_counter() - job_start
        record_job_failed(
            logger=logger,
            metrics=ORDER_RECONCILIATION_JOB_METRICS,
            job=job,
            component=component,
            run_id=run_id,
            exc=exc,
            duration_seconds=duration,
            failure_class=(
                "transient" if isinstance(exc, TransientInfrastructureError) else "unknown"
            ),
        )
        raise

    finally:
        session.close()
