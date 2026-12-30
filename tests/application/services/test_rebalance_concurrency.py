from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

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
from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
from autonomous_trading_platform.storage.sor.models.capital_allocation_policies import (
    CapitalAllocationPolicies,
)
from autonomous_trading_platform.storage.sor.models.metrics_summary import MetricsSummary
from autonomous_trading_platform.storage.sor.models.strategy_configs import StrategyConfigs
from autonomous_trading_platform.storage.sor.models.strategy_governance import (
    StrategyGovernance,
)
from autonomous_trading_platform.storage.sor.repositories.core.kill_switch_state_repository import (
    KillSwitchStateRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.operator_settings_repository import (
    OperatorSettingsRepository,
)

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _seed_policy(session: Session, *, max_pct: float = 0.80) -> None:
    session.add(
        CapitalAllocationPolicies(
            policy_id="paper_default",
            approval_status="approved_paper",
            performance_tier=None,
            max_pct_of_capital=max_pct,
            max_position_size_usd=None,
            max_drawdown_allowed=0.20,
            is_active=True,
            created_at=datetime.now(UTC),
            notes="test",
        )
    )
    session.flush()


def _seed_strategy(
    session: Session,
    strategy_id: str,
    *,
    sharpe: float = 1.0,
    total_return: float = 0.10,
    max_drawdown: float = 0.05,
) -> None:
    now = datetime.now(UTC)
    run_id = f"run_{strategy_id}"
    session.add(
        StrategyConfigs(
            strategy_id=strategy_id,
            config_hash=f"{strategy_id}_hash",
            config_json={"strategy_id": strategy_id},
            created_at=now,
            strategy_type="test",
            metadata_json={},
        )
    )
    session.add(
        StrategyGovernance(
            strategy_id=strategy_id,
            config_hash=f"{strategy_id}_hash",
            current_state="approved_for_paper_trading",
            experiment_id="test",
            source_run_id=None,
            submitted_at=now,
            updated_at=now,
            submitted_by="test",
        )
    )
    session.add(
        MetricsSummary(
            metrics_snapshot_id=f"metrics_{strategy_id}",
            run_id=run_id,
            created_at=now,
            total_return=total_return,
            sharpe_ratio=sharpe,
            max_drawdown=max_drawdown,
            trade_count=20,
            winning_trade_count=12,
            losing_trade_count=8,
            volatility=0.10,
            metrics_json={"strategy_id": strategy_id, "win_rate": 0.60},
        )
    )
    session.flush()


def _running_row(
    rebalance_id: str = "running-lock-1", run_id: str | None = None
) -> AllocationRebalanceHistory:
    return AllocationRebalanceHistory(
        rebalance_id=rebalance_id,
        run_id=run_id,
        actor="auto_rebalance",
        trigger_source="scheduler",
        status="running",
        skipped_reason=None,
        started_at=datetime.now(UTC),
        completed_at=None,
    )


def _make_service(session: Session) -> QualityBasedReallocationService:
    return QualityBasedReallocationService(session=session)


# ---------------------------------------------------------------------------
# Lock acquisition
# ---------------------------------------------------------------------------


def test_first_rebalance_acquires_lock_and_succeeds(db_session: Session) -> None:
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )

    result = _make_service(db_session).rebalance(actor="test")

    assert result.lock_acquired is True
    assert result.skipped_reason is None or result.skipped_reason == "all_changes_below_threshold"


def test_advisory_lock_key_is_stable_positive_int64() -> None:
    assert isinstance(_REBALANCE_ADVISORY_LOCK_KEY, int)
    assert 0 < _REBALANCE_ADVISORY_LOCK_KEY <= 0x7FFFFFFFFFFFFFFF


def test_try_acquire_advisory_lock_returns_true_for_sqlite(db_session: Session) -> None:
    # SQLite dialect → advisory lock function transparently returns True.
    acquired = QualityBasedReallocationService._try_acquire_advisory_lock(db_session)
    assert acquired is True


# ---------------------------------------------------------------------------
# The "running" history row is not a lock ([3.8 #4])
#
# A rebalance writes its running row inside its own transaction and commits it only
# with the final status, so no other session can read status="running" while it runs
# (shown on Postgres in tests/integration/test_rebalance_lock_postgres.py). The guard
# that looked for such a row is gone; the advisory lock is the concurrency guard, and
# the tests below this section cover the skip it produces.
# ---------------------------------------------------------------------------


