import contextlib
from datetime import UTC, datetime
from time import perf_counter

from autonomous_trading_platform.cli.helpers import parse_datetime
from autonomous_trading_platform.common.errors import (
    PersistentInfrastructureError,
    TransientInfrastructureError,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.runtime_job_run import RuntimeJobRun
from autonomous_trading_platform.execution.errors import ExecutionError, FillsNotAppliedError
from autonomous_trading_platform.execution.services.portfolio_drawdown_governance_service import (
    DRAWDOWN_EQUITY_UNAVAILABLE,
    DRAWDOWN_GUARD_ERROR,
    DRAWDOWN_GUARD_PAUSED,
    PortfolioDrawdownConfig,
    PortfolioDrawdownGovernanceService,
    broker_reports_equity,
    fetch_broker_equity,
)
from autonomous_trading_platform.execution.services.trading_freeze_service import (
    TradingFreezeService,
)
from autonomous_trading_platform.observability.enums import SpanTimespan
from autonomous_trading_platform.observability.lifecycle import (
    CycleMetricSet,
    StepMetricSet,
    record_cycle_completed,
    record_cycle_failed,
    record_cycle_started,
    record_step_completed,
    record_step_failed,
    record_step_started,
)
from autonomous_trading_platform.observability.log_context import LogContext
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.observability.metrics import (
    trading_cycle_degraded,
    trading_cycle_duration,
    trading_cycle_failures,
    trading_cycle_runs,
    trading_cycle_step_duration,
    trading_cycle_step_runs,
)
from autonomous_trading_platform.observability.telemetry import setup_telemetry
from autonomous_trading_platform.observability.tracing import start_span
from autonomous_trading_platform.runtime.services.runtime_control_service import (
    RuntimeControlService,
)
from autonomous_trading_platform.safety.errors import SafetyError
from autonomous_trading_platform.scheduler.common.trading_cycle_common import (
    build_trading_base_metadata,
    build_trading_cycle_dependencies,
    build_trading_cycle_window,
    build_trading_run_manifest,
    new_trading_run_id,
    resolve_broker_account_id_for_run,
    resolve_trading_universe,
)
from autonomous_trading_platform.scheduler.jobs.check_ingestion_readiness_job import (
    check_ingestion_readiness_job,
)
from autonomous_trading_platform.scheduler.jobs.run_kill_switch_halt_job import (
    run_kill_switch_halt_job,
)
from autonomous_trading_platform.scheduler.jobs.run_order_reconciliation_job import (
    run_order_reconciliation_job,
)
from autonomous_trading_platform.scheduler.jobs.run_order_submission_job import (
    run_order_submission_job,
)
from autonomous_trading_platform.scheduler.jobs.run_risk_snapshot_job import (
    run_risk_snapshot_job,
)
from autonomous_trading_platform.scheduler.jobs.run_sleeve_snapshot_job import (
    run_sleeve_snapshot_job,
)
from autonomous_trading_platform.scheduler.jobs.run_trading_evaluation_job import (
    run_trading_evaluation_job,
)
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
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
from autonomous_trading_platform.storage.sor.repositories.core.runtime_control_state_repository import (
    RuntimeControlStateRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.runtime_job_run_repository import (
    RuntimeJobRunRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.strategy_control_state_repository import (
    StrategyControlStateRepository,
)

logger = get_logger(__name__)
TRADING_CYCLE_METRICS = CycleMetricSet(
    runs=trading_cycle_runs,
    failures=trading_cycle_failures,
    duration=trading_cycle_duration,
)
TRADING_STEP_METRICS = StepMetricSet(
    runs=trading_cycle_step_runs,
    duration=trading_cycle_step_duration,
)


def _get_active_daily_raw_bars_dataset(
    *,
    session,
    trading_date,
) -> DatasetVersions | None:
    row = (
        session.query(DatasetVersions)
        .filter(DatasetVersions.dataset_name == "raw_bars")
        .filter(DatasetVersions.price_basis == PriceBasis.RAW.value)
        .filter(DatasetVersions.interval == BarInterval.FIVE_MIN.value)
        .filter(DatasetVersions.validation_status == "validated")
        .filter(DatasetVersions.date_coverage_start == trading_date)
        .filter(DatasetVersions.date_coverage_end == trading_date)
        .filter(
            DatasetVersions.metadata_json["dataset_lifecycle"].as_string()
            == "active_daily_incremental"
        )
        .order_by(DatasetVersions.created_at.desc())
        .first()
    )

    return row if isinstance(row, DatasetVersions) else None


KILL_SWITCH_BLOCK_REASON = "kill_switch_enabled"


def _apply_fills_still_waiting(*, trading_cycle_dependencies, now_utc: datetime) -> int:
    """Apply saved fills that are not in the books yet; return how many still are not.

    In a session of its own: each application commits, and the cycle's session may
    hold work of its own at this point.
    """
    from autonomous_trading_platform.db import get_session  # noqa: PLC0415

    own_session = get_session()
    try:
        service = trading_cycle_dependencies.execution_context.fill_application_service
        return int(service.apply_waiting(session=own_session, now_utc=now_utc).waiting)
    finally:
        own_session.close()


def _kill_switch_is_on(session) -> bool:
    """The kill switch as the database has it now. Unreadable counts as on: the only
    thing it decides here is whether working orders get a cancel request."""
    try:
        state = RuntimeControlStateRepository(session).reload_global_state()
        return state is not None and state.kill_switch_enabled is not False
    except Exception:
        return True


def run_trading_cycle(
    now_utc: datetime | None = None,
    broker_client: object | None = None,
    dataset_version_id_override: str | None = None,
):
    if now_utc is None:
        now_utc = datetime.now(UTC)

    trading_cycle_dependencies = build_trading_cycle_dependencies(
        broker_client=broker_client,
        dataset_version_id_override=dataset_version_id_override,
        now_utc=now_utc,
    )

    settings = trading_cycle_dependencies.settings
    session = trading_cycle_dependencies.session
    audit_logger = trading_cycle_dependencies.audit_logger
    manifest_service = trading_cycle_dependencies.manifest_service
    safety_context = trading_cycle_dependencies.safety_context
    freeze_service = TradingFreezeService(session=session)
    component = "scheduler.run_trading_cycle"

    (
        expected_symbols,
        resolved_universe_version_id,
        resolved_universe_source,
        resolved_universe_member_count,
    ) = resolve_trading_universe(session=session, now_utc=now_utc)

    cycle_wall_start = perf_counter()

    if freeze_service.is_trading_frozen():
        logger.warning(
            "trading_cycle_skipped_due_to_freeze: trading is currently frozen",
            extra=LogContext(
                component=component,
                incident_type="trading_frozen",
            ).to_extra(),
        )
        trading_cycle_runs.add(
            1,
            {
                "component": component,
                "status": "skipped_due_to_freeze",
            },
        )
        frozen_metadata: dict[str, object] = {"status": "skipped_due_to_freeze"}
        if _kill_switch_is_on(session):
            # Frozen and halted by the kill switch at once: the halt still has to
            # cancel what is working at the broker.
            frozen_metadata["kill_switch_halt"] = run_kill_switch_halt_job(
                run_id=str(new_trading_run_id()),
                now_utc=now_utc,
                broker_client=broker_client,
            ).to_metadata()
        audit_logger.record_run_completed(
            run_id="frozen_skip",
            component=component,
            metadata=frozen_metadata,
        )
        return
    run_id = new_trading_run_id()
    # A live run is checked against the account the live keys belong to, so its ID is
    # read from the broker before anything else; unreadable means no run (fail closed).
    try:
        broker_account_id = resolve_broker_account_id_for_run(
            trading_environment=settings.trading_environment,
            broker_client=trading_cycle_dependencies.execution_context.broker_client,
        )
    except SafetyError as exc:
        logger.error(
            f"trading_cycle_blocked: {exc}",
            extra=LogContext(
                run_id=str(run_id),
                component=component,
                incident_type="live_account_id_unavailable",
                error_message=str(exc),
            ).to_extra(),
        )
        trading_cycle_runs.add(1, {"component": component, "status": "blocked"})
        with contextlib.suppress(Exception):
            audit_logger.record_run_failed(
                run_id=str(run_id),
                component=component,
                metadata={"error": str(exc), "failure_class": "safety_gate"},
            )
        session.close()
        raise
    runtime_job_run_repository = RuntimeJobRunRepository(session)
    job_run_id = str(run_id)
    job_started_at = now_utc

    def _save_runtime_job_run(
        *,
        status: str,
        completed_at: datetime | None,
        error_message: str | None,
        output_summary_json: dict | None,
    ) -> None:
        runtime_job_run_repository.save(
            RuntimeJobRun(
                job_run_id=job_run_id,
                job_name="trading_cycle",
                parent_job_run_id=None,
                status=status,
                trigger_type="scheduler",
                started_at=job_started_at,
                completed_at=completed_at,
                duration_ms=(
                    int((perf_counter() - cycle_wall_start) * 1000)
                    if completed_at is not None
                    else None
                ),
                error_message=error_message,
                correlation_id=str(run_id),
                input_summary_json={
                    "component": component,
                    "trading_environment": settings.trading_environment.value,
                },
                output_summary_json=output_summary_json,
            )
        )

    _save_runtime_job_run(
        status="running",
        completed_at=None,
        error_message=None,
        output_summary_json=None,
    )

    trading_cycle_window = build_trading_cycle_window(
        now_utc=now_utc,
        # ingestion_grace_seconds= # overload default
    )

    manifest = build_trading_run_manifest(
        run_id=run_id,
        now_utc=now_utc,
        cycle_start=trading_cycle_window.cycle_start,
        cycle_end=trading_cycle_window.cycle_end,
        trading_environment=settings.trading_environment,
        universe_version_id=resolved_universe_version_id,
        universe_source=resolved_universe_source,
        universe_member_count=resolved_universe_member_count,
        strategy_id=trading_cycle_dependencies.active_strategy_id,
        governance_state=trading_cycle_dependencies.active_governance_state,
        broker_account_id=broker_account_id,
    )
    manifest.status = "running"
    manifest.current_step = "starting"
    manifest.last_successful_step = None
    manifest.bar_timestamp = trading_cycle_window.cycle_end
    manifest.error_message = None
    manifest_service.save(manifest)

    base_metadata = build_trading_base_metadata(
        cycle_start=trading_cycle_window.cycle_start,
        cycle_end=trading_cycle_window.cycle_end,
        expected_symbols=expected_symbols,
        manifest=manifest,
    )
    runtime_control_repository = RuntimeControlStateRepository(session)
    runtime_control_service = RuntimeControlService(runtime_control_repository)

    control_block_reason = runtime_control_service.get_cycle_block_reason(
        expected_trading_mode=settings.trading_environment.value,
    )

    if control_block_reason is not None:
        logger.warning(
            "trading_cycle_skipped_due_to_runtime_control_state",
            extra=LogContext(
                run_id=str(run_id),
                component=component,
                incident_type=control_block_reason,
            ).to_extra(),
        )

        halt_metadata: dict[str, object] = {}
        if control_block_reason == KILL_SWITCH_BLOCK_REASON:
            # No order is sent, but orders sent before the halt may still be working:
            # ask the broker to cancel them and record what it answers (and book any
            # fill that got there first). Failures are reported inside the job; the
            # tick stays skipped either way.
            halt_metadata = {
                "kill_switch_halt": run_kill_switch_halt_job(
                    run_id=str(run_id),
                    now_utc=now_utc,
                    broker_client=broker_client,
                ).to_metadata()
            }

        audit_logger.record_run_completed(
            run_id=str(run_id),
            component=component,
            metadata={
                **base_metadata,
                **halt_metadata,
                "status": "skipped",
                "skip_reason": control_block_reason,
            },
        )

        _save_runtime_job_run(
            status="completed",
            completed_at=datetime.now(UTC),
            error_message=None,
            output_summary_json={
                "status": "skipped",
                "skip_reason": control_block_reason,
                "last_successful_step": manifest.last_successful_step,
                "current_step": None,
                **halt_metadata,
            },
        )

        manifest.status = "completed"
        manifest.current_step = None
        manifest.error_message = control_block_reason
        manifest_service.save(manifest)

        trading_cycle_runs.add(
            1,
            {
                "component": component,
                "status": "skipped",
            },
        )

        trading_cycle_duration.record(
            perf_counter() - cycle_wall_start,
            {
                "component": component,
                "status": "skipped",
            },
        )

        return

    # Portfolio drawdown governance: evaluate current drawdown and block the
    # cycle if the configured action pauses new trading.  This check sits
    # between the kill-switch/runtime-control block and the strategy-control
    # block so that governance semantics compose cleanly with existing guards.
    portfolio_governance_skip = _evaluate_portfolio_governance_for_trading(
        session=session,
        logger=logger,
        component=component,
        broker_client=getattr(trading_cycle_dependencies.execution_context, "broker_client", None),
    )
    if portfolio_governance_skip is not None:
        logger.warning(
            "trading_cycle_skipped_portfolio_drawdown_governance",
            extra=LogContext(
                run_id=str(run_id),
                component=component,
                incident_type=portfolio_governance_skip,
            ).to_extra(),
        )
        audit_logger.record_run_completed(
            run_id=str(run_id),
            component=component,
            metadata={
                **base_metadata,
                "status": "skipped",
                "skip_reason": portfolio_governance_skip,
            },
        )
        _save_runtime_job_run(
            status="completed",
            completed_at=datetime.now(UTC),
            error_message=None,
            output_summary_json={
                "status": "skipped",
                "skip_reason": portfolio_governance_skip,
                "last_successful_step": manifest.last_successful_step,
                "current_step": None,
            },
        )
        manifest.status = "completed"
        manifest.current_step = None
        manifest.error_message = portfolio_governance_skip
        manifest_service.save(manifest)
        trading_cycle_runs.add(1, {"component": component, "status": "skipped"})
        trading_cycle_duration.record(
            perf_counter() - cycle_wall_start,
            {"component": component, "status": "skipped"},
        )
        return

    strategy_control_repository = StrategyControlStateRepository(session)
    if not strategy_control_repository.is_enabled(manifest.strategy_id):
        skip_reason = "strategy_disabled"
        logger.warning(
            "trading_cycle_skipped_due_to_strategy_control_state",
            extra=LogContext(
                run_id=str(run_id),
                component=component,
                incident_type=skip_reason,
            ).to_extra(),
        )

        audit_logger.record_run_completed(
            run_id=str(run_id),
            component=component,
            metadata={
                **base_metadata,
                "status": "skipped",
                "skip_reason": skip_reason,
                "strategy_id": manifest.strategy_id,
            },
        )

        _save_runtime_job_run(
            status="completed",
            completed_at=datetime.now(UTC),
            error_message=None,
            output_summary_json={
                "status": "skipped",
                "skip_reason": skip_reason,
                "last_successful_step": manifest.last_successful_step,
                "current_step": None,
            },
        )

        manifest.status = "completed"
        manifest.current_step = None
        manifest.error_message = skip_reason
        manifest_service.save(manifest)

        trading_cycle_runs.add(
            1,
            {
                "component": component,
                "status": "skipped",
            },
        )

        trading_cycle_duration.record(
            perf_counter() - cycle_wall_start,
            {
                "component": component,
                "status": "skipped",
            },
        )

        return

    record_cycle_started(
        logger=logger,
        metrics=TRADING_CYCLE_METRICS,
        component=component,
        run_id=str(run_id),
    )

    with start_span("trading_cycle.run", timespan=SpanTimespan.CYCLE) as cycle_span:
        cycle_span.set_attribute("ratp.run_id", str(run_id))
        cycle_span.set_attribute("ratp.component", component)
        cycle_span.set_attribute("ratp.cycle_start", trading_cycle_window.cycle_start.isoformat())
        cycle_span.set_attribute("ratp.cycle_end", trading_cycle_window.cycle_end.isoformat())
        cycle_span.set_attribute("ratp.expected_symbol_count", len(expected_symbols))
        cycle_span.set_attribute("ratp.trading_environment", settings.trading_environment.value)
        cycle_span.set_attribute("ratp.strategy_id", manifest.strategy_id)
        cycle_span.set_attribute("ratp.dataset_version", manifest.dataset_version)
        cycle_span.set_attribute("ratp.universe_version", manifest.universe_version)
        cycle_span.set_attribute("ratp.bar_timestamp", manifest.bar_timestamp.isoformat())

        try:
            audit_logger.record_run_started(
                run_id=str(run_id),
                component=component,
                metadata=base_metadata,
            )

            safety_context.runtime_trading_guard_service.assert_trading_mode_allowed(
                account_id=manifest.broker_account_id,
                run_type=manifest.run_type,
            )
            # STEP 1: INGESTION READINESS
            step = "ingestion_readiness"
            manifest.current_step = "ingestion_readiness"
            manifest_service.save(manifest)
            record_step_started(
                logger=logger,
                metrics=TRADING_STEP_METRICS,
                step=step,
                component=component,
                run_id=str(run_id),
            )

            step_start = perf_counter()
            try:
                with start_span(
                    "trading_cycle.ingestion_readiness", timespan=SpanTimespan.STEP
                ) as step_span:
                    step_span.set_attribute("ratp.run_id", str(run_id))
                    step_span.set_attribute("ratp.step", step)

                    ingestion_result = check_ingestion_readiness_job(
                        run_id=str(run_id),
                        now_utc=now_utc,
                    )

                    step_span.set_attribute("ratp.ingestion.ready", ingestion_result.ready)
                    step_span.set_attribute(
                        "ratp.ingestion.safe_mode", bool(ingestion_result.safe_mode)
                    )
                    if ingestion_result.reason is not None:
                        step_span.set_attribute(
                            "ratp.ingestion.reason", str(ingestion_result.reason)
                        )

                duration = perf_counter() - step_start
                record_step_completed(
                    logger=logger,
                    metrics=TRADING_STEP_METRICS,
                    step=step,
                    component=component,
                    run_id=str(run_id),
                    duration_seconds=duration,
                )

                if not ingestion_result.ready:
                    if settings.skip_evaluation_on_ingestion_failure:
                        logger.warning(
                            f"trading_cycle_degraded: ingestion_not_ready: {ingestion_result.reason}",
                            extra=LogContext(
                                run_id=str(run_id),
                                component=component,
                                incident_type="degraded_mode",
                                error_message=str(ingestion_result.reason),
                            ).to_extra(),
                        )
                        trading_cycle_degraded.add(
                            1,
                            {
                                "component": component,
                                "mode": "skip_evaluation",
                            },
                        )
                        audit_logger.record_run_completed(
                            run_id=str(run_id),
                            component=component,
                            metadata={
                                **base_metadata,
                                "degraded_mode": "skip_evaluation",
                                "reason": ingestion_result.reason,
                            },
                        )
                        _save_runtime_job_run(
                            status="completed",
                            completed_at=datetime.now(UTC),
                            error_message=None,
                            output_summary_json={
                                "last_successful_step": manifest.last_successful_step,
                                "current_step": None,
                            },
                        )
                        manifest.status = "completed"
                        manifest.current_step = None
                        manifest.error_message = ingestion_result.reason
                        manifest_service.save(manifest)

                        total_duration = perf_counter() - cycle_wall_start
                        trading_cycle_runs.add(
                            1,
                            {
                                "component": component,
                                "status": "completed_degraded",
                            },
                        )
                        trading_cycle_duration.record(
                            total_duration,
                            {
                                "component": component,
                                "status": "completed_degraded",
                            },
                        )
                        return
                    raise RuntimeError(f"Ingestion readiness failed: {ingestion_result.reason}")

                manifest.last_successful_step = "ingestion_readiness"

                latest_raw_bars = _get_active_daily_raw_bars_dataset(
                    session=session,
                    trading_date=trading_cycle_window.cycle_end.date(),
                )
                if latest_raw_bars is not None:
                    manifest.dataset_version = latest_raw_bars.dataset_version_id

                manifest_service.save(manifest)

            except Exception as exc:
                duration = perf_counter() - step_start
                record_step_failed(
                    logger=logger,
                    metrics=TRADING_STEP_METRICS,
                    step=step,
                    component=component,
                    run_id=str(run_id),
                    exc=exc,
                    duration_seconds=duration,
                )
                raise

            # STEP 1b (portfolio mode): apply fills from the previous bar before the sleeves
            # are evaluated and crossed (Finding 20). Without this a sell that filled late
            # in bar T was still in its sleeve at T+1, got crossed to another sleeve, and
            # the broker fill was then dropped as "sleeve holds 0". Same failure handling
            # as the post-submission reconciliation step.
            if trading_cycle_dependencies.strategy_runtimes is not None:
                step = "pre_evaluation_reconciliation"
                manifest.current_step = step
                manifest_service.save(manifest)
                record_step_started(
                    logger=logger,
                    metrics=TRADING_STEP_METRICS,
                    step=step,
                    component=component,
                    run_id=str(run_id),
                )
                step_start = perf_counter()
                try:
                    with start_span(
                        "trading_cycle.pre_evaluation_reconciliation",
                        timespan=SpanTimespan.STEP,
                    ) as step_span:
                        step_span.set_attribute("ratp.run_id", str(run_id))
                        step_span.set_attribute("ratp.step", step)
                        run_order_reconciliation_job(
                            run_id=str(run_id),
                            now_utc=now_utc,
                            broker_client=broker_client,
                        )
                    record_step_completed(
                        logger=logger,
                        metrics=TRADING_STEP_METRICS,
                        step=step,
                        component=component,
                        run_id=str(run_id),
                        duration_seconds=perf_counter() - step_start,
                    )
                    manifest.last_successful_step = step
                    manifest_service.save(manifest)
                except Exception as exc:
                    if settings.freeze_trading_on_reconciliation_failure:
                        freeze_service.freeze_trading(
                            reason=f"reconciliation_failure: {exc}",
                            source=component,
                        )
                    record_step_failed(
                        logger=logger,
                        metrics=TRADING_STEP_METRICS,
                        step=step,
                        component=component,
                        run_id=str(run_id),
                        exc=exc,
                        duration_seconds=perf_counter() - step_start,
                    )
                    manifest.status = "failed"
                    manifest.error_message = str(exc)
                    manifest_service.save(manifest)
                    raise

            # No evaluation on books that are short of a fill: a fill that an earlier
            # step saved and could not apply (a failed ledger update, a process that
            # stopped between the two steps) is applied now, and if it still cannot be,
            # the tick ends here, unsuccessful. Strategies size orders from these books.
            unapplied_fill_count = _apply_fills_still_waiting(
                trading_cycle_dependencies=trading_cycle_dependencies, now_utc=now_utc
            )
            if unapplied_fill_count:
                raise FillsNotAppliedError(
                    unapplied_fill_count=unapplied_fill_count, stage="before_evaluation"
                )

            # STEP 2: TRADING EVALUATION
            step = "trading_evaluation"
            manifest.current_step = step
            manifest_service.save(manifest)
            record_step_started(
                logger=logger,
                metrics=TRADING_STEP_METRICS,
                step=step,
                component=component,
                run_id=str(run_id),
            )

            step_start = perf_counter()
            try:
                with start_span(
                    "trading_cycle.trading_evaluation", timespan=SpanTimespan.STEP
                ) as step_span:
                    step_span.set_attribute("ratp.run_id", str(run_id))
                    step_span.set_attribute("ratp.step", step)

                    try:
                        _, generated_intents = run_trading_evaluation_job(
                            now_utc=now_utc,
                            trading_cycle_dependencies=trading_cycle_dependencies,
                            manifest=manifest,
                            universe_symbols=expected_symbols,
                        )
                        generated_intents = list(generated_intents)
                    except Exception as exc:
                        if settings.hold_positions_on_evaluation_failure:
                            logger.warning(
                                f"trading_cycle_degraded: {exc.__class__.__name__}: {exc}",
                                extra=LogContext(
                                    run_id=str(run_id),
                                    component=component,
                                    incident_type="degraded_mode",
                                    error_message=str(exc),
                                ).to_extra(),
                            )
                            trading_cycle_degraded.add(
                                1,
                                {
                                    "component": component,
                                    "mode": "hold_positions",
                                },
                            )
                            audit_logger.record_run_completed(
                                run_id=str(run_id),
                                component=component,
                                metadata={
                                    **base_metadata,
                                    "degraded_mode": "hold_positions",
                                    "reason": str(exc),
                                },
                            )
                            _save_runtime_job_run(
                                status="completed",
                                completed_at=datetime.now(UTC),
                                error_message=None,
                                output_summary_json={
                                    "last_successful_step": manifest.last_successful_step,
                                    "current_step": None,
                                },
                            )
                            manifest.status = "completed"
                            manifest.current_step = None
                            manifest.error_message = str(exc)
                            manifest_service.save(manifest)

                            total_duration = perf_counter() - cycle_wall_start
                            trading_cycle_runs.add(
                                1,
                                {
                                    "component": component,
                                    "status": "completed_degraded",
                                },
                            )
                            trading_cycle_duration.record(
                                total_duration,
                                {
                                    "component": component,
                                    "status": "completed_degraded",
                                },
                            )
                            return
                        raise

                    step_span.set_attribute("ratp.generated_intent_count", len(generated_intents))

                duration = perf_counter() - step_start
                record_step_completed(
                    logger=logger,
                    metrics=TRADING_STEP_METRICS,
                    step=step,
                    component=component,
                    run_id=str(run_id),
                    duration_seconds=duration,
                )
                manifest.last_successful_step = "trading_evaluation"
                manifest_service.save(manifest)

            except Exception as exc:
                duration = perf_counter() - step_start
                record_step_failed(
                    logger=logger,
                    metrics=TRADING_STEP_METRICS,
                    step=step,
                    component=component,
                    run_id=str(run_id),
                    exc=exc,
                    duration_seconds=duration,
                )
                raise

            # STEP 3: ORDER SUBMISSION
            # Re-check control state and freeze immediately before submitting —
            # a freeze or kill-switch triggered mid-cycle (after evaluation) must
            # block order dispatch even if the cycle-start check passed.
            if freeze_service.is_trading_frozen():
                logger.warning(
                    "trading_cycle_aborted_due_to_mid_cycle_freeze",
                    extra=LogContext(
                        run_id=str(run_id),
                        component=component,
                        incident_type="mid_cycle_freeze",
                    ).to_extra(),
                )
                _save_runtime_job_run(
                    status="failed",
                    completed_at=datetime.now(UTC),
                    error_message="mid_cycle_freeze: trading frozen before order_submission",
                    output_summary_json={
                        "last_successful_step": manifest.last_successful_step,
                        "current_step": None,
                    },
                )
                manifest.status = "failed"
                manifest.error_message = "mid_cycle_freeze"
                manifest_service.save(manifest)
                return

            mid_cycle_block = runtime_control_service.get_cycle_block_reason(
                expected_trading_mode=settings.trading_environment.value,
            )
            if mid_cycle_block is not None:
                logger.warning(
                    "trading_cycle_aborted_due_to_mid_cycle_control_state",
                    extra=LogContext(
                        run_id=str(run_id),
                        component=component,
                        incident_type=mid_cycle_block,
                    ).to_extra(),
                )
                _save_runtime_job_run(
                    status="failed",
                    completed_at=datetime.now(UTC),
                    error_message=f"mid_cycle_control_block: {mid_cycle_block}",
                    output_summary_json={
                        "last_successful_step": manifest.last_successful_step,
                        "current_step": None,
                    },
                )
                manifest.status = "failed"
                manifest.error_message = f"mid_cycle_control_block: {mid_cycle_block}"
                manifest_service.save(manifest)
                return

            step = "order_submission"
            manifest.current_step = step
            manifest_service.save(manifest)
            record_step_started(
                logger=logger,
                metrics=TRADING_STEP_METRICS,
                step=step,
                component=component,
                run_id=str(run_id),
            )

            step_start = perf_counter()

            try:
                with start_span(
                    "trading_cycle.order_submission", timespan=SpanTimespan.STEP
                ) as step_span:
                    step_span.set_attribute("ratp.run_id", str(run_id))
                    step_span.set_attribute("ratp.step", step)
                    step_span.set_attribute("ratp.generated_intent_count", len(generated_intents))

                    run_order_submission_job(
                        now_utc=now_utc,
                        trading_cycle_dependencies=trading_cycle_dependencies,
                        manifest=manifest,
                        run_id=run_id,
                        generated_intents=generated_intents,
                    )
                duration = perf_counter() - step_start
                record_step_completed(
                    logger=logger,
                    metrics=TRADING_STEP_METRICS,
                    step=step,
                    component=component,
                    run_id=str(run_id),
                    duration_seconds=duration,
                )
                manifest.last_successful_step = "order_submission"
                manifest_service.save(manifest)

            except Exception as exc:
                duration = perf_counter() - step_start
                record_step_failed(
                    logger=logger,
                    metrics=TRADING_STEP_METRICS,
                    step=step,
                    component=component,
                    run_id=str(run_id),
                    exc=exc,
                    duration_seconds=duration,
                )
                raise

            # STEP 4: ORDER RECONCILIATION
            # Re-check freeze state before reconciliation — a freeze triggered
            # post-submission (e.g., by a fill callback) must halt reconciliation.
            if freeze_service.is_trading_frozen():
                logger.warning(
                    "trading_cycle_aborted_due_to_mid_cycle_freeze",
                    extra=LogContext(
                        run_id=str(run_id),
                        component=component,
                        incident_type="mid_cycle_freeze",
                    ).to_extra(),
                )
                _save_runtime_job_run(
                    status="failed",
                    completed_at=datetime.now(UTC),
                    error_message="mid_cycle_freeze: trading frozen before order_reconciliation",
                    output_summary_json={
                        "last_successful_step": manifest.last_successful_step,
                        "current_step": None,
                    },
                )
                manifest.status = "failed"
                manifest.error_message = "mid_cycle_freeze"
                manifest_service.save(manifest)
                return

            step = "order_reconciliation"
            manifest.current_step = step
            manifest_service.save(manifest)
            record_step_started(
                logger=logger,
                metrics=TRADING_STEP_METRICS,
                step=step,
                component=component,
                run_id=str(run_id),
            )

            step_start = perf_counter()

            try:
                with start_span(
                    "trading_cycle.order_reconciliation", timespan=SpanTimespan.STEP
                ) as step_span:
                    step_span.set_attribute("ratp.run_id", str(run_id))
                    step_span.set_attribute("ratp.step", step)

                    reconciliation_result = run_order_reconciliation_job(
                        run_id=str(run_id),
                        now_utc=now_utc,
                        broker_client=broker_client,
                    )

                duration = perf_counter() - step_start
                record_step_completed(
                    logger=logger,
                    metrics=TRADING_STEP_METRICS,
                    step=step,
                    component=component,
                    run_id=str(run_id),
                    duration_seconds=duration,
                )
                manifest.last_successful_step = step
                manifest_service.save(manifest)

            except Exception as exc:
                if settings.freeze_trading_on_reconciliation_failure:
                    freeze_service.freeze_trading(
                        reason=f"reconciliation_failure: {exc}",
                        source=component,
                    )
                duration = perf_counter() - step_start
                record_step_failed(
                    logger=logger,
                    metrics=TRADING_STEP_METRICS,
                    step=step,
                    component=component,
                    run_id=str(run_id),
                    exc=exc,
                    duration_seconds=duration,
                )
                manifest.status = "failed"
                manifest.error_message = str(exc)
                manifest_service.save(manifest)
                raise

            # The step ran, and a fill it saved is still not in positions and cash
            # (its ledger update failed, also on the job's own retry). The tick is not
            # a success: the books are short of the broker until the next
            # reconciliation applies the fill, and no order goes out before that.
            if reconciliation_result.unapplied_fill_count:
                raise FillsNotAppliedError(
                    unapplied_fill_count=reconciliation_result.unapplied_fill_count,
                    stage="after_order_reconciliation",
                )

            # STEP 4b: SLEEVE SNAPSHOT (portfolio mode) — per-strategy valuation and the
            # sleeve-vs-account attribution check. Bookkeeping only; never fails the cycle.
            if trading_cycle_dependencies.strategy_runtimes is not None:
                try:
                    run_sleeve_snapshot_job(
                        trading_cycle_dependencies=trading_cycle_dependencies,
                        run_id=run_id,
                        now_utc=now_utc,
                    )
                except Exception as exc:
                    with contextlib.suppress(Exception):
                        session.rollback()
                    logger.warning(
                        "trading_cycle.sleeve_snapshot_failed",
                        extra=LogContext(
                            run_id=str(run_id),
                            component=component,
                            error_message=str(exc),
                        ).to_extra(),
                    )

            # STEP 5: RISK SNAPSHOT
            step = "risk_snapshot"
            manifest.current_step = step
            manifest_service.save(manifest)
            record_step_started(
                logger=logger,
                metrics=TRADING_STEP_METRICS,
                step=step,
                component=component,
                run_id=str(run_id),
            )

            step_start = perf_counter()

            try:
                with start_span(
                    "trading_cycle.risk_snapshot", timespan=SpanTimespan.STEP
                ) as step_span:
                    step_span.set_attribute("ratp.run_id", str(run_id))
                    step_span.set_attribute("ratp.step", step)

                    run_risk_snapshot_job(
                        now_utc=now_utc,
                        trading_cycle_dependencies=trading_cycle_dependencies,
                        run_id=run_id,
                    )

                duration = perf_counter() - step_start
                record_step_completed(
                    logger=logger,
                    metrics=TRADING_STEP_METRICS,
                    step=step,
                    component=component,
                    run_id=str(run_id),
                    duration_seconds=duration,
                )
                manifest.last_successful_step = "risk_snapshot"
                manifest_service.save(manifest)

            except Exception as exc:
                duration = perf_counter() - step_start
                record_step_failed(
                    logger=logger,
                    metrics=TRADING_STEP_METRICS,
                    step=step,
                    component=component,
                    run_id=str(run_id),
                    exc=exc,
                    duration_seconds=duration,
                )
                raise

            audit_logger.record_run_completed(
                run_id=str(run_id),
                component=component,
                metadata=base_metadata,
            )
            _save_runtime_job_run(
                status="completed",
                completed_at=datetime.now(UTC),
                error_message=None,
                output_summary_json={
                    "last_successful_step": manifest.last_successful_step,
                    "current_step": None,
                },
            )
            manifest.status = "completed"
            manifest.current_step = None
            manifest.error_message = None
            manifest_service.save(manifest)

            total_duration = perf_counter() - cycle_wall_start
            record_cycle_completed(
                logger=logger,
                metrics=TRADING_CYCLE_METRICS,
                component=component,
                run_id=str(run_id),
                duration_seconds=total_duration,
            )

        except TransientInfrastructureError as exc:
            total_duration = perf_counter() - cycle_wall_start
            _save_runtime_job_run(
                status="failed",
                completed_at=datetime.now(UTC),
                error_message=str(exc),
                output_summary_json={
                    "last_successful_step": manifest.last_successful_step,
                    "current_step": manifest.current_step,
                },
            )
            record_cycle_failed(
                logger=logger,
                metrics=TRADING_CYCLE_METRICS,
                component=component,
                run_id=str(run_id),
                exc=exc,
                duration_seconds=total_duration,
                failure_class="transient",
            )
            # retry case → let Airflow retry
            audit_logger.record_run_failed(
                run_id=str(run_id),
                component=component,
                metadata={
                    **base_metadata,
                    "error": str(exc),
                    "failure_class": "transient",
                    "action": "retry_by_airflow",
                },
            )
            manifest.status = "failed"
            manifest.error_message = str(exc)
            manifest_service.save(manifest)
            raise

        except (SafetyError, ExecutionError, PersistentInfrastructureError) as exc:
            # persistent failure → stop trading, require manual intervention
            total_duration = perf_counter() - cycle_wall_start
            _save_runtime_job_run(
                status="failed",
                completed_at=datetime.now(UTC),
                error_message=str(exc),
                output_summary_json={
                    "last_successful_step": manifest.last_successful_step,
                    "current_step": manifest.current_step,
                },
            )
            record_cycle_failed(
                logger=logger,
                metrics=TRADING_CYCLE_METRICS,
                component=component,
                run_id=str(run_id),
                exc=exc,
                duration_seconds=total_duration,
                failure_class="persistent",
            )
            freeze_service.freeze_trading(
                reason=f"critical_failure: {exc}",
                source=component,
            )
            audit_logger.record_run_failed(
                run_id=str(run_id),
                component=component,
                metadata={
                    **base_metadata,
                    "error": str(exc),
                    "failure_class": "persistent",
                    "action": "manual_intervention_required",
                },
            )
            manifest.status = "failed"
            manifest.error_message = str(exc)
            manifest_service.save(manifest)
            raise

        except Exception as exc:
            # unknown → fail closed
            _save_runtime_job_run(
                status="failed",
                completed_at=datetime.now(UTC),
                error_message=str(exc),
                output_summary_json={
                    "last_successful_step": manifest.last_successful_step,
                    "current_step": manifest.current_step,
                },
            )
            total_duration = perf_counter() - cycle_wall_start
            record_cycle_failed(
                logger=logger,
                metrics=TRADING_CYCLE_METRICS,
                component=component,
                run_id=str(run_id),
                exc=exc,
                duration_seconds=total_duration,
                failure_class="unknown",
            )
            audit_logger.record_run_failed(
                run_id=str(run_id),
                component=component,
                metadata={
                    **base_metadata,
                    "error": str(exc),
                    "failure_class": "unknown",
                },
            )
            manifest.status = "failed"
            manifest.error_message = str(exc)
            manifest_service.save(manifest)
            raise
        finally:
            session.close()


def _evaluate_portfolio_governance_for_trading(
    *, session, logger, component: str, broker_client: object | None = None
) -> str | None:
    """
    Evaluate portfolio drawdown governance and return a skip_reason string if
    trading should be blocked, or None if it may proceed.

    Equity is the broker's live account equity (the ledger drifts, Findings 21 / 25).
    The ledger's latest cash snapshot is used only when the broker client has no
    account to ask (simulated runs). A broker account that cannot be read skips the
    cycle: the ledger's number is not handed to the guard in its place.

    Fails closed: if the guard cannot be evaluated (settings read, governance state
    or kill switch write), the cycle is skipped. A drawdown limit that cannot be
    checked is not a limit (safety doctrine 5: caps that cannot be computed, halt).
    """
    try:
        op_settings = OperatorSettingsRepository(session).get_or_create_default()
        config = PortfolioDrawdownConfig.from_settings(op_settings)
        if not config.enabled:
            return None

        equity = fetch_broker_equity(broker_client)
        equity_source = "broker"
        if equity is None and broker_reports_equity(broker_client):
            # The account exists and did not answer (or answered nothing usable). The
            # ledger is not a stand-in: it drifts, and the peak only goes up. Skip.
            logger.error(
                "portfolio_governance.broker_equity_unavailable_cycle_skipped",
                extra={"component": component, "skip_reason": DRAWDOWN_EQUITY_UNAVAILABLE},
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
            if evaluation.trading_blocked:
                logger.warning(
                    "trading_cycle_blocked_portfolio_drawdown_governance",
                    extra={
                        "component": component,
                        "equity_source": equity_source,
                        "drawdown_pct": round(evaluation.drawdown_pct, 6),
                        "threshold_pct": evaluation.threshold_pct,
                        "triggered_action": evaluation.triggered_action,
                    },
                )
                return DRAWDOWN_GUARD_PAUSED
        else:
            # No equity data — check whether a prior breach is persisted.
            if governance_svc.is_trading_blocked():
                logger.warning(
                    "trading_cycle_blocked_portfolio_drawdown_governance_persisted_state",
                    extra={"component": component},
                )
                return DRAWDOWN_GUARD_PAUSED

        return None

    except Exception as exc:
        # Rollback any partial transaction state so the session remains usable
        # for the rest of the trading cycle.
        with contextlib.suppress(Exception):
            session.rollback()
        logger.error(
            "portfolio_governance.trading_check_error_cycle_skipped",
            extra={
                "component": component,
                "error": str(exc),
                "error_type": type(exc).__name__,
                "skip_reason": DRAWDOWN_GUARD_ERROR,
            },
        )
        return DRAWDOWN_GUARD_ERROR


if __name__ == "__main__":
    setup_telemetry("scheduler-trading-cycle")
    run_trading_cycle(parse_datetime("2025-02-14T21:00:00Z"))
