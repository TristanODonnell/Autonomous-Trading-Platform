from __future__ import annotations

import pyarrow as pa

UTC_TIMESTAMP = pa.timestamp("us", tz="UTC")

BAR_SCHEMA = pa.schema(
    [
        pa.field("bar_id", pa.string(), nullable=False),
        pa.field("timestamp", UTC_TIMESTAMP, nullable=False),
        pa.field("end_timestamp", UTC_TIMESTAMP, nullable=False),
        pa.field("interval", pa.string(), nullable=False),
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("open", pa.float64(), nullable=False),
        pa.field("high", pa.float64(), nullable=False),
        pa.field("low", pa.float64(), nullable=False),
        pa.field("close", pa.float64(), nullable=False),
        pa.field("volume", pa.int64(), nullable=False),
        pa.field("vwap", pa.float64(), nullable=True),
        pa.field("trade_count", pa.int64(), nullable=True),
        pa.field("price_basis", pa.string(), nullable=False),
        pa.field("adjustment_factor", pa.float64(), nullable=False),
        pa.field("source", pa.string(), nullable=False),
        pa.field("ingested_at", UTC_TIMESTAMP, nullable=False),
        pa.field("quality_flags", pa.list_(pa.string()), nullable=True),
        pa.field("date", pa.date32(), nullable=False),
        pa.field("year", pa.string(), nullable=False),
        pa.field("month", pa.string(), nullable=False),
    ]
)

CORPORATE_ACTION_SCHEMA = pa.schema(
    [
        pa.field("action_id", pa.string(), nullable=False),
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("action_type", pa.string(), nullable=False),
        pa.field("effective_date", pa.date32(), nullable=False),
        pa.field("announced_date", pa.date32(), nullable=True),
        pa.field("record_date", pa.date32(), nullable=True),
        pa.field("payable_date", pa.date32(), nullable=True),
        pa.field("split_ratio", pa.float64(), nullable=True),
        pa.field("cash_amount", pa.float64(), nullable=True),
        pa.field("currency", pa.string(), nullable=False),
        pa.field("new_symbol", pa.string(), nullable=True),
        pa.field("source", pa.string(), nullable=False),
        pa.field("ingested_at", UTC_TIMESTAMP, nullable=False),
        pa.field("metadata", pa.string(), nullable=True),
        pa.field(
            "date", pa.date32(), nullable=False
        ),  # normalized partition/filter date; equals effective_date
        pa.field("year", pa.string(), nullable=False),
        pa.field("month", pa.string(), nullable=False),
    ]
)

FEATURE_RETURNS_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("timestamp", UTC_TIMESTAMP, nullable=False),
        pa.field("date", pa.date32(), nullable=False),
        pa.field("ret_1d", pa.float64(), nullable=True),
        pa.field("ret_5d", pa.float64(), nullable=True),
        pa.field("ret_20d", pa.float64(), nullable=True),
        pa.field("underlying_dataset_version", pa.string(), nullable=False),
        pa.field("price_basis", pa.string(), nullable=False),
        pa.field("year", pa.string(), nullable=False),
        pa.field("month", pa.string(), nullable=False),
    ]
)

FEATURE_VOLATILITY_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string()),
        pa.field("timestamp", pa.timestamp("us", tz="UTC")),
        pa.field("date", pa.date32()),
        pa.field("volatility_value", pa.float64()),
        pa.field("underlying_dataset_version", pa.string()),
        pa.field("price_basis", pa.string()),
        pa.field("year", pa.string()),
        pa.field("month", pa.string()),
    ]
)

FEATURE_MOVING_AVERAGE_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("timestamp", UTC_TIMESTAMP, nullable=False),
        pa.field("date", pa.date32(), nullable=False),
        pa.field("moving_average_value", pa.float64(), nullable=True),
        pa.field("underlying_dataset_version", pa.string(), nullable=False),
        pa.field("price_basis", pa.string(), nullable=False),
        pa.field("year", pa.string(), nullable=False),
        pa.field("month", pa.string(), nullable=False),
    ]
)

