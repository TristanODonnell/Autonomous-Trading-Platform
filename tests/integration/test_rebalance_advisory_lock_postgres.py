"""The rebalance advisory lock on a real Postgres, with two connections ([2.2]).

Every other test of the lock runs on SQLite, where the helper returns True without asking
the database anything, or patches the helper. So nothing proved that a second rebalance on
another connection is actually turned away. These tests call the lock helper itself, not
QualityBasedReallocationService.rebalance(): the order in which rebalance() takes the lock
is a separate concern (backlog [3.8 #5]).
"""

from __future__ import annotations

import threading
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.quality_based_reallocation_service import (
    _REBALANCE_ADVISORY_LOCK_KEY,
    QualityBasedReallocationService,
)
from tests.utilities.postgres import require_postgres_url

pytestmark = pytest.mark.integration

_try_lock = QualityBasedReallocationService._try_acquire_advisory_lock


# The rebalance lock is one lock per database, so two of these tests running at the same
# time against the same Postgres (pytest-xdist workers, two developers, two CI jobs) would
# see each other's locks. Each test therefore holds this second, unrelated advisory lock for
# its whole duration, which makes them take turns whatever runs them.
_TEST_MUTEX_KEY = _REBALANCE_ADVISORY_LOCK_KEY ^ 0x5EED_7E57


@pytest.fixture()
def engine() -> Iterator[Engine]:
    engine = create_engine(require_postgres_url(), pool_size=4, max_overflow=0)
    mutex = create_engine(require_postgres_url(), isolation_level="AUTOCOMMIT")
    try:
        with mutex.connect() as turn:
            turn.execute(text("SELECT pg_advisory_lock(:key)"), {"key": _TEST_MUTEX_KEY})
            try:
                yield engine
            finally:
                turn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": _TEST_MUTEX_KEY})
    finally:
        engine.dispose()
        mutex.dispose()


@pytest.fixture()
def two_sessions(engine: Engine) -> Iterator[tuple[Session, Session]]:
    """Two sessions on two separate connections, each in its own transaction."""
    first, second = Session(engine), Session(engine)
    try:
        assert _backend_pid(first) != _backend_pid(second), "need two separate connections"
        yield first, second
    finally:
        first.rollback()
        second.rollback()
        first.close()
        second.close()


def _backend_pid(session: Session) -> int:
    return int(session.execute(text("SELECT pg_backend_pid()")).scalar_one())


def _holders(engine: Engine) -> list[int]:
    """Backend pids holding the rebalance advisory lock right now."""
    # pg_locks splits a bigint advisory key into two 32-bit halves.
    high, low = _REBALANCE_ADVISORY_LOCK_KEY >> 32, _REBALANCE_ADVISORY_LOCK_KEY & 0xFFFFFFFF
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT pid FROM pg_locks WHERE locktype = 'advisory' AND granted "
                "AND classid::bigint = :high AND objid::bigint = :low AND objsubid = 1"
            ),
            {"high": high, "low": low},
        ).all()
    return [int(row[0]) for row in rows]


def test_the_lock_key_is_a_valid_positive_bigint() -> None:
    assert 0 < _REBALANCE_ADVISORY_LOCK_KEY < 2**63


def test_second_connection_is_refused_while_the_first_holds_the_lock(
    two_sessions: tuple[Session, Session], engine: Engine
) -> None:
    first, second = two_sessions

    assert _try_lock(first) is True
    assert _holders(engine) == [_backend_pid(first)]

    # The second rebalance must skip: this is the whole point of the lock.
    assert _try_lock(second) is False
    assert _try_lock(second) is False, "asking again must not wait or succeed"
    assert _holders(engine) == [_backend_pid(first)]


def test_commit_releases_the_lock_for_the_other_connection(
    two_sessions: tuple[Session, Session], engine: Engine
) -> None:
    first, second = two_sessions

    assert _try_lock(first) is True
    assert _try_lock(second) is False

    first.commit()

    assert _holders(engine) == []
    assert _try_lock(second) is True
    assert _holders(engine) == [_backend_pid(second)]
    # And now the first is the one turned away.
    assert _try_lock(first) is False


def test_rollback_releases_the_lock(two_sessions: tuple[Session, Session], engine: Engine) -> None:
    # A rebalance that fails and rolls back must not leave the next one locked out.
    first, second = two_sessions

    assert _try_lock(first) is True
    first.rollback()

    assert _holders(engine) == []
    assert _try_lock(second) is True


def test_the_holder_can_take_the_lock_again_in_the_same_transaction(
    two_sessions: tuple[Session, Session],
) -> None:
    # Advisory locks are re-entrant per session: a second call on the holder's own
    # connection succeeds. The lock therefore guards against other connections only, never
    # against a second call inside one transaction.
    first, second = two_sessions

    assert _try_lock(first) is True
    assert _try_lock(first) is True
    assert _try_lock(second) is False

    first.commit()
    assert _try_lock(second) is True, "one commit releases every level of a transaction lock"


def test_a_closed_connection_does_not_keep_the_lock(engine: Engine) -> None:
    # A process that dies mid-rebalance drops its connection; the lock must go with it.
    holder = Session(engine)
    assert _try_lock(holder) is True
    holder_pid = _backend_pid(holder)
    assert _holders(engine) == [holder_pid]

    holder.connection().invalidate()
    holder.close()

    waiter = Session(engine)
    try:
        assert _try_lock(waiter) is True
    finally:
        waiter.rollback()
        waiter.close()


def test_of_many_connections_racing_exactly_one_wins(engine: Engine) -> None:
    workers = 4
    start = threading.Barrier(workers)
    release = threading.Event()
    results: list[bool] = []
    errors: list[BaseException] = []
    results_lock = threading.Lock()
    all_answered = threading.Semaphore(0)

    def worker() -> None:
        session = Session(engine)
        try:
            start.wait(timeout=10)
            acquired = _try_lock(session)
            with results_lock:
                results.append(acquired)
            all_answered.release()
            # Keep the transaction open until every worker has answered, so the winner
            # cannot commit early and let a second worker in.
            release.wait(timeout=10)
        except BaseException as exc:  # noqa: BLE001 - reported by the main thread
            errors.append(exc)
            all_answered.release()
        finally:
            session.rollback()
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for _ in range(workers):
        assert all_answered.acquire(timeout=15), "a worker never answered"
    release.set()
    for thread in threads:
        thread.join(timeout=15)

    assert errors == []
    assert sorted(results) == [False] * (workers - 1) + [True]
    assert _holders(engine) == []
