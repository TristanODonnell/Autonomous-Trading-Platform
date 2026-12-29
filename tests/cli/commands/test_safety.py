from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.cli.commands import safety
from autonomous_trading_platform.cli.main import build_parser
from autonomous_trading_platform.contracts.common.enums import (
    OrderStatus,
    OrderType,
    Side,
    TimeInForce,
)
from autonomous_trading_platform.safety.services.runtime_gate_service import RuntimeGateService
from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
from autonomous_trading_platform.storage.sor.models.broker_orders import BrokerOrder
from autonomous_trading_platform.storage.sor.models.kill_switch_state import (
    KILL_SWITCH_SINGLETON_ID,
    KillSwitchState,
)
from autonomous_trading_platform.storage.sor.models.runtime_control_state import (
    RuntimeControlState,
)
from autonomous_trading_platform.storage.sor.repositories.core.runtime_gate_state_repository import (
    RuntimeGateStateRepository,
)


def _extract_json(output: str) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(output[output.index("{") :]))


def _session_factory(db_session: Session):
    return lambda: db_session


@pytest.fixture(autouse=True)
def _no_broker_in_the_unit_suite(monkeypatch: pytest.MonkeyPatch) -> None:
    """`emergency-halt` builds a broker client to send cancels with. No test here may
    reach a broker: by default the halt has no broker access (a test that wants a
    canceller sets its own)."""
    monkeypatch.setattr(safety, "build_open_order_canceller", lambda _deps: None)


def _patch_cli_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("TRADING_ENVIRONMENT", "paper")
    monkeypatch.setenv("NO_LIVE_TRADING", "true")
    monkeypatch.setenv("ENABLE_LIVE_TRADING", "false")
    monkeypatch.setenv("INCLUDE_LIVE_MODULES", "false")
    monkeypatch.setenv("VALIDATE_BROKER_CONFIG", "false")


def test_safety_commands_are_registered() -> None:
    parser = build_parser()

    command_args = [
        ["safety", "status"],
        ["safety", "kill-switch-status"],
        ["safety", "emergency-halt", "--reason", "halt", "--triggered-by", "operator"],
        [
            "safety",
            "release-kill-switch",
            "--reason",
            "clear",
            "--updated-by",
            "operator",
            "--confirm-release",
        ],
        ["safety", "assert-gate", "--account-id", "paper-account"],
        ["safety", "audit-log"],
        ["safety", "startup-check", "--account-id", "paper-account"],
        [
            "safety",
            "pre-trade-check",
            "--symbol",
            "AAPL",
            "--side",
            "buy",
            "--quantity",
            "1",
            "--price",
            "100",
        ],
        [
            "safety",
            "arm-live",
            "--reason",
            "window",
            "--armed-by",
            "operator",
            "--expires-at",
            "2099-01-01T00:00:00Z",
        ],
        ["safety", "disarm-live"],
        ["safety", "enable-kill-switch", "--reason", "halt", "--updated-by", "operator"],
        [
            "safety",
            "disable-kill-switch",
            "--reason",
            "clear",
            "--updated-by",
            "operator",
            "--confirm-release",
        ],
        ["safety", "gate-status", "--account-id", "paper-account"],
    ]

    for argv in command_args:
        args = parser.parse_args(argv)
        assert args.domain == "safety"
        assert hasattr(args, "func")