FEATURE_LIQUIDITY_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("timestamp", UTC_TIMESTAMP, nullable=False),
        pa.field("date", pa.date32(), nullable=False),
        pa.field("avg_volume_value", pa.float64(), nullable=True),
        pa.field("bid_ask_spread", pa.float64(), nullable=True),
        pa.field("underlying_dataset_version", pa.string(), nullable=False),
        pa.field("price_basis", pa.string(), nullable=False),
        pa.field("year", pa.string(), nullable=False),
        pa.field("month", pa.string(), nullable=False),
    ]
)

FEATURE_REGIME_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("timestamp", UTC_TIMESTAMP, nullable=False),
        pa.field("date", pa.date32(), nullable=False),
        pa.field("regime", pa.string(), nullable=False),
        pa.field("underlying_dataset_version", pa.string(), nullable=False),
        pa.field("price_basis", pa.string(), nullable=False),
        pa.field("year", pa.string(), nullable=False),
        pa.field("month", pa.string(), nullable=False),
    ]
)

FEATURE_REGIME_CLASSIFICATION_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("timestamp", UTC_TIMESTAMP, nullable=False),
        pa.field("date", pa.date32(), nullable=False),
        # Trend dimension
        pa.field("regime_trend", pa.string(), nullable=True),
        pa.field("regime_trend_confidence", pa.float64(), nullable=True),
        pa.field("trend_ma_short", pa.float64(), nullable=True),
        pa.field("trend_ma_long", pa.float64(), nullable=True),
        pa.field("trend_rolling_return_20d", pa.float64(), nullable=True),
        # Volatility dimension
        pa.field("regime_volatility", pa.string(), nullable=True),
        pa.field("regime_volatility_confidence", pa.float64(), nullable=True),
        pa.field("volatility_realized", pa.float64(), nullable=True),
        pa.field("volatility_percentile", pa.float64(), nullable=True),
        pa.field("volatility_threshold_high", pa.float64(), nullable=True),
        pa.field("volatility_threshold_low", pa.float64(), nullable=True),
        # Liquidity dimension
        pa.field("regime_liquidity", pa.string(), nullable=True),
        pa.field("regime_liquidity_confidence", pa.float64(), nullable=True),
        pa.field("liquidity_avg_dollar_volume", pa.float64(), nullable=True),
        pa.field("liquidity_percentile", pa.float64(), nullable=True),
        # Mean-reversion dimension
        pa.field("regime_mean_reversion", pa.string(), nullable=True),
        pa.field("regime_mean_reversion_confidence", pa.float64(), nullable=True),
        pa.field("mean_reversion_zscore_std", pa.float64(), nullable=True),
        pa.field("mean_reversion_trend_strength", pa.float64(), nullable=True),
        # Composite risk dimension
        pa.field("regime_risk", pa.string(), nullable=True),
        # Lineage
        pa.field("underlying_dataset_version", pa.string(), nullable=False),
        pa.field("price_basis", pa.string(), nullable=False),
        pa.field("year", pa.string(), nullable=False),
        pa.field("month", pa.string(), nullable=False),
    ]
)

SIMULATION_TRADE_LOGS_SCHEMA = pa.schema(
    [
        pa.field("run_id", pa.string()),
        pa.field("experiment_id", pa.string()),
        pa.field("strategy_id", pa.string()),
        pa.field("stage_name", pa.string()),
        pa.field("window_role", pa.string()),
        pa.field("dataset_version", pa.string()),
        pa.field("symbol", pa.string()),
        pa.field("timestamp", pa.timestamp("us", tz="UTC")),
        pa.field("side", pa.string()),
        pa.field("quantity", pa.float64()),
        pa.field("price", pa.float64()),
        pa.field("notional", pa.float64()),
        pa.field("fees", pa.float64()),
        pa.field("date", pa.date32()),
    ]
)

SIMULATION_EQUITY_CURVE_SCHEMA = pa.schema(
    [
        pa.field("run_id", pa.string()),
        pa.field("experiment_id", pa.string()),
        pa.field("strategy_id", pa.string()),
        pa.field("stage_name", pa.string()),
        pa.field("window_role", pa.string()),
        pa.field("dataset_version", pa.string()),
        pa.field("timestamp", pa.timestamp("us", tz="UTC")),
        pa.field("equity", pa.float64()),
        pa.field("cash", pa.float64()),
        pa.field("positions_value", pa.float64()),
        pa.field("drawdown", pa.float64()),
        pa.field("date", pa.date32()),
    ]
)

