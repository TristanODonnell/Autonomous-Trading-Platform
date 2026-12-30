from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.common.enums import OrderSource, Side
from autonomous_trading_platform.contracts.trading.fill import Fill
from autonomous_trading_platform.execution.services.cash_ledger_service import CashLedgerService
from autonomous_trading_platform.execution.services.position_ledger_service import (
    PositionLedgerService,
)
from autonomous_trading_platform.execution.services.post_fill_accounting_service import (
    PostFillAccountingService,
)
from autonomous_trading_platform.storage.sor.models.cash_snapshots import CashSnapshot
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

_RUN = UUID("00000000-0000-0000-0000-00000000dddd")
_BAR = datetime(2024, 1, 2, 21, 0, tzinfo=UTC)


def _fill(
    fill_id: str,
    symbol: str,
    quantity: str,
    price: str,
    side: Side = Side.BUY,
    run_id: UUID = _RUN,
) -> Fill:
    return Fill(
        fill_id=fill_id,
        broker_order_id=f"order-{fill_id}",
        intent_id=uuid4(),
        run_id=run_id,
        timestamp=_BAR,
        symbol=symbol,
        side=side,
        quantity=Decimal(quantity),
        price=Decimal(price),
    )


def _seed_cash(session: Session, cash: str) -> None:
    session.add(
        CashSnapshot(
            snapshot_id=uuid4(),
            run_id=_RUN,
            timestamp=_BAR - timedelta(days=1),
            currency="USD",
            cash=Decimal(cash),
            buying_power=Decimal(cash),
            reserved_cash=Decimal("0"),
            equity=Decimal(cash),
            source=OrderSource.LEDGER,
        )
    )
    session.flush()


def _service() -> PostFillAccountingService:
    return PostFillAccountingService(
        position_ledger_service=PositionLedgerService(),
        cash_ledger_service=CashLedgerService(),
    )


def test_fills_in_the_same_bar_chain_on_one_cash_row(db_session: Session) -> None:
    _seed_cash(db_session, "100000")
    service = _service()

    for fill in (
        _fill("f1", "AAPL", "10", "100"),
        _fill("f2", "MSFT", "5", "400"),
        _fill("f3", "SPY", "2", "500"),
    ):
        with SorUnitOfWork(db_session) as uow:
            service.apply_fill(uow=uow, fill=fill, now_utc=_BAR)

    bar_rows = db_session.query(CashSnapshot).filter(CashSnapshot.timestamp == _BAR).all()
    assert len(bar_rows) == 1
    # 100000 - 1000 - 2000 - 1000
    assert bar_rows[0].cash == Decimal("96000")


def test_a_later_bar_starts_a_new_cash_row_from_the_previous_balance(
    db_session: Session,
) -> None:
    _seed_cash(db_session, "100000")
    service = _service()
    with SorUnitOfWork(db_session) as uow:
        service.apply_fill(uow=uow, fill=_fill("f1", "AAPL", "10", "100"), now_utc=_BAR)

    next_bar = _BAR + timedelta(days=1)
    with SorUnitOfWork(db_session) as uow:
        service.apply_fill(
            uow=uow, fill=_fill("f2", "AAPL", "10", "110", side=Side.SELL), now_utc=next_bar
        )

    rows = (
        db_session.query(CashSnapshot)
        .filter(CashSnapshot.timestamp.in_([_BAR, next_bar]))
        .order_by(CashSnapshot.timestamp)
        .all()
    )
    assert [row.cash for row in rows] == [Decimal("99000"), Decimal("100100")]


_OTHER_RUN = UUID("00000000-0000-0000-0000-00000000eeee")


def _book(db_session: Session, fills: list[Fill]) -> None:
    service = _service()
    for fill in fills:
        with SorUnitOfWork(db_session) as uow:
            service.apply_fill(uow=uow, fill=fill, now_utc=_BAR)


def _latest_books(db_session: Session) -> tuple[Decimal, dict[str, Decimal]]:
    with SorUnitOfWork(db_session) as uow:
        cash = uow.cash_snapshots.get_latest()
        positions = uow.position_snapshots.get_latest()
        assert cash is not None and positions is not None
        return cash.cash, {item.symbol: item.quantity for item in positions.positions}


def test_one_tick_booking_fills_of_two_runs_keeps_every_fill_in_the_cash_book(
    db_session: Session,
) -> None:
    """One tick applies a late fill of an earlier run and then two fills of its own
    run. The second fill of the same run updates that run's cash row; the update
    cleared ``recorded_at``, ``get_latest`` went back to the other run's row, and the
    two later fills fell out of the cash book (99,000 where 97,000 is right)."""
    _seed_cash(db_session, "100000")

    _book(
        db_session,
        [
            _fill("f1", "AAPL", "10", "100", run_id=_OTHER_RUN),
            _fill("f2", "MSFT", "10", "100"),
            _fill("f3", "SPY", "10", "100"),
        ],
    )

    cash, positions = _latest_books(db_session)
    assert cash == Decimal("97000")
    assert positions == {"AAPL": Decimal("10"), "MSFT": Decimal("10"), "SPY": Decimal("10")}
    rows = db_session.query(CashSnapshot).filter(CashSnapshot.timestamp == _BAR).all()
    assert all(row.recorded_at is not None for row in rows)


def test_fills_of_two_runs_interleaved_in_one_tick_keep_every_fill_in_both_books(
    db_session: Session,
) -> None:
    """Run A, run B, run A again: the third fill rewrites run A's rows, which were
    written first. The row written last is the current one, so both ``get_latest``
    calls must return run A's rows (cash and positions) and the next tick's fill must
    chain from them."""
    _seed_cash(db_session, "100000")

    _book(
        db_session,
        [
            _fill("f1", "AAPL", "10", "100", run_id=_OTHER_RUN),
            _fill("f2", "MSFT", "10", "100"),
            _fill("f3", "SPY", "10", "100", run_id=_OTHER_RUN),
        ],
    )

    cash, positions = _latest_books(db_session)
    assert cash == Decimal("97000")
    assert positions == {"AAPL": Decimal("10"), "MSFT": Decimal("10"), "SPY": Decimal("10")}

    with SorUnitOfWork(db_session) as uow:
        _service().apply_fill(
            uow=uow,
            fill=_fill("f4", "QQQ", "10", "100"),
            now_utc=_BAR + timedelta(minutes=5),
        )
    cash, positions = _latest_books(db_session)
    assert cash == Decimal("96000")
    assert set(positions) == {"AAPL", "MSFT", "SPY", "QQQ"}


def test_write_stamps_never_repeat_or_go_back() -> None:
    from autonomous_trading_platform.storage.sor.repositories.base import next_write_stamp

    stamps = [next_write_stamp() for _ in range(2000)]
    assert stamps == sorted(set(stamps))
