# autonomous_trading_platform/scheduler/jobs/run_order_submission_job.py
from __future__ import annotations

import logging
from datetime import UTC, datetime
from decimal import Decimal
from time import perf_counter
from uuid import UUID

from autonomous_trading_platform.common.errors import (
    TransientInfrastructureError,
)
from autonomous_trading_platform.contracts.common.enums import (
    OrderEvent,
    OrderStatus,
    StrategyEvent,
)
from autonomous_trading_platform.contracts.execution.execution_policy_config import (
    ExecutionPolicyConfig,
)
from autonomous_trading_platform.contracts.runtime.run_manifest import RunManifest
from autonomous_trading_platform.execution.errors import (
    BrokerOrderRejectedError,
    OrderNotAllowedForSubmissionError,
    OrderStateUnknownError,
    SubmitRetryStoppedByHaltError,
)
from autonomous_trading_platform.execution.policy.errors import ExecutionPolicyError
from autonomous_trading_platform.execution.services.strategy_sleeve_ledger_service import (
    SleeveAccountingError,
    StrategySleeveLedgerService,
)
from autonomous_trading_platform.execution.services.trading_freeze_service import (
    TradingFreezeService,
)
from autonomous_trading_platform.observability.enums import SpanTimespan
from autonomous_trading_platform.observability.lifecycle import (
    JobMetricSet,
    record_job_completed,
    record_job_failed,
    record_job_started,
    record_order_execution_latency,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.observability.metrics import (
    order_submission_job_duration,
    order_submission_job_failures,
    order_submission_job_runs,
    order_submission_latency_seconds,
    order_submission_risk_rejection_count,
)
from autonomous_trading_platform.observability.swallowed_faults import record_swallowed_fault
from autonomous_trading_platform.observability.tracing import start_span
from autonomous_trading_platform.runtime.services.runtime_control_service import (
    RuntimeControlService,
)
from autonomous_trading_platform.safety.errors import (
    DuplicateIdempotencyKeyError,
    KillSwitchEnabledError,
    OrdersPerBarLimitExceededError,
    OrdersPerHourLimitExceededError,
    RepeatedOrderInBarError,
    SafetyError,
)
from autonomous_trading_platform.scheduler.common.trading_cycle_common import (
    PORTFOLIO_STRATEGY_ID,
    TradingCycleDependencies,
)
from autonomous_trading_platform.storage.sor.models.order_intents import OrderIntents
from autonomous_trading_platform.storage.sor.repositories.core.runtime_control_state_repository import (
    RuntimeControlStateRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

logger = get_logger(__name__)

_THROTTLE_ERRORS = (
    OrdersPerBarLimitExceededError,
    OrdersPerHourLimitExceededError,
    RepeatedOrderInBarError,
)

ORDER_SUBMISSION_JOB_METRICS = JobMetricSet(
    runs=order_submission_job_runs,
    failures=order_submission_job_failures,
    duration=order_submission_job_duration,
)


def trading_halt_reason(*, session, settings) -> str | None:
    """Why no order may go out right now, or None. Read from the database each time.

    The same answer the trading cycle asks for at the start of a tick (kill switch,
    trading disabled, paused, wrong mode, frozen), over whatever this session loaded earlier:
    another process writes these. Controls that cannot be read block the order.
    """
    try:
        repository = RuntimeControlStateRepository(session)
        repository.reload_global_state()
        reason = RuntimeControlService(repository).get_cycle_block_reason(
            expected_trading_mode=settings.trading_environment.value,
        )
        if reason is None and TradingFreezeService(session=session).is_trading_frozen():
            reason = "trading_frozen"
        return reason
    except Exception as exc:
        record_swallowed_fault(
            logger,
            "order_submission_job.control_state_unreadable",
            component="scheduler.jobs.order_submission_job",
            level=logging.ERROR,
            exc=exc,
            fallback="order_blocked",
        )
        return "control_state_unreadable"


def _resolve_execution_policy(intent) -> ExecutionPolicyConfig:

    if intent.metadata and "execution_policy" in intent.metadata:
        return ExecutionPolicyConfig.from_dict(intent.metadata["execution_policy"])
    return ExecutionPolicyConfig.passthrough()


def run_order_submission_job(
    *,
    now_utc: datetime,
    trading_cycle_dependencies: TradingCycleDependencies,
    manifest: RunManifest,
    run_id: UUID,
    generated_intents: list,
) -> None:
    component = "scheduler.jobs.order_submission_job"
    job = "order_submission_job"
    job_start = perf_counter()

    safety_context = trading_cycle_dependencies.safety_context
    execution_context = trading_cycle_dependencies.execution_context
    session = trading_cycle_dependencies.session
    audit_logger = trading_cycle_dependencies.audit_logger
    shadow_mode_enabled = safety_context.shadow_mode_service.is_enabled()

    safety_context.runtime_trading_guard_service.assert_trading_mode_allowed(
        account_id=manifest.broker_account_id,
        run_type=manifest.run_type,
    )

    record_job_started(
        logger=logger,
        metrics=ORDER_SUBMISSION_JOB_METRICS,
        job=job,
        component=component,
        run_id=str(run_id),
    )
    try:
        with start_span(
            "order_submission_job.run",
            timespan=SpanTimespan.JOB,
        ) as job_span:
            job_span.set_attribute("ratp.run_id", run_id)
            job_span.set_attribute("ratp.component", component)
            job_span.set_attribute("ratp.job", job)
            job_span.set_attribute("ratp.now_utc", now_utc.isoformat())

            order_intents_created = False
            throttle_rejected_count = 0
            duplicate_rejected_count = 0
            risk_limit_rejected_count = 0
            broker_rejected_count = 0
            halt_blocked_count = 0
            # Portfolio mode: intents come from several strategies, each with its own
            # runtime state and sleeve. Legacy mode: one strategy, manifest.strategy_id.
            portfolio_mode = manifest.strategy_id == PORTFOLIO_STRATEGY_ID
            strategies_with_intents: set[str] = set()

            with SorUnitOfWork(session) as uow:
                if not uow.strategy_control_states.is_enabled(manifest.strategy_id):
                    job_span.set_attribute("ratp.strategy_disabled", True)
                    job_span.set_attribute("ratp.skip_reason", "strategy_disabled")
                    logger.warning(
                        "order_submission_job.skipped_due_to_strategy_control_state",
                        extra={
                            "strategy_id": manifest.strategy_id,
                            "run_id": str(run_id),
                            "skip_reason": "strategy_disabled",
                        },
                    )
                    duration = perf_counter() - job_start
                    record_job_completed(
                        logger=logger,
                        metrics=ORDER_SUBMISSION_JOB_METRICS,
                        job=job,
                        component=component,
                        run_id=str(run_id),
                        duration_seconds=duration,
                    )
                    return

            for intent in generated_intents:
                if portfolio_mode:
                    if intent.strategy_id not in strategies_with_intents:
                        strategies_with_intents.add(intent.strategy_id)
                        _apply_state_event_best_effort(
                            session=session,
                            execution_context=execution_context,
                            strategy_id=intent.strategy_id,
                            event=StrategyEvent.ORDER_INTENTS_CREATED,
                            now_utc=now_utc,
                        )
                    order_intents_created = True
                elif not order_intents_created:
                    with SorUnitOfWork(session) as uow:
                        execution_context.strategy_runtime_state_service.apply_event(
                            uow=uow,
                            strategy_id=manifest.strategy_id,
                            event=StrategyEvent.ORDER_INTENTS_CREATED,
                            now_utc=now_utc,
                        )
                    order_intents_created = True

                order_status = OrderStatus.NEW
                # True from the moment the order is handed to the broker client: from
                # then on a failure does not prove the broker does not have it.
                may_be_at_broker = False

                try:
                    idempotency_key = (
                        safety_context.order_idempotency_service.assert_not_duplicate_within_window(
                            intent,
                            now_utc,
                        )
                    )
                except DuplicateIdempotencyKeyError as duplicate_exc:
                    # The key is already on record: this order was attempted before.
                    # Drop the repeat and go on. Nothing is written for it beyond the
                    # audit row the idempotency service added: the repeat can share its
                    # intent_id with the first attempt, and booking a rejection here
                    # would overwrite that order's tracked row (the order would then
                    # never be reconciled). Not a failed tick either: failing here would
                    # also lose every other intent of the bar.
                    duplicate_rejected_count += 1
                    order_submission_risk_rejection_count.add(
                        1, {"component": component, "job": job}
                    )
                    logger.warning(
                        "order_submission_job.intent_rejected_as_duplicate",
                        extra={
                            "run_id": str(run_id),
                            "intent_id": str(intent.intent_id),
                            "symbol": intent.symbol,
                            "strategy_id": intent.strategy_id,
                            "side": intent.side.value,
                            "bar_timestamp": intent.bar_timestamp.isoformat(),
                            "error": str(duplicate_exc),
                        },
                    )
                    with SorUnitOfWork(session):
                        pass  # commit the ORDER_IDEMPOTENCY_DUPLICATE_DETECTED audit row
                    continue
                intent.idempotency_key = idempotency_key

                with SorUnitOfWork(session) as uow:
                    uow.order_intents.upsert(
                        OrderIntents(
                            intent_id=intent.intent_id,
                            idempotency_key=intent.idempotency_key,
                            run_id=intent.run_id,
                            strategy_id=intent.strategy_id,
                            timestamp=intent.timestamp,
                            bar_timestamp=intent.bar_timestamp,
                            symbol=intent.symbol,
                            side=intent.side,
                            qty=intent.qty,
                            notional=intent.notional,
                            order_type=intent.order_type,
                            limit_price=intent.limit_price,
                            stop_price=intent.stop_price,
                            time_in_force=intent.time_in_force,
                            extended_hours=intent.extended_hours,
                            client_order_id=intent.client_order_id,
                            meta=intent.metadata,
                        )
                    )
                if hasattr(audit_logger, "record_event"):
                    audit_logger.record_event(
                        run_id=str(run_id),
                        event_type="ORDER_GENERATED",
                        component=component,
                        message=f"Order intent generated for {intent.symbol}",
                        metadata={
                            "intent_id": str(intent.intent_id),
                            "symbol": intent.symbol,
                            "strategy_id": intent.strategy_id,
                            "side": intent.side.value,
                            "qty": str(intent.qty) if intent.qty is not None else None,
                            "notional": (
                                str(intent.notional) if intent.notional is not None else None
                            ),
                            "severity": "info",
                        },
                    )

                # ── RISK CHECK ────────────────────────────────────
                with start_span(
                    "order_submission_job.risk_check",
                    timespan=SpanTimespan.STEP,
                ) as risk_span:
                    risk_span.set_attribute("ratp.run_id", str(run_id))
                    risk_span.set_attribute("ratp.component", component)
                    risk_span.set_attribute("ratp.job", job)
                    risk_span.set_attribute("ratp.order_intent_id", str(intent.intent_id))
                    risk_span.set_attribute("ratp.symbol", intent.symbol)
                    risk_span.set_attribute("ratp.bar_timestamp", intent.bar_timestamp.isoformat())

                    try:
                        safety_context.order_throttle_service.assert_order_allowed_for_submission(
                            order_intent=intent,
                            now=now_utc,
                            bar_timestamp=intent.bar_timestamp,
                        )
                        # Dollar limits (gross / symbol / daily notional / reserved cash)
                        # against the account's real state. Until soak day 1 only the
                        # throttle ran here, so MAX_GROSS_EXPOSURE was never enforced
                        # and the paper account went 3x leveraged.
                        safety_context.pre_trade_risk_service.assert_order_allowed(
                            intent, now=now_utc
                        )
                        risk_span.set_attribute("ratp.risk_check.allowed", True)

                    except (SafetyError, OrderNotAllowedForSubmissionError, ValueError) as risk_exc:
                        # One intent tripping a limit must not fail the whole tick: that
                        # lost every intent in the bar when the third BUY hit
                        # MAX_ORDERS_PER_BAR=2. Record the rejection and carry on with
                        # the next intent. (ValueError: an intent without a reference
                        # price cannot be risk-checked, so it is not sent either.)
                        risk_span.set_attribute("ratp.risk_check.allowed", False)
                        risk_span.set_attribute("ratp.risk_check.rejected", True)
                        risk_span.set_attribute("ratp.risk_check.error", str(risk_exc))
                        order_submission_risk_rejection_count.add(
                            1, {"component": component, "job": job}
                        )
                        if isinstance(risk_exc, _THROTTLE_ERRORS):
                            throttle_rejected_count += 1
                            event_type = "ORDER_REJECTED_BY_THROTTLE"
                            log_event = "order_submission_job.intent_rejected_by_throttle"
                            message = f"Order intent for {intent.symbol} rejected by throttle"
                        else:
                            risk_limit_rejected_count += 1
                            event_type = "ORDER_REJECTED_BY_RISK_LIMIT"
                            log_event = "order_submission_job.intent_rejected_by_risk_limit"
                            message = f"Order intent for {intent.symbol} rejected by risk limit"
                        _record_pre_trade_rejection(
                            session=session,
                            execution_context=execution_context,
                            audit_logger=audit_logger,
                            intent=intent,
                            order_status=order_status,
                            run_id=run_id,
                            account_id=manifest.broker_account_id,
                            now_utc=now_utc,
                            component=component,
                            exc=risk_exc,
                            event_type=event_type,
                            log_event=log_event,
                            message=message,
                        )
                        continue

                if shadow_mode_enabled:
                    continue

                try:
                    policy_config = _resolve_execution_policy(intent)

                    with start_span(
                        "order_submission_job.execution_policy",
                        timespan=SpanTimespan.STEP,
                    ) as policy_span:
                        policy_span.set_attribute("ratp.run_id", str(run_id))
                        policy_span.set_attribute("ratp.component", component)
                        policy_span.set_attribute("ratp.job", job)
                        policy_span.set_attribute("ratp.order_intent_id", str(intent.intent_id))
                        policy_span.set_attribute("ratp.symbol", intent.symbol)
                        policy_span.set_attribute(
                            "ratp.policy_mode", policy_config.policy_mode.value
                        )

                        try:
                            policy_result = execution_context.execution_policy_engine.apply(
                                intent=intent,
                                config=policy_config,
                            )
                            submit_intent = policy_result.transformed_intent

                            policy_span.set_attribute(
                                "ratp.policy_mode_applied",
                                policy_result.policy_mode_applied.value,
                            )
                            policy_span.set_attribute(
                                "ratp.order_type_resolved",
                                submit_intent.order_type.value,
                            )
                            policy_span.set_attribute("ratp.num_slices", len(policy_result.slices))
                            if policy_result.reference_price is not None:
                                policy_span.set_attribute(
                                    "ratp.reference_price",
                                    str(policy_result.reference_price),
                                )
                            if policy_result.expected_slippage is not None:
                                policy_span.set_attribute(
                                    "ratp.expected_slippage_bps",
                                    str(policy_result.expected_slippage.slippage_bps),
                                )

                        except ExecutionPolicyError as policy_exc:
                            # Policy errors are non-fatal: log, fall back to
                            # original intent, and let the order proceed.
                            # This ensures a misconfigured policy (e.g. LIMIT
                            # with no quote) never silently drops an order.
                            logger.warning(
                                "execution_policy.fallback_to_original_intent",
                                extra={
                                    "symbol": intent.symbol,
                                    "intent_id": str(intent.intent_id),
                                    "policy_mode": policy_config.policy_mode.value,
                                    "error": str(policy_exc),
                                },
                            )
                            policy_span.set_attribute("ratp.policy_fallback", True)
                            policy_span.set_attribute("ratp.policy_error", str(policy_exc))
                            submit_intent = intent
                            policy_result = None

                    # ── HALT CHECK ────────────────────────────────────────────
                    # The cycle read the operator's controls before this step. A kill
                    # switch or pause that lands while the step is sending its orders
                    # must stop the ones still to come, so the controls are read
                    # again, from the database, right before each order goes out.
                    halt_reason = trading_halt_reason(
                        session=session, settings=trading_cycle_dependencies.settings
                    )
                    if halt_reason is not None:
                        halt_blocked_count += 1
                        _record_pre_trade_rejection(
                            session=session,
                            execution_context=execution_context,
                            audit_logger=audit_logger,
                            intent=intent,
                            order_status=order_status,
                            run_id=run_id,
                            account_id=manifest.broker_account_id,
                            now_utc=now_utc,
                            component=component,
                            exc=KillSwitchEnabledError(
                                f"trading halted before this order was sent: {halt_reason}"
                            ),
                            event_type="ORDER_BLOCKED_BY_TRADING_HALT",
                            log_event="order_submission_job.intent_blocked_by_trading_halt",
                            message=(
                                f"Order intent for {intent.symbol} not sent: trading was "
                                f"halted mid-tick ({halt_reason})"
                            ),
                            extra_metadata={"halt_reason": halt_reason},
                        )
                        continue

                    # ── WRITE AHEAD ───────────────────────────────────────────
                    # Before the order leaves, it is on record as sent-and-unanswered
                    # (PENDING_NEW, open, no broker id), committed. Whatever happens
                    # next (the broker's answer, an error, the process dying with the
                    # order already at the broker) there is a row that holds the symbol
                    # back and that reconciliation resolves by client order id: it
                    # adopts the order if the broker has it and closes the row if not.
                    order_status = _record_order_about_to_be_sent(
                        session=session,
                        execution_context=execution_context,
                        intent=intent,
                        order_status=order_status,
                        run_id=run_id,
                        account_id=manifest.broker_account_id,
                        now_utc=now_utc,
                    )
                    may_be_at_broker = True

                    # ── SUBMIT ────────────────────────────────────────────────
                    try:
                        signal_generated_at = _signal_generated_at(submit_intent)
                        submitted_to_broker_at = datetime.now(UTC)
                        with start_span(
                            "order_submission_job.order_lifecycle",
                            timespan=SpanTimespan.REQUEST,
                        ) as lifecycle_span:
                            lifecycle_span.set_attribute("ratp.run_id", str(run_id))
                            lifecycle_span.set_attribute("ratp.component", component)
                            lifecycle_span.set_attribute(
                                "ratp.order_intent_id", str(submit_intent.intent_id)
                            )
                            lifecycle_span.set_attribute("ratp.symbol", submit_intent.symbol)
                            lifecycle_span.set_attribute(
                                "ratp.client_order_id", submit_intent.client_order_id
                            )
                            lifecycle_span.set_attribute(
                                "ratp.signal_generated_at",
                                signal_generated_at.isoformat(),
                            )
                            lifecycle_span.set_attribute(
                                "ratp.submitted_to_broker_at",
                                submitted_to_broker_at.isoformat(),
                            )

                            submit_start = perf_counter()
                            response = execution_context.order_execution_service.submit(
                                submit_intent,
                                # Asked again before every further try: a submit that
                                # failed is not sent again once trading is halted.
                                halt_check=lambda: trading_halt_reason(
                                    session=session,
                                    settings=trading_cycle_dependencies.settings,
                                ),
                            )
                            submit_duration = perf_counter() - submit_start
                            broker_acknowledged_at = datetime.now(UTC)
                            response = {
                                **response,
                                "ratp_signal_generated_at": signal_generated_at.isoformat(),
                                "ratp_submitted_to_broker_at": submitted_to_broker_at.isoformat(),
                                "ratp_broker_acknowledged_at": broker_acknowledged_at.isoformat(),
                            }
                            lifecycle_span.set_attribute(
                                "ratp.broker_acknowledged_at",
                                broker_acknowledged_at.isoformat(),
                            )
                            lifecycle_span.set_attribute(
                                "ratp.submit_to_ack_seconds",
                                _seconds_between(submitted_to_broker_at, broker_acknowledged_at),
                            )

                        _note_submitted_order(safety_context, intent)
                        order_submission_latency_seconds.record(
                            submit_duration, {"component": component, "job": job}
                        )
                        job_span.set_attribute(
                            "ratp.order_submission.last_latency_seconds", submit_duration
                        )
                    except TimeoutError as exc:
                        raise TransientInfrastructureError(f"broker timeout: {exc}") from exc
                    except ConnectionError as exc:
                        raise TransientInfrastructureError(
                            f"broker connection error: {exc}"
                        ) from exc

                    broker_order = execution_context.broker_order_mapper.to_broker_order(
                        payload=response,
                        intent_id=submit_intent.intent_id,
                        run_id=run_id,
                        account_id=manifest.broker_account_id,
                    )
                    if (
                        broker_order.status == OrderStatus.FILLED
                        and broker_order.first_fill_at is None
                    ):
                        broker_order.first_fill_at = broker_order.updated_at

                    signal_to_submit_seconds = _seconds_between(
                        broker_order.signal_generated_at,
                        broker_order.submitted_to_broker_at,
                    )
                    submit_to_ack_seconds = _seconds_between(
                        broker_order.submitted_to_broker_at,
                        broker_order.broker_acknowledged_at,
                    )
                    ack_to_fill_seconds = _seconds_between(
                        broker_order.broker_acknowledged_at,
                        broker_order.first_fill_at,
                    )
                    total_execution_seconds = _seconds_between(
                        broker_order.signal_generated_at,
                        broker_order.first_fill_at or broker_order.broker_acknowledged_at,
                    )
                    record_order_execution_latency(
                        logger=logger,
                        component=component,
                        run_id=str(run_id),
                        symbol=submit_intent.symbol,
                        broker=broker_order.broker,
                        broker_order_id=broker_order.broker_order_id,
                        signal_to_submit_seconds=signal_to_submit_seconds,
                        submit_to_ack_seconds=submit_to_ack_seconds,
                        ack_to_fill_seconds=ack_to_fill_seconds,
                        total_execution_seconds=total_execution_seconds,
                    )

                    order_status = execution_context.order_state_machine_service.apply_event(
                        order_id=intent.intent_id,
                        current_status=order_status,
                        event=OrderEvent.SUBMIT,
                        event_timestamp=now_utc,
                        run_id=str(run_id),
                        metadata={
                            "symbol": submit_intent.symbol,
                            "strategy_id": submit_intent.strategy_id,
                            "broker_order_id": broker_order.broker_order_id,
                            "broker_status": broker_order.status.value,
                            "policy_mode": (
                                policy_result.policy_mode_applied.value
                                if policy_result
                                else "passthrough"
                            ),
                        },
                    )

                    # The broker's answer can already carry a fill: all of the order (the
                    # simulated broker fills synchronously) or part of it. Whatever it
                    # carries is booked here, and the tracked order starts from exactly
                    # what was booked, so reconciliation books the rest and nothing twice.
                    # (It used to start from the answer's filled quantity while a fill
                    # was booked only for a FILLED answer: a partly filled answer's
                    # shares were never booked.)
                    submit_fill = None
                    if broker_order.filled_qty > Decimal("0"):
                        submit_fill = (
                            execution_context.broker_order_mapper.extract_incremental_fill(
                                broker_order=broker_order,
                                previous_filled_qty=Decimal("0"),
                                previous_avg_fill_price=None,
                                received_at=now_utc,
                            ).fill
                        )

                    with SorUnitOfWork(session) as uow:
                        uow.broker_orders.upsert(
                            execution_context.broker_order_mapper.to_orm_row(broker_order)
                        )
                        execution_context.order_runtime_state_service.record_submitted_order(
                            uow=uow,
                            intent=submit_intent,
                            broker_order=broker_order,
                            run_id=run_id,
                            strategy_id=submit_intent.strategy_id,
                            account_id=manifest.broker_account_id,
                            now_utc=now_utc,
                            booked_filled_qty=(
                                submit_fill.quantity if submit_fill is not None else Decimal("0")
                            ),
                        )
                        if submit_fill is not None:
                            uow.fills.upsert(
                                execution_context.broker_order_mapper.to_fill_orm_row(submit_fill)
                            )
                            try:
                                execution_context.post_fill_accounting_service.apply_fill(
                                    uow=uow,
                                    fill=submit_fill,
                                    now_utc=now_utc,
                                )
                            except Exception as _fill_acc_exc:
                                logger.warning(
                                    "post_fill_accounting.failed",
                                    extra={
                                        "fill_id": submit_fill.fill_id,
                                        "error": str(_fill_acc_exc),
                                    },
                                )
                            if portfolio_mode:
                                apply_fill_to_sleeve(
                                    uow=uow,
                                    fill=submit_fill,
                                    strategy_id=submit_intent.strategy_id,
                                )

                    if policy_result is not None and policy_config.record_fill_quality:
                        try:
                            execution_context.realised_slippage_service.record_submission_context(
                                intent=submit_intent,
                                broker_order=broker_order,
                                policy_result=policy_result,
                                submit_duration_seconds=submit_duration,
                                now_utc=now_utc,
                                adverse_threshold_bps=policy_config.adverse_slippage_threshold_bps,
                            )
                        except Exception as analytics_exc:
                            # Analytics failure is non-fatal. Log and continue.
                            logger.warning(
                                "execution_policy.fill_quality_record_failed",
                                extra={
                                    "symbol": submit_intent.symbol,
                                    "intent_id": str(submit_intent.intent_id),
                                    "error": str(analytics_exc),
                                },
                            )

                except SubmitRetryStoppedByHaltError as exc:
                    # The submit failed and trading was halted before the next try, so
                    # the next try was not sent. The row written before the send stays
                    # (unanswered, holding the symbol): reconciliation asks the broker
                    # once more and adopts the order or closes the row. The intents
                    # still to come are stopped by the halt check above.
                    halt_blocked_count += 1
                    _report_retry_stopped_by_halt(
                        session=session,
                        audit_logger=audit_logger,
                        intent=intent,
                        run_id=run_id,
                        component=component,
                        exc=exc,
                    )
                    continue

                except OrderStateUnknownError as exc:
                    # The submit may have reached the broker and the lookup failed too:
                    # the order may be live. Booking it REJECTED (as this did) left a
                    # live order nobody tracked. Keep it as unconfirmed: open, so its
                    # symbol takes no new order, and found again by reconciliation.
                    # The tick still fails: the broker is not answering.
                    _record_unconfirmed_order(
                        session=session,
                        execution_context=execution_context,
                        audit_logger=audit_logger,
                        intent=intent,
                        order_status=order_status,
                        run_id=run_id,
                        account_id=manifest.broker_account_id,
                        now_utc=now_utc,
                        component=component,
                        exc=exc,
                    )
                    raise

                except TransientInfrastructureError:
                    raise

                except BrokerOrderRejectedError as exc:
                    # The broker refused this one order (4xx: buying power, no position to
                    # sell, bad parameters). It is dead; the other intents still go out.
                    # Soak day 1: one 403 failed the whole 15:50 tick.
                    broker_rejected_count += 1
                    _record_pre_trade_rejection(
                        session=session,
                        execution_context=execution_context,
                        audit_logger=audit_logger,
                        intent=intent,
                        order_status=order_status,
                        run_id=run_id,
                        account_id=manifest.broker_account_id,
                        now_utc=now_utc,
                        component=component,
                        exc=exc,
                        event_type="ORDER_REJECTED_BY_BROKER",
                        log_event="order_submission_job.intent_rejected_by_broker",
                        message=f"Order for {intent.symbol} rejected by broker",
                        extra_metadata={
                            "status_code": exc.status_code,
                            "broker_response": exc.body,
                        },
                    )
                    continue

                except Exception as exc:
                    if isinstance(exc, OrderNotAllowedForSubmissionError) and hasattr(
                        audit_logger, "record_event"
                    ):
                        audit_logger.record_event(
                            run_id=str(run_id),
                            event_type="ORDER_REJECTED_BY_SAFEGUARD",
                            component=component,
                            message=f"Order rejected by safeguard for {intent.symbol}",
                            metadata={
                                "intent_id": str(intent.intent_id),
                                "symbol": intent.symbol,
                                "strategy_id": intent.strategy_id,
                                "error": str(exc),
                                "severity": "warning",
                            },
                        )

                    if may_be_at_broker:
                        # The order was handed to the broker client before this
                        # failed (the broker may have accepted it and the bookkeeping
                        # after it broke). Booking REJECTED here recorded a live order
                        # as dead. Its row stays as it is (unanswered, or already
                        # SUBMITTED) and reconciliation settles it with the broker.
                        _report_failure_after_send(
                            session=session,
                            audit_logger=audit_logger,
                            intent=intent,
                            run_id=run_id,
                            component=component,
                            exc=exc,
                        )
                        raise

                    execution_context.order_state_machine_service.apply_event(
                        order_id=intent.intent_id,
                        current_status=order_status,
                        event=OrderEvent.REJECT,
                        event_timestamp=now_utc,
                        run_id=str(run_id),
                        metadata={
                            "symbol": intent.symbol,
                            "strategy_id": intent.strategy_id,
                            "error": str(exc),
                        },
                    )

                    with SorUnitOfWork(session) as uow:
                        execution_context.order_runtime_state_service.record_rejected_order(
                            uow=uow,
                            intent=intent,
                            run_id=run_id,
                            strategy_id=intent.strategy_id,
                            account_id=manifest.broker_account_id,
                            now_utc=now_utc,
                        )

                    raise

            job_span.set_attribute(
                "ratp.order_submission.throttle_rejected_count", throttle_rejected_count
            )
            job_span.set_attribute(
                "ratp.order_submission.risk_limit_rejected_count", risk_limit_rejected_count
            )
            job_span.set_attribute(
                "ratp.order_submission.broker_rejected_count", broker_rejected_count
            )
            job_span.set_attribute(
                "ratp.order_submission.duplicate_rejected_count", duplicate_rejected_count
            )
            job_span.set_attribute("ratp.order_submission.halt_blocked_count", halt_blocked_count)
            for summary_event, rejected in (
                ("order_submission_job.intents_rejected_as_duplicate", duplicate_rejected_count),
                ("order_submission_job.intents_rejected_by_throttle", throttle_rejected_count),
                (
                    "order_submission_job.intents_rejected_by_risk_limit",
                    risk_limit_rejected_count,
                ),
                ("order_submission_job.intents_rejected_by_broker", broker_rejected_count),
                ("order_submission_job.intents_blocked_by_trading_halt", halt_blocked_count),
            ):
                if rejected:
                    logger.warning(
                        summary_event,
                        extra={
                            "run_id": str(run_id),
                            "rejected": rejected,
                            "generated": len(generated_intents),
                        },
                    )

        # If the signal fired but no intents were generated (e.g. holiday gap, missing
        # prices, or allocation denied for all symbols), reset the strategy state to IDLE
        # so the next tick can re-signal cleanly from IDLE.
        if not order_intents_created and manifest.strategy_id != PORTFOLIO_STRATEGY_ID:
            try:
                with SorUnitOfWork(session) as uow:
                    execution_context.strategy_runtime_state_service.apply_event(
                        uow=uow,
                        strategy_id=manifest.strategy_id,
                        event=StrategyEvent.RESET,
                        now_utc=now_utc,
                    )
                logger.info(
                    "order_submission_job.reset_after_empty_intents",
                    extra={"strategy_id": manifest.strategy_id, "run_id": str(run_id)},
                )
            except Exception:
                pass  # best-effort; don't fail the job over a state-reset

        duration = perf_counter() - job_start
        record_job_completed(
            logger=logger,
            metrics=ORDER_SUBMISSION_JOB_METRICS,
            job=job,
            component=component,
            run_id=str(run_id),
            duration_seconds=duration,
        )

    except Exception as exc:
        duration = perf_counter() - job_start
        record_job_failed(
            logger=logger,
            metrics=ORDER_SUBMISSION_JOB_METRICS,
            job=job,
            component=component,
            run_id=str(run_id),
            exc=exc,
            duration_seconds=duration,
            failure_class=(
                "transient" if isinstance(exc, TransientInfrastructureError) else "unknown"
            ),
        )
        raise


def _as_utc(timestamp: datetime) -> datetime:
    if timestamp.tzinfo is None:
        return timestamp.replace(tzinfo=UTC)
    return timestamp.astimezone(UTC)


def _signal_generated_at(intent) -> datetime:
    value = (intent.metadata or {}).get("signal_generated_at")
    if isinstance(value, datetime):
        return _as_utc(value)
    if isinstance(value, str):
        return _as_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
    return _as_utc(intent.timestamp)


def _seconds_between(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None:
        return None
    return max(0.0, (end - start).total_seconds())


def apply_fill_to_sleeve(*, uow: SorUnitOfWork, fill, strategy_id: str) -> None:
    """Attribute a fill to the owning strategy's sleeve.

    Never fails the fill: an unapplied fill shows up in the next sleeve
    reconciliation as a mismatch instead.
    """
    try:
        StrategySleeveLedgerService().apply_fill(uow, fill=fill, strategy_id=strategy_id)
    except SleeveAccountingError as exc:
        logger.error(
            "sleeve_ledger.fill_not_applied",
            extra={"fill_id": fill.fill_id, "strategy_id": strategy_id, "error": str(exc)},
        )
    except Exception:
        logger.exception(
            "sleeve_ledger.fill_apply_failed",
            extra={"fill_id": fill.fill_id, "strategy_id": strategy_id},
        )


def _note_submitted_order(safety_context, intent) -> None:
    """Tell the risk state reader about an order the broker just accepted, so the
    remaining intents of this tick are checked against exposure that includes it."""
    reader = getattr(safety_context.pre_trade_risk_service, "risk_state_reader", None)
    record = getattr(reader, "record_submitted_order", None)
    if record is None or intent.qty is None or intent.limit_price is None:
        return
    try:
        record(
            symbol=intent.symbol,
            side=intent.side,
            notional=abs(float(intent.qty)) * float(intent.limit_price),
        )
    except Exception:
        logger.exception(
            "order_submission_job.submitted_order_not_noted",
            extra={"intent_id": str(intent.intent_id), "symbol": intent.symbol},
        )


def _record_order_about_to_be_sent(
    *,
    session,
    execution_context,
    intent,
    order_status: OrderStatus,
    run_id: UUID,
    account_id: str,
    now_utc: datetime,
) -> OrderStatus:
    """Write the order down as sent-and-unanswered before it is sent; return its status.

    Not best effort: if this row cannot be committed the order is not sent (the error
    goes up and the caller books the intent as failed, with nothing at the broker).
    """
    if order_status == OrderStatus.NEW:
        order_status = execution_context.order_state_machine_service.apply_event(
            order_id=intent.intent_id,
            current_status=order_status,
            event=OrderEvent.PENDING_SUBMIT,
            event_timestamp=now_utc,
            run_id=str(run_id),
            metadata={
                "symbol": intent.symbol,
                "strategy_id": intent.strategy_id,
                "client_order_id": intent.client_order_id,
            },
        )
    with SorUnitOfWork(session) as uow:
        execution_context.order_runtime_state_service.record_unconfirmed_order(
            uow=uow,
            intent=intent,
            run_id=run_id,
            strategy_id=intent.strategy_id,
            account_id=account_id,
            now_utc=now_utc,
        )
    return order_status


def _report_retry_stopped_by_halt(
    *,
    session,
    audit_logger,
    intent,
    run_id: UUID,
    component: str,
    exc: SubmitRetryStoppedByHaltError,
) -> None:
    """Record that an order's further tries were stopped by a trading halt. Best effort:
    the order's own row was committed before the first try."""
    logger.warning(
        "order_submission_job.intent_blocked_by_trading_halt",
        extra={
            "run_id": str(run_id),
            "intent_id": str(intent.intent_id),
            "client_order_id": intent.client_order_id,
            "symbol": intent.symbol,
            "strategy_id": intent.strategy_id,
            "halt_reason": exc.halt_reason,
            "attempts_sent": exc.attempts_sent,
            "action": "retry_not_sent_left_for_reconciliation",
        },
    )
    try:
        if hasattr(audit_logger, "record_event"):
            audit_logger.record_event(
                run_id=str(run_id),
                event_type="ORDER_BLOCKED_BY_TRADING_HALT",
                component=component,
                message=(
                    f"Order for {intent.symbol} not tried again: trading was halted "
                    f"({exc.halt_reason}) after a failed submit"
                ),
                metadata={
                    "intent_id": str(intent.intent_id),
                    "client_order_id": intent.client_order_id,
                    "symbol": intent.symbol,
                    "strategy_id": intent.strategy_id,
                    "side": intent.side.value,
                    "halt_reason": exc.halt_reason,
                    "attempts_sent": exc.attempts_sent,
                    "retry_not_sent": True,
                    "order_state": "unconfirmed until reconciliation asks the broker",
                    "severity": "warning",
                },
            )
            with SorUnitOfWork(session):
                pass
    except Exception:
        session.rollback()
        logger.exception(
            "order_submission_job.retry_stopped_by_halt_not_audited",
            extra={"run_id": str(run_id), "intent_id": str(intent.intent_id)},
        )


def _report_failure_after_send(
    *, session, audit_logger, intent, run_id: UUID, component: str, exc: Exception
) -> None:
    """Say loudly that an order may be live and its bookkeeping failed. Best effort:
    the row that lets reconciliation find the order was committed before the send."""
    logger.error(
        "order_submission_job.failure_after_order_was_sent",
        extra={
            "run_id": str(run_id),
            "intent_id": str(intent.intent_id),
            "client_order_id": intent.client_order_id,
            "symbol": intent.symbol,
            "strategy_id": intent.strategy_id,
            "error": str(exc),
            "action": "left_for_reconciliation",
        },
    )
    try:
        session.rollback()
        if hasattr(audit_logger, "record_event"):
            audit_logger.record_event(
                run_id=str(run_id),
                event_type="ORDER_STATE_UNKNOWN",
                component=component,
                message=(
                    f"Order for {intent.symbol} may be live at the broker: recording it "
                    "failed after it was sent; left for reconciliation"
                ),
                metadata={
                    "intent_id": str(intent.intent_id),
                    "client_order_id": intent.client_order_id,
                    "symbol": intent.symbol,
                    "strategy_id": intent.strategy_id,
                    "side": intent.side.value,
                    "error": str(exc),
                    "severity": "critical",
                },
            )
            with SorUnitOfWork(session):
                pass
    except Exception:
        logger.exception(
            "order_submission_job.failure_after_send_not_audited",
            extra={"run_id": str(run_id), "intent_id": str(intent.intent_id)},
        )


def _record_unconfirmed_order(
    *,
    session,
    execution_context,
    audit_logger,
    intent,
    order_status: OrderStatus,
    run_id: UUID,
    account_id: str,
    now_utc: datetime,
    component: str,
    exc: Exception,
) -> None:
    """Book an order whose state at the broker is unknown: PENDING_NEW, open, no broker
    id. Not best effort: if this cannot be written the error goes up with the original
    as its cause, because an order that may be live must not go unrecorded quietly."""
    logger.error(
        "order_submission_job.order_state_unknown",
        extra={
            "run_id": str(run_id),
            "intent_id": str(intent.intent_id),
            "client_order_id": intent.client_order_id,
            "symbol": intent.symbol,
            "strategy_id": intent.strategy_id,
            "side": intent.side.value,
            "bar_timestamp": intent.bar_timestamp.isoformat(),
            "error": str(exc),
            "action": "kept_unconfirmed_until_the_broker_answers",
        },
    )
    if order_status == OrderStatus.NEW:
        execution_context.order_state_machine_service.apply_event(
            order_id=intent.intent_id,
            current_status=order_status,
            event=OrderEvent.PENDING_SUBMIT,
            event_timestamp=now_utc,
            run_id=str(run_id),
            metadata={
                "symbol": intent.symbol,
                "strategy_id": intent.strategy_id,
                "client_order_id": intent.client_order_id,
                "error": str(exc),
            },
        )
    with SorUnitOfWork(session) as uow:
        execution_context.order_runtime_state_service.record_unconfirmed_order(
            uow=uow,
            intent=intent,
            run_id=run_id,
            strategy_id=intent.strategy_id,
            account_id=account_id,
            now_utc=now_utc,
        )
    if hasattr(audit_logger, "record_event"):
        audit_logger.record_event(
            run_id=str(run_id),
            event_type="ORDER_STATE_UNKNOWN",
            component=component,
            message=(
                f"Order for {intent.symbol} may be live at the broker: submit and lookup "
                "both failed; kept unconfirmed"
            ),
            metadata={
                "intent_id": str(intent.intent_id),
                "client_order_id": intent.client_order_id,
                "symbol": intent.symbol,
                "strategy_id": intent.strategy_id,
                "side": intent.side.value,
                "error": str(exc),
                "severity": "critical",
            },
        )


def _record_pre_trade_rejection(
    *,
    session,
    execution_context,
    audit_logger,
    intent,
    order_status: OrderStatus,
    run_id: UUID,
    account_id: str,
    now_utc: datetime,
    component: str,
    exc: Exception,
    event_type: str,
    log_event: str,
    message: str,
    extra_metadata: dict | None = None,
) -> None:
    """Book a per-intent rejection (throttle, risk limit or broker refusal): audit row,
    REJECT transition, rejected tracked order. Best effort: the rejection is already in
    the logs, the metric and the span, and bookkeeping must not turn a skipped intent
    into a failed tick."""
    logger.warning(
        log_event,
        extra={
            "run_id": str(run_id),
            "intent_id": str(intent.intent_id),
            "symbol": intent.symbol,
            "strategy_id": intent.strategy_id,
            "side": intent.side.value,
            "bar_timestamp": intent.bar_timestamp.isoformat(),
            "error": str(exc),
            **(extra_metadata or {}),
        },
    )
    try:
        if hasattr(audit_logger, "record_event"):
            audit_logger.record_event(
                run_id=str(run_id),
                event_type=event_type,
                component=component,
                message=message,
                metadata={
                    "intent_id": str(intent.intent_id),
                    "symbol": intent.symbol,
                    "strategy_id": intent.strategy_id,
                    "side": intent.side.value,
                    "bar_timestamp": intent.bar_timestamp.isoformat(),
                    "error": str(exc),
                    "severity": "warning",
                    **(extra_metadata or {}),
                },
            )
        execution_context.order_state_machine_service.apply_event(
            order_id=intent.intent_id,
            current_status=order_status,
            event=OrderEvent.REJECT,
            event_timestamp=now_utc,
            run_id=str(run_id),
            metadata={
                "symbol": intent.symbol,
                "strategy_id": intent.strategy_id,
                "error": str(exc),
            },
        )
        with SorUnitOfWork(session) as uow:
            execution_context.order_runtime_state_service.record_rejected_order(
                uow=uow,
                intent=intent,
                run_id=run_id,
                strategy_id=intent.strategy_id,
                account_id=account_id,
                now_utc=now_utc,
            )
    except Exception:
        logger.exception(
            "order_submission_job.rejection_not_recorded",
            extra={
                "run_id": str(run_id),
                "intent_id": str(intent.intent_id),
                "event_type": event_type,
            },
        )


def _apply_state_event_best_effort(
    *, session, execution_context, strategy_id: str, event: StrategyEvent, now_utc: datetime
) -> None:
    try:
        with SorUnitOfWork(session) as uow:
            execution_context.strategy_runtime_state_service.apply_event(
                uow=uow, strategy_id=strategy_id, event=event, now_utc=now_utc
            )
    except Exception as exc:
        logger.warning(
            "order_submission_job.strategy_state_event_skipped",
            extra={"strategy_id": strategy_id, "event": str(event), "error": str(exc)},
        )
