"""A saved fill is applied exactly once on a real Postgres, through the migrated schema.

SQLite cannot show the part that matters: two connections (two processes) reaching
for the same unapplied fill at once. Here one holds the claim open and the other
tries to apply the same fill; it must wait and then find nothing to apply.

Runs in a scratch database that it creates, migrates to head and drops.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.common.enums import OrderSource, Side
from autonomous_trading_platform.contracts.trading.fill import Fill
from autonomous_trading_platform.execution.mappers.broker_order_mapper import BrokerOrderMapper
from autonomous_trading_platform.execution.services.cash_ledger_service import CashLedgerService
from autonomous_trading_platform.execution.services.fill_application_service import (
    FillApplicationService,
    has_unapplied_fills,
)
from autonomous_trading_platform.execution.services.position_ledger_service import (
    PositionLedgerService,
)
from autonomous_trading_platform.execution.services.post_fill_accounting_service import (
    PostFillAccountingService,
)
from autonomous_trading_platform.storage.sor.models.cash_snapshots import CashSnapshot
from autonomous_trading_platform.storage.sor.models.unapplied_fills import UnappliedFillRow
from autonomous_trading_platform.storage.sor.repositories.core.cash_snapshot_repository import (
    CashSnapshotRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork
from tests.utilities.postgres import run_alembic, scratch_database

pytestmark = pytest.mark.integration

_T0 = datetime(2026, 11, 3, 14, 35, tzinfo=UTC)


@pytest.fixture()
def migrated_engine() -> Iterator[Engine]:
    with scratch_database("ratp_unapplied") as url:
        run_alembic("upgrade", "head", database_url=url)
        engine = create_engine(url)
        try:
            yield engine
        finally:
            engine.dispose()


def _service() -> FillApplicationService:
    return FillApplicationService(
        post_fill_accounting_service=PostFillAccountingService(
            position_ledger_service=PositionLedgerService(),
            cash_ledger_service=CashLedgerService(),
        )
    )


def _seed(engine: Engine) -> Fill:
    run_id = uuid4()
    fill = Fill(
        fill_id="fill-1",
        broker_order_id="order-1",
        intent_id=uuid4(),
        run_id=run_id,
        timestamp=_T0,
        symbol="SPY",
        side=Side.BUY,
        quantity=Decimal("10"),
        price=Decimal("100"),
    )
    with Session(engine) as session:
        session.add(
            CashSnapshot(
                snapshot_id=uuid4(),
                run_id=run_id,
                timestamp=_T0 - timedelta(days=1),
                currency="USD",
                cash=Decimal("100000"),
                buying_power=Decimal("100000"),
                reserved_cash=Decimal("0"),
                equity=Decimal("100000"),
                source=OrderSource.LEDGER,
            )
        )
        session.commit()
        with SorUnitOfWork(session) as uow:
            uow.fills.upsert(BrokerOrderMapper.to_fill_orm_row(fill))
            _service().record_unapplied(uow=uow, fill=fill, strategy_id=None, now_utc=_T0)
    return fill


def _cash(engine: Engine) -> Decimal:
    with Session(engine) as session:
        latest = CashSnapshotRepository(session).get_latest()
        assert latest is not None
        return Decimal(str(latest.cash))


def test_the_mark_and_the_ledger_move_in_one_transaction(migrated_engine: Engine) -> None:
    _seed(migrated_engine)

    with Session(migrated_engine) as session:
        assert has_unapplied_fills(session) is True
        summary = _service().apply_waiting(session=session, now_utc=_T0)

    assert (summary.applied, summary.failed, summary.waiting) == (1, 0, 0)
    assert _cash(migrated_engine) == Decimal("99000")
    with Session(migrated_engine) as other:
        assert other.scalars(select(UnappliedFillRow)).all() == []
        again = _service().apply_waiting(session=other, now_utc=_T0)
    assert again.applied == 0
    assert _cash(migrated_engine) == Decimal("99000")


def test_two_connections_cannot_both_apply_one_fill(migrated_engine: Engine) -> None:
    """The first connection has claimed the fill and written the ledger, not yet
    committed. The second one's claim waits on it; after the commit it finds no mark
    and applies nothing."""
    _seed(migrated_engine)
    service = _service()
    second_result: dict[str, object] = {}
    second_started = threading.Event()

    def second_process() -> None:
        with Session(migrated_engine) as session:
            second_started.set()
            second_result["outcome"] = service._apply_one(
                session=session, fill_id="fill-1", now_utc=_T0
            )

    with Session(migrated_engine) as first:
        first.begin()
        claimed = SorUnitOfWork(first).unapplied_fills.claim("fill-1")
        assert claimed is not None
        row = SorUnitOfWork(first).fills.get_by_fill_id("fill-1")
        assert row is not None
        service._accounting.apply_fill(
            uow=SorUnitOfWork(first), fill=BrokerOrderMapper.to_fill(row), now_utc=_T0
        )
        first.flush()

        thread = threading.Thread(target=second_process)
        thread.start()
        assert second_started.wait(timeout=10)
        thread.join(timeout=1.5)
        assert thread.is_alive(), "the second claim waits for the first transaction"

        first.commit()
        thread.join(timeout=20)
        assert not thread.is_alive()

    assert second_result["outcome"] == "not_waiting"
    assert _cash(migrated_engine) == Decimal("99000"), "ten shares paid for once"


def test_a_claim_that_is_rolled_back_leaves_the_fill_waiting(migrated_engine: Engine) -> None:
    _seed(migrated_engine)

    with Session(migrated_engine) as first:
        first.begin()
        assert SorUnitOfWork(first).unapplied_fills.claim("fill-1") is not None
        first.rollback()

    with Session(migrated_engine) as later:
        assert has_unapplied_fills(later) is True
        summary = _service().apply_waiting(session=later, now_utc=_T0)
    assert (summary.applied, summary.waiting) == (1, 0)
    assert _cash(migrated_engine) == Decimal("99000")