SIMULATION_PER_BAR_METRICS_SCHEMA = pa.schema(
    [
        pa.field("run_id", pa.string()),
        pa.field("experiment_id", pa.string()),
        pa.field("strategy_id", pa.string()),
        pa.field("stage_name", pa.string()),
        pa.field("window_role", pa.string()),
        pa.field("dataset_version", pa.string()),
        pa.field("symbol", pa.string()),
        pa.field("timestamp", pa.timestamp("us", tz="UTC")),
        pa.field("bar_return", pa.float64()),
        pa.field("position_size", pa.float64()),
        pa.field("unrealized_pnl", pa.float64()),
        pa.field("realized_pnl", pa.float64()),
        pa.field("date", pa.date32()),
    ]
)

SIMULATION_POSITIONS_SCHEMA = pa.schema(
    [
        pa.field("run_id", pa.string()),
        pa.field("experiment_id", pa.string()),
        pa.field("strategy_id", pa.string()),
        pa.field("stage_name", pa.string()),
        pa.field("window_role", pa.string()),
        pa.field("dataset_version", pa.string()),
        pa.field("symbol", pa.string()),
        pa.field("timestamp", UTC_TIMESTAMP),
        pa.field("quantity", pa.float64()),
        pa.field("avg_cost", pa.float64()),
        pa.field("market_price", pa.float64()),
        pa.field("market_value", pa.float64()),
        pa.field("unrealized_pnl", pa.float64()),
        pa.field("realized_pnl", pa.float64()),
        pa.field("date", pa.date32()),
    ]
)

SIMULATION_SIGNAL_LOG_SCHEMA = pa.schema(
    [
        pa.field("run_id", pa.string()),
        pa.field("experiment_id", pa.string()),
        pa.field("strategy_id", pa.string()),
        pa.field("stage_name", pa.string()),
        pa.field("window_role", pa.string()),
        pa.field("dataset_version", pa.string()),
        pa.field("symbol", pa.string()),
        pa.field("timestamp", pa.timestamp("us", tz="UTC")),
        pa.field("direction", pa.string()),
        pa.field("date", pa.date32()),
    ]
)

_REGIME_ANALYSIS_IDENTITY = [
    pa.field("run_id", pa.string()),
    pa.field("experiment_id", pa.string()),
    pa.field("strategy_id", pa.string()),
    pa.field("stage_name", pa.string()),
    pa.field("window_role", pa.string()),
    pa.field("dataset_version", pa.string()),
]

REGIME_ANALYSIS_METRICS_SCHEMA = pa.schema(
    _REGIME_ANALYSIS_IDENTITY
    + [
        pa.field("regime_dimension", pa.string()),
        pa.field("regime_label", pa.string()),
        pa.field("bar_count", pa.int64()),
        pa.field("exposure_fraction", pa.float64()),
        pa.field("total_return", pa.float64(), nullable=True),
        pa.field("cagr", pa.float64(), nullable=True),
        pa.field("sharpe", pa.float64(), nullable=True),
        pa.field("sortino", pa.float64(), nullable=True),
        pa.field("volatility", pa.float64(), nullable=True),
        pa.field("max_drawdown", pa.float64(), nullable=True),
        pa.field("trade_count", pa.int64()),
        pa.field("win_rate", pa.float64(), nullable=True),
        pa.field("expectancy", pa.float64(), nullable=True),
        pa.field("profit_factor", pa.float64(), nullable=True),
        pa.field("avg_win", pa.float64(), nullable=True),
        pa.field("avg_loss", pa.float64(), nullable=True),
        pa.field("trade_frequency", pa.float64(), nullable=True),
        pa.field("avg_bar_return", pa.float64(), nullable=True),
        pa.field("date", pa.date32()),
    ]
)

