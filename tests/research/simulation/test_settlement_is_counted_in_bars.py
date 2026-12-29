"""The simulator's settlement delay is a count of bars, and is named so
(backlog [7.10 #8], research plan R8).

The setting was called ``settlement_days`` and its comment read "1 = T+1". The engine
adds it to a bar index: on five-minute bars "1" held a sale's proceeds back for five
minutes, not for a day. It is 0 in every research run, so no result was affected; the
name was a trap for whoever switched it on.

It is now ``settlement_bars`` everywhere in research. The count is applied as before,
so every number in ``test_settlement_simulation.py`` stands. A delay in real days
(proceeds usable at the open N sessions later) is not built: see the note in
``SimulationRunConfig``.
"""

from __future__ import annotations

import dataclasses
import inspect
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from pydantic import ValidationError

from autonomous_trading_platform.contracts.common.enums import PriceBasis
from autonomous_trading_platform.execution.clients.simulated_broker_client import (
    build_platform_execution_service,
)
from autonomous_trading_platform.execution.services.cash_ledger_service import CashLedgerService
from autonomous_trading_platform.execution.services.position_ledger_service import (
    PositionLedgerService,
)
from autonomous_trading_platform.research.cache.cache_identity import SimulationCacheKey
from autonomous_trading_platform.research.config.simulation_run_config import SimulationRunConfig
from autonomous_trading_platform.research.simulation.services.lookahead_guard_service import (
    LookaheadGuardService,
)
from autonomous_trading_platform.research.simulation.services.simple_position_sizer import (
    SimplePositionSizer,
)
from autonomous_trading_platform.research.simulation.services.simulation_execution_engine import (
    SimulationExecutionEngine,
)
from autonomous_trading_platform.research.simulation.simulation_runner import SimulationRunRequest
from autonomous_trading_platform.strategy.contexts.strategy_context_builder import (
    StrategyContextBuilder,
)
from autonomous_trading_platform.strategy.implementations.stub_strategy import StubStrategy
from tests.utilities.factories import make_five_minute_bar

_SYMBOL = "AAPL"
_T0 = datetime(2025, 6, 2, 14, 30, tzinfo=UTC)
_FIVE_MINUTES = timedelta(minutes=5)


def _config(**settings: object) -> SimulationRunConfig:
    return SimulationRunConfig(
        strategy_id="s1",
        strategy_type="momentum",
        dataset_version="v1",
        random_seed=42,
        price_basis="adjusted",
        symbols=[_SYMBOL],
        start_date=date(2024, 1, 1),
        end_date=date(2024, 12, 31),
        **settings,
    )


def _held_back_for(settlement_bars: int) -> timedelta:
    """How long the proceeds of the run's closing sale stay unsettled, by the clock
    of the bars: rises (the stub buys), then falls once (it sells), then flat."""
    prices = [100.0, 101.0, 102.0, 103.0, 102.0] + [102.0] * 12
    times = [_T0 + _FIVE_MINUTES * step for step in range(len(prices))]
    bars = [
        make_five_minute_bar(
            timestamp=ts,
            symbol=_SYMBOL,
            open_price=str(price),
            high_price=str(price),
            low_price=str(price),
            close_price=str(price),
            volume=10_000_000,
        )
        for ts, price in zip(times, prices, strict=True)
    ]
    warmup = set(times[:2])
    window = SimpleNamespace(
        symbols=[_SYMBOL],
        timeline=times,
        bars_by_symbol={_SYMBOL: bars},
        bars_by_timestamp={ts: {_SYMBOL: bar} for ts, bar in zip(times, bars, strict=True)},
        warmup_timestamps=warmup,
        is_warmup=lambda ts: ts in warmup,
    )
    engine = SimulationExecutionEngine(
        cash_ledger_service=CashLedgerService(),
        position_ledger_service=PositionLedgerService(),
        lookahead_guard_service=LookaheadGuardService(),
        position_sizer=SimplePositionSizer(total_capital=10_000.0, universe_size=1),
    )
    result = engine.execute(
        run_id=UUID("00000000-0000-0000-0000-000000007108"),
        strategy=StubStrategy(strategy_id="stub", price_change_threshold=0.0),
        window=window,
        context_builder=StrategyContextBuilder(
            market_bar_reader=None,  # type: ignore[arg-type]
            bars_dataset=None,  # type: ignore[arg-type]
            lookback_bars=2,
        ),
        simulated_execution_service=build_platform_execution_service(
            max_volume_participation_rate=None
        ),
        initial_cash=10_000.0,
        settlement_bars=settlement_bars,
    )
    unsettled = [
        row["timestamp"] for row in result.equity_curve.to_dict("records") if row["unsettled_cash"]
    ]
    assert unsettled, "the run sold nothing: the fixture is wrong"
    # From the bar of the last sale (the position closed on the fall) to the first
    # bar on which nothing is unsettled any more.
    sales = [
        row["timestamp"]
        for row in result.trade_logs.to_dict("records")
        if str(row["side"]).lower().endswith("sell")
    ]
    delay: timedelta = (unsettled[-1] + _FIVE_MINUTES) - sales[-1]
    return delay


