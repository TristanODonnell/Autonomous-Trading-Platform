"""
[9.8 #3] The runtime arm must reach the process that trades.

``atp safety arm-live`` runs in its own process and the scheduler builds a new
RuntimeGateService on every cycle, so an arm held in memory never reached the
scheduler. These tests pin the durable behaviour: an arm written through one
service instance is read by another instance on the same database, it always
carries an expiry, and every failure reads as "not armed".
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.config.settings import Settings
from autonomous_trading_platform.safety.contexts.build_safety_context import build_safety_context
from autonomous_trading_platform.safety.environment_policy import EnvironmentSafetyPolicy
from autonomous_trading_platform.safety.errors import RuntimeGateNotArmedError
from autonomous_trading_platform.safety.services.runtime_gate_service import RuntimeGateService
from autonomous_trading_platform.storage.sor.models.runtime_gate_state import (
    RUNTIME_GATE_SINGLETON_ID,
    RuntimeGateState,
)
from autonomous_trading_platform.storage.sor.repositories.core.audit_logs_repository import (
    AuditLogRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.runtime_gate_state_repository import (
    RuntimeGateStateRepository,
)


def _durable(db_session: Session) -> RuntimeGateService:
    return RuntimeGateService(repository=RuntimeGateStateRepository(session=db_session))


def _in_one_hour() -> datetime:
    return datetime.now(UTC) + timedelta(hours=1)


def test_durable_gate_starts_disarmed(db_session: Session) -> None:
    service = _durable(db_session)

    assert service.is_armed() is False
    with pytest.raises(RuntimeGateNotArmedError):
        service.assert_runtime_gate_open()


def test_arm_in_one_instance_is_read_by_another_instance(db_session: Session) -> None:
    operator_cli = _durable(db_session)
    scheduler = _durable(db_session)
    expires_at = _in_one_hour()

    operator_cli.arm(reason="supervised session", armed_by="operator", expires_at=expires_at)

    assert scheduler.is_armed() is True
    scheduler.assert_runtime_gate_open()
    status = scheduler.get_status()
    assert status["armed"] is True
    assert status["armed_by"] == "operator"
    assert status["reason"] == "supervised session"
    assert status["expires_at"] == expires_at.isoformat()

    row = db_session.get(RuntimeGateState, RUNTIME_GATE_SINGLETON_ID)
    assert row is not None
    assert row.is_armed is True


def test_disarm_in_one_instance_is_read_by_another_instance(db_session: Session) -> None:
    operator_cli = _durable(db_session)
    scheduler = _durable(db_session)
    operator_cli.arm(reason="supervised session", armed_by="operator", expires_at=_in_one_hour())
    assert scheduler.is_armed() is True

    operator_cli.disarm()

    assert scheduler.is_armed() is False
    with pytest.raises(RuntimeGateNotArmedError):
        scheduler.assert_runtime_gate_open()


def test_durable_arm_requires_an_expiry(db_session: Session) -> None:
    """A stored arm outlives the process, so it must be a short-lived token (doctrine 3)."""
    service = _durable(db_session)

    with pytest.raises(ValueError, match="expires_at"):
        service.arm(reason="supervised session", armed_by="operator")

    assert service.is_armed() is False


def test_durable_arm_rejects_an_expiry_in_the_past(db_session: Session) -> None:
    service = _durable(db_session)

    with pytest.raises(ValueError, match="future"):
        service.arm(
            reason="supervised session",
            armed_by="operator",
            expires_at=datetime.now(UTC) - timedelta(seconds=1),
        )

    assert service.is_armed() is False


def test_expired_durable_arm_reads_as_not_armed(db_session: Session) -> None:
    service = _durable(db_session)
    service.arm(reason="supervised session", armed_by="operator", expires_at=_in_one_hour())
    row = db_session.get(RuntimeGateState, RUNTIME_GATE_SINGLETON_ID)
    assert row is not None
    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db_session.flush()

    assert _durable(db_session).is_armed() is False
    with pytest.raises(RuntimeGateNotArmedError):
        _durable(db_session).assert_runtime_gate_open()


def test_armed_row_without_an_expiry_reads_as_not_armed(db_session: Session) -> None:
    """A row edited by hand to "armed, no expiry" must not open the gate."""
    service = _durable(db_session)
    service.arm(reason="supervised session", armed_by="operator", expires_at=_in_one_hour())
    row = db_session.get(RuntimeGateState, RUNTIME_GATE_SINGLETON_ID)
    assert row is not None
    row.expires_at = None
    db_session.flush()

    assert _durable(db_session).is_armed() is False


def test_arm_longer_than_the_max_window_is_refused(db_session: Session) -> None:
    service = RuntimeGateService(
        repository=RuntimeGateStateRepository(session=db_session),
        max_arm_window=timedelta(hours=8),
    )

    with pytest.raises(ValueError, match="longest allowed arm"):
        service.arm(
            reason="supervised session",
            armed_by="operator",
            expires_at=datetime.now(UTC) + timedelta(hours=9),
        )
    assert service.is_armed() is False

    service.arm(
        reason="supervised session",
        armed_by="operator",
        expires_at=datetime.now(UTC) + timedelta(hours=7),
    )
    assert service.is_armed() is True


def test_stored_arm_is_never_honoured_past_the_max_window(db_session: Session) -> None:
    """A row whose expiry was pushed out by hand still ends max_arm_window after armed_at."""
    _durable(db_session).arm(
        reason="supervised session", armed_by="operator", expires_at=_in_one_hour()
    )
    row = db_session.get(RuntimeGateState, RUNTIME_GATE_SINGLETON_ID)
    assert row is not None
    row.armed_at = datetime.now(UTC) - timedelta(hours=9)
    row.expires_at = datetime.now(UTC) + timedelta(days=365)
    db_session.flush()

    capped = RuntimeGateService(
        repository=RuntimeGateStateRepository(session=db_session),
        max_arm_window=timedelta(hours=8),
    )
    assert capped.is_armed() is False
    assert capped.get_status()["armed"] is False

    row.armed_at = None
    db_session.flush()
    assert capped.is_armed() is False


def test_max_arm_window_setting_defaults_to_24_hours_and_never_to_no_limit(monkeypatch) -> None:
    from types import SimpleNamespace

    from autonomous_trading_platform.safety.services.runtime_gate_service import (
        max_arm_window_from_settings,
    )

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.delenv("RUNTIME_GATE_MAX_ARM_HOURS", raising=False)
    assert max_arm_window_from_settings(Settings()) == timedelta(hours=24)

    monkeypatch.setenv("RUNTIME_GATE_MAX_ARM_HOURS", "8")
    assert max_arm_window_from_settings(Settings()) == timedelta(hours=8)

    monkeypatch.setenv("RUNTIME_GATE_MAX_ARM_HOURS", "0")
    with pytest.raises(RuntimeError, match="RUNTIME_GATE_MAX_ARM_HOURS"):
        Settings()

    for unusable in (SimpleNamespace(), MagicMock(), SimpleNamespace(runtime_gate_max_arm_hours=0)):
        assert max_arm_window_from_settings(unusable) == timedelta(hours=24)


def test_a_failed_read_blocks_instead_of_opening_the_gate() -> None:
    repository = MagicMock()
    repository.find_current_state.side_effect = RuntimeError("database is down")
    service = RuntimeGateService(repository=repository)

    with pytest.raises(RuntimeError, match="database is down"):
        service.assert_runtime_gate_open()


def test_the_scheduler_safety_context_reads_the_durable_arm(
    monkeypatch, db_session: Session
) -> None:
    """The context the trading cycle builds must see an arm made by another process."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    settings = Settings()

    def _context():
        return build_safety_context(
            settings=settings,
            environment_policy=EnvironmentSafetyPolicy(settings),
            risk_state_reader=MagicMock(),
            order_activity_reader=MagicMock(),
            audit_log_repository=AuditLogRepository(session=db_session),
            session=db_session,
        )

    assert _context().runtime_gate_service.is_armed() is False

    _durable(db_session).arm(
        reason="supervised session", armed_by="operator", expires_at=_in_one_hour()
    )

    context = _context()
    assert context.runtime_gate_service.is_armed() is True
    assert context.live_trading_gate_service.runtime_gate_service is context.runtime_gate_service
    assert (
        context.runtime_trading_guard_service.runtime_gate_service is context.runtime_gate_service
    )