REGIME_TRANSITION_SUMMARY_SCHEMA = pa.schema(
    _REGIME_ANALYSIS_IDENTITY
    + [
        pa.field("regime_dimension", pa.string()),
        pa.field("from_regime", pa.string()),
        pa.field("to_regime", pa.string()),
        pa.field("transition_count", pa.int64()),
        pa.field("avg_duration_before", pa.float64(), nullable=True),
        pa.field("avg_pre_return", pa.float64(), nullable=True),
        pa.field("avg_post_return", pa.float64(), nullable=True),
        pa.field("date", pa.date32()),
    ]
)

STRATEGY_REGIME_PROFILE_SCHEMA = pa.schema(
    _REGIME_ANALYSIS_IDENTITY
    + [
        pa.field("regime_dimension", pa.string()),
        pa.field("sharpe_std", pa.float64()),
        pa.field("sharpe_range", pa.float64()),
        pa.field("best_regime", pa.string(), nullable=True),
        pa.field("worst_regime", pa.string(), nullable=True),
        pa.field("regime_robustness", pa.float64()),
        pa.field("overall_sensitivity", pa.float64()),
        pa.field("is_regime_robust", pa.bool_()),
        pa.field("date", pa.date32()),
    ]
)

# ---------------------------------------------------------------------------
# Validation framework schemas (TASK-2.4)
# ---------------------------------------------------------------------------

_VALIDATION_IDENTITY = [
    pa.field("validation_run_id", pa.string(), nullable=False),
    pa.field("experiment_id", pa.string(), nullable=False),
    pa.field("strategy_id", pa.string(), nullable=False),
    pa.field("dataset_version", pa.string(), nullable=False),
]

VALIDATION_ROBUSTNESS_SCORE_SCHEMA = pa.schema(
    _VALIDATION_IDENTITY
    + [
        pa.field("overall_score", pa.float64()),
        pa.field("walk_forward_consistency", pa.float64(), nullable=True),
        pa.field("mc_stability", pa.float64(), nullable=True),
        pa.field("regime_robustness", pa.float64(), nullable=True),
        pa.field("parameter_stability", pa.float64(), nullable=True),
        pa.field("stress_resilience", pa.float64(), nullable=True),
        pa.field("overfitting_resistance", pa.float64(), nullable=True),
        pa.field("overall_passed", pa.bool_()),
        pa.field("computed_at", UTC_TIMESTAMP),
        pa.field("date", pa.date32()),
    ]
)

VALIDATION_STRESS_TEST_SCHEMA = pa.schema(
    _VALIDATION_IDENTITY
    + [
        pa.field("scenario_name", pa.string()),
        pa.field("description", pa.string()),
        pa.field("original_sharpe", pa.float64()),
        pa.field("stressed_sharpe", pa.float64()),
        pa.field("original_drawdown", pa.float64()),
        pa.field("stressed_drawdown", pa.float64()),
        pa.field("sharpe_degradation", pa.float64()),
        pa.field("survived", pa.bool_()),
        pa.field("date", pa.date32()),
    ]
)

VALIDATION_WALK_FORWARD_SCHEMA = pa.schema(
    _VALIDATION_IDENTITY
    + [
        pa.field("n_folds", pa.int64()),
        pa.field("n_folds_passed", pa.int64()),
        pa.field("fold_consistency", pa.float64()),
        pa.field("avg_train_sharpe", pa.float64()),
        pa.field("avg_test_sharpe", pa.float64()),
        pa.field("train_test_degradation", pa.float64()),
        pa.field("fold_sharpe_cv", pa.float64()),
        pa.field("fold_sharpe_stability", pa.float64()),
        pa.field("date", pa.date32()),
    ]
)

VALIDATION_OVERFITTING_SCHEMA = pa.schema(
    _VALIDATION_IDENTITY
    + [
        pa.field("overfitting_probability", pa.float64()),
        pa.field("resistance_score", pa.float64()),
        pa.field("train_test_degradation", pa.float64(), nullable=True),
        pa.field("fold_instability", pa.float64(), nullable=True),
        pa.field("mc_instability", pa.float64(), nullable=True),
        pa.field("regime_concentration", pa.float64(), nullable=True),
        pa.field("low_trade_count_flag", pa.bool_(), nullable=True),
        pa.field("narrow_period_alpha", pa.float64(), nullable=True),
        pa.field("parameter_fragility", pa.float64(), nullable=True),
        pa.field("date", pa.date32()),
    ]
)

