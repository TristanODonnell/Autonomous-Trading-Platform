"""A throwaway in-memory database that holds only the ledger tables.

The ledger replay (``application/services/ledger_replay``) books recorded fills with
the platform's real ledger services, and never in the database it reads. This module
is the storage half of that: it makes the scratch SQLite database and writes the
books *as recorded* into it. It lives in the storage layer because it works with the
ORM models directly; the replay service reaches the scratch database only through
``SorUnitOfWork`` and its repositories, like every other service.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, String, Text, create_engine
from sqlalchemy.dialects import sqlite as _sqlite
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from autonomous_trading_platform.contracts.accounting.cash_snapshot import CashSnapshot
from autonomous_trading_platform.contracts.accounting.position_snapshot import Position
from autonomous_trading_platform.contracts.common.enums import OrderSource
from autonomous_trading_platform.storage.sor.models import Base
from autonomous_trading_platform.storage.sor.models.cash_snapshots import (
    CashSnapshot as CashSnapshotRow,
)
from autonomous_trading_platform.storage.sor.models.position_snapshot_items import (
    PositionSnapshotItem,
)
from autonomous_trading_platform.storage.sor.models.position_snapshots import (
    PositionSnapshot as PositionSnapshotRow,
)
from autonomous_trading_platform.storage.sor.models.strategy_sleeves import (
    StrategySleeveLedgerRow,
    StrategySleevePositionRow,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

_TABLES = (
    CashSnapshotRow.__table__,
    PositionSnapshotRow.__table__,
    PositionSnapshotItem.__table__,
    StrategySleevePositionRow.__table__,
    StrategySleeveLedgerRow.__table__,
)


def _sqlite_shims() -> None:
    # Same shims as db.get_engine: the models use PostgreSQL column types.
    compiler = _sqlite.base.SQLiteTypeCompiler
    shims = {
        "visit_JSONB": lambda self, type_, **kw: self.visit_JSON(JSON(), **kw),
        "visit_ARRAY": lambda self, type_, **kw: self.visit_TEXT(Text(), **kw),
        "visit_UUID": lambda self, type_, **kw: self.visit_VARCHAR(String(36), **kw),
    }
    for name, shim in shims.items():
        setattr(compiler, name, shim)


def open_scratch_ledger() -> tuple[Engine, Session]:
    """A private in-memory SQLite database with the ledger tables, and a session on it.

    The caller closes the session and disposes of the engine.
    """
    _sqlite_shims()
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine, tables=list(_TABLES))
    return engine, Session(bind=engine, autoflush=False)


def seed_recorded_books(
    uow: SorUnitOfWork,
    *,
    cash_before: CashSnapshot | None,
    positions_before: Sequence[Position],
    seed_at: datetime,
) -> None:
    """Write the books as recorded (cash, if any, and one position snapshot) at ``seed_at``."""
    run_id = uuid4()
    if cash_before is not None:
        uow.cash_snapshots.upsert(
            CashSnapshotRow(
                snapshot_id=uuid4(),
                run_id=run_id,
                timestamp=seed_at,
                currency=cash_before.currency,
                cash=cash_before.cash,
                buying_power=cash_before.buying_power,
                reserved_cash=cash_before.reserved_cash,
                equity=cash_before.equity,
                source=OrderSource.BROKER_RECONCILED,
                capital_bucket=cash_before.capital_bucket,
                settled_cash=cash_before.settled_cash,
                unsettled_cash=cash_before.unsettled_cash,
            )
        )
    snapshot = PositionSnapshotRow(
        snapshot_id=uuid4(),
        run_id=run_id,
        timestamp=seed_at,
        source=OrderSource.BROKER_RECONCILED,
    )
    snapshot.positions = [
        PositionSnapshotItem(
            snapshot_id=snapshot.snapshot_id,
            symbol=position.symbol,
            quantity=position.quantity,
            avg_cost=position.avg_cost,
            market_price=position.market_price,
            market_value=position.market_value,
            unrealized_pnl=position.unrealized_pnl,
        )
        for position in positions_before
    ]
    uow.position_snapshots.upsert(snapshot)
