"""The trading freeze on a real Postgres, through the migrated schema.

On SQLite the tests share one connection or one file lock, so two things only a real
Postgres shows are proven here:

- the freeze is written in a transaction of its own: work the caller had flushed and
  then rolls back is not committed with it, and the freeze is not rolled back with
  the caller;
- another connection (another process: the operator's, the next tick's) sees it.

Runs in a scratch database that it creates, migrates to head and drops.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from autonomous_trading_platform.execution.services import trading_freeze_service as module
from autonomous_trading_platform.execution.services.trading_freeze_service import (
    TradingFreezeService,
)
from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
from autonomous_trading_platform.storage.sor.models.runtime_control_state import (
    RuntimeControlState,
)
from tests.utilities.postgres import run_alembic, scratch_database

pytestmark = pytest.mark.integration


@pytest.fixture()
def migrated_engine() -> Iterator[Engine]:
    with scratch_database("ratp_freeze") as url:
        run_alembic("upgrade", "head", database_url=url)
        engine = create_engine(url)
        module.reset_unpersisted_freeze_for_tests()
        try:
            yield engine
        finally:
            module.reset_unpersisted_freeze_for_tests()
            engine.dispose()


def test_a_freeze_is_its_own_transaction_and_every_connection_sees_it(
    migrated_engine: Engine,
) -> None:
    with Session(migrated_engine) as trading, Session(migrated_engine) as operator:
        assert TradingFreezeService(session=operator).is_trading_frozen() is False

        # The trading process is mid unit of work: flushed, not committed.
        trading.add(
            RuntimeControlState(
                control_id="half-done-work",
                trading_enabled=True,
                trading_paused=False,
                kill_switch_enabled=False,
                trading_mode="paper",
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )
        trading.flush()

        TradingFreezeService(session=trading).freeze_trading(
            reason="reconciliation_failure: broker answered 503", source="scheduler"
        )

        # Seen at once by the other connection, while the caller's work is still open.
        assert TradingFreezeService(session=operator).is_trading_frozen() is True
        assert operator.get(RuntimeControlState, "half-done-work") is None

        trading.rollback()

        assert TradingFreezeService(session=trading).is_trading_frozen() is True
        assert operator.get(RuntimeControlState, "half-done-work") is None
        frozen = operator.scalars(
            select(AuditLogRow).where(AuditLogRow.event_type == "TRADING_FROZEN")
        ).all()
        assert len(frozen) == 1

        # The operator clears it; the trading process sees that on its next question.
        assert TradingFreezeService(session=operator).clear_freeze(
            cleared_by="alice", reason="books checked"
        )
        operator.commit()
        assert TradingFreezeService(session=trading).is_trading_frozen() is False