VALIDATION_SENSITIVITY_SCHEMA = pa.schema(
    _VALIDATION_IDENTITY
    + [
        pa.field("parameter_name", pa.string()),
        pa.field("reference_value", pa.float64()),
        pa.field("sensitivity_score", pa.float64()),
        pa.field("stability_score", pa.float64()),
        pa.field("is_stable", pa.bool_()),
        pa.field("stability_region_min", pa.float64(), nullable=True),
        pa.field("stability_region_max", pa.float64(), nullable=True),
        pa.field("overall_stability_score", pa.float64()),
        pa.field("date", pa.date32()),
    ]
)

# ---------------------------------------------------------------------------
# Research intelligence schemas (TASK-2.5)
# ---------------------------------------------------------------------------

_INTELLIGENCE_IDENTITY = [
    pa.field("experiment_id", pa.string(), nullable=False),
    pa.field("strategy_id", pa.string(), nullable=False),
    pa.field("dataset_version", pa.string(), nullable=False),
    pa.field("run_id", pa.string(), nullable=False),
]

INTELLIGENCE_CANDIDATE_RANKING_SCHEMA = pa.schema(
    _INTELLIGENCE_IDENTITY
    + [
        pa.field("computed_at", UTC_TIMESTAMP),
        pa.field("rank", pa.int64()),
        pa.field("composite_score", pa.float64()),
        pa.field("deployability_score", pa.float64()),
        pa.field("is_deployable", pa.bool_()),
        pa.field("data_completeness", pa.float64()),
        pa.field("config_hash", pa.string()),
        pa.field("robustness_probability", pa.float64()),
        pa.field("fragility_score", pa.float64()),
        pa.field("robustness_confidence", pa.float64()),
        pa.field("deployment_suitability", pa.string()),
        pa.field("overfit_probability", pa.float64()),
        pa.field("overfit_risk_band", pa.string()),
        pa.field("cluster_id", pa.string()),
        pa.field("weakness_count", pa.int64()),
        pa.field("date", pa.date32()),
    ]
)

INTELLIGENCE_REGIME_FINGERPRINT_SCHEMA = pa.schema(
    _INTELLIGENCE_IDENTITY
    + [
        pa.field("regime_dimension", pa.string()),
        pa.field("dimension_sensitivity", pa.float64()),
        pa.field("regime_diversity", pa.float64()),
        pa.field("overall_robustness", pa.float64()),
        pa.field("dominant_regime_dimension", pa.string()),
        pa.field("is_regime_specialist", pa.bool_()),
        pa.field("label_sharpe_json", pa.string()),
        pa.field("date", pa.date32()),
    ]
)

INTELLIGENCE_CLUSTER_ASSIGNMENT_SCHEMA = pa.schema(
    _INTELLIGENCE_IDENTITY
    + [
        pa.field("cluster_id", pa.string()),
        pa.field("representative_strategy_id", pa.string()),
        pa.field("distance_to_centroid", pa.float64()),
        pa.field("cluster_size", pa.int64()),
        pa.field("is_parameter_spam", pa.bool_()),
        pa.field("dominant_family", pa.string()),
        pa.field("regime_bias", pa.string()),
        pa.field("intra_cluster_variance", pa.float64()),
        pa.field("date", pa.date32()),
    ]
)

# ---------------------------------------------------------------------------
# Universe timeline (research): which names were in the universe, and when
# ---------------------------------------------------------------------------

# One row per name per list. A list is in force from ``effective_from`` up to, not
# including, ``effective_to``; the last list of a timeline has no ``effective_to``.
# ``rank`` is the name's rank in the candidate pool the list was picked from.
UNIVERSE_TIMELINE_SCHEMA = pa.schema(
    [
        pa.field("universe_version_id", pa.string(), nullable=False),
        pa.field("effective_from", UTC_TIMESTAMP, nullable=False),
        pa.field("effective_to", UTC_TIMESTAMP, nullable=True),
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("rank", pa.int32(), nullable=True),
    ]
)

