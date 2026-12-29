"""The trading freeze stops trading until a person resets it.

``TradingFreezeService`` was a stub: ``freeze_trading`` printed a line and
``is_trading_frozen`` always answered False, so a failed reconciliation or a safety
error "froze" trading and the next tick sent orders anyway. The freeze is now a row in
the system of record: set by the process that trades, seen by every process, cleared
only by the operator's resume.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from autonomous_trading_platform.execution.services import trading_freeze_service as module
from autonomous_trading_platform.execution.services.trading_freeze_service import (
    TradingFreezeService,
)
from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
from autonomous_trading_platform.storage.sor.models.trading_freeze_state import (
    TradingFreezeStateRow,
)
from autonomous_trading_platform.storage.sor.repositories.core.trading_freeze_state_repository import (
    TradingFreezeStateRepository,
)


@pytest.fixture()
def engine(tmp_path: Path) -> Iterator[Engine]:
    """A database on disk, so two sessions are two connections, as two processes are."""
    engine = create_engine(f"sqlite:///{tmp_path / 'freeze.db'}")
    TradingFreezeStateRow.__table__.create(engine)
    AuditLogRow.__table__.create(engine)
    module.reset_unpersisted_freeze_for_tests()
    try:
        yield engine
    finally:
        module.reset_unpersisted_freeze_for_tests()
        engine.dispose()


def _audit_events(engine: Engine, event_type: str) -> list[AuditLogRow]:
    with Session(engine) as session:
        return list(
            session.scalars(select(AuditLogRow).where(AuditLogRow.event_type == event_type))
        )


def test_nothing_is_frozen_before_the_first_freeze_and_asking_writes_nothing(
    engine: Engine,
) -> None:
    with Session(engine) as session:
        assert TradingFreezeService(session=session).is_trading_frozen() is False
        assert session.scalars(select(TradingFreezeStateRow)).all() == []


def test_a_freeze_is_seen_by_another_process(engine: Engine) -> None:
    with Session(engine) as trading_session, Session(engine) as operator_session:
        operator_view = TradingFreezeService(session=operator_session)
        assert operator_view.is_trading_frozen() is False

        TradingFreezeService(session=trading_session).freeze_trading(
            reason="reconciliation_failure: broker answered 503", source="scheduler"
        )

        # Asked again on a session that already read "not frozen".
        assert operator_view.is_trading_frozen() is True
        state = operator_view.get_state()
        assert state is not None
        assert state.reason == "reconciliation_failure: broker answered 503"
        assert state.source == "scheduler"
        assert state.frozen_at is not None


def test_a_freeze_outlives_the_callers_rollback_and_commits_none_of_its_work(
    engine: Engine,
) -> None:
    with Session(engine) as session:
        # The caller is in the middle of a unit of work that then fails.
        half_done = TradingFreezeStateRow(id="half-done-work", is_frozen=False)
        session.add(half_done)

        TradingFreezeService(session=session).freeze_trading(reason="boom", source="cycle")
        session.rollback()

    with Session(engine) as later:
        assert TradingFreezeService(session=later).is_trading_frozen() is True
        assert later.get(TradingFreezeStateRow, "half-done-work") is None


def test_the_first_reason_is_kept_and_the_freeze_is_audited_once(engine: Engine) -> None:
    with Session(engine) as session:
        service = TradingFreezeService(session=session)
        service.freeze_trading(reason="first", source="scheduler")
        service.freeze_trading(reason="second", source="auto_demotion")

        state = service.get_state()
        assert state is not None
        assert (state.reason, state.source) == ("first", "scheduler")

    events = _audit_events(engine, "TRADING_FROZEN")
    assert len(events) == 1
    assert "first" in events[0].message


def test_only_a_reset_clears_the_freeze(engine: Engine) -> None:
    with Session(engine) as session:
        service = TradingFreezeService(session=session)
        service.freeze_trading(reason="mismatch", source="scheduler")

        assert service.clear_freeze(cleared_by="alice", reason="checked the books") is True
        session.commit()

    with Session(engine) as later:
        service = TradingFreezeService(session=later)
        assert service.is_trading_frozen() is False
        state = service.get_state()
        assert state is not None
        assert state.cleared_by == "alice"
        assert state.cleared_reason == "checked the books"
        assert state.cleared_at is not None
        # What it was frozen for stays on the row.
        assert state.reason == "mismatch"
        # Nothing to clear the second time.
        assert service.clear_freeze(cleared_by="alice", reason="again") is False


def test_a_freeze_after_a_reset_freezes_again_with_the_new_reason(engine: Engine) -> None:
    with Session(engine) as session:
        service = TradingFreezeService(session=session)
        service.freeze_trading(reason="first", source="scheduler")
        service.clear_freeze(cleared_by="alice", reason="ok")
        session.commit()
        service.freeze_trading(reason="second", source="scheduler")

        state = service.get_state()
        assert state is not None
        assert state.is_frozen is True
        assert state.reason == "second"
        assert state.cleared_by is None

    assert len(_audit_events(engine, "TRADING_FROZEN")) == 2


def test_a_freeze_state_that_cannot_be_read_counts_as_frozen(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    def unreadable(self: TradingFreezeStateRepository) -> None:
        raise RuntimeError("database is gone")

    with Session(engine) as session:
        service = TradingFreezeService(session=session)
        with (
            pytest.MonkeyPatch.context() as patch,
            caplog.at_level(logging.ERROR),
        ):
            patch.setattr(TradingFreezeStateRepository, "read_current_state", unreadable)
            assert service.is_trading_frozen() is True

    assert any(
        getattr(record, "swallowed_fault", None) == "trading_freeze.state_unreadable"
        or "trading_freeze.state_unreadable" in record.getMessage()
        for record in caplog.records
    )


def test_a_freeze_that_cannot_be_written_still_freezes_this_process(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    def unwritable(self: TradingFreezeStateRepository, **_: object) -> bool:
        raise RuntimeError("database is gone")

    with Session(engine) as session:
        service = TradingFreezeService(session=session)
        with pytest.MonkeyPatch.context() as patch, caplog.at_level(logging.ERROR):
            patch.setattr(TradingFreezeStateRepository, "freeze", unwritable)
            # Does not raise: it is called while another failure is being handled.
            service.freeze_trading(reason="mismatch", source="scheduler")

        # The database says nothing, the process still refuses to trade.
        assert service.get_state() is None
        assert service.is_trading_frozen() is True
        assert TradingFreezeService().is_trading_frozen() is True

        # The operator's reset clears that too.
        assert service.clear_freeze(cleared_by="alice", reason="database is back") is True
        assert service.is_trading_frozen() is False

    assert any("trading_freeze.not_persisted" in record.getMessage() for record in caplog.records)


def test_a_service_without_a_session_uses_the_platform_database(
    monkeypatch: pytest.MonkeyPatch, engine: Engine
) -> None:
    import autonomous_trading_platform.db as platform_db

    monkeypatch.setattr(platform_db, "get_session", lambda: Session(engine))

    TradingFreezeService().freeze_trading(reason="mismatch", source="auto_demotion")

    assert TradingFreezeService().is_trading_frozen() is True
    assert TradingFreezeService().clear_freeze(cleared_by="alice", reason="ok") is True
    assert TradingFreezeService().is_trading_frozen() is False
