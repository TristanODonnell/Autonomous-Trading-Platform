from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.runtime_control_service import (
    RuntimeControlService,
)
from autonomous_trading_platform.contracts.common.enums import (
    OrderStatus,
    OrderType,
    Side,
    TimeInForce,
)
from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
from autonomous_trading_platform.storage.sor.models.broker_orders import BrokerOrder
from autonomous_trading_platform.storage.sor.models.runtime_control_state import (
    RuntimeControlState,
)


def test_activate_kill_switch_halts_trading_and_leaves_order_state_to_the_broker(
    db_session: Session,
) -> None:
    now = datetime(2026, 5, 8, 16, 0, tzinfo=UTC)
    intent_id = uuid4()
    run_id = uuid4()
    db_session.add(
        BrokerOrder(
            broker_order_id="open-order",
            client_order_id="client-open-order",
            intent_id=intent_id,
            run_id=run_id,
            broker="alpaca",
            account_id="paper",
            symbol="AAPL",
            side=Side.BUY,
            order_type=OrderType.MARKET,
            time_in_force=TimeInForce.DAY,
            extended_hours=False,
            qty=Decimal("1"),
            notional=None,
            limit_price=None,
            stop_price=None,
            status=OrderStatus.SUBMITTED,
            submitted_at=now,
            updated_at=now,
            filled_qty=Decimal("0"),
            avg_fill_price=None,
            last_error=None,
            raw_broker_payload=None,
            requested_qty=Decimal("1"),
        )
    )
    db_session.flush()

    service = RuntimeControlService(session=db_session)

    result = service.activate_kill_switch(
        triggered_by="operator-user",
        reason="emergency halt",
    )

    control_state = db_session.get(RuntimeControlState, "global")
    broker_order = db_session.get(BrokerOrder, "open-order")
    audit_log = db_session.query(AuditLogRow).one()

    assert result.status == "halted"
    assert result.kill_switch_active is True
    # The halt does not talk to the broker, so it cannot say an order is cancelled: it
    # counts the open orders whose cancel the scheduler sends at its next tick.
    assert result.canceled_order_count == 0
    assert result.orders_to_cancel_count == 1
    assert control_state is not None
    assert control_state.kill_switch_enabled is True
    assert control_state.trading_enabled is False
    assert control_state.updated_by == "operator-user"
    assert broker_order is not None
    assert broker_order.status == OrderStatus.SUBMITTED  # until the broker says otherwise
    assert broker_order.last_error is None
    assert audit_log.event_type == "KILL_SWITCH_ACTIVATED"
    assert audit_log.component == "controls"
    assert audit_log.event_metadata is not None
    assert audit_log.event_metadata["actor"] == "operator-user"
    assert audit_log.event_metadata["canceled_order_count"] == 0
    assert audit_log.event_metadata["orders_to_cancel_count"] == 1


def test_pause_and_resume_trading_update_state_and_audit(db_session: Session) -> None:
    service = RuntimeControlService(session=db_session)

    paused = service.pause_trading(
        updated_by="operator-user",
        rationale="market data incident",
    )
    resumed = service.resume_trading(
        updated_by="operator-user",
        rationale="market data recovered",
    )

    control_state = db_session.get(RuntimeControlState, "global")
    audit_logs = db_session.query(AuditLogRow).order_by(AuditLogRow.event_timestamp.asc()).all()

    assert paused.status == "paused"
    assert paused.trading_paused is True
    assert resumed.status == "resumed"
    assert resumed.trading_paused is False
    assert control_state is not None
    assert control_state.trading_paused is False
    assert control_state.reason == "market data recovered"
    assert [row.event_type for row in audit_logs] == [
        "TRADING_PAUSED",
        "TRADING_RESUMED",
    ]


def test_set_trading_enabled_updates_state_and_audits(db_session: Session) -> None:
    service = RuntimeControlService(session=db_session)

    result = service.set_trading_enabled(
        enabled=False,
        updated_by="operator-user",
        rationale="disable runtime",
    )

    control_state = db_session.get(RuntimeControlState, "global")
    audit_log = db_session.query(AuditLogRow).one()

    assert result.status == "disabled"
    assert control_state is not None
    assert control_state.trading_enabled is False
    assert control_state.reason == "disable runtime"
    assert audit_log.event_type == "TRADING_DISABLED"
    assert audit_log.event_metadata is not None
    assert audit_log.event_metadata["actor"] == "operator-user"
    assert audit_log.event_metadata["reason"] == "disable runtime"


def test_update_trading_mode_validates_transition_and_audits(
    db_session: Session,
) -> None:
    service = RuntimeControlService(session=db_session)

    result = service.update_trading_mode(
        updated_by="operator-user",
        mode="simulation",
        rationale="research run",
    )

    control_state = db_session.get(RuntimeControlState, "global")
    audit_log = db_session.query(AuditLogRow).one()

    assert result.previous_mode == "paper"
    assert result.mode == "simulation"
    assert control_state is not None
    assert control_state.trading_mode == "simulation"
    assert audit_log.event_type == "TRADING_MODE_CHANGED"
    assert audit_log.event_metadata is not None
    assert audit_log.event_metadata["previous_mode"] == "paper"
    assert audit_log.event_metadata["mode"] == "simulation"

    try:
        service.update_trading_mode(
            updated_by="operator-user",
            mode="live",
            rationale="unsafe jump",
        )
    except ValueError as exc:
        assert "Invalid trading mode transition" in str(exc)
    else:
        raise AssertionError("Expected invalid transition to raise ValueError")