def test_a_visible_running_row_does_not_block_the_rebalance(db_session: Session) -> None:
    """A committed running row can only be left behind by something other than a live
    rebalance. It used to block every rebalance for four hours."""
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )
    db_session.add(_running_row())
    db_session.flush()

    result = _make_service(db_session).rebalance(actor="test")

    assert result.skipped_reason != "concurrent_lock"
    assert result.lock_acquired is True


def test_only_one_active_override_set_after_concurrent_attempts(db_session: Session) -> None:
    """A wins; B cannot take the advisory lock and skips.
    Final state: A's overrides are the only active ones."""
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    _seed_strategy(db_session, "beta")
    # min_rebalance_interval_hours=0 disables the interval guard so that B is stopped
    # by the lock and nothing else.
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True, "min_rebalance_interval_hours": 0.0},
        updated_by="test",
    )

    # Rebalance A runs first.
    result_a = _make_service(db_session).rebalance(actor="test", run_id="run-A")
    assert result_a.skipped_reason != "concurrent_lock"

    with patch.object(
        QualityBasedReallocationService,
        "_try_acquire_advisory_lock",
        return_value=False,
    ):
        result_b = _make_service(db_session).rebalance(actor="test", run_id="run-B")
    assert result_b.skipped_reason == "concurrent_lock"

    # Only the overrides from run A exist (run B wrote nothing).
    active_overrides = db_session.scalars(
        select(AllocationOverrides).where(AllocationOverrides.is_active.is_(True))
    ).all()
    for override in active_overrides:
        assert "run-B" not in override.override_reason


# ---------------------------------------------------------------------------
# Advisory lock mock path
# ---------------------------------------------------------------------------


def test_advisory_lock_unavailable_skips_rebalance(db_session: Session) -> None:
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )

    with patch.object(
        QualityBasedReallocationService,
        "_try_acquire_advisory_lock",
        return_value=False,
    ):
        result = _make_service(db_session).rebalance(actor="test")

    assert result.skipped_reason == "concurrent_lock"
    assert result.lock_acquired is False


def test_advisory_lock_unavailable_emits_skipped_concurrent_audit(db_session: Session) -> None:
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )

    with patch.object(
        QualityBasedReallocationService,
        "_try_acquire_advisory_lock",
        return_value=False,
    ):
        _make_service(db_session).rebalance(actor="test")

    skipped_events = (
        db_session.query(AuditLogRow)
        .filter_by(event_type="STRATEGY_ALLOCATION_REBALANCE_SKIPPED")
        .all()
    )
    assert len(skipped_events) == 1
    metadata = skipped_events[0].metadata_
    assert metadata is not None
    assert metadata.get("skipped_reason") == "concurrent_lock"


def test_advisory_lock_unavailable_does_not_write_overrides(db_session: Session) -> None:
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )

    with patch.object(
        QualityBasedReallocationService,
        "_try_acquire_advisory_lock",
        return_value=False,
    ):
        _make_service(db_session).rebalance(actor="test")

    assert db_session.query(AllocationOverrides).count() == 0


# ---------------------------------------------------------------------------
# Failure handling and rollback
# ---------------------------------------------------------------------------


def test_failed_rebalance_rolls_back_override_mutations(db_session: Session) -> None:
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )

    with (
        patch.object(
            QualityBasedReallocationService,
            "_compute_proposals",
            side_effect=RuntimeError("injected failure"),
        ),
        pytest.raises(RuntimeError, match="injected failure"),
    ):
        _make_service(db_session).rebalance(actor="test")

    # No active overrides from the failed run.
    assert db_session.query(AllocationOverrides).filter_by(is_active=True).count() == 0


def test_failed_rebalance_writes_failed_history_row(db_session: Session) -> None:
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )

    with (
        patch.object(
            QualityBasedReallocationService,
            "_compute_proposals",
            side_effect=RuntimeError("injected failure"),
        ),
        pytest.raises(RuntimeError),
    ):
        _make_service(db_session).rebalance(actor="test", run_id="failing-run")

    failed_rows = db_session.query(AllocationRebalanceHistory).filter_by(status="failed").all()
    assert len(failed_rows) == 1
    assert failed_rows[0].run_id == "failing-run"


