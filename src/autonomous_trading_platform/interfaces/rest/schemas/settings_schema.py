from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

RiskTolerance = Literal["low", "medium", "high"]
RebalanceFrequency = Literal["daily", "weekly", "monthly"]


SlippageModel = Literal["fixed", "volume_based", "spread"]
TransactionCostModel = Literal["per_share", "per_trade", "notional_pct"]


class OperatorSettingsResponse(BaseModel):
    risk_tolerance: RiskTolerance
    max_drawdown_limit: Decimal
    max_strategy_drawdown: Decimal
    rebalance_frequency: RebalanceFrequency
    auto_promote_enabled: bool
    auto_rebalance_enabled: bool = False
    min_sharpe_for_promotion: Decimal = Field(
        description=(
            "Deprecated compatibility field. PromotionRules.min_sharpe is the "
            "source of truth for governance eligibility."
        ),
        json_schema_extra={"deprecated": True},
    )
    min_paper_trading_period_days: int = Field(
        description=(
            "Deprecated compatibility field. PromotionRules.min_days_tested is the "
            "source of truth for governance eligibility."
        ),
        json_schema_extra={"deprecated": True},
    )
    auto_demote_on_breach: bool
    notify_drawdown_alerts: bool
    notify_strategy_promotion_events: bool
    notify_pipeline_failures: bool
    per_strategy_cap: Decimal
    target_portfolio_volatility: Decimal
    slippage_model: SlippageModel
    transaction_cost_model: TransactionCostModel
    max_total_strategy_allocation_pct: Decimal = Decimal("1")
    # Automation switches (pre-launch plan 3.1), all flippable here without a deploy.
    portfolio_review_mode: Literal["off", "advisory", "auto"] = "off"
    min_rebalance_interval_hours: Decimal = Decimal("168")
    worker_results_enabled: bool = False
    worker_result_max_age_days: int = 3
    worker_result_require_matching_git_sha: bool = True
    # Portfolio-rotation tier switches (plan 3.3(0), Finding 17): off = legacy
    # single-strategy cycle / no bench tier.
    portfolio_mode_enabled: bool = False
    bench_management_enabled: bool = False
    # Per-strategy drawdown ladder: observe = events only; enforce = store the ladder
    # state and apply the allocation scalars.
    drawdown_ladder_mode: Literal["observe", "enforce"] = "observe"
    metadata: dict[str, Any] = Field(default_factory=dict)


class OperatorSettingsUpdateRequest(BaseModel):
    risk_tolerance: RiskTolerance | None = None
    max_drawdown_limit: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("1"))
    max_strategy_drawdown: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("1"))
    rebalance_frequency: RebalanceFrequency | None = None
    auto_promote_enabled: bool | None = None
    auto_rebalance_enabled: bool | None = None
    min_sharpe_for_promotion: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        le=Decimal("10"),
        description=(
            "Deprecated compatibility field. Write PromotionRules instead for "
            "governance eligibility thresholds."
        ),
        json_schema_extra={"deprecated": True},
    )
    min_paper_trading_period_days: int | None = Field(
        default=None,
        ge=1,
        le=365,
        description=(
            "Deprecated compatibility field. Write PromotionRules instead for "
            "governance eligibility thresholds."
        ),
        json_schema_extra={"deprecated": True},
    )
    auto_demote_on_breach: bool | None = None
    notify_drawdown_alerts: bool | None = None
    notify_strategy_promotion_events: bool | None = None
    notify_pipeline_failures: bool | None = None
    per_strategy_cap: Decimal | None = Field(default=None, gt=Decimal("0"), le=Decimal("1"))
    target_portfolio_volatility: Decimal | None = Field(
        default=None, gt=Decimal("0"), le=Decimal("1")
    )
    slippage_model: SlippageModel | None = None
    transaction_cost_model: TransactionCostModel | None = None
    max_total_strategy_allocation_pct: Decimal | None = Field(
        default=None,
        gt=Decimal("0"),
        le=Decimal("10"),
    )
    # Automation switches (pre-launch plan 3.1): per-automation off switches that work
    # without a deploy. The kill switch overrides all of them.
    portfolio_review_mode: Literal["off", "advisory", "auto"] | None = None
    min_rebalance_interval_hours: Decimal | None = Field(
        default=None, ge=Decimal("0"), le=Decimal("8760")
    )
    worker_results_enabled: bool | None = None
    worker_result_max_age_days: int | None = Field(default=None, ge=0, le=60)
    worker_result_require_matching_git_sha: bool | None = None
    # Portfolio-rotation tier switches (plan 3.3(0), Finding 17). Flippable here and by
    # `atp settings set` so the change lands with an OPERATOR_SETTINGS_UPDATED audit row.
    portfolio_mode_enabled: bool | None = None
    bench_management_enabled: bool | None = None
    drawdown_ladder_mode: Literal["observe", "enforce"] | None = None
    reason: str | None = Field(default=None, max_length=500)


class RiskProfileResponse(BaseModel):
    summary: str
    bullets: list[str]


class StrategyDrawdownOverrideResponse(BaseModel):
    strategy_id: str
    max_drawdown_allowed: Decimal
    updated_by: str
    reason: str


class AssetPositionCapResponse(BaseModel):
    asset: str
    max_position_size_usd: Decimal


class CostModelConfigurationResponse(BaseModel):
    fixed_commission: Decimal
    per_share_commission: Decimal
    default_half_spread: Decimal
    extra_slippage_bps: Decimal
    slippage_rate: Decimal


class AdvancedSettingsResponse(BaseModel):
    read_only: bool
    per_strategy_max_drawdown_overrides: list[StrategyDrawdownOverrideResponse]
    position_size_caps_per_asset: list[AssetPositionCapResponse]
    cost_model_configuration: CostModelConfigurationResponse
    metadata: dict[str, Any] = Field(default_factory=dict)
