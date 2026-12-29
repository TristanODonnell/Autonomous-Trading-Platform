from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import cast
from uuid import UUID

import pytest

from autonomous_trading_platform.config.settings import Settings
from autonomous_trading_platform.contracts.common.enums import Side
from autonomous_trading_platform.safety.errors import (
    OrdersPerBarLimitExceededError,
    OrdersPerHourLimitExceededError,
    RepeatedOrderInBarError,
)
from autonomous_trading_platform.safety.services.order_throttle_service import (
    OrderThrottleService,
)
from tests.utilities.factories import make_order_intent


class FakeOrderActivityReader:
    def __init__(
        self,
        *,
        idempotency_exists: bool = False,
        orders_this_hour: int = 0,
        orders_this_bar: int = 0,
        repeated_in_bar: bool = False,
    ) -> None:
        self._idempotency_exists = idempotency_exists
        self._orders_this_hour = orders_this_hour
        self._orders_this_bar = orders_this_bar
        self._repeated_in_bar = repeated_in_bar
        self.calls: list[tuple[str, dict[str, object]]] = []

    def idempotency_key_exists(self, idempotency_key: str) -> bool:
        return self._idempotency_exists

    def count_orders_between(
        self, start: datetime, end: datetime, *, exclude_run_ids: Collection[UUID] = ()
    ) -> int:
        self.calls.append(("count_orders_between", {"exclude_run_ids": set(exclude_run_ids)}))
        return self._orders_this_hour

    def count_orders_for_bar(
        self, bar_timestamp: datetime, *, exclude_run_ids: Collection[UUID] = ()
    ) -> int:
        self.calls.append(("count_orders_for_bar", {"exclude_run_ids": set(exclude_run_ids)}))
        return self._orders_this_bar

    def has_matching_order_in_bar(
        self,
        *,
        symbol: str,
        side: Side,
        bar_timestamp: datetime,
        strategy_id: str | None = None,
        exclude_run_ids: Collection[UUID] = (),
    ) -> bool:
        self.calls.append(
            (
                "has_matching_order_in_bar",
                {"strategy_id": strategy_id, "exclude_run_ids": set(exclude_run_ids)},
            )
        )
        return self._repeated_in_bar


class TimestampAwareOrderActivityReader:
    def __init__(
        self,
        *,
        hourly_count: int = 0,
        per_bar_counts: dict[datetime, int] | None = None,
        repeated_orders_by_bar: dict[tuple[str, Side, datetime], bool] | None = None,
    ) -> None:
        self._hourly_count = hourly_count
        self._per_bar_counts = per_bar_counts or {}
        self._repeated_orders_by_bar = repeated_orders_by_bar or {}

    def count_orders_between(
        self, start: datetime, end: datetime, *, exclude_run_ids: Collection[UUID] = ()
    ) -> int:
        return self._hourly_count

    def count_orders_for_bar(
        self, bar_timestamp: datetime, *, exclude_run_ids: Collection[UUID] = ()
    ) -> int:
        return self._per_bar_counts.get(bar_timestamp, 0)

    def has_matching_order_in_bar(
        self,
        *,
        symbol: str,
        side: Side,
        bar_timestamp: datetime,
        strategy_id: str | None = None,
        exclude_run_ids: Collection[UUID] = (),
    ) -> bool:
        return self._repeated_orders_by_bar.get((symbol, side, bar_timestamp), False)


class RunAwareOrderActivityReader:
    """Accepted orders per run, as the database-backed reader sees them."""

    def __init__(self, accepted_by_run: dict[UUID, int]) -> None:
        self.accepted_by_run = accepted_by_run

    def _count(self, exclude_run_ids: Collection[UUID]) -> int:
        return sum(
            count for run, count in self.accepted_by_run.items() if run not in exclude_run_ids
        )

    def count_orders_between(
        self, start: datetime, end: datetime, *, exclude_run_ids: Collection[UUID] = ()
    ) -> int:
        return self._count(exclude_run_ids)

    def count_orders_for_bar(
        self, bar_timestamp: datetime, *, exclude_run_ids: Collection[UUID] = ()
    ) -> int:
        return self._count(exclude_run_ids)

    def has_matching_order_in_bar(self, **_kwargs: object) -> bool:
        return False