# ---------------------------------------------------------------------------
# Daily history (research): years of daily bars for every index member
# ---------------------------------------------------------------------------

# One row per ticker per day the feed returned a bar for. ``close`` and ``volume`` are
# as traded; the adjusted pair is restated by the provider for splits, dividends and
# spin-offs. ``asof`` is the day the ticker was looked up on (its last day as an index
# member in the window): it says which company the ticker meant.
DAILY_HISTORY_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("session", pa.date32(), nullable=False),
        pa.field("close", pa.float64(), nullable=False),
        pa.field("volume", pa.float64(), nullable=False),
        pa.field("trade_count", pa.int64(), nullable=True),
        pa.field("adjusted_close", pa.float64(), nullable=False),
        pa.field("adjusted_volume", pa.float64(), nullable=False),
        pa.field("asof", pa.date32(), nullable=False),
    ]
)

# ---------------------------------------------------------------------------
# Dividend dates (research): the ex-dividend dates of a daily history
# ---------------------------------------------------------------------------

# One row per ticker per date, read from the step in a daily history's two closes and
# from the provider's dividend records. ``session`` is the ex-date. ``part`` is the part
# of the price the step took (``1 - d / close_before`` leaves the ratio of the two closes
# on a dividend ``d``), and ``allowance`` the most that rounding the restated closes to a
# cent can add to it that day. ``cash`` is the amount of the day's records, ``records``
# how many there were (none on a ``price_only`` date) and ``special`` whether one of them
# was marked special. ``verdict``: confirmed, price_only, too_small or disagrees
# (``contracts/runtime/dividend_dates.py``); a row that disagrees is kept to be looked
# at and is not a dividend of this price series.
DIVIDEND_DATES_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("session", pa.date32(), nullable=False),
        pa.field("verdict", pa.string(), nullable=False),
        pa.field("part", pa.float64(), nullable=False),
        pa.field("allowance", pa.float64(), nullable=False),
        pa.field("close_before", pa.float64(), nullable=False),
        pa.field("cash", pa.float64(), nullable=True),
        pa.field("records", pa.int32(), nullable=False),
        pa.field("special", pa.bool_(), nullable=True),
    ]
)

# ---------------------------------------------------------------------------
# Earnings dates (research): the results announcements of a daily history
# ---------------------------------------------------------------------------

# One row per ticker per session with a results announcement: a form 8-K under item
# 2.02 in the SEC's filing list of the ticker's company. ``session`` is the first session
# the news could be traded on: the day it was accepted, or the next session when it was
# accepted after the close or on a day that is not a session. ``accepted_at`` and
# ``accession`` are those of the session's first such filing, and ``filings`` how many
# there were. ``cik`` is the SEC's number of the company.
EARNINGS_DATES_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("session", pa.date32(), nullable=False),
        pa.field("cik", pa.int64(), nullable=False),
        pa.field("accession", pa.string(), nullable=False),
        pa.field("accepted_at", UTC_TIMESTAMP, nullable=False),
        pa.field("filings", pa.int32(), nullable=False),
    ]
)

# ---------------------------------------------------------------------------
# Listed companies (research): who filed a report with the SEC, by ticker
# ---------------------------------------------------------------------------

# One row per ticker and company: ``symbol`` is the letters the company's data files are
# named by (a ticker by custom, to be confirmed by bars), ``cik`` the SEC's number of the
# company. ``first_filed`` and ``last_filed`` are the first and the last day the company
# filed an annual or quarterly report under that ticker, and ``filings`` how many.
# ``company_first_filed`` and ``company_last_filed`` are the first and the last day the
# company filed any such report, whatever its data file was named: a filing agent may
# name a file by a job number, so the reports under a ticker can stop before the company
# does. ``name``, ``sic`` (industry) and ``size_class`` are those of the last report
# under the ticker: they describe the company and are not to choose names by on an
# earlier day.
LISTED_COMPANIES_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("cik", pa.int64(), nullable=False),
        pa.field("first_filed", pa.date32(), nullable=False),
        pa.field("last_filed", pa.date32(), nullable=False),
        pa.field("filings", pa.int32(), nullable=False),
        pa.field("company_first_filed", pa.date32(), nullable=False),
        pa.field("company_last_filed", pa.date32(), nullable=False),
        pa.field("name", pa.string(), nullable=False),
        pa.field("sic", pa.string(), nullable=True),
        pa.field("size_class", pa.string(), nullable=True),
    ]
)