def test_arm_committed_on_one_connection_is_read_on_another(tmp_path) -> None:
    """Two engines on one database file: the operator's commit reaches the trader's session."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from autonomous_trading_platform.storage.sor.models.base import Base

    url = f"sqlite:///{tmp_path / 'gate.db'}"
    operator_engine = create_engine(url)
    trader_engine = create_engine(url)
    Base.metadata.create_all(operator_engine, tables=[RuntimeGateState.__table__])
    try:
        with sessionmaker(bind=trader_engine)() as trader_session:
            assert _durable(trader_session).is_armed() is False

        with sessionmaker(bind=operator_engine)() as operator_session:
            _durable(operator_session).arm(
                reason="supervised session", armed_by="operator", expires_at=_in_one_hour()
            )
            # Not committed yet: the trading process must not see it.
            with sessionmaker(bind=trader_engine)() as trader_session:
                assert _durable(trader_session).is_armed() is False
            operator_session.commit()

        with sessionmaker(bind=trader_engine)() as trader_session:
            assert _durable(trader_session).is_armed() is True

        with sessionmaker(bind=operator_engine)() as operator_session:
            _durable(operator_session).disarm()
            operator_session.commit()

        with sessionmaker(bind=trader_engine)() as trader_session:
            assert _durable(trader_session).is_armed() is False
    finally:
        operator_engine.dispose()
        trader_engine.dispose()
