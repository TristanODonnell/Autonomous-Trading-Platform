"""The platform's real ledger code, run on a private in-memory database.

The replay never writes to the database it reads. To put recorded fills through
the code that books them in production (``PostFillAccountingService`` over
``PositionLedgerService`` and ``CashLedgerService``, and
``StrategySleeveLedgerService`` for the sleeves) it keeps a scratch SQLite
database holding only the ledger tables, reached through the same
``SorUnitOfWork`` and repositories the trading cycle uses.

Account books: before each tick the scratch books are set to the books *as
recorded* before that tick, the tick's fills are applied, and the caller compares
the result with the books as recorded after it. A fill the ledger refuses is
retried after the tick's other fills (the job applies fills in polling order,
which is not recorded) and reported if it is still refused.

Sleeves: every recorded sleeve ledger entry is applied once, in order, and the
scratch sleeve positions are the sleeves as the real code makes them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4, uuid5

from sqlalchemy import JSON, String, Text, create_engine
from sqlalchemy.dialects import sqlite as _sqlite
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from autonomous_trading_platform.contracts.accounting.cash_snapshot import CashSnapshot
from autonomous_trading_platform.contracts.accounting.position_snapshot import Position
from autonomous_trading_platform.contracts.accounting.strategy_sleeve import (
    SleeveEntrySource,
    SleeveLedgerEntry,
)
from autonomous_trading_platform.contracts.common.enums import OrderSource
from autonomous_trading_platform.contracts.trading.fill import Fill
from autonomous_trading_platform.execution.services.cash_ledger_service import CashLedgerService
from autonomous_trading_platform.execution.services.position_ledger_service import (
    PositionLedgerService,
)
from autonomous_trading_platform.execution.services.post_fill_accounting_service import (
    PostFillAccountingService,
)
from autonomous_trading_platform.execution.services.strategy_sleeve_ledger_service import (
    StrategySleeveLedgerService,
)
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

_SCRATCH_NS = UUID("5d2c1b7e-0f3a-4c69-9a51-3e7f2a8b6c10")
_SEED_BEFORE = timedelta(microseconds=1)
_TABLES = (
    CashSnapshotRow.__table__,
    PositionSnapshotRow.__table__,
    PositionSnapshotItem.__table__,
    StrategySleevePositionRow.__table__,
    StrategySleeveLedgerRow.__table__,
)


@dataclass(frozen=True)
class RefusedFill:
    fill: Fill
    reason: str


@dataclass(frozen=True)
class AccountBooks:
    """Cash and share counts; ``cash`` is None while no cash snapshot exists."""

    cash: Decimal | None
    quantities: dict[str, Decimal]


@dataclass(frozen=True)
class TickReplay:
    books: AccountBooks
    booked: tuple[Fill, ...]
    refused: tuple[RefusedFill, ...]


def _sqlite_shims() -> None:
    # Same shims as db.get_engine: the models use PostgreSQL column types.
    compiler = _sqlite.base.SQLiteTypeCompiler
    compiler.visit_JSONB = lambda self, type_, **kw: self.visit_JSON(JSON(), **kw)  # type: ignore[attr-defined]
    compiler.visit_ARRAY = lambda self, type_, **kw: self.visit_TEXT(Text(), **kw)  # type: ignore[attr-defined]
    compiler.visit_UUID = lambda self, type_, **kw: self.visit_VARCHAR(String(36), **kw)  # type: ignore[attr-defined]


class ScratchLedger:
    """Real ledger services over an in-memory database that is thrown away."""

    def __init__(self) -> None:
        _sqlite_shims()
        self._engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(bind=self._engine, tables=list(_TABLES))
        self._session = Session(bind=self._engine, autoflush=False)
        self._accounting = PostFillAccountingService(PositionLedgerService(), CashLedgerService())
        self._sleeves = StrategySleeveLedgerService()

    def close(self) -> None:
        self._session.close()
        self._engine.dispose()

    # ------------------------------------------------------------------
    # Account books
    # ------------------------------------------------------------------

    def replay_tick(
        self,
        *,
        cash_before: CashSnapshot | None,
        positions_before: Sequence[Position],
        fills: Sequence[Fill],
        now_utc: datetime,
    ) -> TickReplay:
        """Book ``fills`` on top of the recorded books with the real accounting service."""
        self._seed(cash_before=cash_before, positions_before=positions_before, now_utc=now_utc)
        booked: list[Fill] = []
        waiting: list[Fill] = list(fills)
        refused: list[RefusedFill] = []
        while waiting:
            refused = []
            progressed = False
            for fill in waiting:
                reason = self._apply(fill, now_utc)
                if reason is None:
                    booked.append(fill)
                    progressed = True
                else:
                    refused.append(RefusedFill(fill=fill, reason=reason))
            waiting = [item.fill for item in refused]
            if not progressed:
                break
        return TickReplay(books=self._books(), booked=tuple(booked), refused=tuple(refused))

    def _seed(
        self,
        *,
        cash_before: CashSnapshot | None,
        positions_before: Sequence[Position],
        now_utc: datetime,
    ) -> None:
        # Stamped just before the tick, so it is what ``get_latest`` returns to the
        # first fill; later ticks seed later, so earlier scratch rows never win.
        seed_at = now_utc - _SEED_BEFORE
        run_id = uuid4()
        with SorUnitOfWork(self._session) as uow:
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

    def _apply(self, fill: Fill, now_utc: datetime) -> str | None:
        try:
            with SorUnitOfWork(self._session) as uow:
                self._accounting.apply_fill(uow=uow, fill=fill, now_utc=now_utc)
        except Exception as exc:  # the job swallows any accounting failure too
            self._session.rollback()
            return f"{type(exc).__name__}: {exc}"
        return None

    def _books(self) -> AccountBooks:
        with SorUnitOfWork(self._session) as uow:
            cash = uow.cash_snapshots.get_latest()
            positions = uow.position_snapshots.get_latest()
            return AccountBooks(
                cash=Decimal(cash.cash) if cash is not None else None,
                quantities=(
                    {
                        item.symbol: Decimal(item.quantity)
                        for item in positions.positions
                        if Decimal(item.quantity) != 0
                    }
                    if positions is not None
                    else {}
                ),
            )

    # ------------------------------------------------------------------
    # Sleeves
    # ------------------------------------------------------------------

    def apply_sleeve_entry(
        self, entry: SleeveLedgerEntry, legs: Sequence[SleeveLedgerEntry]
    ) -> str | None:
        """Apply one recorded sleeve entry with the real sleeve ledger; error text if refused.

        ``legs`` are the entries sharing this entry's ``cross_id`` (an internal cross
        is applied once, both legs together). Entries with no public operation of
        their own (a resync write-down, a split's share change) go through the same
        position rule as a fill of that side, quantity and price.
        """
        try:
            with SorUnitOfWork(self._session) as uow:
                if entry.source is SleeveEntrySource.INTERNAL_CROSS and entry.cross_id:
                    buyer = next((leg for leg in legs if leg.side.value == "buy"), None)
                    seller = next((leg for leg in legs if leg.side.value == "sell"), None)
                    if buyer is None or seller is None:
                        return "internal cross without both legs"
                    self._sleeves.apply_internal_cross(
                        uow,
                        cross_id=entry.cross_id,
                        symbol=entry.symbol,
                        quantity=entry.quantity,
                        price=entry.price,
                        buyer_strategy_id=buyer.strategy_id,
                        seller_strategy_id=seller.strategy_id,
                        timestamp=entry.timestamp,
                        run_id=entry.run_id,
                    )
                elif entry.source is SleeveEntrySource.ADOPTION:
                    self._sleeves.adopt(
                        uow,
                        strategy_id=entry.strategy_id,
                        symbol=entry.symbol,
                        quantity=entry.quantity,
                        avg_cost=entry.price,
                        timestamp=entry.timestamp,
                    )
                else:
                    self._sleeves.apply_fill(
                        uow,
                        fill=Fill(
                            fill_id=entry.fill_id or entry.entry_id,
                            broker_order_id=entry.entry_id,
                            intent_id=entry.intent_id or uuid5(_SCRATCH_NS, entry.entry_id),
                            run_id=entry.run_id or uuid5(_SCRATCH_NS, entry.entry_id),
                            timestamp=entry.timestamp,
                            symbol=entry.symbol,
                            side=entry.side,
                            quantity=entry.quantity,
                            price=entry.price,
                        ),
                        strategy_id=entry.strategy_id,
                    )
        except Exception as exc:
            self._session.rollback()
            return f"{type(exc).__name__}: {exc}"
        return None

    def sleeve_totals(self) -> dict[str, Decimal]:
        with SorUnitOfWork(self._session) as uow:
            return {
                symbol: Decimal(quantity)
                for symbol, quantity in self._sleeves.aggregate_quantities(uow).items()
                if Decimal(quantity) != 0
            }
