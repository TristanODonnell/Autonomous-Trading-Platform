"""The stand-in broker on its own: its books, its faults, and that the same seed repeats."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest

from autonomous_trading_platform.execution.clients.alpaca_broker_client import (
    AlpacaBrokerClient,
    BrokerOrderRejectedError,
)
from autonomous_trading_platform.execution.clients.scripted_broker_client import (
    IN_SUBMIT_ANSWER,
    NEXT_TICK,
    BrokerFaultMix,
    Execution,
    OrderScript,
    ScriptedBroker,
    ScriptedBrokerClient,
    SimulatedProcessDeath,
)

T0 = datetime(2026, 11, 3, 14, 30, tzinfo=UTC)


def _broker(**kwargs) -> ScriptedBroker:
    kwargs.setdefault("seed", 7)
    kwargs.setdefault("symbols", ("SPY", "TLT"))
    kwargs.setdefault("start_prices", {"SPY": "50", "TLT": "88"})
    kwargs.setdefault("now", T0)
    return ScriptedBroker(**kwargs)


def _order(symbol: str = "SPY", side: str = "buy", qty: str = "100", coid: str = "c-1") -> dict:
    return {
        "symbol": symbol,
        "side": side,
        "qty": qty,
        "type": "market",
        "time_in_force": "day",
        "client_order_id": coid,
    }


def test_it_is_the_real_alpaca_client_on_a_transport_that_cannot_reach_a_network() -> None:
    client = ScriptedBrokerClient(_broker())
    assert isinstance(client, AlpacaBrokerClient)
    assert isinstance(client.client._transport, httpx.MockTransport)


def test_a_fill_moves_the_brokers_own_cash_and_position() -> None:
    broker = _broker()
    client = ScriptedBrokerClient(broker)

    accepted = client.submit_order(_order())
    assert accepted["status"] == "accepted" and accepted["filled_qty"] == "0"

    broker.advance_to(T0 + timedelta(seconds=2))  # the default fill is half a second out
    filled = client.get_order_by_id(accepted["id"])
    assert filled["status"] == "filled" and filled["filled_qty"] == "100"
    assert broker.cash == Decimal("95000")
    assert broker.position_quantities() == {"SPY": Decimal("100")}
    assert client.get_account()["cash"] == "95000.00"
    assert client.get_positions()[0]["qty"] == "100"


def test_a_partial_fill_reports_the_running_average_and_keeps_true_executions() -> None:
    broker = _broker()
    client = ScriptedBrokerClient(broker)
    broker.script_order(
        OrderScript(
            executions=(
                Execution(delay_seconds=0.1, fraction=Decimal("0.4")),
                Execution(delay_seconds=30, fraction=Decimal(1), price_offset_bps=Decimal(40)),
            )
        )
    )
    order_id = client.submit_order(_order())["id"]

    first = client.get_order_by_id(order_id)
    assert (first["status"], first["filled_qty"]) == ("partially_filled", "40")
    broker.advance_to(T0 + timedelta(seconds=60))
    second = client.get_order_by_id(order_id)
    assert (second["status"], second["filled_qty"]) == ("filled", "100")
    assert Decimal(second["filled_avg_price"]) == Decimal("50.12")
    assert [(e.quantity, e.price) for e in broker.executions] == [
        (Decimal(40), Decimal("50.00")),
        (Decimal(60), Decimal("50.20")),
    ]
    assert broker.cash == Decimal("100000") - Decimal("2000") - Decimal("3012")


def test_a_cancelled_remainder_and_an_expiry_at_the_close() -> None:
    broker = _broker()
    client = ScriptedBrokerClient(broker)
    broker.script_order(
        OrderScript(
            executions=(Execution(delay_seconds=0.1, fraction=Decimal("0.5")),), then="cancel"
        )
    )
    cancelled = client.submit_order(_order(coid="c-1"))["id"]
    broker.script_order(OrderScript(executions=()))
    resting = client.submit_order(_order(symbol="TLT", coid="c-2"))["id"]

    broker.advance_to(T0 + timedelta(seconds=5))
    assert client.get_order_by_id(cancelled)["status"] == "canceled"
    assert client.get_order_by_id(cancelled)["filled_qty"] == "50"
    broker.close_market(T0 + timedelta(hours=6))
    assert client.get_order_by_id(resting)["status"] == "expired"


def test_a_piece_can_fill_before_the_broker_answers_the_submit() -> None:
    broker = _broker()
    client = ScriptedBrokerClient(broker)
    broker.script_order(
        OrderScript(
            executions=(
                Execution(fraction=Decimal("0.4"), anchor=IN_SUBMIT_ANSWER),
                Execution(delay_seconds=30, fraction=Decimal(1)),
            )
        )
    )

    answer = client.submit_order(_order())

    assert answer["status"] == "partially_filled"
    assert answer["filled_qty"] == "40" and Decimal(answer["filled_avg_price"]) == Decimal("50")
    assert broker.position_quantities() == {"SPY": Decimal(40)}
    broker.advance_to(T0 + timedelta(seconds=60))
    assert client.get_order_by_id(answer["id"])["status"] == "filled"


def test_a_5xx_where_the_order_landed_leaves_a_live_order_and_refuses_the_copy() -> None:
    broker = _broker()
    client = ScriptedBrokerClient(broker)
    broker.script_order(OrderScript(submit_fault="5xx_landed"))

    with pytest.raises(httpx.HTTPStatusError):
        client.submit_order(_order())
    assert len(broker.orders) == 1

    with pytest.raises(BrokerOrderRejectedError) as refused:
        client.submit_order(_order())
    assert refused.value.status_code == 422
    assert client.get_order_by_client_order_id("c-1") is not None


def test_a_5xx_and_a_timeout_where_the_order_did_not_land() -> None:
    broker = _broker()
    client = ScriptedBrokerClient(broker)
    broker.script_order(OrderScript(submit_fault="5xx_lost"))
    broker.script_order(OrderScript(submit_fault="timeout_lost"))

    with pytest.raises(httpx.HTTPStatusError):
        client.submit_order(_order())
    with pytest.raises(httpx.ConnectTimeout):
        client.submit_order(_order())
    assert broker.orders == {}
    assert client.get_order_by_client_order_id("c-1") is None


def test_a_timeout_after_the_broker_took_the_order() -> None:
    broker = _broker()
    client = ScriptedBrokerClient(broker)
    broker.script_order(OrderScript(submit_fault="timeout_landed"))

    with pytest.raises(httpx.ReadTimeout):
        client.submit_order(_order())
    found = client.get_order_by_client_order_id("c-1")
    assert found is not None and found["symbol"] == "SPY"


def test_the_documented_lookup_route_switch_hides_the_route_the_client_used_to_ask() -> None:
    """Since backlog [3.8 #2] the client asks the documented route, so with the switch
    on it still finds the order; the route it asked before is the one that is gone."""
    broker = _broker(faults=BrokerFaultMix(documented_lookup_route_only=True))
    client = ScriptedBrokerClient(broker)
    client.submit_order(_order())

    found = client.get_order_by_client_order_id("c-1")
    assert found is not None and found["client_order_id"] == "c-1"
    undocumented = client.client.get("/v2/orders/c-1", params={"by": "client_order_id"})
    assert undocumented.status_code == 404


def test_a_refusal_is_the_clients_rejection_error() -> None:
    broker = _broker()
    client = ScriptedBrokerClient(broker)
    broker.script_order(OrderScript(submit_fault="reject"))

    with pytest.raises(BrokerOrderRejectedError) as refused:
        client.submit_order(_order())
    assert refused.value.status_code == 403
    assert broker.orders == {}


def test_a_buy_that_would_flip_a_short_is_refused_like_on_the_paper_account() -> None:
    broker = _broker()
    client = ScriptedBrokerClient(broker)
    client.submit_order(_order(symbol="TLT", side="sell", qty="2", coid="s-1"))
    broker.advance_to(T0 + timedelta(seconds=5))
    assert broker.position_quantities() == {"TLT": Decimal("-2")}

    with pytest.raises(BrokerOrderRejectedError):
        client.submit_order(_order(symbol="TLT", side="buy", qty="20", coid="b-1"))


def test_process_death_passes_through_except_exception() -> None:
    broker = _broker()
    client = ScriptedBrokerClient(broker)
    broker.script_order(OrderScript(submit_fault="death_after"))

    with pytest.raises(SimulatedProcessDeath):
        try:
            client.submit_order(_order())
        except Exception:  # what every handler in the cycle catches
            pytest.fail("a dead process must not be caught as an ordinary error")
    assert len(broker.orders) == 1


def test_an_order_sent_while_the_market_is_closed_waits_for_the_open() -> None:
    broker = _broker()
    client = ScriptedBrokerClient(broker)
    broker.close_market(T0)
    order_id = client.submit_order(_order())["id"]
    broker.advance_to(T0 + timedelta(hours=1))
    assert client.get_order_by_id(order_id)["filled_qty"] == "0"
    assert broker.orders[order_id].accepted_while_closed

    broker.open_market(T0 + timedelta(hours=18))
    broker.advance_to(T0 + timedelta(hours=18, seconds=5))
    assert client.get_order_by_id(order_id)["status"] == "filled"


def test_an_execution_anchored_to_the_next_tick_waits_for_it() -> None:
    broker = _broker()
    client = ScriptedBrokerClient(broker)
    broker.script_order(
        OrderScript(
            executions=(
                Execution(delay_seconds=1, quantity=Decimal(98)),
                Execution(delay_seconds=40, quantity=Decimal(2), anchor=NEXT_TICK),
            )
        )
    )
    order_id = client.submit_order(_order())["id"]
    broker.advance_to(T0 + timedelta(minutes=4))
    assert broker.orders[order_id].filled_quantity == Decimal(98)

    broker.begin_tick(T0 + timedelta(minutes=5), tick_index=1)
    broker.advance_to(T0 + timedelta(minutes=5, seconds=39))
    assert broker.orders[order_id].filled_quantity == Decimal(98)
    broker.advance_to(T0 + timedelta(minutes=5, seconds=41))
    assert broker.orders[order_id].status == "filled"


def test_stale_and_missing_quotes() -> None:
    broker = _broker(faults=BrokerFaultMix(missing_quote=1.0))
    assert ScriptedBrokerClient(broker).get_latest_trades(["SPY", "TLT"]) == {}

    broker = _broker(faults=BrokerFaultMix(stale_quote=1.0))
    broker.set_price("SPY", "51")
    assert ScriptedBrokerClient(broker).get_latest_trades(["SPY"])["SPY"]["p"] == 50.0


def test_a_duplicate_acknowledgement_repeats_the_previous_snapshot() -> None:
    broker = _broker(faults=BrokerFaultMix(duplicate_ack=1.0))
    client = ScriptedBrokerClient(broker)
    broker.script_order(OrderScript(executions=(Execution(delay_seconds=30),)))
    order_id = client.submit_order(_order())["id"]

    assert client.get_order_by_id(order_id)["status"] == "accepted"
    broker.advance_to(T0 + timedelta(seconds=60))
    assert client.get_order_by_id(order_id)["status"] == "accepted"  # the old one, again
    assert broker.orders[order_id].status == "filled"
    assert broker.fault_counts["duplicate_ack"] == 1


def test_the_same_seed_throws_the_same_faults() -> None:
    def run(seed: int) -> list[tuple[str, str, str]]:
        mix = BrokerFaultMix(partial_fill=0.5, late_fill=0.4, reject=0.2, cancel_remainder=0.3)
        broker = _broker(seed=seed, faults=mix)
        client = ScriptedBrokerClient(broker)
        for index in range(30):
            broker.begin_tick(T0 + timedelta(minutes=5 * index), index)
            with contextlib.suppress(BrokerOrderRejectedError):
                client.submit_order(_order(coid=f"c-{index}"))
        broker.advance_to(T0 + timedelta(hours=4))
        return [
            (o.client_order_id, o.status, str(o.filled_quantity)) for o in broker.orders.values()
        ]

    assert run(11) == run(11)
    assert run(11) != run(12)