# ---------------------------------------------------------------------------
# Bar lookups (research): the daily bars each lookup of a ticker returned
# ---------------------------------------------------------------------------

# One row per lookup per day the feed returned a bar for. A lookup is ``symbol`` and
# ``asof``, the day the ticker was looked up on: the provider is asked what the ticker
# meant that day. ``close`` and ``volume`` are as traded. The rows are the provider's
# answer as it came: a bar with no volume may be one it filled in, and the bars of two
# companies that used one ticker may come under one lookup. What is whose is decided
# afterwards, by what reads this.
BAR_LOOKUPS_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("asof", pa.date32(), nullable=False),
        pa.field("session", pa.date32(), nullable=False),
        pa.field("close", pa.float64(), nullable=False),
        pa.field("volume", pa.float64(), nullable=False),
        pa.field("trade_count", pa.int64(), nullable=True),
    ]
)

# ---------------------------------------------------------------------------
# Securities (research): the bars of each security a wider daily history is made of
# ---------------------------------------------------------------------------

# One row per security per day it has a bar. ``security_id`` numbers the security within
# its version (the manifest beside the files says which companies own it). ``symbol`` and
# ``asof`` name the lookup the bar came from: the ticker and the day it was looked up on,
# which is how the same bar is asked of the provider again, adjusted. ``close`` and
# ``volume`` are as traded. A day is in one security once, whatever number of lookups
# returned it.
SECURITIES_SCHEMA = pa.schema(
    [
        pa.field("security_id", pa.int32(), nullable=False),
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("asof", pa.date32(), nullable=False),
        pa.field("session", pa.date32(), nullable=False),
        pa.field("close", pa.float64(), nullable=False),
        pa.field("volume", pa.float64(), nullable=False),
        pa.field("trade_count", pa.int64(), nullable=True),
    ]
)

# ---------------------------------------------------------------------------
# Security ranks (research): each security's rank by a day's trading, month by month
# ---------------------------------------------------------------------------

# One row per rank day and security that has a rank on it. ``rank_day`` is a calendar
# month's first session. ``rank`` is 1 for the security with the largest
# ``middle_dollars``: its middle day's trading in dollars (close times volume, as traded)
# over the sessions of the three calendar months before, the rank day not among them and
# a session it has no bar on counted as nothing traded. ``window_sessions`` counts those
# sessions, ``window_bars`` the ones the security has a bar on, ``window_traded_bars``
# the ones it has a bar with volume on. ``security_id`` is the securities version's.
SECURITY_RANKS_SCHEMA = pa.schema(
    [
        pa.field("rank_day", pa.date32(), nullable=False),
        pa.field("security_id", pa.int32(), nullable=False),
        pa.field("rank", pa.int32(), nullable=False),
        pa.field("middle_dollars", pa.float64(), nullable=False),
        pa.field("window_sessions", pa.int32(), nullable=False),
        pa.field("window_bars", pa.int32(), nullable=False),
        pa.field("window_traded_bars", pa.int32(), nullable=False),
    ]
)

# ---------------------------------------------------------------------------
# Corporate-action records (research): every record the provider files, as it came
# ---------------------------------------------------------------------------

