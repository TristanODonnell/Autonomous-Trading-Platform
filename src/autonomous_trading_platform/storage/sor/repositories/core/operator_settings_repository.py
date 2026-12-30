# storage/sor/repositories/core/operator_settings_repository.py

from typing import cast

from sqlalchemy.orm import Session

from autonomous_trading_platform.storage.sor.models.operator_settings import (
    OperatorSettingsRow,
)

DEFAULT_OPERATOR_SETTINGS_ID = "default"


class OperatorSettingsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_current(self) -> OperatorSettingsRow | None:
        return cast(
            OperatorSettingsRow | None,
            self._session.get(OperatorSettingsRow, DEFAULT_OPERATOR_SETTINGS_ID),
        )

    def get_or_create_default(self) -> OperatorSettingsRow:
        row = self.get_current()
        if row is not None:
            return row

        row = OperatorSettingsRow(
            settings_id=DEFAULT_OPERATOR_SETTINGS_ID,
            risk_tolerance="medium",
            max_drawdown_limit=0.10,
            max_strategy_drawdown=0.12,
            rebalance_frequency="weekly",
            auto_promote_enabled=False,
            auto_rebalance_enabled=False,
            min_sharpe_for_promotion=1.5,
            min_paper_trading_period_days=30,
            auto_demote_on_breach=True,
            notify_drawdown_alerts=True,
            notify_strategy_promotion_events=True,
            notify_strategy_demotion_events=True,
            notify_allocation_rebalance_events=True,
            notify_pipeline_failures=True,
            per_strategy_cap=0.25,
            target_portfolio_volatility=0.15,
            slippage_model="fixed",
            transaction_cost_model="per_share",
            max_total_strategy_allocation_pct=1.0,
            portfolio_mode_enabled=False,
            min_active_strategies=3,
            max_active_strategies=6,
            max_on_deck_strategies=10,
            bench_management_enabled=False,
            max_bench_strategies=25,
            bench_correlation_threshold=0.85,
            bench_resim_window_days=63,
            bench_score_floor=1.0,
            bench_floor_strikes=3,
            bench_max_idle_days=120,
            portfolio_review_mode="off",
            drawdown_ladder_mode="observe",
            review_swap_margin=0.10,
            review_swap_consecutive=4,
            review_min_tenure_days=60,
            review_max_swaps_per_review=1,
            review_swap_interval_days=28,
            review_turnover_cost_bps=20,
            review_min_shadow_days=20,
            review_min_shadow_trades=10,
            review_score_floor=1.0,
            review_on_deck_min_tenure_days=21,
            worker_results_enabled=False,
            worker_result_max_age_days=3,
            worker_result_require_matching_git_sha=True,
        )
        self._session.add(row)
        self._session.flush()
        self._session.commit()
        return row

    def update_current(self, values: dict, updated_by: str | None) -> OperatorSettingsRow:
        row = self.get_or_create_default()

        for key, value in values.items():
            setattr(row, key, value)

        row.updated_by = updated_by

        self._session.add(row)
        self._session.flush()
        self._session.commit()
        return row