def test_failed_rebalance_emits_failure_audit_event(db_session: Session) -> None:
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )

    with (
        patch.object(
            QualityBasedReallocationService,
            "_compute_proposals",
            side_effect=RuntimeError("injected failure"),
        ),
        pytest.raises(RuntimeError),
    ):
        _make_service(db_session).rebalance(actor="test")

    failure_events = (
        db_session.query(AuditLogRow)
        .filter_by(event_type="STRATEGY_ALLOCATION_REBALANCE_FAILED")
        .all()
    )
    assert len(failure_events) == 1


def test_lock_releases_after_failure_so_next_run_can_proceed(db_session: Session) -> None:
    """After a failed run the lock row is rolled back, so a subsequent run is not blocked."""
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )

    with (
        patch.object(
            QualityBasedReallocationService,
            "_compute_proposals",
            side_effect=RuntimeError("injected failure"),
        ),
        pytest.raises(RuntimeError),
    ):
        _make_service(db_session).rebalance(actor="test", run_id="fail-1")

    # The failed run rolled back its "running" row; the next run should not be blocked.
    result = _make_service(db_session).rebalance(actor="test", run_id="retry-after-fail")
    assert result.skipped_reason != "concurrent_lock"


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------


def test_retry_with_same_rebalance_run_id_returns_retry_detected(db_session: Session) -> None:
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )
    fixed_id = "idempotent-rebalance-001"

    # First run succeeds.
    result_first = _make_service(db_session).rebalance(actor="test", rebalance_run_id=fixed_id)
    assert result_first.skipped_reason != "retry_detected"

    # Second run with the same ID → retry detected, no new overrides.
    result_retry = _make_service(db_session).rebalance(actor="test", rebalance_run_id=fixed_id)
    assert result_retry.skipped_reason == "retry_detected"


def test_retry_does_not_create_duplicate_active_overrides(db_session: Session) -> None:
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    _seed_strategy(db_session, "beta")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )
    fixed_id = "idempotent-rebalance-002"

    _make_service(db_session).rebalance(actor="test", rebalance_run_id=fixed_id)
    count_after_first = db_session.query(AllocationOverrides).filter_by(is_active=True).count()

    _make_service(db_session).rebalance(actor="test", rebalance_run_id=fixed_id)
    count_after_retry = db_session.query(AllocationOverrides).filter_by(is_active=True).count()

    assert count_after_first == count_after_retry


def test_retry_emits_retry_detected_audit_event(db_session: Session) -> None:
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )
    fixed_id = "idempotent-rebalance-003"

    _make_service(db_session).rebalance(actor="test", rebalance_run_id=fixed_id)
    _make_service(db_session).rebalance(actor="test", rebalance_run_id=fixed_id)

    retry_events = (
        db_session.query(AuditLogRow)
        .filter_by(event_type="STRATEGY_ALLOCATION_REBALANCE_RETRY_DETECTED")
        .all()
    )
    assert len(retry_events) == 1


def test_unique_rebalance_run_ids_do_not_interfere(db_session: Session) -> None:
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True, "min_rebalance_interval_hours": 0.0},
        updated_by="test",
    )

    result_a = _make_service(db_session).rebalance(actor="test", rebalance_run_id="run-unique-A")
    result_b = _make_service(db_session).rebalance(actor="test", rebalance_run_id="run-unique-B")

    assert result_a.skipped_reason != "retry_detected"
    assert result_b.skipped_reason != "retry_detected"


# ---------------------------------------------------------------------------
# Scheduler and manual entrypoint parity
# ---------------------------------------------------------------------------


def test_scheduler_path_uses_locked_service(db_session: Session) -> None:
    """run_allocation_rebalance_cycle uses QualityBasedReallocationService.rebalance,
    which includes the lock guard."""
    from unittest.mock import patch as _patch

    from autonomous_trading_platform.scheduler.cycles.run_allocation_rebalance_cycle import (
        run_allocation_rebalance_cycle,
    )

    captured: list[dict] = []

    original_rebalance = QualityBasedReallocationService.rebalance

    def spy_rebalance(self, **kwargs):
        result = original_rebalance(self, **kwargs)
        captured.append({"trigger_source": kwargs.get("trigger_source")})
        return result

    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )

    with (
        _patch(
            "autonomous_trading_platform.scheduler.cycles.run_allocation_rebalance_cycle.get_session",
            return_value=db_session,
        ),
        _patch.object(QualityBasedReallocationService, "rebalance", spy_rebalance),
    ):
        run_allocation_rebalance_cycle(trigger_source="scheduler")

    assert len(captured) == 1
    assert captured[0]["trigger_source"] == "scheduler"