def test_status_and_kill_switch_status_do_not_create_singletons(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    _patch_cli_env(monkeypatch)
    monkeypatch.setattr(safety, "get_session", _session_factory(db_session))
    monkeypatch.setattr(db_session, "close", lambda: None)

    assert safety.handle_status(argparse.Namespace(account_id=None)) == 0
    payload = _extract_json(capsys.readouterr().out)
    assert payload["kill_switch"]["found"] is False
    assert payload["runtime_control"]["found"] is False

    assert safety.handle_kill_switch_status(argparse.Namespace()) == 0
    payload = _extract_json(capsys.readouterr().out)
    assert payload["found"] is False

    assert db_session.get(KillSwitchState, KILL_SWITCH_SINGLETON_ID) is None
    assert db_session.get(RuntimeControlState, "global") is None


class _FakeCanceller:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def cancel_open_orders(self, *, reason: str, actor: str, now_utc: datetime):
        from types import SimpleNamespace

        self.calls.append(reason)
        return SimpleNamespace(cancel_requested_count=1, cancel_failed_count=0)


def test_emergency_halt_asks_the_broker_to_cancel_persists_and_audits(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    _patch_cli_env(monkeypatch)
    monkeypatch.setattr(safety, "get_session", _session_factory(db_session))
    canceller = _FakeCanceller()
    monkeypatch.setattr(safety, "build_open_order_canceller", lambda _deps: canceller)
    now = datetime(2026, 5, 8, 16, 0, tzinfo=UTC)
    db_session.add(
        BrokerOrder(
            broker_order_id="open-order",
            client_order_id="client-open-order",
            intent_id=uuid4(),
            run_id=uuid4(),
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

    args = argparse.Namespace(reason="operator emergency halt", triggered_by="operator")

    assert safety.handle_emergency_halt(args) == 0
    payload = _extract_json(capsys.readouterr().out)

    control_state = db_session.get(RuntimeControlState, "global")
    kill_state = db_session.get(KillSwitchState, KILL_SWITCH_SINGLETON_ID)
    broker_order = db_session.get(BrokerOrder, "open-order")
    audit_log = db_session.query(AuditLogRow).one()

    assert payload["status"] == "halted"
    assert payload["kill_switch_active"] is True
    assert payload["canceled_order_count"] == 0
    assert payload["orders_to_cancel_count"] == 1
    assert payload["cancel_requested_count"] == 1
    assert canceller.calls == ["operator emergency halt"]
    assert control_state is not None
    assert control_state.kill_switch_enabled is True
    assert control_state.trading_enabled is False
    assert kill_state is not None
    assert kill_state.is_enabled is True
    assert broker_order is not None
    assert broker_order.status == OrderStatus.SUBMITTED  # the broker has not answered
    assert audit_log.event_type == "KILL_SWITCH_ACTIVATED"


def test_release_kill_switch_requires_confirmation() -> None:
    args = argparse.Namespace(
        reason="clear",
        updated_by="operator",
        confirm_release=False,
    )

    with pytest.raises(ValueError, match="--confirm-release"):
        safety.handle_release_kill_switch(args)


def test_release_kill_switch_clears_state(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    _patch_cli_env(monkeypatch)
    monkeypatch.setattr(safety, "get_session", _session_factory(db_session))

    assert (
        safety.handle_emergency_halt(argparse.Namespace(reason="halt", triggered_by="operator"))
        == 0
    )
    capsys.readouterr()

    assert (
        safety.handle_release_kill_switch(
            argparse.Namespace(
                reason="clear",
                updated_by="operator",
                confirm_release=True,
            )
        )
        == 0
    )
    payload = _extract_json(capsys.readouterr().out)

    control_state = db_session.get(RuntimeControlState, "global")
    kill_state = db_session.get(KillSwitchState, KILL_SWITCH_SINGLETON_ID)

    assert payload["status"] == "resumed"
    assert control_state is not None
    assert control_state.kill_switch_enabled is False
    assert control_state.trading_enabled is True
    assert kill_state is not None
    assert kill_state.is_enabled is False


def test_release_kill_switch_never_clears_a_trading_freeze(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    """Found by the broker rig soak: the release command, run when the kill switch was
    not on, went down the plain resume path and cleared a freeze nobody had looked at."""
    from autonomous_trading_platform.execution.services.trading_freeze_service import (
        TradingFreezeService,
    )

    _patch_cli_env(monkeypatch)
    monkeypatch.setattr(safety, "get_session", _session_factory(db_session))
    freeze = TradingFreezeService(session=db_session)
    freeze.freeze_trading(reason="reconciliation_failure: 503", source="scheduler")
    release = argparse.Namespace(reason="clear", updated_by="operator", confirm_release=True)

    # The kill switch is not on: nothing to release, and the freeze stays.
    assert safety.handle_release_kill_switch(release) == 0
    payload = _extract_json(capsys.readouterr().out)
    assert freeze.is_trading_frozen() is True
    assert payload["trading_paused"] is True
    assert "still frozen" in payload["reason"]

    # The kill switch is on: it is released, and the freeze stays.
    assert (
        safety.handle_emergency_halt(argparse.Namespace(reason="halt", triggered_by="operator"))
        == 0
    )
    capsys.readouterr()
    assert safety.handle_release_kill_switch(release) == 0
    capsys.readouterr()
    control_state = db_session.get(RuntimeControlState, "global")
    assert control_state is not None
    assert control_state.kill_switch_enabled is False
    assert freeze.is_trading_frozen() is True

    status = safety._build_status_payload(deps=safety.build_dependencies(), account_id=None)
    assert status["overall_ok"] is False
    assert status["trading_freeze"]["trading_frozen"] is True
    assert status["trading_freeze"]["frozen_by"] == "scheduler"


def test_assert_gate_returns_nonzero_when_runtime_gate_is_closed(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    _patch_cli_env(monkeypatch)
    monkeypatch.setattr(safety, "get_session", _session_factory(db_session))

    exit_code = safety.handle_assert_gate(argparse.Namespace(account_id="paper-account"))
    payload = _extract_json(capsys.readouterr().out)

    assert exit_code == 1
    assert payload["runtime_ok"] is False
    assert payload["overall_ok"] is False


def test_arm_live_accepts_expires_at(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    _patch_cli_env(monkeypatch)
    monkeypatch.setattr(safety, "get_session", _session_factory(db_session))
    expires_at = datetime.now(UTC) + timedelta(hours=1)

    assert (
        safety.handle_arm_live(
            argparse.Namespace(
                reason="supervised window",
                armed_by="operator",
                expires_at=expires_at.isoformat(),
            )
        )
        == 0
    )
    payload = _extract_json(capsys.readouterr().out)

    assert payload["armed"] is True
    assert payload["expires_at"] == expires_at.isoformat()
    assert payload["persistence"] == "system_of_record"


def test_arm_live_requires_expires_at_on_the_command_line() -> None:
    """[9.8 #3] The arm is stored, so the command refuses an arm with no end."""
    parser = build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(["safety", "arm-live", "--reason", "window", "--armed-by", "operator"])


def test_arm_live_is_stored_and_read_by_another_gate_service(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    """[9.8 #3] What `arm-live` writes is what the trading process reads."""
    _patch_cli_env(monkeypatch)
    monkeypatch.setattr(safety, "get_session", _session_factory(db_session))

    def _trading_process_gate() -> RuntimeGateService:
        return RuntimeGateService(repository=RuntimeGateStateRepository(session=db_session))

    assert _trading_process_gate().is_armed() is False

    assert (
        safety.handle_arm_live(
            argparse.Namespace(
                reason="supervised window",
                armed_by="operator",
                expires_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            )
        )
        == 0
    )
    capsys.readouterr()

    assert _trading_process_gate().is_armed() is True
    armed_events = (
        db_session.query(AuditLogRow)
        .filter(AuditLogRow.event_type == "LIVE_RUNTIME_GATE_ARMED")
        .all()
    )
    assert len(armed_events) == 1

    assert safety.handle_disarm_live(argparse.Namespace()) == 0
    payload = _extract_json(capsys.readouterr().out)

    assert payload["armed"] is False
    assert _trading_process_gate().is_armed() is False
    assert (
        db_session.query(AuditLogRow)
        .filter(AuditLogRow.event_type == "LIVE_RUNTIME_GATE_DISARMED")
        .count()
        == 1
    )


def test_arm_live_longer_than_the_allowed_window_is_refused(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stored arm is a short-lived token: `--expires-at 2099-...` must not arm for good."""
    _patch_cli_env(monkeypatch)
    monkeypatch.setenv("RUNTIME_GATE_MAX_ARM_HOURS", "8")
    monkeypatch.setattr(safety, "get_session", _session_factory(db_session))

    with pytest.raises(ValueError, match="longest allowed arm"):
        safety.handle_arm_live(
            argparse.Namespace(
                reason="supervised window",
                armed_by="operator",
                expires_at="2099-01-01T00:00:00Z",
            )
        )

    gate = RuntimeGateService(repository=RuntimeGateStateRepository(session=db_session))
    assert gate.is_armed() is False


def test_arm_live_without_expiry_is_refused_and_stores_nothing(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_cli_env(monkeypatch)
    monkeypatch.setattr(safety, "get_session", _session_factory(db_session))

    with pytest.raises(ValueError, match="expires-at"):
        safety.handle_arm_live(
            argparse.Namespace(reason="supervised window", armed_by="operator", expires_at=None)
        )

    gate = RuntimeGateService(repository=RuntimeGateStateRepository(session=db_session))
    assert gate.is_armed() is False


def test_audit_log_lists_safety_events(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    _patch_cli_env(monkeypatch)
    monkeypatch.setattr(safety, "get_session", _session_factory(db_session))

    assert (
        safety.handle_emergency_halt(argparse.Namespace(reason="halt", triggered_by="operator"))
        == 0
    )
    capsys.readouterr()

    assert safety.handle_audit_log(argparse.Namespace(limit=20)) == 0
    payload = _extract_json(capsys.readouterr().out)

    assert payload["count"] >= 1
    assert payload["events"][0]["event_type"] == "KILL_SWITCH_ACTIVATED"


def test_pre_trade_check_is_local_and_does_not_persist_audit(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    _patch_cli_env(monkeypatch)
    monkeypatch.setattr(safety, "get_session", _session_factory(db_session))

    assert (
        safety.handle_pre_trade_check(
            argparse.Namespace(
                symbol="aapl",
                side=Side.BUY,
                quantity=Decimal("1"),
                price=Decimal("100"),
                strategy_id="strategy",
                bar_timestamp="2026-05-08T16:00:00Z",
            )
        )
        == 0
    )
    payload = _extract_json(capsys.readouterr().out)

    assert payload["status"] == "allowed"
    assert payload["submitted_to_broker"] is False
    assert payload["persisted"] is False
    assert payload["symbol"] == "AAPL"
    assert db_session.query(AuditLogRow).count() == 0


def test_startup_check_can_emit_audit(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    _patch_cli_env(monkeypatch)
    monkeypatch.setattr(safety, "get_session", _session_factory(db_session))

    assert (
        safety.handle_startup_check(argparse.Namespace(account_id="paper-account", emit_audit=True))
        == 0
    )
    payload = _extract_json(capsys.readouterr().out)
    audit_log = db_session.query(AuditLogRow).one()

    assert payload["startup_audit_emitted"] is True
    assert audit_log.event_type == "KILL_SWITCH_STATE_LOADED"
