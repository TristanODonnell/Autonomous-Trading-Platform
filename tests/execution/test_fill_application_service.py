"""A saved fill reaches positions and cash exactly once, or stays marked unapplied.

The two jobs that book fills used to save the fill and then call the ledger update
inside ``except Exception: logger.warning("post_fill_accounting.failed")``: a failed
update left the fill saved and out of the books for good.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.common.enums import OrderSource, Side
from autonomous_trading_platform.contracts.trading.fill import Fill
from autonomous_trading_platform.execution.mappers.broker_order_mapper import BrokerOrderMapper
from autonomous_trading_platform.execution.services.cash_ledger_service import CashLedgerService
from autonomous_trading_platform.execution.services.fill_application_service import (
    FILL_NOT_APPLIED_HALT_REASON,
    FillApplicationService,
    has_unapplied_fills,
)
from autonomous_trading_platform.execution.services.position_ledger_service import (
    PositionLedgerService,
)
from autonomous_trading_platform.execution.services.post_fill_accounting_service import (
    PostFillAccountingService,
)
from autonomous_trading_platform.scheduler.jobs.run_order_submission_job import (
    trading_halt_reason,
)
from autonomous_trading_platform.storage.sor.models.cash_snapshots import CashSnapshot
from autonomous_trading_platform.storage.sor.models.unapplied_fills import UnappliedFillRow
from autonomous_trading_platform.storage.sor.repositories.core.cash_snapshot_repository import (
    CashSnapshotRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.position_snapshot_repository import (
    PositionSnapshotRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.runtime_control_state_repository import (
    RuntimeControlStateRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

_RUN = UUID("00000000-0000-0000-0000-00000000eeee")
_T0 = datetime(2026, 11, 3, 14, 35, tzinfo=UTC)
_SETTINGS = SimpleNamespace(trading_environment=SimpleNamespace(value="paper"))


def _fill(fill_id: str, quantity: str, price: str, *, side: Side = Side.BUY, minutes: int = 0):
    return Fill(
        fill_id=fill_id,
        broker_order_id=f"order-{fill_id}",
        intent_id=uuid4(),
        run_id=_RUN,
        timestamp=_T0 + timedelta(minutes=minutes),
        symbol="SPY",
        side=side,
        quantity=Decimal(quantity),
        price=Decimal(price),
    )


class _Accounting(PostFillAccountingService):
    """The real ledger update, which can be told to raise: before it writes anything,
    or after it has written positions and cash into the open transaction."""

    def __init__(self) -> None:
        super().__init__(
            position_ledger_service=PositionLedgerService(),
            cash_ledger_service=CashLedgerService(),
        )
        self.fail: list[str] = []  # "before" | "after", one per call, consumed in order
        self.calls: list[str] = []

    def apply_fill(self, uow, fill, now_utc, *args, **kwargs):
        self.calls.append(fill.fill_id)
        mode = self.fail.pop(0) if self.fail else None
        if mode == "before":
            raise RuntimeError(f"ledger down before {fill.fill_id}")
        result = super().apply_fill(uow, fill, now_utc, *args, **kwargs)
        if mode == "after":
            uow.session.flush()
            raise RuntimeError(f"ledger down after writing {fill.fill_id}")
        return result


@pytest.fixture
def accounting() -> _Accounting:
    return _Accounting()


@pytest.fixture
def service(accounting: _Accounting) -> FillApplicationService:
    return FillApplicationService(post_fill_accounting_service=accounting)


@pytest.fixture
def session(db_session: Session) -> Session:
    db_session.add(
        CashSnapshot(
            snapshot_id=uuid4(),
            run_id=_RUN,
            timestamp=_T0 - timedelta(days=1),
            currency="USD",
            cash=Decimal("100000"),
            buying_power=Decimal("100000"),
            reserved_cash=Decimal("0"),
            equity=Decimal("100000"),
            source=OrderSource.LEDGER,
        )
    )
    db_session.commit()
    return db_session


def _save(session: Session, service: FillApplicationService, fill: Fill) -> None:
    """What the jobs do when the broker reports a fill: save it and mark it, in one
    unit of work."""
    with SorUnitOfWork(session) as uow:
        uow.fills.upsert(BrokerOrderMapper.to_fill_orm_row(fill))
        service.record_unapplied(uow=uow, fill=fill, strategy_id=None, now_utc=_T0)


def _cash(session: Session) -> Decimal:
    session.expire_all()
    latest = CashSnapshotRepository(session).get_latest()
    assert latest is not None
    return Decimal(str(latest.cash))


def _shares(session: Session) -> Decimal:
    session.expire_all()
    snapshot = PositionSnapshotRepository(session).get_latest()
    if snapshot is None:
        return Decimal("0")
    return sum((Decimal(str(p.quantity)) for p in snapshot.positions), Decimal("0"))


def _waiting(session: Session) -> list[UnappliedFillRow]:
    session.expire_all()
    return list(session.scalars(select(UnappliedFillRow)).all())


def test_a_saved_fill_is_applied_and_its_mark_removed(session, service) -> None:
    _save(session, service, _fill("f1", "10", "100"))
    assert has_unapplied_fills(session) is True

    summary = service.apply_waiting(session=session, now_utc=_T0)

    assert (summary.applied, summary.failed, summary.waiting) == (1, 0, 0)
    assert _cash(session) == Decimal("99000")
    assert _shares(session) == Decimal("10")
    assert has_unapplied_fills(session) is False


def test_applying_again_does_nothing(session, service, accounting) -> None:
    _save(session, service, _fill("f1", "10", "100"))
    service.apply_waiting(session=session, now_utc=_T0)

    again = service.apply_waiting(session=session, now_utc=_T0 + timedelta(minutes=5))
    directly = service._apply_one(session=session, fill_id="f1", now_utc=_T0)

    assert (again.applied, again.waiting) == (0, 0)
    assert directly == "not_waiting"
    assert accounting.calls == ["f1"], "the ledger was asked once"
    assert _cash(session) == Decimal("99000")
    assert _shares(session) == Decimal("10")


@pytest.mark.parametrize("where", ["before", "after"])
def test_a_failed_ledger_update_leaves_the_fill_marked_and_nothing_half_written(
    session, service, accounting, where: str, caplog: pytest.LogCaptureFixture
) -> None:
    _save(session, service, _fill("f1", "10", "100"))
    accounting.fail = [where]

    with caplog.at_level(logging.WARNING):
        summary = service.apply_waiting(session=session, now_utc=_T0)

    assert (summary.applied, summary.failed, summary.waiting) == (0, 1, 1)
    assert _cash(session) == Decimal("100000"), "no cash moved"
    assert _shares(session) == Decimal("0"), "no position written"
    (row,) = _waiting(session)
    assert row.attempts == 1 and "ledger down" in row.last_error
    assert row.last_attempt_at is not None
    loud = [r for r in caplog.records if r.getMessage() == "fill_application.failed"]
    assert len(loud) == 1 and loud[0].levelno == logging.CRITICAL

    # The next pass applies it, once.
    retried = service.apply_waiting(session=session, now_utc=_T0 + timedelta(minutes=5))

    assert (retried.applied, retried.failed, retried.waiting) == (1, 0, 0)
    assert _cash(session) == Decimal("99000")
    assert _shares(session) == Decimal("10")
    assert _waiting(session) == []


def test_nothing_is_applied_past_a_fill_that_fails(session, service, accounting) -> None:
    """The ledgers are chains: the sell must not be applied before the buy it sells."""
    _save(session, service, _fill("buy", "10", "100", minutes=0))
    _save(session, service, _fill("sell", "4", "110", side=Side.SELL, minutes=5))
    accounting.fail = ["before"]

    summary = service.apply_waiting(session=session, now_utc=_T0)

    assert (summary.applied, summary.failed, summary.waiting) == (0, 1, 2)
    assert accounting.calls == ["buy"], "the later fill was not tried"
    assert _cash(session) == Decimal("100000")

    retried = service.apply_waiting(session=session, now_utc=_T0 + timedelta(minutes=5))

    assert (retried.applied, retried.waiting) == (2, 0)
    assert accounting.calls == ["buy", "buy", "sell"]
    assert _cash(session) == Decimal("100000") - Decimal("1000") + Decimal("440")
    assert _shares(session) == Decimal("6")


def test_a_mark_without_its_saved_fill_is_reported_and_stays(session, service) -> None:
    with SorUnitOfWork(session) as uow:
        uow.unapplied_fills.record(
            fill_id="ghost", strategy_id=None, fill_timestamp=_T0, recorded_at=_T0
        )

    summary = service.apply_waiting(session=session, now_utc=_T0)

    assert (summary.applied, summary.failed, summary.waiting) == (0, 1, 1)
    (row,) = _waiting(session)
    assert "SavedFillMissingError" in row.last_error


def test_marking_a_fill_twice_keeps_one_mark(session, service) -> None:
    fill = _fill("f1", "10", "100")
    _save(session, service, fill)
    _save(session, service, fill)

    assert len(_waiting(session)) == 1
    service.apply_waiting(session=session, now_utc=_T0)
    assert _cash(session) == Decimal("99000")


def test_no_order_is_sent_while_a_saved_fill_is_not_in_the_books(session, service) -> None:
    RuntimeControlStateRepository(session).get_or_create_global_state()
    session.commit()
    assert trading_halt_reason(session=session, settings=_SETTINGS) is None

    _save(session, service, _fill("f1", "10", "100"))

    assert trading_halt_reason(session=session, settings=_SETTINGS) == FILL_NOT_APPLIED_HALT_REASON

    service.apply_waiting(session=session, now_utc=_T0)

    assert trading_halt_reason(session=session, settings=_SETTINGS) is None


def test_without_the_unapplied_fills_table_every_order_is_blocked(session, service) -> None:
    """The new code on a database the migration has not reached: nothing can say that
    no fill is waiting, so no order goes out and the tick's own pass fails."""
    RuntimeControlStateRepository(session).get_or_create_global_state()
    session.commit()
    session.execute(text("DROP TABLE unapplied_fills"))
    session.commit()

    assert trading_halt_reason(session=session, settings=_SETTINGS) == "control_state_unreadable"
    with pytest.raises(OperationalError):
        service.apply_waiting(session=session, now_utc=_T0)