def test_manual_rebalance_also_uses_locked_service_path(db_session: Session) -> None:
    """Direct service calls go through the same lock-guarded rebalance() method."""
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )

    _make_service(db_session).rebalance(
        actor="operator", trigger_source="manual", run_id="manual-001"
    )

    # Manual call flows through the same path; history row records trigger_source.
    history = db_session.scalars(
        select(AllocationRebalanceHistory).where(AllocationRebalanceHistory.run_id == "manual-001")
    ).all()
    assert len(history) >= 1
    assert any(row.trigger_source == "manual" for row in history)


# ---------------------------------------------------------------------------
# Rebalance_id attached to overrides
# ---------------------------------------------------------------------------


def test_rebalance_id_embedded_in_override_reason(db_session: Session) -> None:
    _seed_policy(db_session)
    _seed_strategy(db_session, "alpha")
    OperatorSettingsRepository(db_session).update_current(
        {"auto_rebalance_enabled": True}, updated_by="test"
    )
    fixed_id = "trace-rebalance-001"

    result = _make_service(db_session).rebalance(actor="test", rebalance_run_id=fixed_id)

    # The seed guarantees a real change: one approved strategy and no override yet, so the
    # rebalance moves it from nothing to an allocation. This used to skip on a no-op, which
    # would have hidden a rebalance that stopped writing overrides at all.
    assert result.noop is False
    assert result.skipped_reason is None

    overrides = db_session.query(AllocationOverrides).filter_by(is_active=True).all()
    assert [override.strategy_id for override in overrides] == ["alpha"]
    for override in overrides:
        assert fixed_id in override.override_reason


# ---------------------------------------------------------------------------
# Nothing commits while the lock is held ([3.8 #9])
#
# The advisory lock is transaction-scoped: the first commit or rollback on the session
# releases it. A commit in the middle of a rebalance would hand the lock to a second
# caller while the first is still writing overrides.
# ---------------------------------------------------------------------------


