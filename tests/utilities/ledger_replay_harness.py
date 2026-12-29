"""Recorded histories for the ledger replay, made by the platform itself.

The real trading cycle (``run_trading_cycle``) is driven tick by tick against the
existing ``SimulatedBrokerClient`` over synthetic five-minute bars, for several
sessions and two strategies in portfolio mode. After each session the end-of-day
``broker_reconciliation`` service runs, and on chosen nights the hand resync of
``docs/operations/runbooks/ledger-resync.md`` runs through the real services, so the
database holds what Box A's holds: ticks, order intents, broker orders, fills, ledger
and broker-reconciled snapshots, sleeve ledger, reconciliation rows, audit rows.

The simulated broker keeps no books of its own (its account calls mirror the
platform's ledger), so ``SimAccountView`` derives the broker's cash and positions
from the broker's own order book only. The account activity file is written from
that same order book in the broker's activity format.

``RecordedHistory.mutate_*`` re-create known soak findings *in the recorded data*
(a copy of the database plus the activity list); the downstream ledger snapshots are
then rebuilt with the platform's real ledger services, because that is what the
platform would have recorded. These are for finding bugs in the replay, never a score.
"""

from __future__ import annotations

import copy
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pyarrow as pa
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.accounting.position_snapshot import Position
from autonomous_trading_platform.contracts.common.enums import (
    BarInterval,
    OrderSource,
    OrderStatus,
    OrderType,
    PriceBasis,
    Side,
    TimeInForce,
)
from autonomous_trading_platform.contracts.trading.fill import Fill
from autonomous_trading_platform.execution.services.cash_ledger_service import CashLedgerService
from autonomous_trading_platform.execution.services.position_ledger_service import (
    PositionLedgerService,
)
from autonomous_trading_platform.execution.services.post_fill_accounting_service import (
    PostFillAccountingService,
)
from autonomous_trading_platform.execution.services.strategy_sleeve_ledger_service import (
    SleeveAccountingError,
    StrategySleeveLedgerService,
)
from autonomous_trading_platform.storage.parquet.datasets import RAW_BARS_DATASET
from autonomous_trading_platform.storage.parquet.writer import write_table
from autonomous_trading_platform.storage.sor.models.broker_account_snapshots import (
    BrokerAccountSnapshot,
)
from autonomous_trading_platform.storage.sor.models.broker_orders import (
    BrokerOrder as BrokerOrderRow,
)
from autonomous_trading_platform.storage.sor.models.cash_snapshots import CashSnapshot
from autonomous_trading_platform.storage.sor.models.fills import Fill as FillRow
from autonomous_trading_platform.storage.sor.models.position_snapshot_items import (
    PositionSnapshotItem,
)
from autonomous_trading_platform.storage.sor.models.position_snapshots import PositionSnapshot
from autonomous_trading_platform.storage.sor.models.reconciliation_snapshots import (
    ReconciliationSnapshot,
)
from autonomous_trading_platform.storage.sor.models.runtime_job_runs import RuntimeJobRuns
from autonomous_trading_platform.storage.sor.models.strategy_sleeves import (
    StrategySleeveLedgerRow,
    StrategySleevePositionRow,
)
from autonomous_trading_platform.storage.sor.models.tracked_orders import TrackedOrder
from autonomous_trading_platform.storage.sor.repositories.core.operator_settings_repository import (
    OperatorSettingsRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork
from tests.utilities import parity_harness
from tests.utilities.parity_harness import (
    PARITY_CAPITAL,
    PARITY_DATASET_VERSION,
    PARITY_SYMBOLS,
    ParityStrategy,
    bar_timestamps,
    seed_platform_state,
    seed_strategy,
)

# Mon 8 Jan 2024 feeds warm-up; the cycle trades the sessions after it.
WARMUP_DAY = date(2024, 1, 8)
SESSION_DAYS: tuple[date, ...] = (
    date(2024, 1, 9),
    date(2024, 1, 10),
    date(2024, 1, 11),
    date(2024, 1, 12),
)
HARNESS_STRATEGIES: tuple[ParityStrategy, ...] = (
    ParityStrategy("replay_momentum", "momentum", {"lookback": 5}),
    ParityStrategy(
        "replay_mean_reversion",
        "mean_reversion",
        {"window": 20, "buy_below_z": -1.5, "sell_above_z": 1.5},
    ),
)
ACCOUNT_ID = "paper"
_AFTER_CLOSE = timedelta(hours=1)  # end-of-day reconciliation, after the last tick
_RESYNC_AFTER_CLOSE = timedelta(hours=4)  # the hand resync, later the same evening


# ---------------------------------------------------------------------------
# Bars
# ---------------------------------------------------------------------------


def write_bars(data_root: Path, days: tuple[date, ...]) -> None:
    """The parity fixture's deterministic 5-minute bars, over ``days``."""
    ingested_at = datetime(2024, 2, 1, tzinfo=UTC)
    rows: list[dict[str, Any]] = []
    for symbol_index, symbol in enumerate(PARITY_SYMBOLS):
        i = 0
        previous = parity_harness._close(symbol_index, -1)
        for day in days:
            for ts in bar_timestamps(day):
                close = parity_harness._close(symbol_index, i)
                open_ = previous
                rows.append(
                    {
                        "bar_id": f"{symbol}-{ts.isoformat()}",
                        "timestamp": ts,
                        "end_timestamp": ts + timedelta(minutes=5),
                        "interval": BarInterval.FIVE_MIN.value,
                        "symbol": symbol,
                        "open": open_,
                        "high": max(open_, close) * 1.0005,
                        "low": min(open_, close) * 0.9995,
                        "close": close,
                        "volume": parity_harness._volume(symbol_index, i),
                        "vwap": (open_ + close) / 2,
                        "trade_count": 100,
                        "price_basis": PriceBasis.RAW.value,
                        "adjustment_factor": 1.0,
                        "source": "ledger_replay_fixture",
                        "ingested_at": ingested_at,
                        "quality_flags": [],
                        "date": day,
                        "year": f"{day.year:04d}",
                        "month": f"{day.month:02d}",
                    }
                )
                previous = close
                i += 1
    schema = RAW_BARS_DATASET.schema
    table = pa.table({f.name: [row[f.name] for row in rows] for f in schema}, schema=schema)
    write_table(
        table=table,
        dataset=RAW_BARS_DATASET,
        base_path=data_root,
        dataset_version=PARITY_DATASET_VERSION,
    )


# ---------------------------------------------------------------------------
# The simulated broker's own books
# ---------------------------------------------------------------------------


class SimAccountView:
    """The simulated broker's account as its own orders make it: opening cash plus fills.

    Read-only. Gives the end-of-day reconciliation and the hand resync a broker to
    read that does not copy the platform's ledger.
    """

    def __init__(self, sim_broker: Any, *, starting_cash: Decimal = PARITY_CAPITAL) -> None:
        self._sim = sim_broker
        self._starting_cash = Decimal(starting_cash)

    def _book(self) -> tuple[Decimal, dict[str, Decimal], dict[str, Decimal], dict[str, Decimal]]:
        cash = self._starting_cash
        qty: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        cost: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        last: dict[str, Decimal] = {}
        for order in self._sim._orders.values():
            filled = Decimal(str(order.get("filled_qty") or "0"))
            if filled <= 0 or order.get("filled_avg_price") is None:
                continue
            price = Decimal(str(order["filled_avg_price"]))
            symbol = str(order["symbol"])
            last[symbol] = price
            if str(order["side"]).lower() == "buy":
                cash -= filled * price
                cost[symbol] += filled * price
                qty[symbol] += filled
            else:
                cash += filled * price
                if qty[symbol] > 0:
                    cost[symbol] -= cost[symbol] / qty[symbol] * filled
                qty[symbol] -= filled
        return cash, dict(qty), dict(cost), last

    def get_account(self) -> dict[str, Any]:
        cash, qty, _, last = self._book()
        equity = cash + sum(q * last[s] for s, q in qty.items())
        return {
            "id": ACCOUNT_ID,
            "status": "ACTIVE",
            "currency": "USD",
            "cash": str(cash),
            "buying_power": str(cash),
            "equity": str(equity),
            "portfolio_value": str(equity),
        }

    def get_positions(self) -> list[dict[str, Any]]:
        _, qty, cost, last = self._book()
        positions = []
        for symbol in sorted(qty):
            if qty[symbol] == 0:
                continue
            avg = cost[symbol] / qty[symbol] if qty[symbol] > 0 else last[symbol]
            positions.append(
                {
                    "symbol": symbol,
                    "qty": str(qty[symbol]),
                    "avg_entry_price": str(avg),
                    "current_price": str(last[symbol]),
                    "market_value": str(qty[symbol] * last[symbol]),
                    "unrealized_pl": str((last[symbol] - avg) * qty[symbol]),
                }
            )
        return positions

    def list_open_orders(self) -> list[dict[str, Any]]:
        return list(self._sim.list_open_orders())

    def get_order_by_id(self, order_id: str) -> dict[str, Any]:
        return dict(self._sim.get_order_by_id(order_id))


def activities_from_sim(sim_broker: Any) -> list[dict[str, Any]]:
    """The simulated broker's fills as account-activity objects (``FILL`` type)."""
    activities = []
    for order in sim_broker._orders.values():
        if str(order.get("status")) != "filled":
            continue
        filled_at = datetime.fromisoformat(str(order["filled_at"]))
        activities.append(
            {
                "id": f"{filled_at.strftime('%Y%m%d%H%M%S%f')[:17]}::{order['id']}",
                "activity_type": "FILL",
                "transaction_time": filled_at.isoformat(),
                "type": "fill",
                "price": str(order["filled_avg_price"]),
                "qty": str(order["filled_qty"]),
                "side": str(order["side"]).lower(),
                "symbol": str(order["symbol"]),
                "leaves_qty": "0",
                "order_id": str(order["id"]),
                "cum_qty": str(order["filled_qty"]),
                "order_status": "filled",
            }
        )
    activities.sort(key=lambda a: (a["transaction_time"], a["id"]))
    return activities


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------


@dataclass
class GeneratedHistory:
    session_days: tuple[date, ...]
    ticks: list[datetime]
    activities: list[dict[str, Any]]
    resync_at: list[datetime] = field(default_factory=list)
    eod_at: list[datetime] = field(default_factory=list)

    def last_tick_of(self, day: date) -> datetime:
        return max(t for t in self.ticks if t.date() == day)

    def first_tick_of(self, day: date) -> datetime:
        return min(t for t in self.ticks if t.date() == day)


def seed_two_strategy_platform(session: Session, monkeypatch: Any) -> None:
    seed_platform_state(session, monkeypatch)
    # Orders must reach the (simulated) broker: outside pytest nothing else turns the
    # default shadow mode off.
    monkeypatch.setenv("SHADOW_MODE_ENABLED", "false")
    OperatorSettingsRepository(session).update_current(
        {
            "portfolio_mode_enabled": True,
            "min_active_strategies": 1,
            "max_active_strategies": 2,
            "max_on_deck_strategies": 0,
            "per_strategy_cap": 0.5,
            "max_total_strategy_allocation_pct": 1.0,
        },
        updated_by="ledger_replay_fixture",
    )
    for strategy in HARNESS_STRATEGIES:
        seed_strategy(session, strategy)
    session.commit()


def run_hand_resync(session: Session, broker: Any, *, at: datetime, hold_back: bool = True) -> None:
    """The ledger-resync runbook, step 3, through the real services and audit rows.

    ``hold_back=False`` is the code as it was before Finding 25's fix: the broker book
    is copied without netting out fills that no tick has applied yet.
    """
    from autonomous_trading_platform.cli.commands.execution import (
        _record_execution_cli_audit_event,
    )
    from autonomous_trading_platform.config.settings import Settings
    from autonomous_trading_platform.execution.services.broker_runtime_sync_service import (
        BrokerRuntimeSyncService,
    )
    from autonomous_trading_platform.execution.services.strategy_sleeve_ledger_service import (
        fetch_account_positions,
    )

    run_id = uuid4()
    service = BrokerRuntimeSyncService(session=session, broker_client=broker, settings=Settings())
    pending = None if hold_back else ()
    service.sync_broker_runtime_state(run_id=run_id, observed_at=at, pending=pending)
    _record_execution_cli_audit_event(
        session,
        action="execution_sync_broker_state",
        run_id=str(run_id),
        message="execution sync-broker-state",
        metadata={"run_id": str(run_id)},
        occurred_at=at,
    )
    positions_at = at + timedelta(seconds=5)
    service.sync_positions_from_broker(run_id=run_id, observed_at=positions_at, pending=pending)
    _record_execution_cli_audit_event(
        session,
        action="execution_sync_position_snapshot",
        run_id=str(run_id),
        message=f"execution sync-position-snapshot for run {run_id}",
        metadata={"run_id": str(run_id)},
        occurred_at=positions_at,
    )
    sleeves_at = at + timedelta(seconds=20)
    with SorUnitOfWork(session) as uow:
        open_symbols = sorted(
            {str(row.symbol).upper() for row in uow.tracked_orders.list_reconcilable_orders()}
        )
        StrategySleeveLedgerService().resync(
            uow,
            account_positions=fetch_account_positions(broker),
            timestamp=sleeves_at,
            skip_symbols=open_symbols,
        )
    _record_execution_cli_audit_event(
        session,
        action="execution_sync_sleeves",
        run_id=None,
        message="execution sync-sleeves",
        metadata={},
        occurred_at=sleeves_at,
    )


def run_end_of_day_reconciliation(session: Session, broker: Any, *, at: datetime) -> None:
    """The end-of-day ``broker_reconciliation`` step: the same service and repository."""
    from autonomous_trading_platform.execution.services.external_broker_reconciliation_service import (
        ExternalBrokerReconciliationService,
    )
    from autonomous_trading_platform.storage.sor.repositories.core.reconciliation_snapshot_repository import (
        ReconciliationSnapshotRepository,
    )

    report = ExternalBrokerReconciliationService(
        broker_client=broker, session=session, environment="paper"
    ).reconcile(str(uuid4()), now=at)
    ReconciliationSnapshotRepository(session).append_report(report)
    session.commit()


def generate_history(
    session: Session,
    monkeypatch: Any,
    *,
    data_root: Path,
    session_days: tuple[date, ...] = SESSION_DAYS,
    resync_after: tuple[date, ...] = (),
    ticks_per_session: int | None = None,
) -> GeneratedHistory:
    """Drive the real trading cycle over ``session_days``; cwd must hold ``data_root``.

    ``resync_after`` lists the sessions after whose close the hand resync is run.
    ``ticks_per_session`` shortens each session (tests); None runs all 78 ticks.
    """
    from autonomous_trading_platform.execution.clients.simulated_broker_client import (
        SimulatedBrokerClient,
        build_platform_execution_service,
    )
    from autonomous_trading_platform.scheduler.cycles.run_trading_cycle import run_trading_cycle

    write_bars(data_root, (WARMUP_DAY, *session_days))
    seed_two_strategy_platform(session, monkeypatch)

    ticks: list[datetime] = []
    for day in session_days:
        day_ticks = bar_timestamps(day)
        ticks.extend(day_ticks[:ticks_per_session] if ticks_per_session else day_ticks)

    sim = SimulatedBrokerClient(
        session=session,
        timestamp=ticks[0],
        simulated_execution_service=build_platform_execution_service(),
        dataset_version_id=PARITY_DATASET_VERSION,
        starting_cash=PARITY_CAPITAL,
    )
    view = SimAccountView(sim)
    history = GeneratedHistory(session_days=session_days, ticks=ticks, activities=[])

    # The opening resync, as on Box A before its first paper session.
    opening = ticks[0] - timedelta(hours=2)
    run_hand_resync(session, view, at=opening)
    history.resync_at.append(opening)

    for day in session_days:
        day_ticks = [t for t in ticks if t.date() == day]
        for ts in day_ticks:
            sim.advance_to(ts)
            run_trading_cycle(
                now_utc=ts, broker_client=sim, dataset_version_id_override=PARITY_DATASET_VERSION
            )
        eod_at = day_ticks[-1] + _AFTER_CLOSE
        run_end_of_day_reconciliation(session, view, at=eod_at)
        history.eod_at.append(eod_at)
        if day in resync_after:
            resync_at = day_ticks[-1] + _RESYNC_AFTER_CLOSE
            run_hand_resync(session, view, at=resync_at)
            history.resync_at.append(resync_at)
    session.commit()
    history.activities = activities_from_sim(sim)
    return history


def write_activity_file(path: Path, activities: list[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(a, sort_keys=True) + "\n" for a in activities), encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Re-creating soak findings in the recorded data
# ---------------------------------------------------------------------------


def _fill_contract(row: FillRow) -> Fill:
    return Fill(
        fill_id=row.fill_id,
        broker_order_id=row.broker_order_id,
        intent_id=row.intent_id,
        run_id=row.run_id,
        timestamp=row.timestamp,
        symbol=row.symbol,
        side=row.side,
        quantity=Decimal(row.quantity),
        price=Decimal(row.price),
        metadata=dict(row.meta or {}),
    )


def _received_at(row: FillRow) -> datetime:
    return datetime.fromisoformat(str((row.meta or {})["received_at"]))


def rebuild_account_ledger(session: Session, *, from_time: datetime) -> list[str]:
    """Rebuild the LEDGER snapshots from ``from_time`` on with the real ledger services.

    Fills are re-applied at the tick recorded on each (``metadata.received_at``), in
    time order with the broker-reconciled snapshots, which stay as recorded. A fill
    the ledger refuses is skipped exactly as the reconciliation job skips it
    (``post_fill_accounting.failed``). Returns the ids of refused fills.
    """
    accounting = PostFillAccountingService(PositionLedgerService(), CashLedgerService())

    kept_cash = [
        {c.name: getattr(row, c.name) for c in CashSnapshot.__table__.columns}
        for row in session.scalars(
            select(CashSnapshot)
            .where(CashSnapshot.timestamp >= from_time)
            .where(CashSnapshot.source == OrderSource.BROKER_RECONCILED)
        ).all()
    ]
    kept_positions = []
    for row in session.scalars(
        select(PositionSnapshot)
        .where(PositionSnapshot.timestamp >= from_time)
        .where(PositionSnapshot.source == OrderSource.BROKER_RECONCILED)
    ).all():
        kept_positions.append(
            (
                {c.name: getattr(row, c.name) for c in PositionSnapshot.__table__.columns},
                [
                    {c.name: getattr(item, c.name) for c in PositionSnapshotItem.__table__.columns}
                    for item in row.positions
                ],
            )
        )
    snapshot_ids = session.scalars(
        select(PositionSnapshot.snapshot_id).where(PositionSnapshot.timestamp >= from_time)
    ).all()
    if snapshot_ids:
        session.execute(
            delete(PositionSnapshotItem).where(PositionSnapshotItem.snapshot_id.in_(snapshot_ids))
        )
        session.execute(
            delete(PositionSnapshot).where(PositionSnapshot.snapshot_id.in_(snapshot_ids))
        )
    session.execute(delete(CashSnapshot).where(CashSnapshot.timestamp >= from_time))
    session.commit()
    session.expire_all()

    events: list[tuple[datetime, int, str, Any]] = []
    for row in session.scalars(select(FillRow)).all():
        applied = _received_at(row)
        if applied >= from_time:
            events.append((applied, 1, f"{row.timestamp.isoformat()}:{row.fill_id}", row))
    for payload in kept_cash:
        events.append((payload["timestamp"], 0, "cash", payload))
    for header, items in kept_positions:
        events.append((header["timestamp"], 0, "positions", (header, items)))
    events.sort(key=lambda e: (e[0], e[1], e[2] if e[1] else ""))

    refused: list[str] = []
    for at, kind, label, payload in events:
        if kind == 1:
            try:
                with SorUnitOfWork(session) as uow:
                    accounting.apply_fill(uow=uow, fill=_fill_contract(payload), now_utc=at)
            except Exception:
                session.rollback()
                refused.append(payload.fill_id)
        elif label == "cash":
            fields = dict(payload)
            fields["recorded_at"] = datetime.now(UTC)
            session.add(CashSnapshot(**fields))
            session.commit()
        else:
            header, items = payload
            fields = dict(header)
            fields["recorded_at"] = datetime.now(UTC)
            snapshot = PositionSnapshot(**fields)
            snapshot.positions = [PositionSnapshotItem(**item) for item in items]
            session.add(snapshot)
            session.commit()
    session.commit()
    return refused


def rebuild_sleeves(session: Session, *, resync_at: tuple[datetime, ...] = ()) -> None:
    """Rebuild sleeve positions and ledger from the recorded sleeve events, real code.

    Entries are re-applied in recorded order through ``StrategySleeveLedgerService``;
    a fill entry whose fill row is gone is dropped, a fill or cross the sleeve can no
    longer take is dropped as the cycle drops it (``sleeve_ledger.fill_not_applied``).
    At each time in ``resync_at`` the real sleeve resync runs against the
    broker-reconciled position snapshot of that night, as ``sync-sleeves`` did: on
    the rewritten history it may have something to write down.
    """
    ledger = StrategySleeveLedgerService()
    entries = list(
        session.scalars(
            select(StrategySleeveLedgerRow).order_by(
                StrategySleeveLedgerRow.timestamp, StrategySleeveLedgerRow.entry_id
            )
        ).all()
    )
    fills = {row.fill_id: row for row in session.scalars(select(FillRow)).all()}
    recorded = [
        {c.name: getattr(e, c.name) for c in StrategySleeveLedgerRow.__table__.columns}
        for e in entries
    ]
    session.execute(delete(StrategySleeveLedgerRow))
    session.execute(delete(StrategySleevePositionRow))
    session.commit()
    session.expire_all()

    def _applied_at(entry: dict[str, Any]) -> datetime:
        if entry["source"] == "broker_fill" and entry["fill_id"] in fills:
            return _received_at(fills[entry["fill_id"]])
        return _aware(entry["timestamp"])

    _source_order = {"adoption": 0, "internal_cross": 1, "broker_fill": 2, "resync": 3}
    steps: list[tuple[datetime, int, str, dict[str, Any] | None]] = [
        (_applied_at(e), _source_order.get(e["source"], 9), e["entry_id"], e)
        for e in recorded
        if not (e["source"] in ("resync", "adoption") and _aware(e["timestamp"]) in resync_at)
    ]
    steps += [(at, 99, "", None) for at in resync_at]
    steps.sort(key=lambda s: s[:3])
    crosses_done: set[str] = set()
    for at, _, _, entry in steps:
        if entry is None:
            _run_sleeve_resync(session, at=at)
            continue
        try:
            with SorUnitOfWork(session) as uow:
                if entry["source"] == "broker_fill":
                    row = fills.get(entry["fill_id"])
                    if row is None:
                        continue
                    ledger.apply_fill(
                        uow, fill=_fill_contract(row), strategy_id=entry["strategy_id"]
                    )
                elif entry["source"] == "internal_cross":
                    if entry["cross_id"] in crosses_done:
                        continue
                    crosses_done.add(entry["cross_id"])
                    legs = [e for e in recorded if e["cross_id"] == entry["cross_id"]]
                    seller = next(e for e in legs if e["side"] == "sell")
                    buyer = next(e for e in legs if e["side"] == "buy")
                    ledger.apply_internal_cross(
                        uow,
                        cross_id=entry["cross_id"],
                        symbol=entry["symbol"],
                        quantity=Decimal(entry["quantity"]),
                        price=Decimal(entry["price"]),
                        buyer_strategy_id=buyer["strategy_id"],
                        seller_strategy_id=seller["strategy_id"],
                        timestamp=entry["timestamp"],
                        run_id=entry["run_id"],
                    )
                elif entry["source"] == "adoption":
                    ledger.adopt(
                        uow,
                        strategy_id=entry["strategy_id"],
                        symbol=entry["symbol"],
                        quantity=Decimal(entry["quantity"]),
                        avg_cost=Decimal(entry["price"]),
                        timestamp=entry["timestamp"],
                    )
                elif entry["source"] == "resync":
                    ledger._write_down(
                        uow,
                        strategy_id=entry["strategy_id"],
                        symbol=entry["symbol"],
                        quantity=Decimal(entry["quantity"]),
                        price=Decimal(entry["price"]),
                        timestamp=entry["timestamp"],
                        run_id=entry["run_id"],
                    )
        except SleeveAccountingError:
            session.rollback()
    session.commit()


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _run_sleeve_resync(session: Session, *, at: datetime) -> None:
    snapshot = session.scalars(
        select(PositionSnapshot)
        .where(PositionSnapshot.source == OrderSource.BROKER_RECONCILED)
        .where(PositionSnapshot.timestamp <= at)
        .order_by(PositionSnapshot.timestamp.desc())
        .limit(1)
    ).one()
    account_positions = {
        item.symbol: Position(
            symbol=item.symbol, quantity=Decimal(item.quantity), avg_cost=item.avg_cost
        )
        for item in snapshot.positions
    }
    with SorUnitOfWork(session) as uow:
        StrategySleeveLedgerService().resync(uow, account_positions=account_positions, timestamp=at)
    session.commit()


def shift_recorded_broker_balances(
    session: Session,
    *,
    after: datetime,
    cash_delta: Decimal,
    symbol: str,
    quantity_delta: Decimal,
) -> None:
    """The broker's account moved at ``after``: every broker balance the platform
    recorded later (account snapshots, end-of-day reconciliation rows) saw it."""
    for account in session.scalars(
        select(BrokerAccountSnapshot).where(BrokerAccountSnapshot.observed_at > after)
    ).all():
        if account.cash is not None:
            account.cash = Decimal(account.cash) + cash_delta
    reports: dict[tuple[str, datetime], list[ReconciliationSnapshot]] = defaultdict(list)
    for check in session.scalars(
        select(ReconciliationSnapshot).where(ReconciliationSnapshot.reconciled_at > after)
    ).all():
        reports[(check.run_id, check.reconciled_at)].append(check)
    for (run_id, reconciled_at), checks in reports.items():
        seen = False
        for check in checks:
            if check.check_type == "cash" and check.actual_value is not None:
                check.actual_value = Decimal(check.actual_value) + cash_delta
            if check.check_type == "positions" and check.symbol == symbol:
                check.actual_value = Decimal(check.actual_value or 0) + quantity_delta
                seen = True
        if not seen:
            session.add(
                ReconciliationSnapshot(
                    run_id=run_id,
                    reconciled_at=reconciled_at,
                    check_type="positions",
                    symbol=symbol,
                    expected_value=Decimal("0"),
                    actual_value=quantity_delta,
                    delta=quantity_delta,
                    tolerance=Decimal("0"),
                    severity="critical",
                    status="failed",
                    detail="fixture: position the ledger does not hold",
                )
            )
    session.commit()


class RecordedHistory:
    """A generated database (already copied for this scenario) plus its activity list."""

    def __init__(self, session: Session, history: GeneratedHistory) -> None:
        self.session = session
        self.history = history
        self.activities: list[dict[str, Any]] = copy.deepcopy(history.activities)

    # -- lookups ------------------------------------------------------------

    def fills_at(self, tick: datetime) -> list[FillRow]:
        rows = [
            row for row in self.session.scalars(select(FillRow)).all() if _received_at(row) == tick
        ]
        # Fill ids are random; order by what the fill is, so a scenario picks the
        # same fill on every run.
        return sorted(
            rows, key=lambda r: (r.symbol, r.side.value, Decimal(r.quantity), Decimal(r.price))
        )

    def ticks_with_fills(self, day: date) -> list[datetime]:
        applied = {_received_at(row) for row in self.session.scalars(select(FillRow)).all()}
        return sorted(t for t in applied if t.date() == day)

    def pick_fill(self, tick: datetime, *, side: Side | None = None, min_qty: int = 1) -> FillRow:
        for row in self.fills_at(tick):
            if (side is None or row.side == side) and Decimal(row.quantity) >= min_qty:
                return row
        raise LookupError(f"no fill at {tick} with side={side} qty>={min_qty}")

    def tick_with_fill(
        self, day: date, *, side: Side | None = None, min_qty: int = 1, start: int = 0
    ) -> datetime:
        """The first tick of ``day``, from its ``start``-th trading tick on, that applied
        a fill of this side and size."""
        for tick in self.ticks_with_fills(day)[start:]:
            if any(
                (side is None or row.side == side) and Decimal(row.quantity) >= min_qty
                for row in self.fills_at(tick)
            ):
                return tick
        raise LookupError(f"no tick on {day} with a fill side={side} qty>={min_qty}")

    def last_buy_not_sold_again(self, day: date) -> FillRow:
        """The session's last buy whose symbol is not sold later that session.

        Such a fill can be moved to after the last tick (the broker fills it after the
        final poll) without any other recorded fill of the day depending on its shares.
        """
        sold_later: set[str] = set()
        for tick in reversed(self.ticks_with_fills(day)):
            fills = self.fills_at(tick)
            sold_here = {row.symbol for row in fills if row.side == Side.SELL}
            for row in fills:
                if row.side == Side.BUY and row.symbol not in sold_later | sold_here:
                    return row
            sold_later |= sold_here
        raise LookupError(f"no buy on {day} that is not sold again later that session")

    def one_fill_per_run(self, tick: datetime) -> None:
        """Leave ``tick`` applying at most one fill per submitting run.

        A fill carried over from an earlier tick lands in a tick that also fills its
        own orders at submit (the simulated broker does that; Alpaca does not). Two
        fills of one run applied after a fill of another run is the ledger defect of
        the ``two_runs_one_tick`` scenario; the scenarios that call this are about
        something else, so the tick's own fills beyond the first are applied one tick
        later, which is also what polling a real broker would do.
        """
        own = [f for f in self.fills_at(tick) if _aware(f.timestamp) == tick]
        for fill in own[1:]:
            self.make_fill_late(fill.fill_id)

    def tick_after(self, tick: datetime) -> datetime:
        return min(t for t in self.history.ticks if t > tick)

    def _activity_for(self, broker_order_id: str) -> dict[str, Any]:
        return next(a for a in self.activities if a.get("order_id") == broker_order_id)

    # -- mutations ----------------------------------------------------------

    def make_fill_late(
        self,
        fill_id: str,
        *,
        executed_at: datetime | None = None,
        applied_at: datetime | None = None,
    ) -> tuple[datetime, datetime]:
        """The broker fills the order after its tick's poll; a later tick applies it.

        Not a bug: the books trail the broker until that tick. By default the broker
        executes 45 seconds after the submitting tick and the next tick applies the
        fill. Returns (broker execution time, applying tick).
        """
        row = self.session.get(FillRow, fill_id)
        assert row is not None
        tick = _received_at(row)
        applied = applied_at or self.tick_after(tick)
        broker_time = executed_at or tick + timedelta(seconds=45)
        assert tick < broker_time < applied
        activity = self._activity_for(row.broker_order_id)
        activity["transaction_time"] = broker_time.isoformat()
        self.activities.sort(key=lambda a: (a.get("transaction_time") or a.get("date"), a["id"]))
        meta = dict(row.meta or {})
        meta["received_at"] = applied.isoformat()
        meta["broker_update_timestamp"] = broker_time.isoformat()
        row.meta = meta
        row.timestamp = broker_time
        for entry in self.session.scalars(
            select(StrategySleeveLedgerRow).where(StrategySleeveLedgerRow.fill_id == fill_id)
        ).all():
            entry.timestamp = broker_time
        self.session.commit()
        refused = rebuild_account_ledger(self.session, from_time=tick)
        assert not refused, "a later fill no longer books; pick a different fill"
        return broker_time, applied

    def hold_back_in_resync(self, fill_id: str, *, resync_at: datetime) -> None:
        """Rewrite the resync snapshots as the fixed code writes them: net of this fill."""
        row = self.session.get(FillRow, fill_id)
        assert row is not None
        notional = Decimal(row.quantity) * Decimal(row.price)
        signed_cash = notional if row.side == Side.BUY else -notional
        signed_qty = -Decimal(row.quantity) if row.side == Side.BUY else Decimal(row.quantity)
        window = (resync_at, resync_at + timedelta(minutes=5))
        cash = self.session.scalars(
            select(CashSnapshot)
            .where(CashSnapshot.source == OrderSource.BROKER_RECONCILED)
            .where(CashSnapshot.timestamp.between(*window))
        ).one()
        cash.cash = Decimal(cash.cash) + signed_cash
        cash.buying_power = Decimal(cash.buying_power) + signed_cash
        snapshot = self.session.scalars(
            select(PositionSnapshot)
            .where(PositionSnapshot.source == OrderSource.BROKER_RECONCILED)
            .where(PositionSnapshot.timestamp.between(*window))
        ).one()
        items = {item.symbol: item for item in snapshot.positions}
        if row.symbol in items:
            items[row.symbol].quantity = Decimal(items[row.symbol].quantity) + signed_qty
            if items[row.symbol].quantity == 0:
                snapshot.positions = [i for i in snapshot.positions if i.symbol != row.symbol]
        else:
            snapshot.positions = [
                *snapshot.positions,
                PositionSnapshotItem(
                    symbol=row.symbol,
                    quantity=signed_qty,
                    avg_cost=row.price,
                    market_price=row.price,
                    market_value=signed_qty * Decimal(row.price),
                    unrealized_pnl=Decimal("0"),
                ),
            ]
        self.session.commit()
        rebuild_account_ledger(self.session, from_time=resync_at)

    def drop_fill(
        self, fill_id: str, *, broker_delay: timedelta = timedelta(seconds=2)
    ) -> datetime:
        """Finding 21's shape: the broker filled the order, the platform never applied it.

        The fill row and its sleeve entry are removed, the tracked order is closed
        as expired, and every later ledger snapshot is rebuilt without the fill.
        Returns the tick the order was submitted in.
        """
        row = self.session.get(FillRow, fill_id)
        assert row is not None
        tick = _received_at(row)
        activity = self._activity_for(row.broker_order_id)
        activity["transaction_time"] = (tick + broker_delay).isoformat()
        tracked = self.session.scalars(
            select(TrackedOrder).where(TrackedOrder.broker_order_id == row.broker_order_id)
        ).one()
        tracked.current_status = OrderStatus.EXPIRED
        tracked.is_open = False
        tracked.previous_filled_qty = Decimal("0")
        tracked.previous_avg_fill_price = None
        self.session.execute(
            delete(StrategySleeveLedgerRow).where(StrategySleeveLedgerRow.fill_id == fill_id)
        )
        self.session.delete(row)
        self.session.commit()
        refused = rebuild_account_ledger(self.session, from_time=tick)
        assert not refused, "a later fill no longer books; pick a different fill"
        rebuild_sleeves(
            self.session,
            resync_at=tuple(
                at + timedelta(seconds=20) for at in self.history.resync_at if at > tick
            ),
        )
        return tick

    def split_into_partial_fills(
        self, fill_id: str, *, first_qty: int, rest_delay: timedelta
    ) -> datetime:
        """Finding 23's shape as the brief words it: a partial fill applied as full.

        The broker executed ``first_qty`` just after the tick and the rest
        ``rest_delay`` later; the platform's record (the whole order booked in the
        first tick) is left as it is. Only the broker's activity changes.
        """
        row = self.session.get(FillRow, fill_id)
        assert row is not None
        tick = _received_at(row)
        total = Decimal(row.quantity)
        first = Decimal(first_qty)
        assert 0 < first < total
        whole = self._activity_for(row.broker_order_id)
        self.activities.remove(whole)
        first_time = tick + timedelta(seconds=2)
        rest_time = tick + rest_delay
        for when, qty, cum, kind in (
            (first_time, first, first, "partial_fill"),
            (rest_time, total - first, total, "fill"),
        ):
            part = dict(whole)
            part.update(
                {
                    "id": f"{when.strftime('%Y%m%d%H%M%S%f')[:17]}::{uuid4()}",
                    "transaction_time": when.isoformat(),
                    "type": kind,
                    "qty": str(qty),
                    "cum_qty": str(cum),
                    "leaves_qty": str(total - cum),
                    "order_status": "filled" if kind == "fill" else "partially_filled",
                }
            )
            self.activities.append(part)
        self.activities.sort(key=lambda a: (a.get("transaction_time") or a.get("date"), a["id"]))
        return tick

    def add_oversell(self, *, tick: datetime, symbol: str, quantity: int, price: Decimal) -> str:
        """Finding 23's footprint on Box A: a second sell the ledger could not book.

        A sell order for shares the books no longer hold filled at the broker (which
        goes short); the fill row was recorded and the ledger refused it. Returns the
        broker order id.
        """
        broker_order_id = str(uuid4())
        intent_id = uuid4()
        run_id = UUID(
            self.session.scalars(
                select(RuntimeJobRuns.job_run_id)
                .where(RuntimeJobRuns.job_name == "trading_cycle")
                .where(RuntimeJobRuns.started_at == tick)
            ).one()
        )
        filled_at = tick + timedelta(seconds=2)
        qty = Decimal(quantity)
        self.session.add(
            BrokerOrderRow(
                broker_order_id=broker_order_id,
                client_order_id=f"replay-fixture-{broker_order_id[:8]}",
                intent_id=intent_id,
                run_id=run_id,
                broker="alpaca",
                account_id=ACCOUNT_ID,
                symbol=symbol,
                side=Side.SELL,
                order_type=OrderType.MARKET,
                time_in_force=TimeInForce.DAY,
                extended_hours=False,
                qty=qty,
                status=OrderStatus.FILLED,
                submitted_at=tick,
                updated_at=filled_at,
                filled_qty=qty,
                avg_fill_price=price,
                requested_qty=qty,
            )
        )
        self.session.add(
            TrackedOrder(
                order_id=intent_id,
                intent_id=intent_id,
                run_id=run_id,
                strategy_id=HARNESS_STRATEGIES[0].strategy_id,
                account_id=ACCOUNT_ID,
                symbol=symbol,
                broker_order_id=broker_order_id,
                current_status=OrderStatus.FILLED,
                previous_filled_qty=qty,
                previous_avg_fill_price=price,
                is_open=False,
                created_at=tick,
                updated_at=tick,
            )
        )
        self.session.add(
            FillRow(
                fill_id=str(uuid4()),
                broker_order_id=broker_order_id,
                intent_id=intent_id,
                run_id=run_id,
                timestamp=filled_at,
                symbol=symbol,
                side=Side.SELL,
                quantity=qty,
                price=price,
                venue="alpaca",
                meta={"received_at": tick.isoformat(), "previous_filled_qty": "0"},
            )
        )
        self.session.commit()
        self.activities.append(
            {
                "id": f"{filled_at.strftime('%Y%m%d%H%M%S%f')[:17]}::{uuid4()}",
                "activity_type": "FILL",
                "transaction_time": filled_at.isoformat(),
                "type": "fill",
                "price": str(price),
                "qty": str(qty),
                "side": "sell",
                "symbol": symbol,
                "leaves_qty": "0",
                "order_id": broker_order_id,
                "cum_qty": str(qty),
                "order_status": "filled",
            }
        )
        self.activities.sort(key=lambda a: (a.get("transaction_time") or a.get("date"), a["id"]))
        shift_recorded_broker_balances(
            self.session,
            after=filled_at,
            cash_delta=qty * price,
            symbol=symbol,
            quantity_delta=-qty,
        )
        refused = rebuild_account_ledger(self.session, from_time=tick)
        assert refused, "the ledger booked the oversell; pick a symbol the books do not hold"
        return broker_order_id

    def add_broker_only_trade(
        self, *, at: datetime, symbol: str, side: Side, quantity: int, price: Decimal
    ) -> str:
        """A trade made at the broker directly (the dashboard): no platform record at all."""
        broker_order_id = str(uuid4())
        qty = Decimal(quantity)
        sign = Decimal(1) if side == Side.BUY else Decimal(-1)
        self.activities.append(
            {
                "id": f"{at.strftime('%Y%m%d%H%M%S%f')[:17]}::{uuid4()}",
                "activity_type": "FILL",
                "transaction_time": at.isoformat(),
                "type": "fill",
                "price": str(price),
                "qty": str(qty),
                "side": side.value,
                "symbol": symbol,
                "leaves_qty": "0",
                "order_id": broker_order_id,
                "cum_qty": str(qty),
                "order_status": "filled",
            }
        )
        self.activities.sort(key=lambda a: (a.get("transaction_time") or a.get("date"), a["id"]))
        shift_recorded_broker_balances(
            self.session,
            after=at,
            cash_delta=-sign * qty * price,
            symbol=symbol,
            quantity_delta=sign * qty,
        )
        return broker_order_id

    def ledger_quantity(self, symbol: str, *, at: datetime) -> Decimal:
        snapshot = self.session.scalars(
            select(PositionSnapshot)
            .where(PositionSnapshot.timestamp <= at)
            .order_by(PositionSnapshot.timestamp.desc(), PositionSnapshot.recorded_at.desc())
            .limit(1)
        ).first()
        if snapshot is None:
            return Decimal("0")
        return next(
            (Decimal(i.quantity) for i in snapshot.positions if i.symbol == symbol), Decimal("0")
        )


# ---------------------------------------------------------------------------
# Named scenarios (used by the Postgres proof run)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScenarioExpectation:
    """What the replay must say about a scenario."""

    passes: bool
    # The first tick with an unexplained difference, and the classes named in the run.
    first_red_tick: datetime | None = None
    causes: frozenset[str] = frozenset()
    describes: str = ""


def apply_scenario(recorded: RecordedHistory, name: str) -> ScenarioExpectation:
    """Rewrite ``recorded`` into the named scenario. Needs three sessions with the hand
    resync after the second (``resync_night``); the session after it is ``next_day``."""
    history = recorded.history
    first_day, resync_night, next_day = history.session_days[:3]
    last_tick = history.last_tick_of(resync_night)
    next_open = history.first_tick_of(next_day)

    if name == "clean":
        return ScenarioExpectation(passes=True, describes="the history as recorded")

    if name == "late_fill":
        tick = recorded.tick_with_fill(first_day, side=Side.BUY, start=3)
        recorded.make_fill_late(recorded.pick_fill(tick, side=Side.BUY).fill_id)
        return ScenarioExpectation(
            passes=True, describes="a fill the broker made after the poll, applied a tick later"
        )

    if name == "missed_fill":
        halfway = len(recorded.ticks_with_fills(resync_night)) // 2
        tick = recorded.tick_with_fill(resync_night, side=Side.SELL, start=halfway)
        recorded.drop_fill(recorded.pick_fill(tick, side=Side.SELL).fill_id)
        return ScenarioExpectation(
            passes=False,
            first_red_tick=recorded.tick_after(tick),
            causes=frozenset({"missed_fill"}),
            describes="Finding 21: the broker filled an order, no tick applied the fill",
        )

    if name == "partial_fill_applied_as_full":
        tick = recorded.tick_with_fill(first_day, min_qty=4, start=5)
        fill = recorded.pick_fill(tick, min_qty=4)
        recorded.split_into_partial_fills(
            fill.fill_id, first_qty=1, rest_delay=timedelta(minutes=7)
        )
        return ScenarioExpectation(
            passes=False,
            first_red_tick=tick,
            causes=frozenset({"over_applied_fill"}),
            describes="Finding 23: the whole order booked while the broker had filled part",
        )

    if name == "fill_the_ledger_refused":
        tick = recorded.ticks_with_fills(next_day)[2]
        symbol = PARITY_SYMBOLS[0]
        held = recorded.ledger_quantity(symbol, at=tick)
        recorded.add_oversell(
            tick=tick, symbol=symbol, quantity=int(held) + 5, price=Decimal("101.25")
        )
        return ScenarioExpectation(
            passes=False,
            first_red_tick=tick,
            causes=frozenset({"fill_not_booked"}),
            describes="Finding 23 on Box A: a second sell filled, the ledger could not book it",
        )

    if name in ("resync_holds_back_pending_fill", "resync_counts_pending_fill_twice"):
        fill = recorded.last_buy_not_sold_again(resync_night)
        resync_at = next(at for at in history.resync_at if last_tick < at < next_open)
        recorded.make_fill_late(
            fill.fill_id, executed_at=last_tick + timedelta(seconds=45), applied_at=next_open
        )
        if name == "resync_holds_back_pending_fill":
            recorded.hold_back_in_resync(fill.fill_id, resync_at=resync_at)
            recorded.one_fill_per_run(next_open)
            return ScenarioExpectation(
                passes=True,
                describes="the fixed resync: books written net of the fill still to apply",
            )
        recorded.one_fill_per_run(next_open)
        return ScenarioExpectation(
            passes=False,
            first_red_tick=next_open,
            causes=frozenset({"resync_double_count"}),
            describes="Finding 25: resync copied the broker, the next tick applied the fill again",
        )

    if name == "two_runs_one_tick":
        tick = next(
            t
            for t in recorded.ticks_with_fills(first_day)
            if len(recorded.fills_at(recorded.tick_after(t))) >= 2
        )
        recorded.make_fill_late(recorded.pick_fill(tick).fill_id)
        return ScenarioExpectation(
            passes=False,
            first_red_tick=recorded.tick_after(tick),
            causes=frozenset({"ledger_drops_fill"}),
            describes="new: a tick applying fills of two runs drops the later ones from cash",
        )

    raise KeyError(name)


SCENARIOS: tuple[str, ...] = (
    "clean",
    "late_fill",
    "resync_holds_back_pending_fill",
    "missed_fill",
    "partial_fill_applied_as_full",
    "fill_the_ledger_refused",
    "resync_counts_pending_fill_twice",
    "two_runs_one_tick",
)
