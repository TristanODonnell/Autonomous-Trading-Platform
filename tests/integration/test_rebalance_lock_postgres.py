"""The rebalance lock on real Postgres, with two connections ([3.8 #5], [3.8 #4], [3.8 #9]).

``pg_try_advisory_xact_lock`` does not block, so the two "processes" are two sessions
(two connections) driven from one thread: the second is started at a chosen point of
the first by a hook, which pins down the interleaving exactly.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from autonomous_trading_platform.application.services.quality_based_reallocation_service import (
    _REBALANCE_ADVISORY_LOCK_KEY,
    QualityBasedReallocationService,
)
from autonomous_trading_platform.storage.sor.models.allocation_overrides import (
    AllocationOverrides,
)
from autonomous_trading_platform.storage.sor.models.allocation_rebalance_history import (
    AllocationRebalanceHistory,
)
from autonomous_trading_platform.storage.sor.repositories.core.kill_switch_state_repository import (
    KillSwitchStateRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.operator_settings_repository import (
    OperatorSettingsRepository,
)
from tests.application.services.test_rebalance_concurrency import _seed_policy, _seed_strategy
from tests.utilities.postgres_schema import throwaway_postgres_schema

pytestmark = pytest.mark.integration


@pytest.fixture
def sessions() -> Iterator[sessionmaker[Session]]:
    with throwaway_postgres_schema() as (_engine, session_factory):
        seed = session_factory()
        # The shared seed helpers write metrics without their simulation run (SQLite
        # does not enforce the foreign key). The lock does not depend on it.
        seed.execute(
            text(
                "ALTER TABLE metrics_summary "
                "DROP CONSTRAINT fk_metrics_summary_run_id_simulation_runs"
            )
        )
        # The kill-switch row exists on any database that has run before; without it
        # the first reader inserts it and a second one waits on that insert.
        KillSwitchStateRepository(seed).get_current_state()
        _seed_policy(seed)
        # Unequal quality, so the first rebalance changes allocations ("completed",
        # which is what starts the interval; a no-op does not).
        _seed_strategy(seed, "alpha", sharpe=2.0, total_return=0.30)
        _seed_strategy(seed, "beta", sharpe=0.2, total_return=0.01)
        OperatorSettingsRepository(seed).update_current(
            {"auto_rebalance_enabled": True}, updated_by="test"
        )
        seed.commit()
        seed.close()
        yield session_factory


def _history(session_factory: sessionmaker[Session]) -> list[tuple[str, str]]:
    with session_factory() as session:
        rows = session.scalars(
            select(AllocationRebalanceHistory).order_by(AllocationRebalanceHistory.started_at)
        ).all()
        return sorted((row.rebalance_id, row.status) for row in rows)


def _statuses(session_factory: sessionmaker[Session]) -> list[str]:
    return sorted(status for _id, status in _history(session_factory))


def _run_other_process_when(
    service: QualityBasedReallocationService,
    method_name: str,
    other_process: Callable[[], Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Run ``other_process`` once, the moment ``service`` reaches ``method_name``."""
    original = getattr(service, method_name)
    fired = False

    def hooked(*args: Any, **kwargs: Any) -> Any:
        nonlocal fired
        if not fired:
            fired = True
            other_process()
        return original(*args, **kwargs)

    monkeypatch.setattr(service, method_name, hooked)


def _lock_is_free(session_factory: sessionmaker[Session]) -> bool:
    """Whether a third connection could take the rebalance lock right now."""
    with session_factory() as probe:
        free = bool(
            probe.execute(
                text("SELECT pg_try_advisory_xact_lock(:key)"),
                {"key": _REBALANCE_ADVISORY_LOCK_KEY},
            ).scalar()
        )
        probe.rollback()
        return free


# ---------------------------------------------------------------------------
# [3.8 #5] the guards run inside the lock
# ---------------------------------------------------------------------------


