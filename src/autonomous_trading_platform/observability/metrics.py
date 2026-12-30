from __future__ import annotations

import os
import threading
from collections.abc import Mapping
from dataclasses import dataclass

from opentelemetry import metrics

from autonomous_trading_platform.observability.runtime_context import get_runtime_context

meter = metrics.get_meter("autonomous_trading_platform")


class LastValueGauge:
    """A gauge that goes on reporting the last value it was given.

    For state: paused or not, a ladder rung, a peak, the size of the latest
    batch. The value that matters is the current one, and a histogram cannot
    give it back (it exports how many observations fell under each boundary).

    The SDK's synchronous Gauge is not used: it exports a point only for an
    interval in which it was set, so state that is evaluated every few minutes
    would be missing from most scrapes. This one is an observable gauge whose
    callback returns the last value for each attribute set on every collection,
    for as long as the process lives. Nothing is reported before the first
    ``set``.

    Declare it with unit "" or a braced unit such as "{candidates}": the
    collector appends ``_ratio`` to a gauge whose unit is "1".
    """

    def __init__(
        self,
        *,
        name: str,
        description: str,
        unit: str,
        owner: metrics.Meter | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._values: dict[tuple[tuple[str, str], ...], tuple[float, dict[str, str]]] = {}
        self._instrument = (owner or meter).create_observable_gauge(
            name=name,
            description=description,
            callbacks=[self._observe],
            unit=unit,
        )

    def set(self, amount: float, attributes: Mapping[str, str] | None = None) -> None:
        """Replace the value reported for this attribute set.

        Attributes identify the thing whose state this is (a strategy, a
        stage). Never put the state itself in an attribute: the previous
        state's series would go on being reported beside the new one.
        """
        attrs = dict(attributes or {})
        with self._lock:
            self._values[tuple(sorted(attrs.items()))] = (amount, attrs)

    def current(self, attributes: Mapping[str, str] | None = None) -> float | None:
        key = tuple(sorted(dict(attributes or {}).items()))
        with self._lock:
            entry = self._values.get(key)
        return None if entry is None else entry[0]

    def _observe(self, options: metrics.CallbackOptions) -> list[metrics.Observation]:
        with self._lock:
            entries = list(self._values.values())
        return [metrics.Observation(amount, attrs) for amount, attrs in entries]


@dataclass
class RuntimeFreshnessState:
    ingestion_lag_seconds: float | None = None
    symbols_expected: int | None = None
    symbols_received: int | None = None


_runtime_freshness_state = RuntimeFreshnessState()


def record_runtime_freshness(
    *,
    ingestion_lag_seconds: float | None = None,
    symbols_expected: int | None = None,
    symbols_received: int | None = None,
) -> None:
    if ingestion_lag_seconds is not None:
        _runtime_freshness_state.ingestion_lag_seconds = max(0.0, float(ingestion_lag_seconds))
    if symbols_expected is not None:
        _runtime_freshness_state.symbols_expected = max(0, int(symbols_expected))
    if symbols_received is not None:
        _runtime_freshness_state.symbols_received = max(0, int(symbols_received))


# ==========================================
# INCIDENT METRICS
# ==========================================

incident_events = meter.create_counter(
    name="ratp_incident_events_total",
    description="Total number of incident events",
    unit="1",
)

# =========================
# TRADING CYCLE METRICS
# =========================
trading_cycle_runs = meter.create_counter(
    name="ratp_trading_cycle_runs_total",
    description="Total number of trading cycle executions",
    unit="1",
)

trading_cycle_duration = meter.create_histogram(
    name="ratp_trading_cycle_duration_seconds",
    description="Trading cycle execution duration",
    unit="s",
)

trading_cycle_step_runs = meter.create_counter(
    name="ratp_trading_cycle_step_runs_total",
    description="Total number of trading cycle step executions",
    unit="1",
)

trading_cycle_step_duration = meter.create_histogram(
    name="ratp_trading_cycle_step_duration_seconds",
    description="Trading cycle step execution duration",
    unit="s",
)

trading_cycle_failures = meter.create_counter(
    name="ratp_trading_cycle_failures_total",
    description="Total number of trading cycle failures",
    unit="1",
)

trading_cycle_degraded = meter.create_counter(
    name="ratp_trading_cycle_degraded_total",
    description="Total number of degraded trading cycle outcomes",
    unit="1",
)

open_orders = meter.create_up_down_counter(
    name="ratp_open_orders",
    description="Current number of open orders",
    unit="1",
)

# --- Job-level metrics ---

# --- Ingestion Readiness ---

ingestion_readiness_job_runs = meter.create_counter(
    name="ratp_ingestion_readiness_job_runs_total",
    description="Total number of ingestion readiness job executions",
    unit="1",
)

ingestion_readiness_job_failures = meter.create_counter(
    name="ratp_ingestion_readiness_job_failures_total",
    description="Total number of ingestion readiness job failures",
    unit="1",
)

ingestion_readiness_job_duration = meter.create_histogram(
    name="ratp_ingestion_readiness_job_duration_seconds",
    description="Ingestion readiness job execution duration",
    unit="s",
)

ingestion_readiness_job_ingestion_lag = meter.create_histogram(
    name="ratp_ingestion_readiness_job_ingestion_lag_seconds",
    description="Ingestion readiness job ingestion lag seconds",
    unit="s",
)


# --- Strategy Evaluation ---

evaluate_strategy_job_runs = meter.create_counter(
    name="ratp_evaluate_strategy_job_runs_total",
    description="Total number of evaluate_strategy job executions",
    unit="1",
)

evaluate_strategy_job_failures = meter.create_counter(
    name="ratp_evaluate_strategy_job_failures_total",
    description="Total number of evaluate_strategy job failures",
    unit="1",
)

evaluate_strategy_job_duration = meter.create_histogram(
    name="ratp_evaluate_strategy_job_duration_seconds",
    description="Evaluate_strategy job execution duration",
    unit="s",
)

# --- Trading Evaluation ---

trading_evaluation_job_runs = meter.create_counter(
    name="ratp_trading_evaluation_job_runs_total",
    description="Total number of trading_evaluation job executions",
    unit="1",
)

trading_evaluation_job_failures = meter.create_counter(
    name="ratp_trading_evaluation_job_failures_total",
    description="Total number of trading_evaluation job failures",
    unit="1",
)

trading_evaluation_job_duration = meter.create_histogram(
    name="ratp_trading_evaluation_job_duration_seconds",
    description="Trading_evaluation job execution duration",
    unit="s",
)

# --- Order Submission ---

order_submission_job_runs = meter.create_counter(
    name="ratp_order_submission_job_runs_total",
    description="Total number of order submission job executions",
    unit="1",
)

order_submission_job_failures = meter.create_counter(
    name="ratp_order_submission_job_failures_total",
    description="Total number of order submission job failures",
    unit="1",
)

order_submission_job_duration = meter.create_histogram(
    name="ratp_order_submission_job_duration_seconds",
    description="Order submission job execution duration",
    unit="s",
)

order_submission_latency_seconds = meter.create_histogram(
    name="ratp_order_submission_latency_seconds",
    description="Latency of broker order submission requests",
    unit="s",
)

order_execution_signal_to_submit_latency_seconds = meter.create_histogram(
    name="ratp_order_execution_signal_to_submit_latency_seconds",
    description="Latency from signal generation to broker order submission attempt",
    unit="s",
)

order_execution_submit_to_ack_latency_seconds = meter.create_histogram(
    name="ratp_order_execution_submit_to_ack_latency_seconds",
    description="Latency from broker order submission attempt to broker acknowledgement",
    unit="s",
)

order_execution_ack_to_fill_latency_seconds = meter.create_histogram(
    name="ratp_order_execution_ack_to_fill_latency_seconds",
    description="Latency from broker acknowledgement to fill receipt",
    unit="s",
)

order_execution_total_latency_seconds = meter.create_histogram(
    name="ratp_order_execution_total_latency_seconds",
    description="Total latency from signal generation to fill receipt or broker acknowledgement",
    unit="s",
)

order_submission_risk_rejection_count = meter.create_counter(
    name="ratp_order_submission_risk_rejection_count_total",
    description="Total number of order submission risk rejection count",
    unit="1",
)

ratp_broker_api_requests_total = meter.create_counter(
    name="ratp_broker_api_requests_total",
    description="Total number of broker API requests",
    unit="1",
)

ratp_broker_api_failures_total = meter.create_counter(
    name="ratp_broker_api_failures_total",
    description="Total number of failed broker API requests",
    unit="1",
)

ratp_broker_api_latency_seconds = meter.create_histogram(
    name="ratp_broker_api_latency_seconds",
    description="Broker API request latency",
    unit="s",
)

ratp_broker_api_retries_total = meter.create_counter(
    name="ratp_broker_api_retries_total",
    description="Total number of broker API retry attempts",
    unit="1",
)

# --- Order Reconciliation ---

order_reconciliation_job_runs = meter.create_counter(
    name="ratp_order_reconciliation_job_runs_total",
    description="Total number of order reconciliation job executions",
    unit="1",
)

order_reconciliation_job_failures = meter.create_counter(
    name="ratp_order_reconciliation_job_failures_total",
    description="Total number of order reconciliation job failures",
    unit="1",
)

order_reconciliation_job_duration = meter.create_histogram(
    name="ratp_order_reconciliation_job_duration_seconds",
    description="Order reconciliation job execution duration",
    unit="s",
)

order_reconciliation_mismatches = meter.create_counter(
    name="ratp_order_reconciliation_mismatches_total",
    description="Total number of reconciliation mismatches detected",
    unit="1",
)

# --- External Broker Reconciliation metrics (TASK-514 to TASK-519) ---

# TASK-514: open tracked orders whose broker_order_id is absent from broker's open order list
ratp_unreconciled_orders = meter.create_up_down_counter(
    name="ratp_unreconciled_orders",
    description="Current number of platform-open orders not present in broker's open order list",
    unit="1",
)

# TASK-515: fills where platform-side cumulative qty exceeds broker-reported filled qty
ratp_duplicate_fills_detected_total = meter.create_counter(
    name="ratp_duplicate_fills_detected_total",
    description="Total number of possible duplicate fill events detected during reconciliation",
    unit="1",
)

# TASK-516: signed cash drift (platform internal cash minus broker-reported cash)
ratp_cash_drift_amount = meter.create_histogram(
    name="ratp_cash_drift_amount",
    description="Signed cash drift (platform minus broker) detected during external reconciliation",
    unit="USD",
)

# TASK-517: count of per-symbol position drift events
ratp_position_drift_count_total = meter.create_counter(
    name="ratp_position_drift_count_total",
    description="Total number of per-symbol position drift events detected during reconciliation",
    unit="1",
)

# TASK-518: signed position quantity drift per symbol (platform minus broker)
ratp_position_quantity_drift = meter.create_histogram(
    name="ratp_position_quantity_drift",
    description="Signed position quantity drift (platform minus broker) per symbol during reconciliation",
    unit="1",
)

# TASK-519: signed equity drift (platform internal equity minus broker-reported equity)
ratp_equity_drift_amount = meter.create_histogram(
    name="ratp_equity_drift_amount",
    description="Signed equity drift (platform minus broker) detected during external reconciliation",
    unit="USD",
)

# --- Sector Concentration ---

sector_concentration_blocks = meter.create_counter(
    name="ratp_sector_concentration_blocks_total",
    description="Total number of orders blocked due to sector concentration limits",
    unit="1",
)

missing_sector_metadata = meter.create_counter(
    name="ratp_missing_sector_metadata_total",
    description="Total number of pre-trade sector lookups with no symbol-to-sector mapping",
    unit="1",
)

sector_exposure_pct = meter.create_histogram(
    name="ratp_sector_exposure_pct",
    description="Portfolio sector exposure as a fraction of total equity at pre-trade check time",
    unit="1",
)

sector_limit_utilization = meter.create_histogram(
    name="ratp_sector_limit_utilization",
    description="Sector exposure as a fraction of the configured sector limit (1.0 = at limit)",
    unit="1",
)

# --- Risk Snapshot ---

risk_snapshot_job_runs = meter.create_counter(
    name="ratp_risk_snapshot_job_runs_total",
    description="Total number of risk_snapshot job executions",
    unit="1",
)

risk_snapshot_job_failures = meter.create_counter(
    name="ratp_risk_snapshot_job_failures_total",
    description="Total number of risk_snapshot job failures",
    unit="1",
)

risk_snapshot_job_duration = meter.create_histogram(
    name="ratp_risk_snapshot_job_duration_seconds",
    description="Risk_snapshot job execution duration",
    unit="s",
)


# =========================
# INGESTION CYCLE METRICS
# =========================

# --- Cycle-level metrics ---

ingestion_cycle_runs = meter.create_counter(
    name="ratp_ingestion_cycle_runs_total",
    description="Total number of ingestion cycle executions",
    unit="1",
)

ingestion_cycle_failures = meter.create_counter(
    name="ratp_ingestion_cycle_failures_total",
    description="Total number of ingestion cycle failures",
    unit="1",
)

ingestion_cycle_duration = meter.create_histogram(
    name="ratp_ingestion_cycle_duration_seconds",
    description="Ingestion cycle execution duration",
    unit="s",
)

ingestion_cycle_step_runs = meter.create_counter(
    name="ratp_ingestion_cycle_step_runs_total",
    description="Total number of ingestion cycle step executions",
    unit="1",
)

ingestion_cycle_step_duration = meter.create_histogram(
    name="ratp_ingestion_cycle_step_duration_seconds",
    description="Ingestion cycle step execution duration",
    unit="s",
)

# --- Job-level metrics ---

ingestion_job_runs = meter.create_counter(
    name="ratp_ingestion_job_runs_total",
    description="Total number of ingestion job executions",
    unit="1",
)

ingestion_job_failures = meter.create_counter(
    name="ratp_ingestion_job_failures_total",
    description="Total number of ingestion job failures",
    unit="1",
)

ingestion_job_duration = meter.create_histogram(
    name="ratp_ingestion_job_duration_seconds",
    description="Ingestion job execution duration",
    unit="s",
)


# --- Data throughput metrics ---

bars_ingested = meter.create_counter(
    name="ratp_bars_ingested_total",
    description="Total number of market bars successfully ingested",
    unit="1",
)

missing_bars = meter.create_counter(
    name="ratp_missing_bars_total",
    description="Total number of expected bars that were missing",
    unit="1",
)

late_bars = meter.create_counter(
    name="ratp_late_bars_total",
    description="Total number of bars arriving after SLA threshold",
    unit="1",
)


# --- Performance & distribution metrics ---

bar_ingestion_latency = meter.create_histogram(
    name="ratp_bar_ingestion_latency_seconds",
    description="Latency between bar timestamp and ingestion time",
    unit="s",
)

ingestion_batch_size = meter.create_histogram(
    name="ratp_ingestion_batch_size",
    description="Number of bars processed per ingestion batch",
    unit="1",
)


# --- State / health metrics (gauges) ---


def _ingestion_lag_callback(options):
    if _runtime_freshness_state.ingestion_lag_seconds is None:
        return []
    return [metrics.Observation(_runtime_freshness_state.ingestion_lag_seconds)]


ingestion_lag_seconds = meter.create_observable_gauge(
    name="ratp_ingestion_lag_seconds",
    description="Current lag between latest available market data and system ingestion",
    callbacks=[_ingestion_lag_callback],
    unit="s",
)


def _symbols_expected_callback(options):
    if _runtime_freshness_state.symbols_expected is None:
        return []
    return [metrics.Observation(_runtime_freshness_state.symbols_expected)]


symbols_expected = meter.create_observable_gauge(
    name="ratp_symbols_expected",
    description="Number of symbols expected for ingestion in current cycle",
    callbacks=[_symbols_expected_callback],
    unit="{symbols}",
)


def _symbols_received_callback(options):
    if _runtime_freshness_state.symbols_received is None:
        return []
    return [metrics.Observation(_runtime_freshness_state.symbols_received)]


symbols_received = meter.create_observable_gauge(
    name="ratp_symbols_received",
    description="Number of symbols successfully received in ingestion",
    callbacks=[_symbols_received_callback],
    unit="{symbols}",
)

# =============================
# MARKET BACKFILL CYCLE METRICS
# =============================

# --- Cycle-level metrics ---

market_backfill_cycle_runs = meter.create_counter(
    name="ratp_market_backfill_cycle_runs_total",
    description="Total number of market backfill cycle executions",
    unit="1",
)

market_backfill_cycle_failures = meter.create_counter(
    name="ratp_market_backfill_cycle_failures_total",
    description="Total number of market backfill cycle failures",
    unit="1",
)

market_backfill_cycle_duration = meter.create_histogram(
    name="ratp_market_backfill_cycle_duration_seconds",
    description="Market backfill cycle execution duration",
    unit="s",
)

market_backfill_cycle_step_runs = meter.create_counter(
    name="ratp_market_backfill_cycle_step_runs_total",
    description="Total number of market backfill cycle step executions",
    unit="1",
)

market_backfill_cycle_step_duration = meter.create_histogram(
    name="ratp_market_backfill_cycle_step_duration_seconds",
    description="Market backfill cycle step execution duration",
    unit="s",
)

# --- Job-level metrics ---

market_backfill_job_runs = meter.create_counter(
    name="ratp_market_backfill_job_runs_total",
    description="Total number of market backfill job executions",
    unit="1",
)

market_backfill_job_failures = meter.create_counter(
    name="ratp_market_backfill_job_failures_total",
    description="Total number of market backfill job failures",
    unit="1",
)

market_backfill_job_duration = meter.create_histogram(
    name="ratp_market_backfill_job_duration_seconds",
    description="Market backfill job execution duration",
    unit="s",
)

backfill_throughput = meter.create_histogram(
    name="ratp_backfill_throughput_bars_per_second",
    description="Backfill throughput measured in bars processed per second",
    unit="bars/s",
)

# --- Data throughput & processing metrics ---

historical_bars_backfilled = meter.create_counter(
    name="ratp_historical_bars_backfilled_total",
    description="Total number of historical market bars successfully backfilled",
    unit="1",
)

backfill_symbols_processed = meter.create_counter(
    name="ratp_backfill_symbols_processed_total",
    description="Total number of symbols processed during backfill",
    unit="1",
)

backfill_symbol_failures = meter.create_counter(
    name="ratp_backfill_symbol_failures_total",
    description="Total number of symbol-level failures during backfill",
    unit="1",
)

backfill_windows_processed = meter.create_counter(
    name="ratp_backfill_windows_processed_total",
    description="Total number of time windows processed during backfill",
    unit="1",
)

backfill_api_requests = meter.create_counter(
    name="ratp_backfill_api_requests_total",
    description="Total number of API requests made during backfill",
    unit="1",
)

backfill_api_request_failures = meter.create_counter(
    name="ratp_backfill_api_request_failures_total",
    description="Total number of failed API requests during backfill",
    unit="1",
)


# --- Performance & distribution metrics ---

backfill_symbol_duration_seconds = meter.create_histogram(
    name="ratp_backfill_symbol_duration_seconds",
    description="Time taken to backfill data for a single symbol",
    unit="s",
)

backfill_window_duration_seconds = meter.create_histogram(
    name="ratp_backfill_window_duration_seconds",
    description="Time taken to process a single time window during backfill",
    unit="s",
)

backfill_batch_size = meter.create_histogram(
    name="ratp_backfill_batch_size",
    description="Number of bars processed per batch during backfill",
    unit="1",
)

backfill_days_requested = meter.create_histogram(
    name="ratp_backfill_days_requested",
    description="Number of days requested per backfill operation",
    unit="1",
)

backfill_bars_per_symbol = meter.create_histogram(
    name="ratp_backfill_bars_per_symbol",
    description="Number of bars retrieved per symbol during backfill",
    unit="1",
)

backfill_request_latency_seconds = meter.create_histogram(
    name="ratp_backfill_request_latency_seconds",
    description="Latency of API requests during backfill",
    unit="s",
)

# ==========================================
# CORPORATE ACTION INGESTION CYCLE METRICS
# ==========================================

# --- Cycle-level metrics ---

corporate_action_ingestion_cycle_runs = meter.create_counter(
    name="ratp_corporate_action_ingestion_cycle_runs_total",
    description="Total number of corporate action ingestion cycle executions",
    unit="1",
)

corporate_action_ingestion_cycle_failures = meter.create_counter(
    name="ratp_corporate_action_ingestion_cycle_failures_total",
    description="Total number of corporate action ingestion cycle failures",
    unit="1",
)

corporate_action_ingestion_cycle_duration = meter.create_histogram(
    name="ratp_corporate_action_ingestion_cycle_duration_seconds",
    description="Corporate action ingestion cycle execution duration",
    unit="s",
)

corporate_action_ingestion_cycle_step_runs = meter.create_counter(
    name="ratp_corporate_action_ingestion_cycle_step_runs_total",
    description="Total number of corporate action ingestion cycle step executions",
    unit="1",
)

corporate_action_ingestion_cycle_step_duration = meter.create_histogram(
    name="ratp_corporate_action_ingestion_cycle_step_duration_seconds",
    description="Corporate action ingestion cycle step execution duration",
    unit="s",
)

# --- Job-level metrics ---

corporate_action_ingestion_job_runs = meter.create_counter(
    name="ratp_corporate_action_ingestion_job_runs_total",
    description="Total number of corporate action ingestion job executions",
    unit="1",
)

corporate_action_ingestion_job_failures = meter.create_counter(
    name="ratp_corporate_action_ingestion_job_failures_total",
    description="Total number of corporate action ingestion job failures",
    unit="1",
)

corporate_action_ingestion_job_duration = meter.create_histogram(
    name="ratp_corporate_action_ingestion_job_duration_seconds",
    description="Corporate action ingestion job execution duration",
    unit="s",
)

# --- Data throughput & processing metrics ---

corporate_actions_ingested = meter.create_counter(
    name="ratp_corporate_actions_ingested_total",
    description="Total number of corporate actions successfully ingested",
    unit="1",
)

corporate_action_records_processed = meter.create_counter(
    name="ratp_corporate_action_records_processed_total",
    description="Total number of corporate action records processed",
    unit="1",
)

affected_symbols_processed = meter.create_counter(
    name="ratp_affected_symbols_processed_total",
    description="Total number of symbols affected by processed corporate actions",
    unit="1",
)

adjustments_applied = meter.create_counter(
    name="ratp_adjustments_applied_total",
    description="Total number of price/history adjustments applied due to corporate actions",
    unit="1",
)

adjustment_failures = meter.create_counter(
    name="ratp_adjustment_failures_total",
    description="Total number of failures while applying corporate action adjustments",
    unit="1",
)

corporate_action_validation_failures = meter.create_counter(
    name="ratp_corporate_action_validation_failures_total",
    description="Total number of corporate action validation failures",
    unit="1",
)

corporate_action_normalization_failures = meter.create_counter(
    name="ratp_corporate_action_normalization_failures_total",
    description="Total number of corporate action normalization failures",
    unit="1",
)

unsupported_corporate_actions = meter.create_counter(
    name="ratp_unsupported_corporate_actions_total",
    description="Total number of unsupported corporate action records encountered",
    unit="1",
)


# --- Performance & distribution metrics ---

corporate_action_ingestion_batch_size = meter.create_histogram(
    name="ratp_corporate_action_ingestion_batch_size",
    description="Number of corporate action records processed per batch",
    unit="1",
)

corporate_action_request_latency_seconds = meter.create_histogram(
    name="ratp_corporate_action_request_latency_seconds",
    description="Latency of upstream corporate action data requests",
    unit="s",
)

corporate_action_processing_duration_seconds = meter.create_histogram(
    name="ratp_corporate_action_processing_duration_seconds",
    description="Time taken to process a corporate action record or batch",
    unit="s",
)

corporate_action_adjustment_duration_seconds = meter.create_histogram(
    name="ratp_corporate_action_adjustment_duration_seconds",
    description="Time taken to apply historical adjustments for a corporate action",
    unit="s",
)

affected_bars_per_action = meter.create_histogram(
    name="ratp_affected_bars_per_action",
    description="Number of historical bars affected by a single corporate action",
    unit="1",
)

actions_per_symbol = meter.create_histogram(
    name="ratp_actions_per_symbol",
    description="Number of corporate actions processed per symbol",
    unit="1",
)

# =========================
# FEATURE PIPELINE CYCLE METRICS
# =========================

feature_pipeline_cycle_duration = meter.create_histogram(
    name="ratp_feature_pipeline_cycle_duration_seconds",
    description="Feature pipeline cycle execution duration",
    unit="s",
)
feature_pipeline_cycle_failures = meter.create_counter(
    name="ratp_feature_pipeline_cycle_failures_total",
    description="Total number of Feature pipeline cycle failures",
    unit="1",
)
feature_pipeline_cycle_runs = meter.create_counter(
    name="ratp_feature_pipeline_cycle_runs_total",
    description="Total number of Feature pipeline cycle executions",
    unit="1",
)
feature_pipeline_cycle_step_duration = meter.create_histogram(
    name="ratp_feature_pipeline_cycle_step_duration_seconds",
    description="Feature pipeline cycle step execution duration",
    unit="s",
)
feature_pipeline_cycle_step_runs = meter.create_counter(
    name="ratp_feature_pipeline_cycle_step_runs_total",
    description="Total number of Feature pipeline step executions",
    unit="1",
)

# =========================
# EXPERIMENT PIPELINE CYCLE METRICS
# =========================

experiment_pipeline_cycle_runs = meter.create_counter(
    name="ratp_experiment_pipeline_cycle_runs_total",
    description="Total number of experiment pipeline cycle executions",
    unit="1",
)

experiment_pipeline_cycle_failures = meter.create_counter(
    name="ratp_experiment_pipeline_cycle_failures_total",
    description="Total number of experiment pipeline cycle failures",
    unit="1",
)

experiment_pipeline_cycle_duration = meter.create_histogram(
    name="ratp_experiment_pipeline_cycle_duration_seconds",
    description="Experiment pipeline cycle execution duration",
    unit="s",
)

experiment_pipeline_cycle_step_runs = meter.create_counter(
    name="ratp_experiment_pipeline_cycle_step_runs_total",
    description="Total number of experiment pipeline cycle step executions",
    unit="1",
)

experiment_pipeline_cycle_step_duration = meter.create_histogram(
    name="ratp_experiment_pipeline_cycle_step_duration_seconds",
    description="Experiment pipeline cycle step execution duration",
    unit="s",
)

# =========================
# GOVERNANCE / ALLOCATION CYCLE METRICS
# =========================

governance_cycle_runs = meter.create_counter(
    name="ratp_governance_cycle_runs_total",
    description="Total number of governance cycle executions",
    unit="1",
)

governance_cycle_failures = meter.create_counter(
    name="ratp_governance_cycle_failures_total",
    description="Total number of governance cycle failures",
    unit="1",
)

governance_cycle_duration = meter.create_histogram(
    name="ratp_governance_cycle_duration_seconds",
    description="Governance cycle execution duration",
    unit="s",
)

auto_demotion_scan_total = meter.create_counter(
    name="ratp_auto_demotion_scan_total",
    description="Total number of auto-demotion scans",
    unit="1",
)

auto_demotion_breach_total = meter.create_counter(
    name="ratp_auto_demotion_breach_total",
    description="Total number of auto-demotion breaches detected",
    unit="1",
)

strategy_demotion_total = meter.create_counter(
    name="ratp_strategy_demotion_total",
    description="Total number of strategy demotions executed",
    unit="1",
)

auto_demotion_scan_duration_seconds = meter.create_histogram(
    name="ratp_auto_demotion_scan_duration_seconds",
    description="Auto-demotion scan duration",
    unit="s",
)

# --- Cash snapshot freshness (FINDING-13) ---

ratp_cash_snapshot_age_seconds = meter.create_histogram(
    name="ratp_cash_snapshot_age_seconds",
    description="Age of the latest CashSnapshot at time of capital resolution for allocation",
    unit="s",
)

ratp_allocation_blocked_stale_capital_total = meter.create_counter(
    name="ratp_allocation_blocked_stale_capital_total",
    description="Total number of allocation attempts blocked because the CashSnapshot was stale",
    unit="1",
)

# --- Drawdown-aware allocation scaling (FINDING-12) ---

ratp_strategy_drawdown_utilization = meter.create_histogram(
    name="ratp_strategy_drawdown_utilization",
    description="Ratio of realized drawdown to max_drawdown_allowed per strategy per bar",
    unit="1",
)

ratp_strategy_drawdown_scalar = meter.create_histogram(
    name="ratp_strategy_drawdown_scalar",
    description="Drawdown scaling factor applied to position notional (1.0 = no scaling)",
    unit="1",
)

ratp_drawdown_scaling_applied_total = meter.create_counter(
    name="ratp_drawdown_scaling_applied_total",
    description="Total number of position sizing calls where drawdown scaling reduced the notional",
    unit="1",
)

ratp_cash_snapshot_missing_total = meter.create_counter(
    name="ratp_cash_snapshot_missing_total",
    description="Total number of allocation attempts blocked due to a missing CashSnapshot",
    unit="1",
)

allocation_cycle_runs = meter.create_counter(
    name="ratp_allocation_cycle_runs_total",
    description="Total number of allocation cycle executions",
    unit="1",
)

allocation_cycle_failures = meter.create_counter(
    name="ratp_allocation_cycle_failures_total",
    description="Total number of allocation cycle failures",
    unit="1",
)

allocation_cycle_duration = meter.create_histogram(
    name="ratp_allocation_cycle_duration_seconds",
    description="Allocation cycle execution duration",
    unit="s",
)

# --- Rebalance stability metrics ---

rebalance_runs = meter.create_counter(
    name="ratp_rebalance_runs_total",
    description="Total number of allocation rebalance executions (applied + noop)",
    unit="1",
)

rebalance_skipped = meter.create_counter(
    name="ratp_rebalance_skipped_total",
    description="Total number of allocation rebalances skipped by stability guards",
    unit="1",
)

rebalance_noop = meter.create_counter(
    name="ratp_rebalance_noop_total",
    description="Total number of no-op allocation rebalances (all changes below threshold)",
    unit="1",
)

rebalance_turnover_pct = meter.create_histogram(
    name="ratp_rebalance_turnover_pct",
    description="Sum of absolute allocation deltas per rebalance (churn fraction)",
    unit="1",
)

rebalance_allocation_changes = meter.create_counter(
    name="ratp_rebalance_allocation_changes_total",
    description="Total number of strategy allocation overrides written per rebalance",
    unit="1",
)

rebalance_duration_seconds = meter.create_histogram(
    name="ratp_rebalance_duration_seconds",
    description="Allocation rebalance service execution duration",
    unit="s",
)

rebalance_lock_acquired = meter.create_counter(
    name="ratp_rebalance_lock_acquired_total",
    description="Total number of times the rebalance advisory/row lock was successfully acquired",
    unit="1",
)

rebalance_lock_contention = meter.create_counter(
    name="ratp_rebalance_lock_contention_total",
    description="Total number of times the rebalance lock could not be acquired due to contention",
    unit="1",
)

rebalance_skipped_concurrent = meter.create_counter(
    name="ratp_rebalance_skipped_concurrent_total",
    description="Total number of rebalance cycles skipped because a concurrent run held the lock",
    unit="1",
)

rebalance_failed = meter.create_counter(
    name="ratp_rebalance_failed_total",
    description="Total number of rebalance cycles that failed with an unhandled exception",
    unit="1",
)

# --- Portfolio drawdown governance (FINDING-16) ---

ratp_portfolio_drawdown_pct = meter.create_histogram(
    name="ratp_portfolio_drawdown_pct",
    description="Realized portfolio drawdown as a fraction of peak equity (0.0 = at peak, 1.0 = fully drawn down)",
    unit="1",
)

# Exported as ratp_portfolio_peak_equity_USD (the collector appends the unit).
ratp_portfolio_peak_equity = LastValueGauge(
    name="ratp_portfolio_peak_equity",
    description="Portfolio all-time peak equity in USD as of the latest governance evaluation",
    unit="USD",
)

ratp_portfolio_drawdown_breach_total = meter.create_counter(
    name="ratp_portfolio_drawdown_breach_total",
    description="Total number of portfolio drawdown governance breaches detected",
    unit="1",
)

ratp_portfolio_governance_paused = LastValueGauge(
    name="ratp_portfolio_governance_paused",
    description="Portfolio governance pause state as of the latest evaluation (1 = paused, 0 = active)",
    unit="",
)

ratp_portfolio_kill_switch_activations_total = meter.create_counter(
    name="ratp_portfolio_kill_switch_activations_total",
    description="Total number of times the global kill switch was automatically activated by portfolio drawdown governance",
    unit="1",
)

# =========================
# UNIVERSE METRICS
# =========================

universe_candidate_count = meter.create_histogram(
    name="ratp_universe_candidate_count",
    description="Number of symbols considered during candidate universe generation",
    unit="1",
)

universe_rejected_symbol_count = meter.create_histogram(
    name="ratp_universe_rejected_symbol_count",
    description="Number of symbols rejected during candidate universe generation",
    unit="1",
)

universe_ranking_duration_seconds = meter.create_histogram(
    name="ratp_universe_ranking_duration_seconds",
    description="Duration of universe candidate ranking",
    unit="s",
)

universe_rebalance_duration_seconds = meter.create_histogram(
    name="ratp_universe_rebalance_duration_seconds",
    description="Duration of universe rebalance proposal generation",
    unit="s",
)

universe_rotation_duration_seconds = meter.create_histogram(
    name="ratp_universe_rotation_duration_seconds",
    description="Duration of universe rotation or rollback operations",
    unit="s",
)

universe_rebalance_churn_pct = meter.create_histogram(
    name="ratp_universe_rebalance_churn_pct",
    description="Churn percentage applied in universe rebalance operations",
    unit="1",
)

universe_symbols_added_count = meter.create_histogram(
    name="ratp_universe_symbols_added_count",
    description="Number of symbols added by universe rebalance or rotation",
    unit="1",
)

universe_symbols_removed_count = meter.create_histogram(
    name="ratp_universe_symbols_removed_count",
    description="Number of symbols removed by universe rebalance or rotation",
    unit="1",
)

universe_symbols_retained_count = meter.create_histogram(
    name="ratp_universe_symbols_retained_count",
    description="Number of symbols retained by universe rebalance or rotation",
    unit="1",
)

universe_invalid_member_count = meter.create_histogram(
    name="ratp_universe_invalid_member_count",
    description="Number of invalid members found during universe validation",
    unit="1",
)

universe_validation_failures = meter.create_counter(
    name="ratp_universe_validation_failures_total",
    description="Total number of universe validation failures",
    unit="1",
)

universe_resolution_latency_seconds = meter.create_histogram(
    name="ratp_universe_resolution_latency_seconds",
    description="Latency of universe resolution operations",
    unit="s",
)

universe_rejected_trade_count = meter.create_counter(
    name="ratp_universe_rejected_trade_count_total",
    description="Total number of trade rejections due to symbol being outside the active universe",
    unit="1",
)

universe_rejected_trade_outside_universe_count = universe_rejected_trade_count

_universe_active_size_state: int | None = None


def record_universe_active_size(size: int) -> None:
    global _universe_active_size_state
    _universe_active_size_state = size


def _universe_active_size_callback(options):
    if _universe_active_size_state is None:
        return []
    return [
        metrics.Observation(
            _universe_active_size_state,
            _universe_metric_attrs("universe_resolution"),
        )
    ]


universe_active_size = meter.create_observable_gauge(
    name="ratp_universe_active_size",
    description="Number of symbols in the current active universe",
    callbacks=[_universe_active_size_callback],
    unit="{symbols}",
)


def _universe_metric_attrs(component: str, **extra: str) -> dict[str, str]:
    ctx = get_runtime_context()
    environment = (
        (ctx.environment if ctx else None)
        or os.getenv("APP_ENV")
        or os.getenv("TRADING_ENVIRONMENT")
        or "unknown"
    )
    attrs = {"environment": str(environment), "component": component}
    attrs.update({key: str(value) for key, value in extra.items() if value is not None})
    return attrs


def record_universe_candidate_generation_metrics(
    *,
    candidate_count: int,
    rejected_count: int,
    ranking_duration_seconds: float,
) -> None:
    attrs = _universe_metric_attrs("universe_candidate_generation")
    universe_candidate_count.record(max(0, int(candidate_count)), attrs)
    universe_rejected_symbol_count.record(max(0, int(rejected_count)), attrs)
    universe_ranking_duration_seconds.record(max(0.0, float(ranking_duration_seconds)), attrs)


def record_universe_rebalance_metrics(
    *,
    duration_seconds: float,
    churn_pct: float,
    added_count: int,
    removed_count: int,
    retained_count: int,
) -> None:
    attrs = _universe_metric_attrs("universe_rebalance")
    universe_rebalance_duration_seconds.record(max(0.0, float(duration_seconds)), attrs)
    universe_rebalance_churn_pct.record(max(0.0, float(churn_pct)), attrs)
    universe_symbols_added_count.record(max(0, int(added_count)), attrs)
    universe_symbols_removed_count.record(max(0, int(removed_count)), attrs)
    universe_symbols_retained_count.record(max(0, int(retained_count)), attrs)


def record_universe_rotation_metrics(
    *,
    duration_seconds: float,
    churn_pct: float | None,
    added_count: int,
    removed_count: int,
    retained_count: int,
    rotation_type: str,
) -> None:
    attrs = _universe_metric_attrs("universe_rotation", rotation_type=rotation_type)
    universe_rotation_duration_seconds.record(max(0.0, float(duration_seconds)), attrs)
    if churn_pct is not None:
        universe_rebalance_churn_pct.record(max(0.0, float(churn_pct)), attrs)
    universe_symbols_added_count.record(max(0, int(added_count)), attrs)
    universe_symbols_removed_count.record(max(0, int(removed_count)), attrs)
    universe_symbols_retained_count.record(max(0, int(retained_count)), attrs)


def record_universe_validation_metrics(*, invalid_member_count: int, failure_count: int) -> None:
    attrs = _universe_metric_attrs("universe_validation")
    universe_invalid_member_count.record(max(0, int(invalid_member_count)), attrs)
    if failure_count > 0:
        universe_validation_failures.add(int(failure_count), attrs)


def record_universe_resolution_latency(duration_seconds: float) -> None:
    universe_resolution_latency_seconds.record(
        max(0.0, float(duration_seconds)),
        _universe_metric_attrs("universe_resolution"),
    )


def record_rejected_trade_outside_universe(count: int = 1) -> None:
    universe_rejected_trade_count.add(
        max(0, int(count)),
        _universe_metric_attrs("universe_runtime_guard"),
    )


# =========================
# SIGNAL AGGREGATION METRICS  (FINDING-08)
# =========================

ratp_signal_conflicts_total = meter.create_counter(
    name="ratp_signal_conflicts_total",
    description="Total number of cross-strategy signal conflicts detected during portfolio aggregation",
    unit="1",
)

ratp_signal_netting_suppressed_total = meter.create_counter(
    name="ratp_signal_netting_suppressed_total",
    description="Total number of symbols whose signals were suppressed by portfolio signal netting",
    unit="1",
)

ratp_signal_gross_exposure = meter.create_histogram(
    name="ratp_signal_gross_exposure",
    description="Gross exposure (sum of absolute signal notionals or counts) before netting per aggregation",
    unit="1",
)

ratp_signal_net_exposure = meter.create_histogram(
    name="ratp_signal_net_exposure",
    description="Net directional exposure (buy minus sell notional or count) after netting per aggregation",
    unit="1",
)

ratp_signal_aggregation_duration_seconds = meter.create_histogram(
    name="ratp_signal_aggregation_duration_seconds",
    description="Duration of portfolio signal aggregation per trading cycle",
    unit="s",
)

# =========================
# RESEARCH PIPELINE METRICS
# =========================

research_stage_runs = meter.create_counter(
    name="ratp_research_stage_runs_total",
    description="Total number of research pipeline stage executions",
    unit="1",
)

research_stage_duration = meter.create_histogram(
    name="ratp_research_stage_duration_seconds",
    description="Research pipeline stage execution duration",
    unit="s",
)

research_stage_survivors_entered = LastValueGauge(
    name="ratp_research_stage_survivors_entered",
    description="Strategy candidates that entered each research pipeline stage in its latest run",
    unit="{candidates}",
)

research_stage_survivors_passed = LastValueGauge(
    name="ratp_research_stage_survivors_passed",
    description="Strategy candidates that passed each research pipeline stage in its latest run",
    unit="{candidates}",
)

# ===================================
# RESEARCH PARALLEL EXECUTION METRICS
# ===================================

research_parallel_unit_runs = meter.create_counter(
    name="ratp_research_parallel_unit_runs_total",
    description="Total number of research parallel execution unit completions",
    unit="1",
)

research_parallel_unit_duration = meter.create_histogram(
    name="ratp_research_parallel_unit_duration_seconds",
    description="Research parallel execution unit duration",
    unit="s",
)

# ==============================
# RESEARCH CHECKPOINT METRICS
# ==============================

research_checkpoint_transitions = meter.create_counter(
    name="ratp_research_checkpoint_transitions_total",
    description="Total number of research checkpoint state transitions",
    unit="1",
)

research_checkpoint_duration = meter.create_histogram(
    name="ratp_research_checkpoint_duration_seconds",
    description="Research checkpoint duration from creation to terminal state",
    unit="s",
)

# =========================
# RESEARCH CACHE METRICS
# =========================

research_cache_lookups = meter.create_counter(
    name="ratp_research_cache_lookups_total",
    description="Total number of research cache lookup attempts",
    unit="1",
)

# ==============================
# RESEARCH VALIDATION METRICS
# ==============================

research_validation_stage_runs = meter.create_counter(
    name="ratp_research_validation_stage_runs_total",
    description="Total number of research validation stage executions",
    unit="1",
)

research_validation_stage_duration = meter.create_histogram(
    name="ratp_research_validation_stage_duration_seconds",
    description="Research validation stage execution duration",
    unit="s",
)

research_robustness_score = meter.create_histogram(
    name="ratp_research_robustness_score",
    description="Research strategy robustness scores",
    unit="1",
)

# ==================================
# RESEARCH REGIME ANALYSIS METRICS
# ==================================

research_regime_analysis_duration = meter.create_histogram(
    name="ratp_research_regime_analysis_duration_seconds",
    description="Research regime analysis execution duration",
    unit="s",
)

research_regime_dimension_coverage_pct = meter.create_histogram(
    name="ratp_research_regime_dimension_coverage_pct",
    description="Fraction of regime buckets with observations per dimension",
    unit="1",
)

# ================================
# RESEARCH INTELLIGENCE METRICS
# ================================

research_intelligence_ranking_score = meter.create_histogram(
    name="ratp_research_intelligence_ranking_score",
    description="Research intelligence candidate composite ranking scores",
    unit="1",
)

research_intelligence_cluster_count = meter.create_histogram(
    name="ratp_research_intelligence_cluster_count",
    description="Number of strategy clusters produced by intelligence clustering",
    unit="1",
)

research_intelligence_overfit_estimate = meter.create_histogram(
    name="ratp_research_intelligence_overfit_estimate",
    description="Research intelligence overfitting probability estimates",
    unit="1",
)

# =========================
# POSITION SCALING METRICS  (FINDING-18)
# =========================

ratp_position_scaling_absent_total = meter.create_counter(
    name="ratp_position_scaling_absent_total",
    description=(
        "Total number of position sizing calls where both vol_scalar and sharpe_scalar "
        "were absent and full notional was used as fallback"
    ),
    unit="1",
)

ratp_vol_scalar_value = meter.create_histogram(
    name="ratp_vol_scalar_value",
    description="Distribution of combined vol/Sharpe scalar values applied to position sizing",
    unit="1",
)

ratp_position_scaling_applied_total = meter.create_counter(
    name="ratp_position_scaling_applied_total",
    description="Total number of position sizing calls where a combined scalar reduced the notional",
    unit="1",
)

# ==========================================
# STRATEGY HEALTH MONITORING (FINDING-09)
# ==========================================

strategy_health_degrading_total = meter.create_counter(
    name="ratp_strategy_health_degrading_total",
    description="Total number of strategy health evaluations resulting in degrading status",
    unit="1",
)

strategy_health_critical_total = meter.create_counter(
    name="ratp_strategy_health_critical_total",
    description="Total number of strategy health evaluations resulting in critical status",
    unit="1",
)

strategy_health_quality_decline_streak = meter.create_histogram(
    name="ratp_strategy_quality_decline_streak",
    description="Distribution of consecutive quality score decline counts across strategies",
    unit="1",
)

strategy_health_evaluation_duration_seconds = meter.create_histogram(
    name="ratp_strategy_health_evaluation_duration_seconds",
    description="Duration of a full strategy health monitor evaluation run",
    unit="s",
)

# ==========================================
# STRATEGY HEALTH LIFECYCLE (REC 6.3)
# ==========================================

strategy_health_lifecycle_watch_total = meter.create_counter(
    name="ratp_strategy_health_lifecycle_watch_total",
    description="Total strategy health lifecycle evaluations resulting in watch status",
    unit="1",
)

strategy_health_lifecycle_degrading_total = meter.create_counter(
    name="ratp_strategy_health_lifecycle_degrading_total",
    description="Total strategy health lifecycle evaluations resulting in degrading status",
    unit="1",
)

strategy_health_lifecycle_critical_total = meter.create_counter(
    name="ratp_strategy_health_lifecycle_critical_total",
    description="Total strategy health lifecycle evaluations resulting in critical status",
    unit="1",
)

strategy_health_lifecycle_suspended_total = meter.create_counter(
    name="ratp_strategy_suspended_total",
    description="Total strategy auto-suspension events from health lifecycle",
    unit="1",
)

strategy_health_lifecycle_transition_total = meter.create_counter(
    name="ratp_strategy_health_transition_total",
    description="Total strategy health lifecycle state transitions",
    unit="1",
)

strategy_health_lifecycle_allocation_penalty = meter.create_histogram(
    name="ratp_strategy_health_allocation_penalty",
    description="Distribution of health-driven allocation penalty scalars (0=healthy, 1=suspended)",
    unit="1",
)

strategy_health_lifecycle_duration_seconds = meter.create_histogram(
    name="ratp_strategy_health_lifecycle_duration_seconds",
    description="Duration of a full strategy health lifecycle evaluation run",
    unit="s",
)

# =========================
# CORRELATION / COVARIANCE MONITORING (TASK-5.1)
# =========================

ratp_average_portfolio_correlation = meter.create_histogram(
    name="ratp_average_portfolio_correlation",
    description=(
        "Average pairwise symbol correlation across the portfolio at each monitoring cycle"
    ),
    unit="1",
)

ratp_max_strategy_correlation = meter.create_histogram(
    name="ratp_max_strategy_correlation",
    description="Maximum pairwise strategy correlation observed in the latest monitoring run",
    unit="1",
)

ratp_max_symbol_correlation = meter.create_histogram(
    name="ratp_max_symbol_correlation",
    description="Maximum pairwise symbol correlation observed in the latest monitoring run",
    unit="1",
)

ratp_covariance_snapshot_duration_seconds = meter.create_histogram(
    name="ratp_covariance_snapshot_duration_seconds",
    description="Total wall-clock time to compute and persist all correlation/covariance snapshots",
    unit="s",
)

ratp_correlation_cluster_count = meter.create_histogram(
    name="ratp_correlation_cluster_count",
    description=(
        "Number of high-correlation clusters detected across symbols and strategies "
        "per monitoring run"
    ),
    unit="1",
)

# =========================
# RISK BUDGETING / RISK PARITY  (TASK-5.2)
# =========================

ratp_portfolio_volatility_estimate = meter.create_histogram(
    name="ratp_portfolio_volatility_estimate",
    description=(
        "Annualised portfolio volatility estimate produced by the risk budgeting service "
        "per computation run"
    ),
    unit="1",
)

ratp_strategy_risk_contribution = meter.create_histogram(
    name="ratp_strategy_risk_contribution",
    description=(
        "Fraction of total portfolio variance contributed by each strategy at each "
        "risk budgeting computation (0.0–1.0)"
    ),
    unit="1",
)

ratp_risk_budget_utilization = meter.create_histogram(
    name="ratp_risk_budget_utilization",
    description=(
        "Ratio of realized risk contribution to target risk budget per strategy "
        "(1.0 = exactly at budget)"
    ),
    unit="1",
)

ratp_diversification_ratio = meter.create_histogram(
    name="ratp_diversification_ratio",
    description=(
        "Portfolio diversification ratio: weighted average of individual strategy "
        "volatilities divided by portfolio volatility (>1 indicates diversification benefit)"
    ),
    unit="1",
)

ratp_risk_parity_compute_duration_seconds = meter.create_histogram(
    name="ratp_risk_parity_compute_duration_seconds",
    description="Wall-clock time to compute and persist a full risk budgeting run",
    unit="s",
)

# =========================
# MEAN-VARIANCE OPTIMIZER  (TASK-5.3)
# =========================

ratp_mvo_run_total = meter.create_counter(
    name="ratp_mvo_run_total",
    description="Total number of mean-variance optimizer invocations",
    unit="1",
)

ratp_mvo_infeasible_total = meter.create_counter(
    name="ratp_mvo_infeasible_total",
    description="Total number of mean-variance optimizer runs that produced an infeasible result",
    unit="1",
)

ratp_mvo_expected_return = meter.create_histogram(
    name="ratp_mvo_expected_return",
    description="Expected portfolio return produced by the MVO optimizer per run",
    unit="1",
)

ratp_mvo_expected_volatility = meter.create_histogram(
    name="ratp_mvo_expected_volatility",
    description="Expected portfolio volatility produced by the MVO optimizer per run",
    unit="1",
)

ratp_mvo_turnover = meter.create_histogram(
    name="ratp_mvo_turnover",
    description=("Realized turnover (sum of absolute weight changes) per MVO optimizer run"),
    unit="1",
)

ratp_mvo_duration_seconds = meter.create_histogram(
    name="ratp_mvo_duration_seconds",
    description="Wall-clock time for a complete MVO optimizer run including persistence",
    unit="s",
)

# =========================
# FACTOR EXPOSURE MONITORING (TASK-5.4)
# =========================

ratp_portfolio_beta_exposure = meter.create_histogram(
    name="ratp_portfolio_beta_exposure",
    description="Benchmark-relative portfolio beta exposure per factor monitoring run",
    unit="1",
)

ratp_portfolio_momentum_exposure = meter.create_histogram(
    name="ratp_portfolio_momentum_exposure",
    description="Portfolio momentum factor exposure per factor monitoring run",
    unit="1",
)

ratp_portfolio_volatility_exposure = meter.create_histogram(
    name="ratp_portfolio_volatility_exposure",
    description="Portfolio realized-volatility factor exposure per factor monitoring run",
    unit="1",
)

ratp_factor_concentration_alerts_total = meter.create_counter(
    name="ratp_factor_concentration_alerts_total",
    description="Total number of observed factor concentration alerts",
    unit="1",
)

ratp_factor_exposure_compute_duration_seconds = meter.create_histogram(
    name="ratp_factor_exposure_compute_duration_seconds",
    description="Wall-clock time to compute and persist a factor exposure snapshot",
    unit="s",
)

# =========================
# FACTOR NEUTRALIZATION CONTROLS (TASK-5.5)
# =========================

ratp_portfolio_beta_exposure_post_neutralization = meter.create_histogram(
    name="ratp_portfolio_beta_exposure_post_neutralization",
    description="Portfolio beta exposure after factor neutralization controls are evaluated",
    unit="1",
)

ratp_factor_exposure_reduction = meter.create_histogram(
    name="ratp_factor_exposure_reduction",
    description="Absolute factor exposure reduction achieved by neutralization",
    unit="1",
)

ratp_factor_constraint_binding_total = meter.create_counter(
    name="ratp_factor_constraint_binding_total",
    description="Total number of binding factor-neutralization constraints",
    unit="1",
)

ratp_factor_neutralization_failures_total = meter.create_counter(
    name="ratp_factor_neutralization_failures_total",
    description="Total number of infeasible or fallback factor-neutralization attempts",
    unit="1",
)

ratp_factor_neutralization_duration_seconds = meter.create_histogram(
    name="ratp_factor_neutralization_duration_seconds",
    description="Wall-clock time to evaluate factor neutralization controls",
    unit="s",
)

# =========================
# OPTIMIZATION BACKEND (TASK-5.6)
# =========================

ratp_optimizer_runs_total = meter.create_counter(
    name="ratp_optimizer_runs_total",
    description="Total number of generic optimizer backend runs",
    unit="1",
)

ratp_optimizer_infeasible_total = meter.create_counter(
    name="ratp_optimizer_infeasible_total",
    description="Total number of generic optimizer backend infeasible results",
    unit="1",
)

ratp_optimizer_fallback_total = meter.create_counter(
    name="ratp_optimizer_fallback_total",
    description="Total number of generic optimizer backend fallback results",
    unit="1",
)

ratp_optimizer_duration_seconds = meter.create_histogram(
    name="ratp_optimizer_duration_seconds",
    description="Wall-clock time for generic optimizer backend execution",
    unit="s",
)

ratp_optimizer_constraint_binding_total = meter.create_counter(
    name="ratp_optimizer_constraint_binding_total",
    description="Total number of binding constraints reported by optimizer backend runs",
    unit="1",
)

# ============================================
# SHADOW RUNTIME VALIDATION METRICS (5.5)
# ============================================

ratp_shadow_runs_total = meter.create_counter(
    name="ratp_shadow_runs_total",
    description="Total number of shadow validation runs started",
    unit="1",
)

ratp_shadow_divergence_total = meter.create_counter(
    name="ratp_shadow_divergence_total",
    description="Total number of threshold-exceeding divergences detected in shadow mode",
    unit="1",
)

ratp_shadow_threshold_exceedances_total = meter.create_counter(
    name="ratp_shadow_threshold_exceedances_total",
    description="Total number of threshold exceedances across all shadow validation categories",
    unit="1",
)

ratp_shadow_weight_drift = meter.create_histogram(
    name="ratp_shadow_weight_drift",
    description="Absolute portfolio weight drift between simulation and live execution",
    unit="1",
)

ratp_shadow_factor_exposure_drift = meter.create_histogram(
    name="ratp_shadow_factor_exposure_drift",
    description="Absolute factor or risk exposure drift between simulation and live execution",
    unit="1",
)

ratp_shadow_execution_slippage_drift = meter.create_histogram(
    name="ratp_shadow_execution_slippage_drift",
    description="Execution slippage drift in basis points between simulation and live fills",
    unit="bps",
)

ratp_shadow_optimizer_divergence = meter.create_histogram(
    name="ratp_shadow_optimizer_divergence",
    description="Maximum optimizer weight divergence between simulation and live portfolio construction",
    unit="1",
)

ratp_shadow_validation_duration_seconds = meter.create_histogram(
    name="ratp_shadow_validation_duration_seconds",
    description="Wall-clock time to finalize a shadow validation run",
    unit="s",
)

# =========================
# METRIC LINEAGE METRICS
# =========================

ratp_live_strategy_sharpe = meter.create_histogram(
    name="ratp_live_strategy_sharpe",
    description="Rolling Sharpe ratio computed from realized live fills for a strategy",
    unit="1",
)

ratp_live_strategy_drawdown = meter.create_histogram(
    name="ratp_live_strategy_drawdown",
    description="Realized maximum drawdown from live equity curve for a strategy",
    unit="1",
)

ratp_blended_strategy_score = meter.create_histogram(
    name="ratp_blended_strategy_score",
    description="Blended quality score (alpha*live + (1-alpha)*research) for a strategy",
    unit="1",
)

ratp_live_metric_weight_alpha = meter.create_histogram(
    name="ratp_live_metric_weight_alpha",
    description="Live-vs-research blending weight alpha for a strategy (0=all research, 1=all live)",
    unit="1",
)

ratp_strategy_runtime_maturity = meter.create_histogram(
    name="ratp_strategy_runtime_maturity",
    description="Number of days a strategy has been live in production",
    unit="d",
)

ratp_live_metrics_computed_total = meter.create_counter(
    name="ratp_live_metrics_computed_total",
    description="Total number of live metric computation events",
    unit="1",
)

ratp_research_metrics_resolved_total = meter.create_counter(
    name="ratp_research_metrics_resolved_total",
    description="Total number of research metric resolution events",
    unit="1",
)

ratp_blended_metrics_computed_total = meter.create_counter(
    name="ratp_blended_metrics_computed_total",
    description="Total number of blended metric computation events",
    unit="1",
)

ratp_metric_lineage_resolved_total = meter.create_counter(
    name="ratp_metric_lineage_resolved_total",
    description="Total number of metric lineage resolution events",
    unit="1",
)

ratp_live_metric_weight_updated_total = meter.create_counter(
    name="ratp_live_metric_weight_updated_total",
    description="Total number of live metric weight (alpha) update events",
    unit="1",
)

# =========================
# PORTFOLIO CONSTRUCTION PIPELINE METRICS (REC 6.5)
# =========================

ratp_signal_suppressed_notional = meter.create_histogram(
    name="ratp_signal_suppressed_notional",
    description="Total USD notional of BUY signals suppressed by netting or constraint application per construction cycle",
    unit="USD",
)

ratp_portfolio_raw_gross_signal_exposure = meter.create_histogram(
    name="ratp_portfolio_raw_gross_signal_exposure",
    description="Gross portfolio signal exposure (sum of absolute signal notionals) before netting per construction cycle",
    unit="USD",
)

ratp_portfolio_net_signal_exposure = meter.create_histogram(
    name="ratp_portfolio_net_signal_exposure",
    description="Net portfolio signal exposure (buy minus sell notional) after netting per construction cycle",
    unit="USD",
)

ratp_portfolio_construction_duration_seconds = meter.create_histogram(
    name="ratp_portfolio_construction_duration_seconds",
    description="Total wall-clock time for the full two-phase portfolio construction pipeline",
    unit="s",
)

# =========================
# DRAWDOWN GOVERNANCE LADDER (REC 6.6)
# =========================

drawdown_governance_utilization = meter.create_histogram(
    name="ratp_drawdown_utilization",
    description="Per-strategy drawdown utilization (realized_drawdown / max_drawdown_allowed)",
    unit="1",
)

# One series per strategy_id; the rung is the value, never a label.
drawdown_governance_state = LastValueGauge(
    name="ratp_drawdown_governance_state",
    description=(
        "Current drawdown governance ladder rung per strategy "
        "(0=normal, 1=warning, 2=probation, 3=suspended, 4=breached)"
    ),
    unit="",
)

strategy_allocation_scalar = meter.create_histogram(
    name="ratp_strategy_allocation_scalar",
    description="Allocation scalar applied to a strategy by the drawdown governance ladder (0.0–1.0)",
    unit="1",
)

drawdown_governance_breaches_total = meter.create_counter(
    name="ratp_drawdown_breaches_total",
    description="Total number of drawdown limit breach events across all strategies",
    unit="1",
)

drawdown_governance_recoveries_total = meter.create_counter(
    name="ratp_drawdown_recoveries_total",
    description="Total number of drawdown governance ladder recovery transitions",
    unit="1",
)

# ==========================================
# GOVERNANCE AUDIT COMPLETENESS METRICS (Rec 6.7)
# ==========================================

governance_decisions_total = meter.create_counter(
    name="ratp_governance_decisions_total",
    description="Total number of governance decisions recorded (promotions, demotions, health, drawdown)",
    unit="1",
)

governance_promotions_total = meter.create_counter(
    name="ratp_governance_promotions_total",
    description="Total number of governance promotion decisions recorded",
    unit="1",
)

governance_demotions_total = meter.create_counter(
    name="ratp_governance_demotions_total",
    description="Total number of governance demotion decisions recorded",
    unit="1",
)

governance_auto_actions_total = meter.create_counter(
    name="ratp_governance_auto_actions_total",
    description="Total number of automated governance actions (auto-promotion, auto-demotion, drawdown escalation)",
    unit="1",
)

automation_blocked_total = meter.create_counter(
    name="ratp_automation_blocked_total",
    description="Automated actions not taken, by automation and reason (kill switch, switch off)",
    unit="1",
)

worker_results_total = meter.create_counter(
    name="ratp_worker_results_total",
    description="Results handed over by the research worker, by type, outcome and rejection reason",
    unit="1",
)

governance_superseded_events_total = meter.create_counter(
    name="ratp_governance_superseded_events_total",
    description="Total number of governance audit events marked as superseded by an amendment",
    unit="1",
)


# =========================
# SCHEDULER HEARTBEAT (pre-launch plan 1.4)
# =========================
# Set by the soak-loop scheduler on every loop iteration. Prometheus cannot see the
# market calendar, so the process says whether the market is open and whether the
# end-of-day chain is overdue; the alert rules only compare timestamps.


@dataclass
class SchedulerHeartbeatState:
    heartbeat_at: float | None = None
    market_open: bool | None = None
    trading_cycle_last_success_at: float | None = None
    eod_chain_completed_at: float | None = None
    eod_chain_overdue: bool | None = None


_scheduler_heartbeat_state = SchedulerHeartbeatState()


def record_scheduler_heartbeat(
    *,
    heartbeat_at: float,
    market_open: bool,
    eod_chain_overdue: bool,
    trading_cycle_last_success_at: float | None = None,
    eod_chain_completed_at: float | None = None,
) -> None:
    st = _scheduler_heartbeat_state
    st.heartbeat_at = heartbeat_at
    st.market_open = market_open
    st.eod_chain_overdue = eod_chain_overdue
    if trading_cycle_last_success_at is not None:
        st.trading_cycle_last_success_at = trading_cycle_last_success_at
    if eod_chain_completed_at is not None:
        st.eod_chain_completed_at = eod_chain_completed_at


def _heartbeat_callback(options):
    if _scheduler_heartbeat_state.heartbeat_at is None:
        return []
    return [metrics.Observation(_scheduler_heartbeat_state.heartbeat_at)]


def _market_open_callback(options):
    if _scheduler_heartbeat_state.market_open is None:
        return []
    return [metrics.Observation(1 if _scheduler_heartbeat_state.market_open else 0)]


def _trading_cycle_last_success_callback(options):
    if _scheduler_heartbeat_state.trading_cycle_last_success_at is None:
        return []
    return [metrics.Observation(_scheduler_heartbeat_state.trading_cycle_last_success_at)]


def _eod_chain_completed_callback(options):
    if _scheduler_heartbeat_state.eod_chain_completed_at is None:
        return []
    return [metrics.Observation(_scheduler_heartbeat_state.eod_chain_completed_at)]


def _eod_chain_overdue_callback(options):
    if _scheduler_heartbeat_state.eod_chain_overdue is None:
        return []
    return [metrics.Observation(1 if _scheduler_heartbeat_state.eod_chain_overdue else 0)]


scheduler_heartbeat_timestamp = meter.create_observable_gauge(
    name="ratp_scheduler_heartbeat_timestamp_seconds",
    description="Unix time of the scheduler loop's last iteration",
    callbacks=[_heartbeat_callback],
    unit="s",
)

market_open = meter.create_observable_gauge(
    name="ratp_market_open",
    description="1 while the scheduler's market calendar says the market is open",
    callbacks=[_market_open_callback],
    unit="",
)

trading_cycle_last_success_timestamp = meter.create_observable_gauge(
    name="ratp_trading_cycle_last_success_timestamp_seconds",
    description="Unix time of the last intraday tick that completed",
    callbacks=[_trading_cycle_last_success_callback],
    unit="s",
)

eod_chain_completed_timestamp = meter.create_observable_gauge(
    name="ratp_eod_chain_completed_timestamp_seconds",
    description="Unix time the end-of-day chain last finished (with or without step errors)",
    callbacks=[_eod_chain_completed_callback],
    unit="s",
)

eod_chain_overdue = meter.create_observable_gauge(
    name="ratp_eod_chain_overdue",
    description="1 after 19:00 ET on a trading day while the end-of-day chain has not completed",
    callbacks=[_eod_chain_overdue_callback],
    unit="",
)