# One row per record. ``kind`` is the provider's list the record came in
# (``cash_dividends``, ``reverse_splits``, ``name_changes``, ...): an item carries no
# kind of its own. ``kind`` and ``record_id`` (the provider's id) name one record.
# ``day`` is the day the record is of, and ``day_field`` the field it was read from:
# ``ex_date``; else ``effective_date`` (a merger); else ``process_date`` (a change of
# name has no other). ``process_date`` is the day the provider processed the record,
# and the day it matches a request's window by: days to weeks after a dividend's
# ex-date since about 2020, the ex-date itself before.
# ``symbol`` is the ticker the event happens to (a merger's company bought, a
# spin-off's parent, a change of name's old ticker) and ``new_symbol`` the other
# ticker where there are two. A ticker is letters, not a company: one company after
# another uses them, and nothing here says whose a record is.
# ``cash`` is dollars a share and set for a cash dividend and a cash merger only;
# ``old_rate`` and ``new_rate`` are the item's own (a split's shares before and
# after; a spin-off holds only the second). ``raw`` is the whole item as JSON, its
# keys in order: every field of every kind, read or not.
CORPORATE_ACTION_RECORDS_SCHEMA = pa.schema(
    [
        pa.field("kind", pa.string(), nullable=False),
        pa.field("record_id", pa.string(), nullable=False),
        pa.field("symbol", pa.string(), nullable=True),
        pa.field("day", pa.date32(), nullable=False),
        pa.field("day_field", pa.string(), nullable=False),
        pa.field("process_date", pa.date32(), nullable=True),
        pa.field("cash", pa.float64(), nullable=True),
        pa.field("old_rate", pa.float64(), nullable=True),
        pa.field("new_rate", pa.float64(), nullable=True),
        pa.field("special", pa.bool_(), nullable=True),
        pa.field("new_symbol", pa.string(), nullable=True),
        pa.field("raw", pa.string(), nullable=False),
    ]
)

# ---------------------------------------------------------------------------
# Security dividends (research): the dividend records sorted to securities
# ---------------------------------------------------------------------------

# One row per security and day. ``verdict`` is what the day is read as, in the words
# of DIVIDEND_DATES_SCHEMA and one more: ``confirmed``, ``too_small`` and ``disagrees``
# (a record under letters the security holds that day, by the test), ``price_only`` (a
# step and no record), and ``another_security`` (a step up on a day a record under the
# security's letters is another security's: carried falsely by the provider).
# ``symbol`` is the letters the record is filed under (null for ``price_only``).
# ``by_stretch`` says the security holds those letters that day by a stretch of the
# sorting; false, it was only looked up under them and no security owns the day.
# ``owner_id`` is set on ``another_security`` alone: the security that paid.
# ``part``, ``allowance`` and ``close_before`` are of the security's own bars, as in
# the dividend dates. ``cash`` is the amount the step agrees with where it agrees,
# else the day's records added; ``records`` how many records the day holds.
SECURITY_DIVIDENDS_SCHEMA = pa.schema(
    [
        pa.field("security_id", pa.int32(), nullable=False),
        pa.field("session", pa.date32(), nullable=False),
        pa.field("verdict", pa.string(), nullable=False),
        pa.field("symbol", pa.string(), nullable=True),
        pa.field("by_stretch", pa.bool_(), nullable=False),
        pa.field("owner_id", pa.int32(), nullable=True),
        pa.field("part", pa.float64(), nullable=False),
        pa.field("allowance", pa.float64(), nullable=False),
        pa.field("close_before", pa.float64(), nullable=False),
        pa.field("cash", pa.float64(), nullable=True),
        pa.field("records", pa.int32(), nullable=False),
        pa.field("special", pa.bool_(), nullable=True),
    ]
)

# ---------------------------------------------------------------------------
# Security adjusted bars (research): each security's bars as traded and adjusted
# ---------------------------------------------------------------------------

# One row per security per day it has a bar: the securities' own rows, with the adjusted
# pair beside the bar as traded. ``close``, ``volume`` and ``trade_count`` are as traded.
# ``adjusted_close`` is the provider's restated close with the steps taken out that are
# another security's dividend, and with the answers of two lookups put on one footing.
# ``adjusted_volume`` is the volume as traded restated for the splits the adjusted close
# keeps, not rounded to whole shares: it is never zero on a day that traded.
# ``security_id`` is the securities version's.
SECURITY_ADJUSTED_BARS_SCHEMA = pa.schema(
    [
        pa.field("security_id", pa.int32(), nullable=False),
        pa.field("session", pa.date32(), nullable=False),
        pa.field("close", pa.float64(), nullable=False),
        pa.field("volume", pa.float64(), nullable=False),
        pa.field("trade_count", pa.int64(), nullable=True),
        pa.field("adjusted_close", pa.float64(), nullable=False),
        pa.field("adjusted_volume", pa.float64(), nullable=False),
    ]
)
