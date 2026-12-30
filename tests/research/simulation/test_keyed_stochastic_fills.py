"""Random fill decisions keyed per decision (backlog [7.5 #1], research plan R8).

The fill model's random decisions (reject the order, fill it on a touch, fill it in
part) have always been drawn from one stream, in the order the orders are handed in.
Put one more symbol in the run and every order after it gets the draws the order before
it used to get: one symbol's fills depend on which other symbols are in the run.

``stochastic_draw_mode="keyed"`` gives each decision its own draw, from the run's seed,
the order, the bar it is tried on and the kind of decision. The setting is off by
default: ``"positional"`` is the old stream, draw for draw, and the first tests here
hold it there.

The order is named by what it says (strategy, symbol, side, the time it was decided,
its slice), not by its ``intent_id``: the engine builds that id from the run id, and
the run id from the run's list of symbols, so keying on it would bring the other
symbols straight back in.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid5

import pytest

from autonomous_trading_platform.contracts.common.enums import Side
from autonomous_trading_platform.execution.services.cash_ledger_service import CashLedgerService
from autonomous_trading_platform.execution.services.position_ledger_service import (
    PositionLedgerService,
)
from autonomous_trading_platform.research.simulation.models.fill_model import (
    SimulatedFillModelConfig,
    StochasticDrawMode,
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
    UnseededStochasticFillError,
)
from autonomous_trading_platform.research.simulation.services.simulation_cost_model_service import (
    SimulationCostModelConfig,
    SimulationCostModelService,
)
from autonomous_trading_platform.research.simulation.services.simulation_execution_engine import (
    SimulationExecutionEngine,
)
from autonomous_trading_platform.strategy.contexts.strategy_context_builder import (
    StrategyContextBuilder,
)
from autonomous_trading_platform.strategy.implementations.stub_strategy import StubStrategy
from tests.utilities.factories import make_five_minute_bar

_T0 = datetime(2025, 6, 2, 14, 30, tzinfo=UTC)
_RUN = UUID("22222222-0000-0000-0000-000000000001")
_NS = UUID("33333333-0000-0000-0000-000000000000")
_SHARED = ("AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOGL", "TSLA", "AMD")
_QTY = Decimal("1000")


@dataclass
class _Order:
    """The fields of an OrderIntent the fill service reads, and none of its rules."""

    symbol: str
    timestamp: datetime = _T0
    side: Side = Side.BUY
    qty: Decimal = _QTY
    order_type: str = "market"
    limit_price: Decimal | None = None
    strategy_id: str = "s1"
    run_id: UUID = _RUN
    intent_id: UUID | None = None
    metadata: dict | None = None

    def __post_init__(self) -> None:
        if self.intent_id is None:
            self.intent_id = uuid5(_NS, f"{self.run_id}:{self.symbol}:{self.timestamp}")
        self.bar_timestamp = self.timestamp


def _bar(timestamp: datetime = _T0) -> SimpleNamespace:
    return SimpleNamespace(
        timestamp=timestamp,
        open=Decimal("101"),
        high=Decimal("102"),
        low=Decimal("99"),
        close=Decimal("100"),
        volume=10_000_000,
    )


def _cost_service() -> SimulationCostModelService:
    return SimulationCostModelService(
        config=SimulationCostModelConfig(
            commission_per_share=Decimal("0"), min_commission=Decimal("0")
        ),
        slippage_model=SlippageModel(config=SlippageModelConfig(slippage_rate=Decimal("0"))),
    )


def _service(
    mode: str | StochasticDrawMode | None, *, seed: int | None = 42, **settings: object
) -> SimulatedExecutionService:
    if mode is not None:
        settings["stochastic_draw_mode"] = mode
    return SimulatedExecutionService(
        simulation_cost_model_service=_cost_service(),
        fill_model_config=SimulatedFillModelConfig(**settings),  # type: ignore[arg-type]
        rng=random.Random(seed) if seed is not None else None,
    )


def _filled(service: SimulatedExecutionService, orders: list[_Order]) -> dict[str, Decimal]:
    """Symbol -> quantity filled on one bar (a rejected order is absent)."""
    batch = service.fill(
        order_intents=orders,
        bars_at_timestamp={order.symbol: _bar() for order in orders},
    )
    return {fill.symbol: fill.quantity for fill in batch.fills}


def _shared_orders() -> list[_Order]:
    return [_Order(symbol) for symbol in _SHARED]


_BOTH: dict[str, Any] = {"order_rejection_probability": 0.3, "partial_fill_probability": 0.5}


# --- positional: the default, and the old stream draw for draw -------------------


def test_positional_is_the_default() -> None:
    assert SimulatedFillModelConfig().stochastic_draw_mode is StochasticDrawMode.POSITIONAL


@pytest.mark.parametrize("mode", [None, "positional"])
def test_positional_draws_are_the_old_stream_draw_for_draw(mode) -> None:
    # The stream as the service has always read it, written out by hand: for each
    # order in turn one draw for rejection, then one for "in part?", then, if in
    # part, one for the fraction.
    stream = random.Random(42)
    expected: dict[str, Decimal] = {}
    for symbol in _SHARED:
        if stream.random() < 0.3:
            continue
        quantity = _QTY
        if stream.random() < 0.5:
            fraction = stream.uniform(0.10, 0.75)
            quantity = max(
                (_QTY * Decimal(str(fraction))).to_integral_value(rounding=ROUND_DOWN),
                Decimal("1"),
            )
        expected[symbol] = quantity

    assert _filled(_service(mode, **_BOTH), _shared_orders()) == expected
    assert 0 < len(expected) < len(_SHARED)  # some rejected, some not: the settings bite


def test_positional_draws_depend_on_the_other_symbols() -> None:
    # The defect, kept on record: one more symbol at the head of the list and the
    # shared symbols fill differently. This is what the default still does.
    alone = _filled(_service("positional", **_BOTH), _shared_orders())
    with_one_more = _filled(_service("positional", **_BOTH), [_Order("AAA"), *_shared_orders()])
    with_one_more.pop("AAA", None)

    assert with_one_more != alone


# --- keyed ---------------------------------------------------------------------


def test_keyed_draws_do_not_depend_on_the_other_symbols() -> None:
    alone = _filled(_service("keyed", **_BOTH), _shared_orders())

    for extra in ("AAA", "ZZZ"):
        orders = sorted([_Order(extra), *_shared_orders()], key=lambda order: order.symbol)
        with_one_more = _filled(_service("keyed", **_BOTH), orders)
        with_one_more.pop(extra, None)
        assert with_one_more == alone

    fewer = _filled(_service("keyed", **_BOTH), _shared_orders()[3:])
    assert fewer == {symbol: qty for symbol, qty in alone.items() if symbol in _SHARED[3:]}
    assert 0 < len(alone) < len(_SHARED)  # some rejected, some not
    assert len(set(alone.values())) > 1  # some in part


def test_keyed_draws_do_not_depend_on_the_order_of_the_orders() -> None:
    forwards = _filled(_service("keyed", **_BOTH), _shared_orders())
    backwards = _filled(_service("keyed", **_BOTH), _shared_orders()[::-1])

    assert backwards == forwards


def test_keyed_draws_follow_the_seed() -> None:
    first = _filled(_service("keyed", seed=42, **_BOTH), _shared_orders())
    again = _filled(_service("keyed", seed=42, **_BOTH), _shared_orders())
    other = _filled(_service("keyed", seed=43, **_BOTH), _shared_orders())

    assert again == first
    assert other != first


def test_keyed_draws_start_again_at_reset_with_the_same_seed() -> None:
    service = _service("keyed", seed=None, **_BOTH)

    runs = []
    for seed in (42, 42, 43):
        service.reset_for_run(rng=random.Random(seed))
        runs.append(_filled(service, _shared_orders()))

    assert runs[0] == runs[1]
    assert runs[2] != runs[0]


def test_keyed_draws_do_not_depend_on_the_run_id_or_the_intent_id() -> None:
    # The engine's intent id is built from the run id, and the run id from the run's
    # symbols. An order that says the same thing draws the same, whatever its ids.
    here = [_Order(symbol) for symbol in _SHARED]
    elsewhere = [
        _Order(symbol, run_id=UUID("99999999-0000-0000-0000-000000000009")) for symbol in _SHARED
    ]
    assert [o.intent_id for o in here] != [o.intent_id for o in elsewhere]

    assert _filled(_service("keyed", **_BOTH), elsewhere) == _filled(
        _service("keyed", **_BOTH), here
    )


def test_an_order_tried_on_a_later_bar_draws_again() -> None:
    # A carried-forward order is the same order on another bar: a new decision.
    service = _service("keyed", order_rejection_probability=0.5)
    order = _Order("AAPL")

    outcomes = []
    for step in range(40):
        bar = _bar(_T0 + timedelta(minutes=5 * step))
        batch = service.fill(order_intents=[order], bars_at_timestamp={"AAPL": bar})
        outcomes.append(len(batch.fills))

    assert 5 < sum(outcomes) < 35


def test_the_same_decision_asked_twice_gets_the_same_answer() -> None:
    # What "keyed" means, and how it differs from the stream: the draw belongs to
    # the decision, not to the moment it is asked.
    service = _service("keyed", partial_fill_probability=1.0)
    order = _Order("AAPL")

    first = _filled(service, [order])
    second = _filled(service, [order])

    assert second == first
    assert first["AAPL"] < _QTY


def test_orders_decided_at_other_times_or_on_the_other_side_draw_separately() -> None:
    service = _service("keyed", partial_fill_probability=1.0)
    quantities = set()
    for step in range(10):
        decided = _T0 - timedelta(minutes=5 * step)
        for side in (Side.BUY, Side.SELL):
            quantities.add(_filled(service, [_Order("AAPL", timestamp=decided, side=side)])["AAPL"])

    assert len(quantities) > 15  # 20 decisions, 20 draws (a tie or two by rounding)


def test_slices_of_one_parent_order_draw_separately() -> None:
    # An execution policy cuts a parent order into slices that say the same thing
    # but for their slice number.
    service = _service("keyed", partial_fill_probability=1.0)
    quantities = {
        _filled(service, [_Order("AAPL", metadata={"slice_index": index})])["AAPL"]
        for index in range(10)
    }

    assert len(quantities) > 7


def test_an_order_with_no_strategy_or_time_is_keyed_by_its_intent_id() -> None:
    # The simulated broker's stand-in for an order carries an id and little else.
    def bare(intent_id: UUID) -> SimpleNamespace:
        return SimpleNamespace(
            intent_id=intent_id,
            run_id=_RUN,
            symbol="AAPL",
            side="buy",
            qty=_QTY,
            order_type="market",
            limit_price=None,
        )

    service = _service("keyed", partial_fill_probability=1.0)
    ids = [uuid5(_NS, f"order-{n}") for n in range(10)]
    by_id = {
        intent_id: _filled(service, [bare(intent_id)])["AAPL"]  # type: ignore[list-item]
        for intent_id in ids
    }

    assert len(set(by_id.values())) > 7
    assert _filled(service, [bare(ids[3])])["AAPL"] == by_id[ids[3]]  # type: ignore[list-item]


def test_the_kinds_of_decision_on_one_order_are_drawn_separately() -> None:
    # Rejection and "in part" at 0.5 each: were they one draw, an order that got
    # past rejection (draw >= 0.5) could never be filled in part (draw < 0.5).
    service = _service("keyed", order_rejection_probability=0.5, partial_fill_probability=0.5)
    orders = [_Order(f"S{n:03d}") for n in range(200)]

    filled = _filled(service, orders)
    in_part = sum(1 for quantity in filled.values() if quantity < _QTY)

    assert 70 < len(filled) < 130
    assert 0.3 * len(filled) < in_part < 0.7 * len(filled)


@pytest.mark.parametrize("probability", [0.1, 0.5, 0.9])
def test_keyed_draws_come_out_at_the_probability_asked_for(probability) -> None:
    service = _service("keyed", order_rejection_probability=probability)
    orders = [_Order(f"S{n:04d}") for n in range(4000)]

    rejected = 1 - len(_filled(service, orders)) / len(orders)

    assert rejected == pytest.approx(probability, abs=0.03)


def test_a_touch_on_a_limit_order_is_keyed_too() -> None:
    # Opens above the buy limit and trades down to it: an intrabar touch.
    def limits(symbols) -> list[_Order]:
        return [
            _Order(symbol, order_type="limit", limit_price=Decimal("100")) for symbol in symbols
        ]

    settings: dict[str, Any] = {
        "fill_probability_on_touch": 0.5,
        "expire_unfilled_limit_orders": True,
    }
    alone = _filled(_service("keyed", **settings), limits(_SHARED))
    with_one_more = _filled(_service("keyed", **settings), limits(("AAA", *_SHARED)))
    with_one_more.pop("AAA", None)

    assert with_one_more == alone
    assert 0 < len(alone) < len(_SHARED)


def test_keyed_mode_is_refused_without_a_seeded_generator_too() -> None:
    service = _service("keyed", seed=None, **_BOTH)

    with pytest.raises(UnseededStochasticFillError):
        _filled(service, _shared_orders())


def test_keyed_mode_draws_nothing_when_no_random_setting_is_on() -> None:
    generator = random.Random(42)
    state = generator.getstate()
    service = SimulatedExecutionService(
        simulation_cost_model_service=_cost_service(),
        fill_model_config=SimulatedFillModelConfig(stochastic_draw_mode="keyed"),  # type: ignore[arg-type]
        rng=generator,
    )

    assert _filled(service, _shared_orders()) == dict.fromkeys(_SHARED, _QTY)
    assert generator.getstate() == state


def test_the_setting_takes_its_two_names_and_nothing_else() -> None:
    assert (
        SimulatedFillModelConfig(stochastic_draw_mode="keyed").stochastic_draw_mode  # type: ignore[arg-type]
        is StochasticDrawMode.KEYED
    )
    with pytest.raises(ValueError, match="stochastic_draw_mode"):
        SimulatedFillModelConfig(stochastic_draw_mode="per_symbol")  # type: ignore[arg-type]


def test_a_saved_run_is_matched_on_how_its_draws_were_made() -> None:
    # The settings that go into the fingerprint a completed run is read back by
    # (completed_run_reuse): a run drawn one way never answers for the other.
    positional = _service("positional", **_BOTH).fill_settings_summary
    keyed = _service("keyed", **_BOTH).fill_settings_summary

    assert positional["stochastic_draw_mode"] == "positional"
    assert keyed["stochastic_draw_mode"] == "keyed"
    assert keyed["order_rejection_probability"] == 0.3
    assert keyed["partial_fill_probability"] == 0.5
    assert json.loads(json.dumps(keyed)) == keyed  # plain values only


# --- through the engine, on its own OrderIntents ------------------------------


def _engine_trades(mode: str, seed: int) -> list[tuple]:
    symbol = "AAPL"
    # Rising all the way, so the stub strategy only ever buys: the engine's own
    # OrderIntents, rejected, filled in part and carried to the next bar.
    prices = [100.0 + 0.05 * step for step in range(60)]
    times = [_T0 + timedelta(minutes=5 * step) for step in range(len(prices))]
    bars = [
        make_five_minute_bar(
            timestamp=ts,
            symbol=symbol,
            open_price=str(price),
            high_price=str(price),
            low_price=str(price),
            close_price=str(price),
            volume=1_000_000,
        )
        for ts, price in zip(times, prices, strict=True)
    ]
    window = SimpleNamespace(
        symbols=[symbol],
        timeline=times,
        bars_by_symbol={symbol: bars},
        bars_by_timestamp={ts: {symbol: bar} for ts, bar in zip(times, bars, strict=True)},
        warmup_timestamps=set(),
        is_warmup=lambda ts: False,
    )
    engine = SimulationExecutionEngine(
        cash_ledger_service=CashLedgerService(),
        position_ledger_service=PositionLedgerService(),
        lookahead_guard_service=LookaheadGuardService(),
        position_sizer=SimplePositionSizer(total_capital=100_000.0, universe_size=1),
    )
    result = engine.execute(
        run_id=_RUN,
        strategy=StubStrategy(strategy_id="keyed_stub", price_change_threshold=0.0),
        window=window,
        context_builder=StrategyContextBuilder(
            market_bar_reader=None,  # type: ignore[arg-type]
            bars_dataset=None,  # type: ignore[arg-type]
            lookback_bars=2,
        ),
        simulated_execution_service=_service(
            mode,
            seed=seed,
            order_rejection_probability=0.3,
            partial_fill_probability=0.9,
        ),
        initial_cash=100_000.0,
    )
    return [
        (row["timestamp"], str(row["side"]), row["quantity"])
        for row in result.trade_logs.to_dict("records")
    ]


def test_a_keyed_run_through_the_engine_replays_and_follows_its_seed() -> None:
    first = _engine_trades("keyed", seed=8)
    again = _engine_trades("keyed", seed=8)
    other = _engine_trades("keyed", seed=9)

    assert len(first) > 5
    assert again == first
    assert other != first