def _record_lock_and_transaction_ends(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    """Record, in order, the lock being taken and every commit or rollback after it."""
    events: list[str] = []
    real_commit, real_rollback = session.commit, session.rollback
    real_acquire = QualityBasedReallocationService._try_acquire_advisory_lock

    def commit() -> None:
        events.append("commit")
        real_commit()

    def rollback() -> None:
        events.append("rollback")
        real_rollback()

    def acquire(lock_session: Session) -> bool:
        events.append("lock")
        return real_acquire(lock_session)

    monkeypatch.setattr(session, "commit", commit)
    monkeypatch.setattr(session, "rollback", rollback)
    monkeypatch.setattr(
        QualityBasedReallocationService, "_try_acquire_advisory_lock", staticmethod(acquire)
    )
    return events


def _seed_two_unequal_strategies(session: Session, **settings: object) -> None:
    _seed_policy(session)
    _seed_strategy(session, "alpha", sharpe=2.0, total_return=0.30)
    _seed_strategy(session, "beta", sharpe=0.2, total_return=0.01)
    OperatorSettingsRepository(session).update_current(
        {"auto_rebalance_enabled": True, "notify_allocation_rebalance_events": True, **settings},
        updated_by="test",
    )


def test_applied_rebalance_commits_once_after_taking_the_lock(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_two_unequal_strategies(db_session)
    events = _record_lock_and_transaction_ends(db_session, monkeypatch)

    result = _make_service(db_session).rebalance(actor="test")

    assert result.skipped_reason is None
    assert result.allocation_changes_count > 0
    assert events[events.index("lock") :] == ["lock", "commit"]


def test_noop_rebalance_commits_once_after_taking_the_lock(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_two_unequal_strategies(db_session, min_rebalance_interval_hours=0.0)
    _make_service(db_session).rebalance(actor="test")
    events = _record_lock_and_transaction_ends(db_session, monkeypatch)

    result = _make_service(db_session).rebalance(actor="test")

    assert result.noop is True
    assert events[events.index("lock") :] == ["lock", "commit"]


def test_interval_skip_commits_once_after_taking_the_lock(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_two_unequal_strategies(db_session)
    _make_service(db_session).rebalance(actor="test")
    events = _record_lock_and_transaction_ends(db_session, monkeypatch)

    result = _make_service(db_session).rebalance(actor="test")

    assert result.skipped_reason == "interval_guard"
    assert events[events.index("lock") :] == ["lock", "commit"]


def test_failed_rebalance_rolls_back_before_anything_else_is_committed(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_two_unequal_strategies(db_session)
    events = _record_lock_and_transaction_ends(db_session, monkeypatch)
    service = _make_service(db_session)

    def boom(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("override write failed")

    monkeypatch.setattr(service, "_write_auto_overrides", boom)
    with pytest.raises(RuntimeError):
        service.rebalance(actor="test")

    # The rollback ends the rebalance (and releases the lock); the commit after it
    # only records the failure.
    assert events[events.index("lock") :][:2] == ["lock", "rollback"]


# ---------------------------------------------------------------------------
# A run skipped by a switch is finished; its id is never run a second time ([3.8 #6])
# ---------------------------------------------------------------------------


def _kill_switch(session: Session, *, enabled: bool) -> None:
    repository = KillSwitchStateRepository(session)
    if enabled:
        repository.enable(reason="incident", updated_by="ops", updated_at=datetime.now(UTC))
    else:
        repository.disable(reason="cleared", cleared_by="ops", cleared_at=datetime.now(UTC))
    session.commit()


def _history_statuses(session: Session, rebalance_id: str) -> list[str]:
    return [
        row.status
        for row in session.scalars(
            select(AllocationRebalanceHistory).where(
                AllocationRebalanceHistory.rebalance_id == rebalance_id
            )
        ).all()
    ]


def test_retry_of_a_run_skipped_by_the_kill_switch_does_not_rebalance_later(
    db_session: Session,
) -> None:
    """The run was stopped by the kill switch. The same run id arriving again after
    the switch is cleared is a retry of a finished run, not permission to trade."""
    _seed_two_unequal_strategies(db_session)
    _kill_switch(db_session, enabled=True)
    first = _make_service(db_session).rebalance(actor="test", rebalance_run_id="run-killed")
    assert first.skipped_reason == "kill_switch_enabled"

    _kill_switch(db_session, enabled=False)
    retry = _make_service(db_session).rebalance(actor="test", rebalance_run_id="run-killed")

    assert retry.skipped_reason == "retry_detected"
    assert db_session.scalars(select(AllocationOverrides)).all() == []
    assert _history_statuses(db_session, "run-killed") == ["skipped_kill_switch"]


def test_a_new_run_after_the_kill_switch_is_cleared_rebalances(db_session: Session) -> None:
    _seed_two_unequal_strategies(db_session)
    _kill_switch(db_session, enabled=True)
    _make_service(db_session).rebalance(actor="test", rebalance_run_id="run-killed")

    _kill_switch(db_session, enabled=False)
    result = _make_service(db_session).rebalance(actor="test", rebalance_run_id="run-next")

    assert result.skipped_reason is None
    assert result.allocation_changes_count > 0
    assert _history_statuses(db_session, "run-next") == ["completed"]


def test_retry_while_the_kill_switch_is_still_on_is_skipped_again(db_session: Session) -> None:
    """The switch checks come before the retry guard, so the retry reaches the same
    skip; it must not try to write a second history row under the same id."""
    _seed_two_unequal_strategies(db_session)
    _kill_switch(db_session, enabled=True)
    _make_service(db_session).rebalance(actor="test", rebalance_run_id="run-killed")

    retry = _make_service(db_session).rebalance(actor="test", rebalance_run_id="run-killed")

    assert retry.skipped_reason == "kill_switch_enabled"
    assert _history_statuses(db_session, "run-killed") == ["skipped_kill_switch"]


def test_retry_while_auto_rebalance_is_still_disabled_is_skipped_again(
    db_session: Session,
) -> None:
    _seed_two_unequal_strategies(db_session, auto_rebalance_enabled=False)
    _make_service(db_session).rebalance(actor="test", rebalance_run_id="run-disabled")

    retry = _make_service(db_session).rebalance(actor="test", rebalance_run_id="run-disabled")

    assert retry.skipped_reason == "auto_rebalance_disabled"
    assert _history_statuses(db_session, "run-disabled") == ["skipped_disabled"]
