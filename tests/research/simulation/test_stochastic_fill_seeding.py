"""A random fill setting needs a seeded generator (backlog [7.5 #2], research plan R8).

Three settings of the fill model draw random numbers: ``partial_fill_probability``,
``order_rejection_probability`` and ``fill_probability_on_touch``. Before this change a
service built without a generator made its own, seeded from the clock, so a run with
one of the three switched on and no seed handed in gave different fills every time and
said nothing. And ``reset_for_run()`` with no generator kept the previous run's
generator, part-way through its stream, so a second run started where the first ended.

Now: no seeded generator, no random fill. The service raises before it fills anything.
With every random setting off (the platform's fill model) no generator is needed and
nothing here applies.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID

import pytest

from autonomous_trading_platform.contracts.common.enums import Side
from autonomous_trading_platform.execution.clients.simulated_broker_client import (
    build_platform_execution_service,
)
from autonomous_trading_platform.research.simulation.models.fill_model import (
    SimulatedFillModelConfig,
)
from autonomous_trading_platform.research.simulation.models.slippage_model import (
    SlippageModel,
    SlippageModelConfig,
)
from autonomous_trading_platform.research.simulation.services.simulated_execution_service import (
    SimulatedExecutionService,
    UnseededStochasticFillError,
)
from autonomous_trading_platform.research.simulation.services.simulation_cost_model_service import (
    SimulationCostModelConfig,
    SimulationCostModelService,
)

_TS = datetime(2025, 6, 2, 14, 30, tzinfo=UTC)
_SYMBOL = "AAPL"


def _service(
    *, rng: random.Random | None = None, **fill_settings: object
) -> SimulatedExecutionService:
    return SimulatedExecutionService(
        simulation_cost_model_service=SimulationCostModelService(
            config=SimulationCostModelConfig(
                commission_per_share=Decimal("0"), min_commission=Decimal("0")
            ),
            slippage_model=SlippageModel(config=SlippageModelConfig(slippage_rate=Decimal("0"))),
        ),
        fill_model_config=SimulatedFillModelConfig(**fill_settings),  # type: ignore[arg-type]
        rng=rng,
    )


def _bar() -> SimpleNamespace:
    return SimpleNamespace(
        timestamp=_TS,
        open=Decimal("101"),
        high=Decimal("102"),
        low=Decimal("99"),
        close=Decimal("100"),
        volume=1_000_000,
    )


def _market_intent() -> SimpleNamespace:
    return SimpleNamespace(
        intent_id=UUID("11111111-0000-0000-0000-000000000001"),
        run_id=UUID("22222222-0000-0000-0000-000000000001"),
        strategy_id="s1",
        symbol=_SYMBOL,
        side=Side.BUY,
        qty=Decimal("1000"),
        order_type="market",
        limit_price=None,
        timestamp=_TS,
    )


def _limit_intent() -> SimpleNamespace:
    # Opens above the limit and trades down to it: an intrabar touch, the one case
    # that asks fill_probability_on_touch.
    intent = _market_intent()
    intent.order_type = "limit"
    intent.limit_price = Decimal("100")
    return intent


def _fill(service: SimulatedExecutionService, intent: SimpleNamespace):
    return service.fill(order_intents=[intent], bars_at_timestamp={_SYMBOL: _bar()})


@pytest.mark.parametrize(
    ("setting", "intent"),
    [
        pytest.param({"partial_fill_probability": 0.5}, _market_intent(), id="partial_fill"),
        pytest.param({"order_rejection_probability": 0.5}, _market_intent(), id="rejection"),
        pytest.param({"fill_probability_on_touch": 0.5}, _limit_intent(), id="touch"),
        # A certain outcome is still a random setting: it is refused all the same,
        # so that nobody learns the rule from the one value where it did not bite.
        pytest.param({"order_rejection_probability": 1.0}, _market_intent(), id="certain"),
    ],
)
def test_a_random_fill_setting_with_no_seeded_generator_is_refused(setting, intent) -> None:
    service = _service(**setting)

    with pytest.raises(UnseededStochasticFillError, match="seeded"):
        _fill(service, intent)


def test_the_refusal_names_the_settings_that_are_on() -> None:
    service = _service(partial_fill_probability=0.5, order_rejection_probability=0.1)

    with pytest.raises(UnseededStochasticFillError) as refused:
        _fill(service, _market_intent())

    assert "partial_fill_probability" in str(refused.value)
    assert "order_rejection_probability" in str(refused.value)
    assert "fill_probability_on_touch" not in str(refused.value)


def test_nothing_is_filled_before_the_refusal() -> None:
    # The whole pass is refused before its first order: no order of a run that
    # cannot be replayed is filled, and no fill number is used up.
    service = _service(partial_fill_probability=0.5)
    first, second = _market_intent(), _market_intent()
    second.intent_id = UUID("11111111-0000-0000-0000-000000000002")

    with pytest.raises(UnseededStochasticFillError):
        service.fill(order_intents=[first, second], bars_at_timestamp={_SYMBOL: _bar()})

    # The fill counter did not move: the next seeded run numbers its fills from 1.
    service.reset_for_run(rng=random.Random(7))
    seeded = _service(rng=random.Random(7), partial_fill_probability=0.5)
    assert _fill(service, first).fills[0].fill_id == _fill(seeded, first).fills[0].fill_id


def test_a_seeded_generator_is_accepted_at_construction_and_at_reset() -> None:
    at_construction = _service(rng=random.Random(7), partial_fill_probability=0.5)
    at_reset = _service(partial_fill_probability=0.5)
    at_reset.reset_for_run(rng=random.Random(7))

    first = _fill(at_construction, _market_intent())
    second = _fill(at_reset, _market_intent())

    assert [f.quantity for f in first.fills] == [f.quantity for f in second.fills]


def test_reset_for_run_without_a_generator_does_not_keep_the_last_runs() -> None:
    # Before: reset_for_run() left the first run's generator in place, part-way
    # through its stream, and the second run drew on from there.
    service = _service(rng=random.Random(7), partial_fill_probability=0.5)
    _fill(service, _market_intent())

    service.reset_for_run()

    with pytest.raises(UnseededStochasticFillError):
        _fill(service, _market_intent())


def test_two_runs_reset_with_the_same_seed_fill_the_same() -> None:
    service = _service(partial_fill_probability=0.5)

    runs = []
    for _ in range(2):
        service.reset_for_run(rng=random.Random(11))
        runs.append([_fill(service, _market_intent()).fills[0].quantity for _ in range(20)])

    assert runs[0] == runs[1]
    assert len(set(runs[0])) > 1  # the setting is on: quantities do vary


def test_with_no_random_setting_no_generator_is_needed() -> None:
    service = _service()

    batch = _fill(service, _market_intent())
    service.reset_for_run()
    again = _fill(service, _market_intent())

    assert [f.quantity for f in batch.fills] == [Decimal("1000")]
    assert [f.quantity for f in again.fills] == [Decimal("1000")]


def test_the_platform_fill_model_has_no_random_setting_and_needs_no_generator() -> None:
    # The service research runs, the simulated broker and shadow fills all build.
    service = build_platform_execution_service()

    assert service.fill_model_config.partial_fill_probability is None
    assert service.fill_model_config.order_rejection_probability is None
    assert service.fill_model_config.fill_probability_on_touch is None

    batch = _fill(service, _market_intent())
    assert [f.quantity for f in batch.fills] == [Decimal("1000")]