class FakePositionReader:
    def __init__(self, positions: dict[str, float] | None = None, *, fails: bool = False) -> None:
        self._positions = positions or {}
        self._fails = fails

    def get_position_qty(self, symbol: str) -> float:
        if self._fails:
            raise RuntimeError("positions unavailable")
        return self._positions.get(symbol.upper(), 0.0)


def _settings(
    *,
    max_orders_per_hour: int = 5,
    max_orders_per_bar: int = 1,
    block_repeat_orders_same_bar: bool = True,
) -> Settings:
    return cast(
        Settings,
        cast(
            object,
            SimpleNamespace(
                max_orders_per_hour=max_orders_per_hour,
                max_orders_per_bar=max_orders_per_bar,
                block_repeat_orders_same_bar=block_repeat_orders_same_bar,
            ),
        ),
    )


def _order_intent(
    *,
    symbol: str = "AAPL",
    side: Side = Side.BUY,
    idempotency_key: str = "abc-123",
    bar_timestamp: datetime | None = None,
):
    effective_bar_timestamp = bar_timestamp or datetime(2025, 1, 1, 15, 30, tzinfo=UTC)
    return make_order_intent(
        symbol=symbol,
        side=side,
        idempotency_key=idempotency_key,
        bar_timestamp=effective_bar_timestamp,
        timestamp=effective_bar_timestamp,
    )


def test_order_throttle_allows_order_when_within_limits() -> None:
    bar_timestamp = datetime(2025, 1, 1, 15, 30, tzinfo=UTC)

    service = OrderThrottleService(
        settings=_settings(),
        order_activity_reader=FakeOrderActivityReader(),
    )

    service.assert_order_allowed_for_submission(
        order_intent=_order_intent(bar_timestamp=bar_timestamp),
        now=bar_timestamp,
        bar_timestamp=bar_timestamp,
    )


def test_order_throttle_blocks_when_hourly_limit_reached() -> None:
    bar_timestamp = datetime(2025, 1, 1, 15, 30, tzinfo=UTC)

    service = OrderThrottleService(
        settings=_settings(max_orders_per_hour=5),
        order_activity_reader=FakeOrderActivityReader(orders_this_hour=5),
    )

    with pytest.raises(OrdersPerHourLimitExceededError, match="trailing hour"):
        service.assert_order_allowed_for_submission(
            order_intent=_order_intent(bar_timestamp=bar_timestamp),
            now=bar_timestamp,
            bar_timestamp=bar_timestamp,
        )


def test_order_throttle_blocks_when_bar_limit_reached() -> None:
    bar_timestamp = datetime(2025, 1, 1, 15, 30, tzinfo=UTC)

    service = OrderThrottleService(
        settings=_settings(max_orders_per_bar=1),
        order_activity_reader=FakeOrderActivityReader(orders_this_bar=1),
    )

    with pytest.raises(OrdersPerBarLimitExceededError, match="reached limit"):
        service.assert_order_allowed_for_submission(
            order_intent=_order_intent(bar_timestamp=bar_timestamp),
            now=bar_timestamp,
            bar_timestamp=bar_timestamp,
        )


def test_order_throttle_blocks_repeated_order_in_same_bar_when_enabled() -> None:
    bar_timestamp = datetime(2025, 1, 1, 15, 30, tzinfo=UTC)

    service = OrderThrottleService(
        settings=_settings(block_repeat_orders_same_bar=True, max_orders_per_bar=5),
        order_activity_reader=FakeOrderActivityReader(repeated_in_bar=True),
    )

    with pytest.raises(RepeatedOrderInBarError, match="Repeated order blocked"):
        service.assert_order_allowed_for_submission(
            order_intent=_order_intent(
                symbol="AAPL",
                side=Side.BUY,
                bar_timestamp=bar_timestamp,
            ),
            now=bar_timestamp,
            bar_timestamp=bar_timestamp,
        )