def test_a_rebalance_that_finishes_while_another_is_starting_is_not_repeated(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    """B has read "no rebalance in the last 24 hours" and is about to take the lock;
    A runs start to finish in that gap. With the guards ahead of the lock, B then took
    the free lock and rebalanced a second time inside the interval."""
    session_a, session_b = sessions(), sessions()
    try:
        results: dict[str, Any] = {}

        def process_a() -> None:
            results["a"] = QualityBasedReallocationService(session=session_a).rebalance(
                actor="process-a"
            )

        service_b = QualityBasedReallocationService(session=session_b)
        _run_other_process_when(service_b, "_try_acquire_advisory_lock", process_a, monkeypatch)
        result_b = service_b.rebalance(actor="process-b")

        assert results["a"].skipped_reason is None
        assert results["a"].allocation_changes_count > 0
        assert result_b.skipped_reason == "interval_guard"
        assert result_b.allocation_changes_count == 0
        assert _statuses(sessions) == ["completed", "skipped_interval"]
    finally:
        session_a.close()
        session_b.close()


def test_a_retried_run_id_that_finishes_in_the_gap_is_recognised(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Same race for the retry guard: two callers hold the same rebalance_run_id."""
    session_a, session_b = sessions(), sessions()
    try:

        def process_a() -> None:
            QualityBasedReallocationService(session=session_a).rebalance(
                actor="process-a", rebalance_run_id="nightly-2026-11-04"
            )

        service_b = QualityBasedReallocationService(session=session_b)
        _run_other_process_when(service_b, "_try_acquire_advisory_lock", process_a, monkeypatch)
        result_b = service_b.rebalance(actor="process-b", rebalance_run_id="nightly-2026-11-04")

        assert result_b.skipped_reason == "retry_detected"
        assert _history(sessions) == [("nightly-2026-11-04", "completed")]
    finally:
        session_a.close()
        session_b.close()


def test_a_rebalance_started_while_another_holds_the_lock_is_skipped(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    session_a, session_b = sessions(), sessions()
    try:
        results: dict[str, Any] = {}

        def process_b() -> None:
            results["b"] = QualityBasedReallocationService(session=session_b).rebalance(
                actor="process-b"
            )
            with sessions() as observer:
                results["overrides_seen_mid_flight"] = observer.scalars(
                    select(AllocationOverrides)
                ).all()

        service_a = QualityBasedReallocationService(session=session_a)
        # A is past its guards, has written its overrides and has not committed.
        _run_other_process_when(service_a, "_audit", process_b, monkeypatch)
        result_a = service_a.rebalance(actor="process-a")

        assert result_a.skipped_reason is None
        assert results["b"].skipped_reason == "concurrent_lock"
        assert results["b"].lock_acquired is False
        assert results["overrides_seen_mid_flight"] == []
        assert _statuses(sessions) == ["completed", "skipped_concurrent"]
    finally:
        session_a.close()
        session_b.close()


def test_the_lock_is_free_again_after_a_rebalance_and_after_a_failure(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    session_a = sessions()
    try:
        service = QualityBasedReallocationService(session=session_a)

        def boom(*_args: Any, **_kwargs: Any) -> None:
            raise RuntimeError("scores unavailable")

        monkeypatch.setattr(service, "_persist_quality_scores", boom)
        with pytest.raises(RuntimeError):
            service.rebalance(actor="process-a")
        assert _lock_is_free(sessions)
        monkeypatch.undo()

        result = QualityBasedReallocationService(session=session_a).rebalance(actor="process-a")
        assert result.skipped_reason is None
        assert _lock_is_free(sessions)
    finally:
        session_a.close()


# ---------------------------------------------------------------------------
# [3.8 #4] the "running" history row is not a lock
# ---------------------------------------------------------------------------


def test_the_running_row_of_a_rebalance_in_flight_is_invisible_to_other_connections(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The row is written inside the rebalance's own transaction and only committed with
    its final status, so under READ COMMITTED no other session can ever read
    status="running". A guard that looked for such a row could not see a concurrent
    rebalance; the advisory lock is what stops the second caller."""
    session_a = sessions()
    try:
        seen: dict[str, Any] = {}

        def another_connection_looks() -> None:
            with sessions() as observer:
                seen["rows"] = observer.scalars(select(AllocationRebalanceHistory)).all()
            seen["lock_free"] = _lock_is_free(sessions)

        service_a = QualityBasedReallocationService(session=session_a)
        _run_other_process_when(service_a, "_audit", another_connection_looks, monkeypatch)
        result_a = service_a.rebalance(actor="process-a")

        assert result_a.skipped_reason is None
        assert seen["rows"] == [], "an uncommitted running row was visible to another session"
        assert seen["lock_free"] is False
        assert _statuses(sessions) == ["completed"]
    finally:
        session_a.close()


# ---------------------------------------------------------------------------
# [3.8 #9] the lock is held from the guards to the final commit
# ---------------------------------------------------------------------------

_STEPS_OF_AN_APPLIED_REBALANCE = (
    "_load_strategy_inputs",
    "_persist_quality_scores",
    "_write_auto_overrides",
    "_audit",
    "_emit_rebalance_notification",
)


def test_the_lock_is_held_at_every_step_of_an_applied_rebalance(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A commit anywhere between taking the lock and the final commit would release it
    early; another connection tries to take it at each step and must be refused."""
    with sessions() as setup:
        OperatorSettingsRepository(setup).update_current(
            {"notify_allocation_rebalance_events": True}, updated_by="test"
        )
    session_a = sessions()
    try:
        lock_free_at: dict[str, bool] = {}
        service_a = QualityBasedReallocationService(session=session_a)
        for step in _STEPS_OF_AN_APPLIED_REBALANCE:

            def probe(step: str = step) -> None:
                lock_free_at[step] = _lock_is_free(sessions)

            _run_other_process_when(service_a, step, probe, monkeypatch)

        result = service_a.rebalance(actor="process-a")

        assert result.skipped_reason is None
        assert result.allocation_changes_count > 0
        assert lock_free_at == dict.fromkeys(_STEPS_OF_AN_APPLIED_REBALANCE, False)
        assert _lock_is_free(sessions)
    finally:
        session_a.close()
