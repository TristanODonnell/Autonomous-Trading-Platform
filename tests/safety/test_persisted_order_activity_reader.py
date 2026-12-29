"""The order-activity reader that answers from the database ([3.8 #1]).

The reader that was wired in answered "no" and "zero" to everything, so the 15-minute
idempotency window and the persisted half of the throttle never saw an earlier order.
Two rules the real one keeps apart:

* duplicate checks look at every order intent that was *recorded* (sent or not): one
  attempt per key, and per strategy / symbol / side / bar;
* the frequency counts look only at intents the broker *accepted* (a ``broker_orders``
  row), so intents the throttle or a risk limit refused do not eat the cap. Counting
  those is what would turn Finding 19 (829 of 985 intents refused) into a standstill.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from autonomous_trading_platform.contracts.common.enums import (
    OrderStatus,
    OrderType,
    Side,
    TimeInForce,
)
from autonomous_trading_platform.safety.readers.order_activity_reader import (
    PersistedOrderActivityReader,
)
from autonomous_trading_platform.storage.sor.models.broker_orders import BrokerOrder
from autonomous_trading_platform.storage.sor.models.order_intents import OrderIntents

_BAR = datetime(2026, 11, 4, 14, 35, tzinfo=UTC)
_NOW = _BAR + timedelta(seconds=10)
_RUN_A = UUID("00000000-0000-0000-0000-0000000000a1")
_RUN_B = UUID("00000000-0000-0000-0000-0000000000b2")


def _record_intent(
    session,
    *,
    key: str,
    run_id: UUID = _RUN_A,
    strategy_id: str = "momentum_v1",
    symbol: str = "AAPL",
    side: Side = Side.BUY,
    timestamp: datetime = _NOW,
    bar_timestamp: datetime = _BAR,
    accepted_by_broker: bool = False,
) -> OrderIntents:
    intent_id = uuid4()
    row = OrderIntents(
        intent_id=intent_id,
        idempotency_key=key,
        run_id=run_id,
        strategy_id=strategy_id,
        timestamp=timestamp,
        bar_timestamp=bar_timestamp,
        symbol=symbol,
        side=side,
        qty=Decimal("5"),
        notional=None,
        order_type=OrderType.MARKET,
        limit_price=Decimal("100"),
        stop_price=None,
        time_in_force=TimeInForce.DAY,
        extended_hours=False,
        client_order_id=f"coid-{intent_id.hex[:16]}",
        meta=None,
    )
    session.add(row)
    if accepted_by_broker:
        session.add(
            BrokerOrder(
                broker_order_id=f"brk-{intent_id.hex[:16]}",
                client_order_id=row.client_order_id,
                intent_id=intent_id,
                run_id=run_id,
                broker="alpaca",
                account_id="paper",
                symbol=symbol,
                side=side,
                order_type=OrderType.MARKET,
                time_in_force=TimeInForce.DAY,
                extended_hours=False,
                qty=Decimal("5"),
                status=OrderStatus.SUBMITTED,
                updated_at=timestamp,
                filled_qty=Decimal("0"),
            )
        )
    session.flush()
    return row


@pytest.fixture
def reader(db_session) -> PersistedOrderActivityReader:
    return PersistedOrderActivityReader.from_session(db_session)


class TestIdempotencyKeyWindow:
    def test_a_recorded_key_inside_the_window_is_found(self, db_session, reader) -> None:
        _record_intent(db_session, key="key-1", timestamp=_NOW - timedelta(minutes=5))

        assert reader.idempotency_key_exists_between(
            idempotency_key="key-1",
            start_time=_NOW - timedelta(minutes=15),
            end_time=_NOW,
        )

    def test_a_key_recorded_before_the_window_is_not_found(self, db_session, reader) -> None:
        _record_intent(db_session, key="key-1", timestamp=_NOW - timedelta(minutes=16))

        assert not reader.idempotency_key_exists_between(
            idempotency_key="key-1",
            start_time=_NOW - timedelta(minutes=15),
            end_time=_NOW,
        )

    def test_another_key_is_not_found(self, db_session, reader) -> None:
        _record_intent(db_session, key="key-1")

        assert not reader.idempotency_key_exists_between(
            idempotency_key="key-2",
            start_time=_NOW - timedelta(minutes=15),
            end_time=_NOW,
        )
        assert reader.idempotency_key_exists("key-1")
        assert not reader.idempotency_key_exists("key-2")


class TestFrequencyCounts:
    def test_only_intents_the_broker_accepted_are_counted(self, db_session, reader) -> None:
        # Finding 19 shape: most intents were refused before the broker saw them.
        for index in range(8):
            _record_intent(db_session, key=f"refused-{index}", symbol=f"R{index}")
        _record_intent(db_session, key="sent-1", symbol="AAPL", accepted_by_broker=True)
        _record_intent(db_session, key="sent-2", symbol="MSFT", accepted_by_broker=True)

        assert reader.count_orders_between(_NOW - timedelta(hours=1), _NOW) == 2
        assert reader.count_orders_for_bar(_BAR) == 2

    def test_counts_respect_the_time_window_and_the_bar(self, db_session, reader) -> None:
        _record_intent(
            db_session,
            key="old",
            timestamp=_NOW - timedelta(hours=2),
            bar_timestamp=_BAR - timedelta(hours=2),
            accepted_by_broker=True,
        )
        _record_intent(db_session, key="recent", accepted_by_broker=True)

        assert reader.count_orders_between(_NOW - timedelta(hours=1), _NOW) == 1
        assert reader.count_orders_for_bar(_BAR) == 1
        assert reader.count_orders_for_bar(_BAR - timedelta(hours=2)) == 1
        assert reader.count_orders_for_bar(_BAR + timedelta(minutes=5)) == 0

    def test_a_run_can_be_left_out_of_the_counts(self, db_session, reader) -> None:
        # The throttle already holds a reservation for every order of its own run;
        # counting the same order again from the database would halve the cap.
        _record_intent(db_session, key="mine", run_id=_RUN_A, accepted_by_broker=True)
        _record_intent(
            db_session, key="theirs", run_id=_RUN_B, symbol="MSFT", accepted_by_broker=True
        )

        hour_ago = _NOW - timedelta(hours=1)
        assert reader.count_orders_between(hour_ago, _NOW, exclude_run_ids={_RUN_A}) == 1
        assert reader.count_orders_for_bar(_BAR, exclude_run_ids={_RUN_A}) == 1
        assert reader.count_orders_for_bar(_BAR, exclude_run_ids={_RUN_A, _RUN_B}) == 0

    def test_symbol_counts(self, db_session, reader) -> None:
        _record_intent(db_session, key="a", symbol="AAPL", accepted_by_broker=True)
        _record_intent(db_session, key="m", symbol="MSFT", accepted_by_broker=True)

        hour_ago = _NOW - timedelta(hours=1)
        assert reader.count_symbol_orders_between("aapl", hour_ago, _NOW) == 1
        assert reader.count_symbol_orders_for_bar("AAPL", _BAR) == 1
        assert reader.count_symbol_orders_submitted_since("TSLA", hour_ago) == 0
        assert reader.count_orders_submitted_since(hour_ago) == 2


class TestRepeatInBar:
    def test_an_earlier_attempt_in_the_bar_is_found_even_if_it_was_never_sent(
        self, db_session, reader
    ) -> None:
        # An intent with no broker order may still have reached the broker (the process
        # died between the broker's answer and our write), so it counts as an attempt.
        _record_intent(db_session, key="k", strategy_id="momentum_v1", symbol="AAPL")

        assert reader.has_matching_order_in_bar(
            symbol="AAPL", side=Side.BUY, bar_timestamp=_BAR, strategy_id="momentum_v1"
        )

    def test_the_check_is_scoped_to_the_strategy(self, db_session, reader) -> None:
        # Two strategies may trade the same symbol and side in one bar.
        _record_intent(db_session, key="k", strategy_id="momentum_v1", symbol="AAPL")

        assert not reader.has_matching_order_in_bar(
            symbol="AAPL", side=Side.BUY, bar_timestamp=_BAR, strategy_id="mean_reversion_v1"
        )

    def test_other_side_other_symbol_and_other_bar_do_not_match(self, db_session, reader) -> None:
        _record_intent(db_session, key="k", strategy_id="momentum_v1", symbol="AAPL")

        def matches(**overrides) -> bool:
            query = {
                "symbol": "AAPL",
                "side": Side.BUY,
                "bar_timestamp": _BAR,
                "strategy_id": "momentum_v1",
            }
            query.update(overrides)
            matched: bool = reader.has_matching_order_in_bar(**query)
            return matched

        assert matches()
        assert not matches(side=Side.SELL)
        assert not matches(symbol="MSFT")
        assert not matches(bar_timestamp=_BAR + timedelta(minutes=5))

    def test_the_asking_run_can_leave_its_own_intents_out(self, db_session, reader) -> None:
        _record_intent(db_session, key="k", run_id=_RUN_A)

        assert not reader.has_matching_order_in_bar(
            symbol="AAPL",
            side=Side.BUY,
            bar_timestamp=_BAR,
            strategy_id="momentum_v1",
            exclude_run_ids={_RUN_A},
        )
        assert reader.has_matching_order_in_bar(
            symbol="AAPL",
            side=Side.BUY,
            bar_timestamp=_BAR,
            strategy_id="momentum_v1",
            exclude_run_ids={_RUN_B},
        )