def test_order_throttle_allows_repeated_order_when_same_bar_blocking_disabled() -> None:
    bar_timestamp = datetime(2025, 1, 1, 15, 30, tzinfo=UTC)

    service = OrderThrottleService(
        settings=_settings(block_repeat_orders_same_bar=False, max_orders_per_bar=5),
        order_activity_reader=FakeOrderActivityReader(repeated_in_bar=True),
    )

    service.assert_order_allowed_for_submission(
        order_intent=_order_intent(
            symbol="AAPL",
            side=Side.BUY,
            bar_timestamp=bar_timestamp,
        ),
        now=bar_timestamp,
        bar_timestamp=bar_timestamp,
    )


def test_order_throttle_resets_per_bar_limit_when_crossing_into_new_bar() -> None:
    first_bar = datetime(2025, 1, 1, 15, 30, tzinfo=UTC)
    second_bar = first_bar + timedelta(minutes=5)

    reader = TimestampAwareOrderActivityReader(
        per_bar_counts={
            first_bar: 1,
            second_bar: 0,
        }
    )
    service = OrderThrottleService(
        settings=_settings(max_orders_per_bar=1),
        order_activity_reader=reader,
    )

    with pytest.raises(OrdersPerBarLimitExceededError):
        service.assert_order_allowed_for_submission(
            order_intent=_order_intent(bar_timestamp=first_bar),
            now=first_bar,
            bar_timestamp=first_bar,
        )

    service.assert_order_allowed_for_submission(
        order_intent=_order_intent(bar_timestamp=second_bar),
        now=second_bar,
        bar_timestamp=second_bar,
    )


def test_order_throttle_repeat_prevention_is_scoped_to_current_bar() -> None:
    first_bar = datetime(2025, 1, 1, 15, 30, tzinfo=UTC)
    second_bar = first_bar + timedelta(minutes=5)

    reader = TimestampAwareOrderActivityReader(
        repeated_orders_by_bar={
            ("AAPL", Side.BUY, first_bar): True,
            ("AAPL", Side.BUY, second_bar): False,
        }
    )
    service = OrderThrottleService(
        settings=_settings(block_repeat_orders_same_bar=True, max_orders_per_bar=5),
        order_activity_reader=reader,
    )

    with pytest.raises(RepeatedOrderInBarError):
        service.assert_order_allowed_for_submission(
            order_intent=_order_intent(
                symbol="AAPL",
                side=Side.BUY,
                bar_timestamp=first_bar,
            ),
            now=first_bar,
            bar_timestamp=first_bar,
        )

    service.assert_order_allowed_for_submission(
        order_intent=_order_intent(
            symbol="AAPL",
            side=Side.BUY,
            bar_timestamp=second_bar,
        ),
        now=second_bar,
        bar_timestamp=second_bar,
    )


def test_order_throttle_prevents_race_condition_for_shared_concurrent_submissions() -> None:

    shared_bar = datetime(2025, 1, 1, 15, 30, tzinfo=UTC)

    reader = TimestampAwareOrderActivityReader(
        hourly_count=3,
        per_bar_counts={shared_bar: 0},
    )
    service = OrderThrottleService(
        settings=_settings(max_orders_per_hour=5, max_orders_per_bar=1),
        order_activity_reader=reader,
    )

    strategy_alpha_order = _order_intent(
        symbol="AAPL",
        side=Side.BUY,
        idempotency_key="alpha-order",
        bar_timestamp=shared_bar,
    )
    strategy_beta_order = _order_intent(
        symbol="AAPL",
        side=Side.BUY,
        idempotency_key="beta-order",
        bar_timestamp=shared_bar,
    )

    service.assert_order_allowed_for_submission(
        order_intent=strategy_alpha_order,
        now=shared_bar,
        bar_timestamp=shared_bar,
    )

    with pytest.raises(
        OrdersPerBarLimitExceededError,
        match="reached limit",
    ):
        service.assert_order_allowed_for_submission(
            order_intent=strategy_beta_order,
            now=shared_bar,
            bar_timestamp=shared_bar,
        )