@pytest.mark.parametrize("bars", [1, 3, 6])
def test_proceeds_are_held_back_for_that_many_bars_not_days(bars: int) -> None:
    assert _held_back_for(bars) == bars * _FIVE_MINUTES


def test_zero_bars_settles_at_once() -> None:
    with pytest.raises(AssertionError, match="sold nothing"):
        # No bar ever shows unsettled cash: the helper's own check is what trips.
        _held_back_for(0)


def test_the_request_the_engine_and_the_cache_key_say_bars() -> None:
    request_fields = {field.name for field in dataclasses.fields(SimulationRunRequest)}
    engine_parameters = set(inspect.signature(SimulationExecutionEngine.execute).parameters)
    key_fields = {field.name for field in dataclasses.fields(SimulationCacheKey)}

    config_fields = set(SimulationRunConfig.model_fields)

    for names in (request_fields, engine_parameters, key_fields, config_fields):
        assert "settlement_bars" in names
        assert "settlement_days" not in names


def test_a_request_under_the_old_name_is_refused() -> None:
    with pytest.raises(TypeError, match="settlement_days"):
        SimulationRunRequest(  # type: ignore[call-arg]
            strategy_id="s1",
            strategy_config={"type": "momentum", "parameters": {}},
            dataset_version="v1",
            random_seed=1,
            price_basis=PriceBasis.RAW,
            symbols=[_SYMBOL],
            start_date=date(2024, 1, 2),
            end_date=date(2024, 3, 28),
            settlement_days=1,
        )


def test_a_run_config_takes_bars() -> None:
    assert _config().settlement_bars == 0
    assert _config(settlement_bars=78).settlement_bars == 78
    with pytest.raises(ValidationError, match="settlement_bars"):
        _config(settlement_bars=-1)


def test_a_run_config_under_the_old_name_is_refused_and_told_why() -> None:
    # Pydantic drops a field it does not know. Dropped in silence, "settlement_days: 1"
    # in a config would switch settlement off without a word.
    with pytest.raises(ValidationError) as refused:
        _config(settlement_days=1)

    message = str(refused.value)
    assert "settlement_bars" in message
    assert "bars" in message and "not days" in message


def test_the_old_name_at_zero_meant_no_delay_and_still_loads() -> None:
    # A stored config that says "settlement_days: 0" asked for nothing.
    assert _config(settlement_days=0).settlement_bars == 0
    assert _config(settlement_days=None).settlement_bars == 0


def test_both_names_at_once_are_refused() -> None:
    with pytest.raises(ValidationError, match="settlement_bars"):
        _config(settlement_days=0, settlement_bars=1)


def test_the_cache_key_carries_the_bar_count_under_its_new_name() -> None:
    def key(bars: int) -> SimulationCacheKey:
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
            settlement_bars=bars,
        )

    assert key(1).to_dict()["settlement_bars"] == 1
    assert "settlement_days" not in key(1).to_dict()
    assert key(0).key_id != key(1).key_id


def test_the_cash_ledger_keeps_its_argument() -> None:
    # execution/'s ledger only asks whether proceeds are delayed at all; its argument
    # is not part of this rename. The engine hands it the bar count under that name.
    assert "settlement_days" in inspect.signature(CashLedgerService.apply_fill).parameters
