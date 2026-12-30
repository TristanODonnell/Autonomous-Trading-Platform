"""The operator's controls are read again, from the database, before each order.

The trading cycle read them at the start of the tick and once before the submission
step. A kill switch that went on while the step was sending its orders did not stop
the orders still to come (rig scenario ``open_kill_switch_between_orders``).
"""

from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import text
from sqlalchemy.orm import Session

from autonomous_trading_platform.scheduler.jobs.run_order_submission_job import (
    trading_halt_reason,
)
from autonomous_trading_platform.storage.sor.repositories.core.runtime_control_state_repository import (
    RuntimeControlStateRepository,
)

_SETTINGS = SimpleNamespace(trading_environment=SimpleNamespace(value="paper"))


def _write_behind_the_sessions_back(session: Session, column: str, value: int) -> None:
    """What another process's commit looks like to this session: the row changes in
    the database while the object this session loaded stays as it was."""
    session.execute(text(f"UPDATE runtime_control_state SET {column} = :value"), {"value": value})


def test_no_halt_means_no_reason(db_session: Session) -> None:
    RuntimeControlStateRepository(db_session).get_or_create_global_state()

    assert trading_halt_reason(session=db_session, settings=_SETTINGS) is None


def test_a_kill_switch_written_by_another_process_is_seen(db_session: Session) -> None:
    state = RuntimeControlStateRepository(db_session).get_or_create_global_state()
    assert state.kill_switch_enabled is False  # loaded: the session now holds this object

    _write_behind_the_sessions_back(db_session, "kill_switch_enabled", 1)

    assert trading_halt_reason(session=db_session, settings=_SETTINGS) == "kill_switch_enabled"


def test_a_pause_written_by_another_process_is_seen(db_session: Session) -> None:
    RuntimeControlStateRepository(db_session).get_or_create_global_state()

    _write_behind_the_sessions_back(db_session, "trading_paused", 1)

    assert trading_halt_reason(session=db_session, settings=_SETTINGS) == "trading_paused"


def test_controls_that_cannot_be_read_block_the_order(db_session: Session) -> None:
    class _Broken:
        def scalars(self, *_args, **_kwargs):
            raise RuntimeError("database gone")

    assert trading_halt_reason(session=_Broken(), settings=_SETTINGS) == "control_state_unreadable"


def test_a_trading_freeze_set_by_another_process_blocks_the_order(db_session: Session) -> None:
    from autonomous_trading_platform.execution.services.trading_freeze_service import (
        TradingFreezeService,
    )

    RuntimeControlStateRepository(db_session).get_or_create_global_state()
    assert trading_halt_reason(session=db_session, settings=_SETTINGS) is None

    TradingFreezeService(session=db_session).freeze_trading(
        reason="reconciliation_failure: broker answered 503", source="scheduler"
    )

    assert trading_halt_reason(session=db_session, settings=_SETTINGS) == "trading_frozen"
