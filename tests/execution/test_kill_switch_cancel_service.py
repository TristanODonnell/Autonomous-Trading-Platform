"""The kill switch sends a cancel to the broker for every order still working there.

It used to mark the platform's own rows CANCELED and send nothing, so an order the
operator was told was cancelled went on to fill. The cancel service only asks: what
the order then is (cancelled, or filled first) is recorded by reconciliation from the
broker's answer.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.common.enums import OrderStatus
from autonomous_trading_platform.execution.services.kill_switch_cancel_service import (
    KillSwitchCancelService,
)
from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
from autonomous_trading_platform.storage.sor.models.tracked_orders import TrackedOrder

_NOW = datetime(2026, 11, 3, 15, 0, tzinfo=UTC)


class _Broker:
    def __init__(self, *, fail: dict[str, Exception] | None = None) -> None:
        self.cancelled: list[str] = []
        self._fail = fail or {}

    def cancel_order(self, order_id: str) -> None:
        if order_id in self._fail:
            raise self._fail[order_id]
        self.cancelled.append(order_id)


def _tracked(
    session: Session, broker_order_id: str | None, status: OrderStatus, symbol: str = "SPY"
) -> TrackedOrder:
    order_id = uuid4()
    row = TrackedOrder(
        order_id=order_id,
        intent_id=order_id,
        run_id=uuid4(),
        strategy_id="strat-1",
        account_id="paper",
        symbol=symbol,
        broker_order_id=broker_order_id,
        current_status=status,
        previous_filled_qty=Decimal("0"),
        previous_avg_fill_price=None,
        is_open=status
        in {OrderStatus.PENDING_NEW, OrderStatus.SUBMITTED, OrderStatus.PARTIALLY_FILLED},
        created_at=_NOW,
        updated_at=_NOW,
    )
    session.add(row)
    session.flush()
    return row


def test_a_cancel_is_sent_for_every_order_working_at_the_broker(db_session: Session) -> None:
    _tracked(db_session, "bo-working", OrderStatus.SUBMITTED)
    _tracked(db_session, "bo-partial", OrderStatus.PARTIALLY_FILLED, symbol="QQQ")
    _tracked(db_session, "bo-filled", OrderStatus.FILLED, symbol="TLT")
    _tracked(db_session, "bo-cancelled", OrderStatus.CANCELED, symbol="AAPL")
    broker = _Broker()

    outcome = KillSwitchCancelService(session=db_session, broker_client=broker).cancel_open_orders(
        reason="emergency halt", actor="operator-user", now_utc=_NOW
    )

    assert sorted(broker.cancelled) == ["bo-partial", "bo-working"]
    assert outcome.open_order_count == 2
    assert outcome.cancel_requested_count == 2
    assert outcome.cancel_failed_count == 0


def test_the_platforms_rows_are_left_for_the_brokers_answer(db_session: Session) -> None:
    row = _tracked(db_session, "bo-working", OrderStatus.SUBMITTED)

    KillSwitchCancelService(session=db_session, broker_client=_Broker()).cancel_open_orders(
        reason="emergency halt", actor="operator-user", now_utc=_NOW
    )

    # Asked, not answered: reconciliation records what the broker then says.
    assert row.current_status == OrderStatus.SUBMITTED


def test_a_cancel_already_requested_is_not_sent_again(db_session: Session) -> None:
    _tracked(db_session, "bo-pending-cancel", OrderStatus.PENDING_CANCEL)
    broker = _Broker()

    outcome = KillSwitchCancelService(session=db_session, broker_client=broker).cancel_open_orders(
        reason="emergency halt", actor="operator-user", now_utc=_NOW
    )

    assert broker.cancelled == []
    assert outcome.cancel_requested_count == 0


def test_an_order_with_no_broker_id_yet_is_counted_as_not_cancellable_here(
    db_session: Session,
) -> None:
    """An unconfirmed submission has no broker order id to cancel by. Reconciliation
    finds it by client order id first; the halted tick then cancels it."""
    _tracked(db_session, None, OrderStatus.PENDING_NEW)
    broker = _Broker()

    outcome = KillSwitchCancelService(session=db_session, broker_client=broker).cancel_open_orders(
        reason="emergency halt", actor="operator-user", now_utc=_NOW
    )

    assert broker.cancelled == []
    assert outcome.unconfirmed_order_count == 1


def test_one_cancel_failing_does_not_stop_the_others_and_is_reported(
    db_session: Session,
) -> None:
    _tracked(db_session, "bo-a", OrderStatus.SUBMITTED)
    _tracked(db_session, "bo-b", OrderStatus.SUBMITTED, symbol="QQQ")
    broker = _Broker(fail={"bo-a": ConnectionError("broker down")})

    outcome = KillSwitchCancelService(session=db_session, broker_client=broker).cancel_open_orders(
        reason="emergency halt", actor="operator-user", now_utc=_NOW
    )

    assert broker.cancelled == ["bo-b"]
    assert outcome.cancel_requested_count == 1
    assert outcome.cancel_failed_count == 1
    assert outcome.failed_broker_order_ids == ("bo-a",)


def test_what_was_asked_of_the_broker_is_in_the_audit_log(db_session: Session) -> None:
    _tracked(db_session, "bo-a", OrderStatus.SUBMITTED)
    _tracked(db_session, "bo-b", OrderStatus.SUBMITTED, symbol="QQQ")
    broker = _Broker(fail={"bo-a": ConnectionError("broker down")})

    KillSwitchCancelService(session=db_session, broker_client=broker).cancel_open_orders(
        reason="emergency halt", actor="operator-user", now_utc=_NOW
    )
    db_session.flush()

    audit = db_session.query(AuditLogRow).one()
    assert audit.event_type == "KILL_SWITCH_CANCELS_REQUESTED"
    assert audit.event_metadata["cancel_requested"] == ["bo-b"]
    assert audit.event_metadata["cancel_failed"] == {"bo-a": "ConnectionError: broker down"}


def test_nothing_working_means_nothing_sent_and_nothing_logged(db_session: Session) -> None:
    _tracked(db_session, "bo-filled", OrderStatus.FILLED)
    broker = _Broker()

    outcome = KillSwitchCancelService(session=db_session, broker_client=broker).cancel_open_orders(
        reason="emergency halt", actor="operator-user", now_utc=_NOW
    )

    assert broker.cancelled == []
    assert outcome.open_order_count == 0
    assert db_session.query(AuditLogRow).count() == 0