def test_order_throttle_blocks_same_strategy_repeating_symbol_side_in_bar() -> None:
    bar_timestamp = datetime(2025, 1, 1, 15, 30, tzinfo=UTC)
    service = OrderThrottleService(
        settings=_settings(block_repeat_orders_same_bar=True, max_orders_per_bar=5),
        order_activity_reader=FakeOrderActivityReader(),
    )
    intent = make_order_intent(strategy_id="alpha", bar_timestamp=bar_timestamp)

    service.assert_order_allowed_for_submission(
        order_intent=intent, now=bar_timestamp, bar_timestamp=bar_timestamp
    )
    with pytest.raises(RepeatedOrderInBarError):
        service.assert_order_allowed_for_submission(
            order_intent=make_order_intent(
                strategy_id="alpha", idempotency_key="other", bar_timestamp=bar_timestamp
            ),
            now=bar_timestamp,
            bar_timestamp=bar_timestamp,
        )


def test_order_throttle_allows_different_strategies_same_symbol_side_in_bar() -> None:
    bar_timestamp = datetime(2025, 1, 1, 15, 30, tzinfo=UTC)
    service = OrderThrottleService(
        settings=_settings(block_repeat_orders_same_bar=True, max_orders_per_bar=5),
        order_activity_reader=FakeOrderActivityReader(),
    )

    for strategy_id in ("alpha", "beta"):
        service.assert_order_allowed_for_submission(
            order_intent=make_order_intent(
                strategy_id=strategy_id,
                idempotency_key=f"key-{strategy_id}",
                bar_timestamp=bar_timestamp,
            ),
            now=bar_timestamp,
            bar_timestamp=bar_timestamp,
        )


# ---------------------------------------------------------------------------
# Database-backed counts ([3.8 #1]): the asking run is left out of them, and an
# order that only reduces a held position is never held back by the hourly cap.
# ---------------------------------------------------------------------------

_RUN_1 = UUID("00000000-0000-0000-0000-000000000001")
_RUN_2 = UUID("00000000-0000-0000-0000-000000000002")
_BAR = datetime(2025, 1, 1, 15, 30, tzinfo=UTC)


def _allow(service: OrderThrottleService, **intent_overrides: object) -> None:
    intent = make_order_intent(bar_timestamp=_BAR, timestamp=_BAR, **intent_overrides)  # type: ignore[arg-type]
    service.assert_order_allowed_for_submission(order_intent=intent, now=_BAR, bar_timestamp=_BAR)


def test_order_throttle_asks_the_reader_per_strategy_and_without_its_own_run() -> None:
    reader = FakeOrderActivityReader()
    service = OrderThrottleService(
        settings=_settings(max_orders_per_bar=5), order_activity_reader=reader
    )

    _allow(service, run_id=_RUN_1, strategy_id="alpha")

    assert reader.calls == [
        ("count_orders_between", {"exclude_run_ids": {_RUN_1}}),
        ("count_orders_for_bar", {"exclude_run_ids": {_RUN_1}}),
        ("has_matching_order_in_bar", {"strategy_id": "alpha", "exclude_run_ids": {_RUN_1}}),
    ]


def test_order_throttle_does_not_count_its_own_orders_twice() -> None:
    """Each order this run sends is a reservation here and, once the broker has
    accepted it, a row the reader can see. Counted twice, a cap of 4 would stop at 2."""
    reader = RunAwareOrderActivityReader(accepted_by_run={})
    service = OrderThrottleService(
        settings=_settings(max_orders_per_hour=10, max_orders_per_bar=4),
        order_activity_reader=reader,
    )

    for index, symbol in enumerate(["AAPL", "MSFT", "DIA", "TLT"]):
        _allow(service, run_id=_RUN_1, symbol=symbol)
        reader.accepted_by_run[_RUN_1] = index + 1  # the broker accepted it

    with pytest.raises(OrdersPerBarLimitExceededError):
        _allow(service, run_id=_RUN_1, symbol="QQQ")


def test_order_throttle_counts_the_orders_of_other_runs() -> None:
    reader = RunAwareOrderActivityReader(accepted_by_run={_RUN_2: 3})
    service = OrderThrottleService(
        settings=_settings(max_orders_per_hour=10, max_orders_per_bar=4),
        order_activity_reader=reader,
    )

    _allow(service, run_id=_RUN_1, symbol="AAPL")
    with pytest.raises(OrdersPerBarLimitExceededError):
        _allow(service, run_id=_RUN_1, symbol="MSFT")