def _sleeve_shares(session: Session, strategy_id: str) -> Decimal:
    from autonomous_trading_platform.execution.services.strategy_sleeve_ledger_service import (
        StrategySleeveLedgerService,
    )

    session.expire_all()
    position = (
        StrategySleeveLedgerService().positions(SorUnitOfWork(session), strategy_id).get("SPY")
    )
    return Decimal(str(position.quantity)) if position is not None else Decimal("0")


def _save_for_sleeve(session, service, fill: Fill, strategy_id: str) -> None:
    with SorUnitOfWork(session) as uow:
        uow.fills.upsert(BrokerOrderMapper.to_fill_orm_row(fill))
        service.record_unapplied(uow=uow, fill=fill, strategy_id=strategy_id, now_utc=_T0)


def test_the_sleeve_moves_with_the_account_books_once(session, service, accounting) -> None:
    _save_for_sleeve(session, service, _fill("f1", "10", "100"), "A")
    accounting.fail = ["after"]

    service.apply_waiting(session=session, now_utc=_T0)

    assert _sleeve_shares(session, "A") == Decimal("0"), "not before the account books"

    service.apply_waiting(session=session, now_utc=_T0 + timedelta(minutes=5))
    service.apply_waiting(session=session, now_utc=_T0 + timedelta(minutes=10))

    assert _sleeve_shares(session, "A") == Decimal("10")
    assert _shares(session) == Decimal("10")


def test_a_sleeve_that_refuses_the_fill_does_not_keep_it_out_of_the_account_books(
    session, service, caplog: pytest.LogCaptureFixture
) -> None:
    """As before this change: the sleeve mismatch is for the sleeve reconciliation."""
    _save_for_sleeve(session, service, _fill("buy", "10", "100"), "A")
    service.apply_waiting(session=session, now_utc=_T0)
    # Sleeve B holds nothing, and the account does: a sell attributed to B.
    _save_for_sleeve(session, service, _fill("sell", "4", "110", side=Side.SELL, minutes=5), "B")

    with caplog.at_level(logging.ERROR):
        summary = service.apply_waiting(session=session, now_utc=_T0 + timedelta(minutes=5))

    assert (summary.applied, summary.failed, summary.waiting) == (1, 0, 0)
    assert _shares(session) == Decimal("6")
    assert _sleeve_shares(session, "A") == Decimal("10")
    assert any(r.getMessage().startswith("sleeve_ledger.") for r in caplog.records)
