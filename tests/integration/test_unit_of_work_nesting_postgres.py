"""SorUnitOfWork inner scopes on real Postgres, seen from a second connection ([3.8 #7])."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from autonomous_trading_platform.contracts.runtime.audit_log import AuditLogEvent
from autonomous_trading_platform.runtime.services.audit_logging_service import (
    AuditLoggingService,
)
from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork
from tests.utilities.postgres_schema import throwaway_postgres_schema

pytestmark = pytest.mark.integration

_LOCK_KEY = 815_007


@pytest.fixture
def sessions() -> Iterator[sessionmaker[Session]]:
    with throwaway_postgres_schema() as (_engine, session_factory):
        yield session_factory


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


def _seen_by_another_connection(sessions: sessionmaker[Session]) -> list[str]:
    with sessions() as other:
        return sorted(other.scalars(select(AuditLogRow.message)).all())


def _lock_is_free(sessions: sessionmaker[Session]) -> bool:
    with sessions() as other:
        free = bool(
            other.execute(
                text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": _LOCK_KEY}
            ).scalar()
        )
        other.rollback()
        return free


def test_inner_scope_neither_publishes_rows_nor_releases_a_transaction_lock(
    sessions: sessionmaker[Session],
) -> None:
    session = sessions()
    try:
        with SorUnitOfWork(session) as outer:
            assert session.execute(
                text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": _LOCK_KEY}
            ).scalar()
            outer.audit_logs.add(_event("outer-first"))

            # The audit logger opens its own scope for the event.
            AuditLoggingService(session).record_run_started(run_id="run-1", component="test")

            assert _seen_by_another_connection(sessions) == []
            assert _lock_is_free(sessions) is False
            outer.audit_logs.add(_event("outer-last"))

        assert _seen_by_another_connection(sessions) == [
            "Run started",
            "outer-first",
            "outer-last",
        ]
        assert _lock_is_free(sessions)
    finally:
        session.close()


def test_failed_inner_scope_keeps_the_outer_unit_and_its_lock(
    sessions: sessionmaker[Session],
) -> None:
    session = sessions()
    try:
        with SorUnitOfWork(session) as outer:
            session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK_KEY})
            outer.audit_logs.add(_event("outer-first"))

            with pytest.raises(RuntimeError), SorUnitOfWork(session) as inner:
                inner.audit_logs.add(_event("inner"))
                session.flush()
                raise RuntimeError("inner scope fails")

            assert _lock_is_free(sessions) is False
            outer.audit_logs.add(_event("outer-last"))

        assert _seen_by_another_connection(sessions) == ["outer-first", "outer-last"]
    finally:
        session.close()


def test_scope_entered_after_a_read_commits(sessions: sessionmaker[Session]) -> None:
    session = sessions()
    try:
        session.scalars(select(AuditLogRow.message)).all()
        with SorUnitOfWork(session) as uow:
            uow.audit_logs.add(_event("after-read"))
        assert _seen_by_another_connection(sessions) == ["after-read"]
    finally:
        session.close()