class _Canceller:
    def __init__(self, session: Session, *, error: Exception | None = None) -> None:
        self._session = session
        self._error = error
        self.switch_was_on_when_called: bool | None = None

    def cancel_open_orders(self, *, reason: str, actor: str, now_utc: datetime):
        from types import SimpleNamespace

        state = self._session.get(RuntimeControlState, "global")
        self.switch_was_on_when_called = bool(state and state.kill_switch_enabled)
        if self._error is not None:
            raise self._error
        return SimpleNamespace(cancel_requested_count=2, cancel_failed_count=1)


def test_the_halt_is_in_place_before_the_broker_is_asked_to_cancel(db_session: Session) -> None:
    canceller = _Canceller(db_session)
    service = RuntimeControlService(session=db_session, open_order_canceller=canceller)

    result = service.activate_kill_switch(triggered_by="operator-user", reason="halt")

    assert canceller.switch_was_on_when_called is True
    assert result.cancel_requested_count == 2
    assert result.cancel_failed_count == 1
    assert result.canceled_order_count == 0
    audit_log = db_session.query(AuditLogRow).one()
    assert audit_log.event_metadata["cancel_requested_count"] == 2
    assert audit_log.event_metadata["cancel_sent_by"] == "this process"


def test_a_cancel_step_that_blows_up_leaves_the_halt_in_place(db_session: Session) -> None:
    canceller = _Canceller(db_session, error=ConnectionError("broker down"))
    service = RuntimeControlService(session=db_session, open_order_canceller=canceller)

    result = service.activate_kill_switch(triggered_by="operator-user", reason="halt")

    control_state = db_session.get(RuntimeControlState, "global")
    assert result.kill_switch_active is True
    assert control_state is not None and control_state.kill_switch_enabled is True
    assert result.cancel_requested_count == 0
    audit_log = db_session.query(AuditLogRow).one()
    assert audit_log.event_metadata["cancel_error"] == "ConnectionError: broker down"


# ----------------------------------------------------------------------
# The trading freeze: seen on the controls, cleared only by an explicit resume
# ----------------------------------------------------------------------


def _freeze(session: Session, reason: str = "reconciliation_failure: 503") -> None:
    from autonomous_trading_platform.execution.services.trading_freeze_service import (
        TradingFreezeService,
    )

    TradingFreezeService(session=session).freeze_trading(reason=reason, source="scheduler")


def _audit(session: Session, event_type: str) -> list[AuditLogRow]:
    return [row for row in session.query(AuditLogRow).all() if row.event_type == event_type]


def test_a_frozen_platform_reads_as_paused_with_the_freeze_as_the_reason(
    db_session: Session,
) -> None:
    service = RuntimeControlService(session=db_session)
    assert service.get_controls_state().trading_frozen is False

    _freeze(db_session)

    state = service.get_controls_state()
    assert state.trading_frozen is True
    assert state.trading_paused is True
    assert state.freeze_reason == "reconciliation_failure: 503"
    assert state.frozen_by == "scheduler"
    assert state.frozen_at is not None
    assert state.reason is not None and "TRADING FROZEN" in state.reason


def test_resume_clears_the_freeze_and_says_so_in_the_audit_log(db_session: Session) -> None:
    service = RuntimeControlService(session=db_session)
    _freeze(db_session)

    result = service.resume_trading(updated_by="alice", rationale="books checked")

    assert result.trading_paused is False
    assert service.get_controls_state().trading_frozen is False
    resumed = _audit(db_session, "TRADING_RESUMED")[-1]
    assert resumed.event_metadata["freeze_cleared"] is True
    assert resumed.event_metadata["freeze_reason"] == "reconciliation_failure: 503"


def test_releasing_the_kill_switch_does_not_clear_a_freeze_under_it(db_session: Session) -> None:
    service = RuntimeControlService(session=db_session)
    _freeze(db_session)
    service.activate_kill_switch(triggered_by="alice", reason="halting while I look")

    first = service.resume_trading(updated_by="alice", rationale="releasing the kill switch")

    state = service.get_controls_state()
    assert state.kill_switch_active is False
    assert state.trading_frozen is True
    assert first.trading_paused is True
    assert "still frozen" in first.reason
    assert _audit(db_session, "TRADING_RESUMED")[-1].event_metadata["still_frozen"] is True

    second = service.resume_trading(updated_by="alice", rationale="books checked")

    assert second.trading_paused is False
    assert service.get_controls_state().trading_frozen is False


def test_restoring_a_pause_setting_does_not_clear_a_freeze(db_session: Session) -> None:
    service = RuntimeControlService(session=db_session)
    _freeze(db_session)

    result = service.resume_trading(updated_by="alice", rationale="restore", clear_freeze=False)

    assert result.trading_paused is True
    assert service.get_controls_state().trading_frozen is True


def test_clearing_the_freeze_alone_leaves_a_pause_in_place(db_session: Session) -> None:
    service = RuntimeControlService(session=db_session)
    service.pause_trading(updated_by="alice", rationale="lunch")
    _freeze(db_session)

    assert service.clear_trading_freeze(updated_by="alice", rationale="books checked") is True

    state = service.get_controls_state()
    assert state.trading_frozen is False
    assert state.trading_paused is True
    assert _audit(db_session, "TRADING_FREEZE_CLEARED")
