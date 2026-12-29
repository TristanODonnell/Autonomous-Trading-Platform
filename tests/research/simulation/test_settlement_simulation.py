"""
Simulation-level tests for settlement-aware cash accounting (TASK F-06).

Validates that SimulationExecutionEngine:
- Preserves legacy immediate-settlement behavior when settlement_days=0
- Creates pending settlement records for SELL fills when settlement_days>0
- Matures pending settlements after the configured number of bars
- Excludes unsettled proceeds from buying_power until settled
- Includes unsettled proceeds in equity (economic value)
- Keeps settled_cash and reserved_cash separate from unsettled_cash
- Blocks new BUY reservations that exceed settled buying_power
- Handles multi-sell settlement queues deterministically
- Produces identical results on identical replays
- Records settled_cash and unsettled_cash columns in the equity curve
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID

import pytest

from autonomous_trading_platform.execution.services.cash_ledger_service import CashLedgerService
from autonomous_trading_platform.execution.services.position_ledger_service import (
    PositionLedgerService,
)
from autonomous_trading_platform.research.simulation.models.fill_model import (
    SimulatedFillModelConfig,
)
from autonomous_trading_platform.research.simulation.models.slippage_model import (
    SlippageModel,
    SlippageModelConfig,
)
from autonomous_trading_platform.research.simulation.services.lookahead_guard_service import (
    LookaheadGuardService,
)
from autonomous_trading_platform.research.simulation.services.simple_position_sizer import (
    SimplePositionSizer,
)
from autonomous_trading_platform.research.simulation.services.simulated_execution_service import (
    SimulatedExecutionService,
)
from autonomous_trading_platform.research.simulation.services.simulation_cost_model_service import (
    SimulationCostModelConfig,
    SimulationCostModelService,
)
from autonomous_trading_platform.research.simulation.services.simulation_execution_engine import (
    SimulationExecutionEngine,
    SimulationExecutionResult,
)
from autonomous_trading_platform.strategy.contexts.strategy_context_builder import (
    StrategyContextBuilder,
)
from autonomous_trading_platform.strategy.implementations.stub_strategy import StubStrategy
from tests.utilities.factories import make_five_minute_bar

_SYMBOL = "AAPL"
_BASE_TS = datetime(2025, 6, 1, 9, 30, tzinfo=UTC)
_RUN_ID = UUID("00000000-0000-0000-0000-000000009902")
_INITIAL_CASH = 10_000.0


def _make_bar(ts: datetime, close: float, open_price: float | None = None, volume: int = 50_000):
    op = open_price if open_price is not None else close
    return make_five_minute_bar(
        timestamp=ts,
        symbol=_SYMBOL,
        open_price=str(op),
        high_price=str(max(op, close)),
        low_price=str(min(op, close)),
        close_price=str(close),
        volume=volume,
    )


def _build_window(prices: list[float], warmup_count: int = 0, volume: int = 50_000):
    ts_list = [_BASE_TS + timedelta(minutes=5 * i) for i in range(len(prices))]
    bars = [_make_bar(ts, p, volume=volume) for ts, p in zip(ts_list, prices, strict=True)]
    bars_by_timestamp = {ts: {_SYMBOL: bar} for ts, bar in zip(ts_list, bars, strict=True)}
    warmup_ts = set(ts_list[:warmup_count])
    return SimpleNamespace(
        symbols=[_SYMBOL],
        timeline=ts_list,
        bars_by_symbol={_SYMBOL: bars},
        bars_by_timestamp=bars_by_timestamp,
        warmup_timestamps=warmup_ts,
        is_warmup=lambda ts: ts in warmup_ts,
    )


def _build_engine() -> SimulationExecutionEngine:
    return SimulationExecutionEngine(
        cash_ledger_service=CashLedgerService(),
        position_ledger_service=PositionLedgerService(),
        lookahead_guard_service=LookaheadGuardService(),
        position_sizer=SimplePositionSizer(
            total_capital=_INITIAL_CASH,
            universe_size=1,
        ),
    )


def _build_exec_svc(
    *,
    latency_bars: int = 0,
    rejection_probability: float | None = None,
) -> SimulatedExecutionService:
    cost_cfg = SimulationCostModelConfig(
        commission_per_share=Decimal("0"),
        min_commission=Decimal("0"),
    )
    slippage = SlippageModel(config=SlippageModelConfig(slippage_rate=Decimal("0")))
    cost_svc = SimulationCostModelService(config=cost_cfg, slippage_model=slippage)
    fill_cfg = SimulatedFillModelConfig(
        latency_bars=latency_bars,
        order_rejection_probability=rejection_probability,
    )
    return SimulatedExecutionService(
        simulation_cost_model_service=cost_svc,
        fill_model_config=fill_cfg,
    )


def _run(
    engine: SimulationExecutionEngine,
    exec_svc: SimulatedExecutionService,
    prices: list[float],
    *,
    warmup_count: int = 2,
    initial_cash: float = _INITIAL_CASH,
    settlement_days: int = 0,
) -> SimulationExecutionResult:
    window = _build_window(prices, warmup_count=warmup_count)
    strategy = StubStrategy(strategy_id="stub", price_change_threshold=0.0)
    ctx = StrategyContextBuilder(
        market_bar_reader=None,  # type: ignore[arg-type]
        bars_dataset=None,  # type: ignore[arg-type]
        lookback_bars=2,
    )
    return engine.execute(
        run_id=_RUN_ID,
        strategy=strategy,
        window=window,
        context_builder=ctx,
        simulated_execution_service=exec_svc,
        initial_cash=initial_cash,
        settlement_days=settlement_days,
    )


# A sequence that guarantees one buy and one sell. StubStrategy buys on a close above the
# previous close and sells on a close below it, and a signal fills at the next bar's open:
#   bars 0-1  warmup
#   bar 2     closes up (101 > 100)   -> BUY, filled at bar 3's open
#   bar 3     closes down (100 < 101) -> SELL, filled at bar 4's open
#   bar 4+    flat                    -> no further signal, so the proceeds can settle
# The sequences these tests used before ([100, 100, 100, 99, ...]) never rose, so nothing was
# ever bought, nothing was sold, and the settlement assertions were skipped or never reached.
_ROUND_TRIP_PRICES = [100.0, 100.0, 101.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0]
# The same round trip with no bar left after the sell fills.
_ROUND_TRIP_ENDING_ON_THE_SELL = [100.0, 100.0, 101.0, 100.0, 100.0]
_ROUND_TRIP_PROCEEDS = 10_000.0  # 100 shares bought and sold at 100.0, no costs


def _sell_fills(result: SimulationExecutionResult):
    """The sell rows of the trade log; fails the test if the scenario produced none."""
    assert len(result.trade_logs) > 0, "scenario did not happen: no trade at all"
    sells = result.trade_logs[result.trade_logs["side"] == "sell"]
    assert len(sells) > 0, "scenario did not happen: no sell, so nothing to settle"
    return sells


def _assert_one_round_trip(result: SimulationExecutionResult) -> None:
    assert list(result.trade_logs["side"]) == ["buy", "sell"]
    assert len(_sell_fills(result)) == 1


# ---------------------------------------------------------------------------
# Equity curve columns
# ---------------------------------------------------------------------------


class TestEquityCurveSettlementColumns:
    def test_equity_curve_has_settled_cash_column(self) -> None:
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        result = _run(engine, exec_svc, [100.0, 101.0, 102.0])

        assert "settled_cash" in result.equity_curve.columns

    def test_equity_curve_has_unsettled_cash_column(self) -> None:
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        result = _run(engine, exec_svc, [100.0, 101.0, 102.0])

        assert "unsettled_cash" in result.equity_curve.columns

    def test_equity_curve_has_pending_settlement_count_column(self) -> None:
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        result = _run(engine, exec_svc, [100.0, 101.0, 102.0])

        assert "pending_settlement_count" in result.equity_curve.columns

    def test_settled_plus_unsettled_equals_cash(self) -> None:
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        result = _run(engine, exec_svc, [100.0, 101.0, 102.0, 103.0, 104.0])

        for _, row in result.equity_curve.iterrows():
            assert row["settled_cash"] + row["unsettled_cash"] == pytest.approx(row["cash"]), (
                f"settled + unsettled != cash at row: {dict(row)}"
            )


# ---------------------------------------------------------------------------
# Legacy behavior: settlement_days=0
# ---------------------------------------------------------------------------


class TestLegacyImmediateSettlement:
    def test_all_cash_settled_when_days_zero(self) -> None:
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        result = _run(engine, exec_svc, [100.0, 101.0, 102.0, 103.0, 104.0], settlement_days=0)

        for _, row in result.equity_curve.iterrows():
            assert row["unsettled_cash"] == pytest.approx(0.0), (
                f"unsettled_cash should be 0 with settlement_days=0, got {row['unsettled_cash']}"
            )

    def test_buying_power_equals_cash_minus_reserved_when_days_zero(self) -> None:
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        result = _run(engine, exec_svc, [100.0, 101.0, 102.0, 103.0, 104.0], settlement_days=0)

        for _, row in result.equity_curve.iterrows():
            expected = row["cash"] - row["reserved_cash"]
            assert row["buying_power"] == pytest.approx(expected)

    def test_no_pending_settlements_when_days_zero(self) -> None:
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        result = _run(engine, exec_svc, [100.0, 101.0, 102.0, 103.0, 104.0], settlement_days=0)

        for _, row in result.equity_curve.iterrows():
            assert row["pending_settlement_count"] == 0


# ---------------------------------------------------------------------------
# Pending settlement creation: settlement_days > 0
# ---------------------------------------------------------------------------


class TestPendingSettlementCreation:
    def test_unsettled_cash_nonzero_after_sell_with_settlement(self) -> None:
        """After a strategy sells a position, the proceeds are unsettled, not spendable."""
        result = _run(
            _build_engine(),
            _build_exec_svc(),
            _ROUND_TRIP_PRICES,
            warmup_count=2,
            settlement_days=1,
        )
        _assert_one_round_trip(result)

        ec = result.equity_curve.reset_index(drop=True)
        unsettled_rows = ec[ec["unsettled_cash"] > 0]
        assert len(unsettled_rows) == 1, "one sell, one bar of settlement: one unsettled row"
        row = unsettled_rows.iloc[0]
        assert row["unsettled_cash"] == pytest.approx(_ROUND_TRIP_PROCEEDS)
        assert row["pending_settlement_count"] == 1
        assert row["settled_cash"] == pytest.approx(0.0)
        assert row["buying_power"] == pytest.approx(0.0)

    def test_equity_includes_unsettled_cash(self) -> None:
        """Total equity must include unsettled proceeds even though they are not spendable."""
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        prices = [100.0, 101.0, 102.0, 103.0, 104.0, 103.0, 102.0, 101.0]
        result = _run(engine, exec_svc, prices, warmup_count=2, settlement_days=1)

        for _, row in result.equity_curve.iterrows():
            # equity >= cash (positions may add more, but equity should include all cash)
            assert row["equity"] >= row["cash"] - 1e-6, (
                f"equity ({row['equity']}) should be >= cash ({row['cash']})"
            )

    def test_buying_power_equals_settled_minus_reserved(self) -> None:
        """With settlement_days>0, buying_power = settled_cash - reserved_cash."""
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        prices = [100.0, 101.0, 102.0, 103.0, 102.0, 101.0, 100.0, 99.0]
        result = _run(engine, exec_svc, prices, warmup_count=2, settlement_days=1)

        for _, row in result.equity_curve.iterrows():
            expected_bp = row["settled_cash"] - row["reserved_cash"]
            assert row["buying_power"] == pytest.approx(expected_bp), (
                f"buying_power ({row['buying_power']}) != settled_cash - reserved_cash "
                f"({row['settled_cash']} - {row['reserved_cash']})"
            )


# ---------------------------------------------------------------------------
# Settlement maturation
# ---------------------------------------------------------------------------


class TestSettlementMaturation:
    def test_unsettled_cash_eventually_becomes_zero_after_settlement_matures(self) -> None:
        """After settlement_days bars pass the sell, unsettled_cash returns to 0."""
        result = _run(
            _build_engine(),
            _build_exec_svc(),
            _ROUND_TRIP_PRICES,
            warmup_count=2,
            settlement_days=1,
        )
        _assert_one_round_trip(result)

        ec = result.equity_curve.reset_index(drop=True)
        # The proceeds were unsettled first: without this the zero below proves nothing.
        assert (ec["unsettled_cash"] > 0).any()

        last_rows = ec.tail(3)
        assert last_rows["unsettled_cash"].max() == pytest.approx(0.0, abs=1e-6)
        assert (last_rows["pending_settlement_count"] == 0).all()
        assert last_rows["settled_cash"].min() == pytest.approx(_ROUND_TRIP_PROCEEDS)

    def test_settled_cash_increases_when_settlement_matures(self) -> None:
        """When a pending settlement matures, the same amount moves into settled_cash."""
        result = _run(
            _build_engine(),
            _build_exec_svc(),
            _ROUND_TRIP_PRICES,
            warmup_count=2,
            settlement_days=1,
        )
        _assert_one_round_trip(result)

        ec = result.equity_curve.reset_index(drop=True)
        maturations = [
            i
            for i in range(1, len(ec))
            if ec.loc[i - 1, "unsettled_cash"] > 0
            and ec.loc[i, "unsettled_cash"] < ec.loc[i - 1, "unsettled_cash"]
        ]
        assert len(maturations) == 1, "one sell must mature exactly once"

        i = maturations[0]
        delta_unsettled = ec.loc[i - 1, "unsettled_cash"] - ec.loc[i, "unsettled_cash"]
        delta_settled = ec.loc[i, "settled_cash"] - ec.loc[i - 1, "settled_cash"]
        assert delta_unsettled == pytest.approx(_ROUND_TRIP_PROCEEDS)
        assert delta_settled == pytest.approx(delta_unsettled)
        assert ec.loc[i, "buying_power"] == pytest.approx(_ROUND_TRIP_PROCEEDS)

    @pytest.mark.parametrize("settlement_days", [1, 2, 3])
    def test_proceeds_stay_unsettled_for_exactly_the_configured_number_of_bars(
        self, settlement_days: int
    ) -> None:
        result = _run(
            _build_engine(),
            _build_exec_svc(),
            _ROUND_TRIP_PRICES,
            warmup_count=2,
            settlement_days=settlement_days,
        )
        _assert_one_round_trip(result)

        ec = result.equity_curve
        assert int((ec["unsettled_cash"] > 0).sum()) == settlement_days
        assert ec["unsettled_cash"].iloc[-1] == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# Buying power excludes unsettled cash
# ---------------------------------------------------------------------------


class TestBuyingPowerExcludesUnsettled:
    def test_buying_power_does_not_include_unsettled_proceeds(self) -> None:
        """At any bar with unsettled_cash > 0, buying_power should not include it."""
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        prices = [100.0, 101.0, 102.0, 103.0, 102.0, 101.0, 100.0, 99.0]
        result = _run(engine, exec_svc, prices, warmup_count=2, settlement_days=2)

        _sell_fills(result)
        assert (result.equity_curve["unsettled_cash"] > 0).any(), "no unsettled bar to check"
        for _, row in result.equity_curve.iterrows():
            if row["unsettled_cash"] > 0:
                # buying_power must NOT count unsettled proceeds
                assert row["buying_power"] <= row["settled_cash"] + 1e-6, (
                    f"buying_power ({row['buying_power']}) exceeds settled_cash "
                    f"({row['settled_cash']}) — unsettled proceeds should be excluded"
                )

    def test_equity_still_includes_unsettled_proceeds(self) -> None:
        """Equity (economic value) should include unsettled proceeds."""
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        prices = [100.0, 101.0, 102.0, 101.0, 100.0, 99.0, 98.0, 97.0]
        result = _run(engine, exec_svc, prices, warmup_count=2, settlement_days=2)

        for _, row in result.equity_curve.iterrows():
            # equity = positions_value + cash (total), cash = settled + unsettled
            expected_equity = row["positions_value"] + row["settled_cash"] + row["unsettled_cash"]
            assert row["equity"] == pytest.approx(expected_equity, abs=1e-4), (
                f"equity ({row['equity']}) != positions_value + settled + unsettled "
                f"({expected_equity})"
            )


# ---------------------------------------------------------------------------
# Reserved cash integration with settlement
# ---------------------------------------------------------------------------


class TestReservedCashWithSettlement:
    def test_reserved_cash_remains_distinct_from_unsettled(self) -> None:
        """reserved_cash and unsettled_cash must not overlap."""
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        prices = [100.0, 101.0, 102.0, 101.0, 100.0, 101.0, 102.0, 103.0]
        result = _run(engine, exec_svc, prices, warmup_count=2, settlement_days=1)

        for _, row in result.equity_curve.iterrows():
            # All three must be non-negative
            assert row["reserved_cash"] >= -1e-6
            assert row["unsettled_cash"] >= -1e-6
            assert row["settled_cash"] >= -1e-6

    def test_buying_power_formula_with_both_reserved_and_unsettled(self) -> None:
        """buying_power = settled_cash - reserved_cash at every bar."""
        engine = _build_engine()
        exec_svc = _build_exec_svc(latency_bars=1)  # creates reservations
        prices = [100.0, 101.0, 102.0, 101.0, 100.0, 101.0, 102.0, 103.0]
        result = _run(engine, exec_svc, prices, warmup_count=2, settlement_days=1)

        for _, row in result.equity_curve.iterrows():
            expected = row["settled_cash"] - row["reserved_cash"]
            assert row["buying_power"] == pytest.approx(expected, abs=1e-4), (
                f"buying_power ({row['buying_power']}) != settled - reserved ({expected})"
            )


# ---------------------------------------------------------------------------
# Multi-sell settlement queue
# ---------------------------------------------------------------------------


class TestMultiSellSettlementQueue:
    def test_multiple_sells_create_independent_settlement_records(self) -> None:
        """Multiple sells within the simulation window should all eventually settle."""
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        # Alternating prices cause multiple buy/sell cycles
        prices = [
            100.0,
            100.0,  # warmup
            100.0,
            99.0,
            100.0,
            99.0,
            100.0,
            99.0,
            100.0,
            99.0,  # alternating
        ]
        result = _run(engine, exec_svc, prices, warmup_count=2, settlement_days=1)

        sells = _sell_fills(result)
        assert len(sells) >= 2, "scenario did not happen: fewer than two sells"

        ec = result.equity_curve
        # Each sell was unsettled for a bar, and never more are pending than were sold.
        assert int((ec["unsettled_cash"] > 0).sum()) >= 2
        assert ec["pending_settlement_count"].max() >= 1
        assert (ec["pending_settlement_count"] <= len(sells)).all()

    def test_total_cash_monotonically_accounts_for_trades(self) -> None:
        """settled_cash + unsettled_cash = cash must hold at every bar regardless
        of how many pending settlements are in the queue."""
        engine = _build_engine()
        exec_svc = _build_exec_svc()
        prices = [100.0, 100.0, 100.0, 99.0, 100.0, 99.0, 100.0, 99.0, 100.0, 99.0]
        result = _run(engine, exec_svc, prices, warmup_count=2, settlement_days=2)

        for _, row in result.equity_curve.iterrows():
            assert row["settled_cash"] + row["unsettled_cash"] == pytest.approx(
                row["cash"], abs=1e-4
            )


# ---------------------------------------------------------------------------
# Deterministic replay
# ---------------------------------------------------------------------------


class TestDeterministicReplay:
    def test_identical_simulation_produces_identical_equity_curve(self) -> None:
        """Running the same simulation twice must yield bit-identical equity curves."""
        prices = [100.0, 100.0, 100.0, 99.0, 98.0, 99.0, 100.0, 101.0, 102.0, 101.0]

        def _make_result() -> SimulationExecutionResult:
            return _run(
                _build_engine(),
                _build_exec_svc(),
                prices,
                warmup_count=2,
                settlement_days=1,
            )

        r1 = _make_result()
        r2 = _make_result()

        assert len(r1.equity_curve) == len(r2.equity_curve)
        for col in [
            "equity",
            "cash",
            "settled_cash",
            "unsettled_cash",
            "reserved_cash",
            "buying_power",
        ]:
            for i, (v1, v2) in enumerate(
                zip(r1.equity_curve[col], r2.equity_curve[col], strict=True)
            ):
                assert v1 == pytest.approx(v2, abs=1e-9), (
                    f"Column '{col}' differs at bar {i}: {v1} vs {v2}"
                )

    def test_different_settlement_days_produce_different_equity_curves(self) -> None:
        """settlement_days=0 and settlement_days=1 should produce different buying_power timelines
        when there are sells."""
        prices = _ROUND_TRIP_PRICES

        r0 = _run(_build_engine(), _build_exec_svc(), prices, warmup_count=2, settlement_days=0)
        r1 = _run(_build_engine(), _build_exec_svc(), prices, warmup_count=2, settlement_days=1)

        _assert_one_round_trip(r0)
        _assert_one_round_trip(r1)

        # With settlement_days=1, there should be at least one bar with unsettled_cash > 0
        has_unsettled = any(row["unsettled_cash"] > 0 for _, row in r1.equity_curve.iterrows())
        assert has_unsettled, "Expected unsettled_cash > 0 with settlement_days=1"

        # With settlement_days=0, no bar should have unsettled_cash > 0
        all_settled = all(row["unsettled_cash"] == 0 for _, row in r0.equity_curve.iterrows())
        assert all_settled, "Expected no unsettled_cash with settlement_days=0"

        # The timelines differ on buying power, and only there: equity is the same.
        assert list(r0.equity_curve["buying_power"]) != list(r1.equity_curve["buying_power"])
        assert list(r0.equity_curve["equity"]) == pytest.approx(list(r1.equity_curve["equity"]))


# ---------------------------------------------------------------------------
# End-of-simulation behavior
# ---------------------------------------------------------------------------


class TestEndOfSimulation:
    def test_simulation_completes_with_pending_settlements(self) -> None:
        """The run ends cleanly while a settlement is still pending at the last bar."""
        result = _run(
            _build_engine(),
            _build_exec_svc(),
            _ROUND_TRIP_ENDING_ON_THE_SELL,
            warmup_count=2,
            settlement_days=2,
        )
        _assert_one_round_trip(result)

        assert len(result.equity_curve) >= 1
        assert result.equity_curve.iloc[-1]["pending_settlement_count"] == 1

    def test_equity_reflects_unsettled_at_last_bar(self) -> None:
        """Even if settlement hasn't matured, the last bar's equity includes the proceeds."""
        result = _run(
            _build_engine(),
            _build_exec_svc(),
            _ROUND_TRIP_ENDING_ON_THE_SELL,
            warmup_count=2,
            settlement_days=2,
        )
        _assert_one_round_trip(result)

        last = result.equity_curve.iloc[-1]
        assert last["unsettled_cash"] == pytest.approx(_ROUND_TRIP_PROCEEDS)
        assert last["settled_cash"] == pytest.approx(0.0)
        assert last["buying_power"] == pytest.approx(0.0)
        assert last["equity"] == pytest.approx(
            last["positions_value"] + last["settled_cash"] + last["unsettled_cash"],
            abs=1e-4,
        )
        assert last["equity"] == pytest.approx(_INITIAL_CASH)


# ---------------------------------------------------------------------------
# SimulationRunConfig settlement_days validation
# ---------------------------------------------------------------------------


class TestSimulationRunConfigSettlementDays:
    def test_settlement_days_defaults_to_zero(self) -> None:
        from datetime import date

        from autonomous_trading_platform.research.config.simulation_run_config import (
            SimulationRunConfig,
        )

        cfg = SimulationRunConfig(
            strategy_id="s1",
            strategy_type="momentum",
            dataset_version="v1",
            random_seed=42,
            price_basis="adjusted",
            symbols=["AAPL"],
            start_date=date(2024, 1, 1),
            end_date=date(2024, 12, 31),
        )
        assert cfg.settlement_days == 0

    def test_settlement_days_one_is_valid(self) -> None:
        from datetime import date

        from autonomous_trading_platform.research.config.simulation_run_config import (
            SimulationRunConfig,
        )

        cfg = SimulationRunConfig(
            strategy_id="s1",
            strategy_type="momentum",
            dataset_version="v1",
            random_seed=42,
            price_basis="adjusted",
            symbols=["AAPL"],
            start_date=date(2024, 1, 1),
            end_date=date(2024, 12, 31),
            settlement_days=1,
        )
        assert cfg.settlement_days == 1

    def test_settlement_days_two_is_valid(self) -> None:
        from datetime import date

        from autonomous_trading_platform.research.config.simulation_run_config import (
            SimulationRunConfig,
        )

        cfg = SimulationRunConfig(
            strategy_id="s1",
            strategy_type="momentum",
            dataset_version="v1",
            random_seed=42,
            price_basis="adjusted",
            symbols=["AAPL"],
            start_date=date(2024, 1, 1),
            end_date=date(2024, 12, 31),
            settlement_days=2,
        )
        assert cfg.settlement_days == 2

    def test_negative_settlement_days_raises(self) -> None:
        from datetime import date

        from pydantic import ValidationError

        from autonomous_trading_platform.research.config.simulation_run_config import (
            SimulationRunConfig,
        )

        with pytest.raises(ValidationError, match="settlement_days"):
            SimulationRunConfig(
                strategy_id="s1",
                strategy_type="momentum",
                dataset_version="v1",
                random_seed=42,
                price_basis="adjusted",
                symbols=["AAPL"],
                start_date=date(2024, 1, 1),
                end_date=date(2024, 12, 31),
                settlement_days=-1,
            )


# ---------------------------------------------------------------------------
# SimulationCacheKey settlement_days
# ---------------------------------------------------------------------------


class TestSimulationCacheKeySettlementDays:
    def test_cache_key_includes_settlement_days(self) -> None:
        from autonomous_trading_platform.research.cache.cache_identity import SimulationCacheKey

        key = SimulationCacheKey(
            config_hash="abc123",
            dataset_version="v1",
            universe_version="v1",
            price_basis="adjusted",
            symbols_hash="sym123",
            start_date="2024-01-01",
            end_date="2024-12-31",
            random_seed=42,
            stage_name="default",
            window_role="default",
            fill_policy="market",
            latency_bars=0,
            cost_model_type="volume_share",
            slippage_config_hash="slp123",
            commission_per_share="0",
            regime_dataset_version="",
            feature_versions_hash="",
            settlement_days=1,
        )
        assert key.settlement_days == 1
        assert "settlement_days" in key.to_dict()
        assert key.to_dict()["settlement_days"] == 1

    def test_different_settlement_days_produce_different_cache_keys(self) -> None:
        from autonomous_trading_platform.research.cache.cache_identity import SimulationCacheKey

        def _key(days: int) -> SimulationCacheKey:
            return SimulationCacheKey(
                config_hash="abc",
                dataset_version="v1",
                universe_version="v1",
                price_basis="adjusted",
                symbols_hash="sym",
                start_date="2024-01-01",
                end_date="2024-12-31",
                random_seed=42,
                stage_name="default",
                window_role="default",
                fill_policy="market",
                latency_bars=0,
                cost_model_type="volume_share",
                slippage_config_hash="slp",
                commission_per_share="0",
                regime_dataset_version="",
                feature_versions_hash="",
                settlement_days=days,
            )

        assert _key(0).key_id != _key(1).key_id
        assert _key(1).key_id != _key(2).key_id

    def test_settlement_days_zero_is_default(self) -> None:
        from autonomous_trading_platform.research.cache.cache_identity import SimulationCacheKey

        key = SimulationCacheKey(
            config_hash="abc",
            dataset_version="v1",
            universe_version="v1",
            price_basis="adjusted",
            symbols_hash="sym",
            start_date="2024-01-01",
            end_date="2024-12-31",
            random_seed=42,
            stage_name="default",
            window_role="default",
            fill_policy="market",
            latency_bars=0,
            cost_model_type="volume_share",
            slippage_config_hash="slp",
            commission_per_share="0",
            regime_dataset_version="",
            feature_versions_hash="",
        )
        assert key.settlement_days == 0
