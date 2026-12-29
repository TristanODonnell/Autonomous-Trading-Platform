"""SorUnitOfWork scopes opened inside another scope on the same session ([3.8 #7]).

The outermost scope owns the transaction: it commits or rolls back. A scope opened
inside it is a savepoint: it never commits and never rolls back the outer scope's work.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from autonomous_trading_platform.contracts.runtime.audit_log import AuditLogEvent
from autonomous_trading_platform.runtime.services.audit_logging_service import (
    AuditLoggingService,
)
from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork


@pytest.fixture
def engine() -> Iterator[Engine]:
    # One shared in-memory connection, with the driver's own transaction handling
    # switched off so that BEGIN, SAVEPOINT and ROLLBACK behave as they do on Postgres.
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )

    @event.listens_for(engine, "connect")
    def _no_driver_transactions(dbapi_connection, _record) -> None:  # type: ignore[no-untyped-def]
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _emit_begin(connection) -> None:  # type: ignore[no-untyped-def]
        connection.exec_driver_sql("BEGIN")

    AuditLogRow.__table__.create(engine)  # type: ignore[attr-defined]
    yield engine
    engine.dispose()


def _event(name: str) -> AuditLogEvent:
    return AuditLogEvent(
        event_id=name,
        run_id=None,
        event_type="TEST",
        component="test",
        event_timestamp=datetime.now(UTC),
        message=name,
        metadata=None,
    )


def _committed(engine: Engine) -> list[str]:
    """What a later transaction can see: only committed rows survive the rollback."""
    with Session(engine) as session:
        session.rollback()
        return sorted(session.scalars(select(AuditLogRow.event_id)).all())


def test_inner_scope_does_not_commit_the_outer_scope_s_work(engine: Engine) -> None:
    """The outer unit fails after an inner scope has finished: nothing of it may stay."""
    session = Session(engine)
    with pytest.raises(RuntimeError), SorUnitOfWork(session) as outer:
        outer.audit_logs.add(_event("outer-first"))
        with SorUnitOfWork(session) as inner:
            inner.audit_logs.add(_event("inner"))
        raise RuntimeError("outer unit fails after the inner scope finished")

    assert _committed(engine) == []
    session.close()


def test_inner_scope_leaves_the_outer_transaction_open(engine: Engine) -> None:
    session = Session(engine)
    commits: list[str] = []

    @event.listens_for(session, "after_transaction_end")
    def _outer_transaction_ended(_session, transaction) -> None:  # type: ignore[no-untyped-def]
        if transaction.parent is None:
            commits.append("commit")

    with SorUnitOfWork(session) as outer:
        outer.audit_logs.add(_event("outer-first"))
        with SorUnitOfWork(session) as inner:
            inner.audit_logs.add(_event("inner"))
        assert commits == []
        outer.audit_logs.add(_event("outer-last"))

    assert commits == ["commit"]
    assert _committed(engine) == ["inner", "outer-first", "outer-last"]
    session.close()


def test_failed_inner_scope_rolls_back_only_its_own_work(engine: Engine) -> None:
    """The caller handles the inner failure and carries on: the outer unit stays whole."""
    session = Session(engine)
    with SorUnitOfWork(session) as outer:
        outer.audit_logs.add(_event("outer-first"))
        with pytest.raises(RuntimeError), SorUnitOfWork(session) as inner:
            inner.audit_logs.add(_event("inner"))
            session.flush()
            raise RuntimeError("inner scope fails")
        outer.audit_logs.add(_event("outer-last"))

    assert _committed(engine) == ["outer-first", "outer-last"]
    session.close()


def test_unhandled_inner_failure_rolls_back_the_whole_unit(engine: Engine) -> None:
    session = Session(engine)
    with pytest.raises(RuntimeError), SorUnitOfWork(session) as outer:
        outer.audit_logs.add(_event("outer-first"))
        with SorUnitOfWork(session) as inner:
            inner.audit_logs.add(_event("inner"))
            raise RuntimeError("inner scope fails")

    assert _committed(engine) == []
    session.close()


def test_three_levels_commit_together(engine: Engine) -> None:
    session = Session(engine)
    with SorUnitOfWork(session) as one:
        one.audit_logs.add(_event("one"))
        with SorUnitOfWork(session) as two:
            two.audit_logs.add(_event("two"))
            with SorUnitOfWork(session) as three:
                three.audit_logs.add(_event("three"))
            assert _committed_count_inside(session) == 3
    assert _committed(engine) == ["one", "three", "two"]
    session.close()


def _committed_count_inside(session: Session) -> int:
    return len(session.scalars(select(AuditLogRow.event_id)).all())


def test_audit_event_logged_inside_a_unit_is_part_of_that_unit(engine: Engine) -> None:
    """The real case: AuditLoggingService opens its own scope for every event."""
    session = Session(engine)
    audit = AuditLoggingService(session)
    with pytest.raises(RuntimeError), SorUnitOfWork(session) as outer:
        outer.audit_logs.add(_event("outer-first"))
        audit.record_run_started(run_id="run-1", component="test")
        raise RuntimeError("the unit fails after logging")

    assert _committed(engine) == []
    session.close()


# ---------------------------------------------------------------------------
# The other direction: a scope that is not inside another one still commits
# ---------------------------------------------------------------------------


def test_scope_entered_after_the_session_has_read_still_commits(engine: Engine) -> None:
    """Almost every caller reads before its first scope, so the session is already in
    a transaction when the scope opens. The scope must commit all the same: the order
    path relies on an intent being durable before the order is sent."""
    session = Session(engine)
    session.scalars(select(AuditLogRow.event_id)).all()
    assert session.in_transaction()

    with SorUnitOfWork(session) as uow:
        uow.audit_logs.add(_event("after-read"))

    assert _committed(engine) == ["after-read"]
    session.close()


def test_scopes_one_after_another_each_commit(engine: Engine) -> None:
    session = Session(engine)
    with SorUnitOfWork(session) as first:
        first.audit_logs.add(_event("first"))
    assert _committed(engine) == ["first"]

    with pytest.raises(RuntimeError), SorUnitOfWork(session) as second:
        second.audit_logs.add(_event("second"))
        raise RuntimeError("second unit fails")
    assert _committed(engine) == ["first"]

    with SorUnitOfWork(session) as third:
        third.audit_logs.add(_event("third"))
    assert _committed(engine) == ["first", "third"]
    session.close()


def test_scope_after_a_direct_commit_inside_an_outer_scope_commits_its_own_work(
    engine: Engine,
) -> None:
    """Code inside a scope that commits the session itself has ended the outer
    transaction; a scope opened after that owns a new one and must commit it."""
    session = Session(engine)
    with pytest.raises(RuntimeError), SorUnitOfWork(session) as outer:
        outer.audit_logs.add(_event("outer-first"))
        session.commit()
        with SorUnitOfWork(session) as later:
            later.audit_logs.add(_event("later"))
        assert _committed(engine) == ["later", "outer-first"]
        raise RuntimeError("outer scope fails at the end")

    assert _committed(engine) == ["later", "outer-first"]
    session.close()


def test_same_unit_of_work_object_can_be_entered_inside_itself(engine: Engine) -> None:
    session = Session(engine)
    uow = SorUnitOfWork(session)
    with pytest.raises(RuntimeError), uow:
        uow.audit_logs.add(_event("outer-first"))
        with uow:
            uow.audit_logs.add(_event("inner"))
        raise RuntimeError("fails after the inner scope")
    assert _committed(engine) == []

    with uow:
        uow.audit_logs.add(_event("again"))
    assert _committed(engine) == ["again"]
    session.close()