def _hour_is_full_service(positions: dict[str, float], **kwargs: object) -> OrderThrottleService:
    return OrderThrottleService(
        settings=_settings(max_orders_per_hour=5, max_orders_per_bar=10),
        order_activity_reader=FakeOrderActivityReader(orders_this_hour=5),
        position_reader=FakePositionReader(positions, **kwargs),  # type: ignore[arg-type]
    )


def test_a_full_hour_refuses_an_entry_but_not_an_exit() -> None:
    service = _hour_is_full_service({"AAPL": 10.0})

    with pytest.raises(OrdersPerHourLimitExceededError):
        _allow(service, symbol="MSFT", side=Side.BUY, qty=Decimal("1"))
    with pytest.raises(OrdersPerHourLimitExceededError):
        _allow(service, symbol="AAPL", side=Side.BUY, qty=Decimal("1"))  # adds to the long

    _allow(service, symbol="AAPL", side=Side.SELL, qty=Decimal("10"))  # closes it


def test_a_sell_larger_than_the_position_is_capped_like_an_entry() -> None:
    service = _hour_is_full_service({"AAPL": 10.0})

    with pytest.raises(OrdersPerHourLimitExceededError):
        _allow(service, symbol="AAPL", side=Side.SELL, qty=Decimal("11"))
    with pytest.raises(OrdersPerHourLimitExceededError):
        _allow(service, symbol="TLT", side=Side.SELL, qty=Decimal("1"))  # nothing held


def test_exits_let_through_cannot_add_up_to_more_than_the_position() -> None:
    service = _hour_is_full_service({"AAPL": 10.0})

    _allow(service, strategy_id="alpha", symbol="AAPL", side=Side.SELL, qty=Decimal("6"))
    with pytest.raises(OrdersPerHourLimitExceededError):
        _allow(service, strategy_id="beta", symbol="AAPL", side=Side.SELL, qty=Decimal("6"))
    _allow(service, strategy_id="beta", symbol="AAPL", side=Side.SELL, qty=Decimal("4"))


def test_buying_back_a_short_is_an_exit() -> None:
    service = _hour_is_full_service({"AAPL": -10.0})

    _allow(service, symbol="AAPL", side=Side.BUY, qty=Decimal("10"))
    with pytest.raises(OrdersPerHourLimitExceededError):
        _allow(service, strategy_id="beta", symbol="AAPL", side=Side.SELL, qty=Decimal("1"))


def test_without_a_position_answer_the_hourly_cap_applies_to_every_order() -> None:
    no_reader = OrderThrottleService(
        settings=_settings(max_orders_per_hour=5, max_orders_per_bar=10),
        order_activity_reader=FakeOrderActivityReader(orders_this_hour=5),
    )
    with pytest.raises(OrdersPerHourLimitExceededError):
        _allow(no_reader, symbol="AAPL", side=Side.SELL, qty=Decimal("1"))

    failing_reader = _hour_is_full_service({"AAPL": 10.0}, fails=True)
    with pytest.raises(OrdersPerHourLimitExceededError):
        _allow(failing_reader, symbol="AAPL", side=Side.SELL, qty=Decimal("1"))


def test_an_exit_still_counts_toward_the_hour_and_obeys_the_bar_cap() -> None:
    service = OrderThrottleService(
        settings=_settings(max_orders_per_hour=2, max_orders_per_bar=2),
        order_activity_reader=FakeOrderActivityReader(),
        position_reader=FakePositionReader({"AAPL": 10.0, "MSFT": 10.0, "DIA": 10.0}),
    )

    _allow(service, symbol="AAPL", side=Side.SELL, qty=Decimal("1"))
    _allow(service, symbol="MSFT", side=Side.SELL, qty=Decimal("1"))
    # Two exits used the hour: the next entry is refused by it ...
    with pytest.raises(OrdersPerHourLimitExceededError):
        _allow(service, symbol="TLT", side=Side.BUY, qty=Decimal("1"))
    # ... and a third exit in the same bar by the per-bar cap.
    with pytest.raises(OrdersPerBarLimitExceededError):
        _allow(service, symbol="DIA", side=Side.SELL, qty=Decimal("1"))
