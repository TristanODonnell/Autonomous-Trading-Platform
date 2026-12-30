from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from sqlalchemy.orm import Session

from autonomous_trading_platform.config.settings import Settings
from autonomous_trading_platform.contracts.common.enums import OrderSource, Side
from autonomous_trading_platform.execution.errors import BrokerRuntimeSyncError
from autonomous_trading_platform.execution.mappers.broker_order_mapper import BrokerOrderMapper
from autonomous_trading_platform.observability.lifecycle import record_order_execution_latency
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.storage.sor.models.broker_account_snapshots import (
    BrokerAccountSnapshot,
)
from autonomous_trading_platform.storage.sor.models.cash_snapshots import CashSnapshot
from autonomous_trading_platform.storage.sor.models.position_snapshot_items import (
    PositionSnapshotItem,
)
from autonomous_trading_platform.storage.sor.models.position_snapshots import PositionSnapshot
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

logger = get_logger(__name__)


class BrokerRuntimeClient(Protocol):
    def get_account(self) -> dict[str, Any]: ...

    def get_positions(self) -> list[dict[str, Any]]: ...

    def list_open_orders(self) -> list[dict[str, Any]]: ...

    def get_order_by_id(self, order_id: str) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class PendingFill:
    """A fill the broker has executed that no tick has applied to the ledger yet.

    The ledger chains forward from its newest snapshot, and a tracked order that filled
    after its bar's reconciliation is applied by the *next* tick. A broker-sourced
    snapshot written in between already contains that fill, so the later application
    double-counts it (Finding 25: AAPL 3 bought Tue 2026-11-03 15:56 ET, ledger resynced
    at 20:19, the same 3 applied again at Wed 09:30 -> ledger 6 vs broker 3). The resync
    therefore writes the broker book *net of* pending fills, so the ledger lands on the
    broker once the tick applies them, and the validator compares against the same.
    """

    broker_order_id: str
    symbol: str
    side: str
    quantity: Decimal
    price: Decimal

    @property
    def cash_delta(self) -> Decimal:
        """Cash to hold back from the broker figure until this fill is applied."""
        notional = self.quantity * self.price
        return notional if self.side == Side.BUY.value else -notional

    @property
    def quantity_delta(self) -> Decimal:
        """Shares to hold back from the broker position until this fill is applied."""
        return -self.quantity if self.side == Side.BUY.value else self.quantity


@dataclass(frozen=True, slots=True)
class BrokerRuntimeSyncResult:
    account_snapshot_id: UUID
    cash_snapshot_id: UUID | None
    broker_account_id: str
    observed_at: datetime
    position_snapshot_id: UUID | None = None
    synced_broker_order_ids: tuple[str, ...] = ()
    synced_fill_ids: tuple[str, ...] = ()
    pending_fills: tuple[PendingFill, ...] = ()


@dataclass(frozen=True, slots=True)
class BrokerRuntimeConsistencyResult:
    ok: bool
    mismatches: list[str] = field(default_factory=list)
    account_snapshot_id: UUID | None = None
    cash_snapshot_id: UUID | None = None
    pending_fills: tuple[PendingFill, ...] = ()


class BrokerRuntimeSyncService:
    """
    Orchestrates broker state synchronization into persisted runtime state.

    The current implementation intentionally prioritizes account and cash sync.
    Positions, open orders, order status, and fill reconciliation are left as
    narrow stubs until their repository/service integration points are clarified.
    """

    def __init__(
        self,
        *,
        session: Session,
        broker_client: BrokerRuntimeClient,
        settings: Settings,
    ) -> None:
        self.session = session
        self.broker_client = broker_client
        self.settings = settings
        self.broker_order_mapper = BrokerOrderMapper()

    def sync_account_snapshot(
        self,
        *,
        observed_at: datetime | None = None,
    ) -> BrokerAccountSnapshot:
        account = self._fetch_account()
        snapshot = self._map_account_snapshot(
            account=account,
            observed_at=observed_at or datetime.now(UTC),
        )

        with SorUnitOfWork(self.session) as uow:
            uow.broker_account_snapshots.upsert(snapshot)

        return snapshot

    def sync_cash_snapshot_from_account(
        self,
        *,
        run_id: UUID,
        account: dict[str, Any] | None = None,
        observed_at: datetime | None = None,
        capital_bucket: Decimal | None = None,
    ) -> CashSnapshot:
        resolved_account = account or self._fetch_account()
        snapshot = CashSnapshot(
            snapshot_id=uuid4(),
            run_id=run_id,
            timestamp=observed_at or datetime.now(UTC),
            currency=str(resolved_account.get("currency") or "USD"),
            cash=_required_decimal(resolved_account, "cash"),
            buying_power=_required_decimal(resolved_account, "buying_power"),
            reserved_cash=Decimal("0"),
            equity=_optional_decimal(resolved_account, "equity"),
            source=OrderSource.BROKER_RECONCILED,
            capital_bucket=capital_bucket,
        )

        with SorUnitOfWork(self.session) as uow:
            uow.cash_snapshots.upsert(snapshot)

        return snapshot

    def pending_fills(self) -> tuple[PendingFill, ...]:
        """Fills the ledger does not have yet: those the broker reports on our open
        tracked orders that no tick has seen, and those a tick saved and could not
        apply (``unapplied_fills``).

        Uses the same incremental-fill extraction as the reconciliation job, so what is
        held back here is exactly what the next tick will apply.
        """
        with SorUnitOfWork(self.session) as uow:
            # Saved, and their ledger update failed or never ran. Their tracked orders
            # have moved on, so the loop below does not find them; the next
            # reconciliation applies them all the same.
            saved_not_applied = [
                PendingFill(
                    broker_order_id=str(row.broker_order_id),
                    symbol=str(row.symbol),
                    side=row.side.value,
                    quantity=Decimal(str(row.quantity)),
                    price=Decimal(str(row.price)),
                )
                for row in uow.unapplied_fills.list_waiting_fill_rows()
            ]
        with SorUnitOfWork(self.session) as uow:
            tracked = [
                (
                    row.broker_order_id,
                    row.intent_id,
                    row.run_id,
                    row.account_id,
                    Decimal(str(row.previous_filled_qty)),
                    (
                        Decimal(str(row.previous_avg_fill_price))
                        if row.previous_avg_fill_price is not None
                        else None
                    ),
                )
                for row in uow.tracked_orders.list_reconcilable_orders()
                if row.broker_order_id is not None
            ]

        pending: list[PendingFill] = list(saved_not_applied)
        for broker_order_id, intent_id, run_id, account_id, prev_qty, prev_price in tracked:
            try:
                payload = self.broker_client.get_order_by_id(broker_order_id)
            except Exception as exc:
                raise BrokerRuntimeSyncError(
                    f"Broker order fetch failed for open order {broker_order_id}: {exc}"
                ) from exc
            if payload.get("status") == "not_found":
                continue
            broker_order = self.broker_order_mapper.to_broker_order(
                payload=payload,
                intent_id=intent_id,
                run_id=run_id,
                account_id=account_id,
            )
            extracted = self.broker_order_mapper.extract_incremental_fill(
                broker_order=broker_order,
                previous_filled_qty=prev_qty,
                previous_avg_fill_price=prev_price,
            )
            if extracted.fill is None:
                continue
            pending.append(
                PendingFill(
                    broker_order_id=broker_order_id,
                    symbol=extracted.fill.symbol,
                    side=extracted.fill.side.value,
                    quantity=Decimal(str(extracted.fill.quantity)),
                    price=Decimal(str(extracted.fill.price)),
                )
            )

        if pending:
            logger.info(
                "broker_runtime_sync.pending_fills_held_back",
                extra={
                    "count": len(pending),
                    "symbols": sorted({fill.symbol for fill in pending}),
                    "cash_held_back": str(_cash_held_back(pending)),
                },
            )
        return tuple(pending)

    def sync_broker_runtime_state(
        self,
        *,
        run_id: UUID | None = None,
        observed_at: datetime | None = None,
        pending: tuple[PendingFill, ...] | None = None,
    ) -> BrokerRuntimeSyncResult:
        """Snapshot the broker account; with ``run_id`` also write the ledger's cash row.

        The cash row is the broker's cash net of pending fills (see ``PendingFill``), so the
        ledger ends up on the broker's number once the next tick applies them.
        """
        resolved_observed_at = observed_at or datetime.now(UTC)
        account = self._fetch_account()
        account_snapshot = self._map_account_snapshot(
            account=account,
            observed_at=resolved_observed_at,
        )
        resolved_pending: tuple[PendingFill, ...] = ()
        if run_id is not None:
            resolved_pending = pending if pending is not None else self.pending_fills()
        held_back = _cash_held_back(resolved_pending)

        cash_snapshot = None
        with SorUnitOfWork(self.session) as uow:
            uow.broker_account_snapshots.upsert(account_snapshot)
            if run_id is not None:
                cash_snapshot = CashSnapshot(
                    snapshot_id=uuid4(),
                    run_id=run_id,
                    timestamp=resolved_observed_at,
                    currency=str(account.get("currency") or "USD"),
                    cash=_required_decimal(account, "cash") + held_back,
                    buying_power=_required_decimal(account, "buying_power") + held_back,
                    reserved_cash=Decimal("0"),
                    equity=_optional_decimal(account, "equity"),
                    source=OrderSource.BROKER_RECONCILED,
                    capital_bucket=_optional_decimal(account, "portfolio_value"),
                )
                uow.cash_snapshots.upsert(cash_snapshot)

        return BrokerRuntimeSyncResult(
            account_snapshot_id=account_snapshot.snapshot_id,
            cash_snapshot_id=cash_snapshot.snapshot_id if cash_snapshot else None,
            broker_account_id=account_snapshot.broker_account_id,
            observed_at=resolved_observed_at,
            pending_fills=resolved_pending,
        )

    def validate_broker_runtime_consistency(
        self,
        *,
        tolerance: Decimal = Decimal("0.01"),
        pending: tuple[PendingFill, ...] | None = None,
    ) -> BrokerRuntimeConsistencyResult:
        """Compare persisted account / cash state with the broker.

        The ledger's cash row is expected to equal the broker's cash net of pending fills
        (the amount a resync holds back and the next tick applies), so a resync followed
        by this check reads ``ok`` even while fills from the last bar are still open.
        """
        account = self._fetch_account()
        mismatches: list[str] = []
        resolved_pending = pending if pending is not None else self.pending_fills()
        held_back = _cash_held_back(resolved_pending)

        with SorUnitOfWork(self.session) as uow:
            account_snapshot = uow.broker_account_snapshots.get_latest()
            cash_snapshot = uow.cash_snapshots.get_latest()

        if account_snapshot is None:
            mismatches.append("missing_broker_account_snapshot")
        else:
            if account_snapshot.broker_account_id != str(account.get("id") or ""):
                mismatches.append("broker_account_id")
            _compare_optional_decimal(
                mismatches,
                "account.cash",
                account_snapshot.cash,
                _optional_decimal(account, "cash"),
                tolerance,
            )
            _compare_optional_decimal(
                mismatches,
                "account.buying_power",
                account_snapshot.buying_power,
                _optional_decimal(account, "buying_power"),
                tolerance,
            )
            _compare_optional_decimal(
                mismatches,
                "account.equity",
                account_snapshot.equity,
                _optional_decimal(account, "equity"),
                tolerance,
            )
            _compare_optional_decimal(
                mismatches,
                "account.portfolio_value",
                account_snapshot.portfolio_value,
                _optional_decimal(account, "portfolio_value"),
                tolerance,
            )

        if cash_snapshot is None:
            mismatches.append("missing_cash_snapshot")
        else:
            _compare_required_decimal(
                mismatches,
                "cash.cash",
                cash_snapshot.cash,
                _required_decimal(account, "cash") + held_back,
                tolerance,
            )
            _compare_required_decimal(
                mismatches,
                "cash.buying_power",
                cash_snapshot.buying_power,
                _required_decimal(account, "buying_power") + held_back,
                tolerance,
            )
            _compare_optional_decimal(
                mismatches,
                "cash.equity",
                cash_snapshot.equity,
                _optional_decimal(account, "equity"),
                tolerance,
            )

        return BrokerRuntimeConsistencyResult(
            ok=not mismatches,
            mismatches=mismatches,
            account_snapshot_id=(
                account_snapshot.snapshot_id if account_snapshot is not None else None
            ),
            cash_snapshot_id=cash_snapshot.snapshot_id if cash_snapshot is not None else None,
            pending_fills=resolved_pending,
        )

    def sync_positions_from_broker(
        self,
        *,
        run_id: UUID,
        observed_at: datetime | None = None,
        pending: tuple[PendingFill, ...] | None = None,
    ) -> PositionSnapshot:
        """Write the broker's positions as the ledger's newest snapshot.

        Quantities are net of pending fills (see ``PendingFill``): a share the broker
        already holds from a fill no tick has applied is left out, a share a pending sell
        has already removed is kept, so the ledger lands on the broker book once the next
        tick applies those fills. A symbol flat at the broker but with a pending sell is
        carried at the fill price.
        """
        try:
            positions = self.broker_client.get_positions()
        except Exception as exc:
            raise BrokerRuntimeSyncError(f"Broker positions fetch failed: {exc}") from exc

        resolved_pending = pending if pending is not None else self.pending_fills()
        held_back: dict[str, Decimal] = {}
        last_fill_price: dict[str, Decimal] = {}
        for fill in resolved_pending:
            held_back[fill.symbol] = held_back.get(fill.symbol, Decimal("0")) + fill.quantity_delta
            last_fill_price[fill.symbol] = fill.price

        broker_by_symbol = {str(position["symbol"]): position for position in positions}

        snapshot = PositionSnapshot(
            snapshot_id=uuid4(),
            run_id=run_id,
            timestamp=observed_at or datetime.now(UTC),
            source=OrderSource.BROKER_RECONCILED,
        )
        items: list[PositionSnapshotItem] = []
        for symbol in sorted(set(broker_by_symbol) | set(held_back)):
            position = broker_by_symbol.get(symbol)
            delta = held_back.get(symbol, Decimal("0"))
            broker_qty = (
                _required_decimal(position, "qty") if position is not None else Decimal("0")
            )
            quantity = broker_qty + delta
            if quantity == 0:
                continue
            if position is not None and delta == 0:
                items.append(
                    PositionSnapshotItem(
                        snapshot_id=snapshot.snapshot_id,
                        symbol=symbol,
                        quantity=quantity,
                        avg_cost=_optional_decimal(position, "avg_entry_price"),
                        market_price=_optional_decimal(position, "current_price"),
                        market_value=_optional_decimal(position, "market_value"),
                        unrealized_pnl=_optional_decimal(position, "unrealized_pl"),
                    )
                )
                continue
            if position is not None:
                avg_cost = _optional_decimal(position, "avg_entry_price")
                market_price = _optional_decimal(position, "current_price")
            else:
                avg_cost = last_fill_price.get(symbol)
                market_price = last_fill_price.get(symbol)
            market_value = market_price * quantity if market_price is not None else None
            unrealized_pnl = (
                (market_price - avg_cost) * quantity
                if market_price is not None and avg_cost is not None
                else None
            )
            items.append(
                PositionSnapshotItem(
                    snapshot_id=snapshot.snapshot_id,
                    symbol=symbol,
                    quantity=quantity,
                    avg_cost=avg_cost,
                    market_price=market_price,
                    market_value=market_value,
                    unrealized_pnl=unrealized_pnl,
                )
            )
        snapshot.positions = items

        with SorUnitOfWork(self.session) as uow:
            uow.position_snapshots.upsert(snapshot)

        return snapshot

    def sync_open_orders_from_broker(
        self,
        *,
        run_id: UUID,
        account_id: str,
    ) -> tuple[str, ...]:
        try:
            open_orders = self.broker_client.list_open_orders()
        except Exception as exc:
            raise BrokerRuntimeSyncError(f"Broker open orders fetch failed: {exc}") from exc

        broker_order_ids = []
        with SorUnitOfWork(self.session) as uow:
            for payload in open_orders:
                broker_order = self.broker_order_mapper.to_broker_order(
                    payload=payload,
                    intent_id=_runtime_sync_intent_id(payload),
                    run_id=run_id,
                    account_id=account_id,
                )
                uow.broker_orders.upsert(self.broker_order_mapper.to_orm_row(broker_order))
                broker_order_ids.append(broker_order.broker_order_id)

        return tuple(broker_order_ids)

    def sync_order_status(
        self,
        *,
        order_id: str,
        run_id: UUID,
        account_id: str,
    ) -> str:
        try:
            payload = self.broker_client.get_order_by_id(order_id)
        except Exception as exc:
            raise BrokerRuntimeSyncError(f"Broker order status fetch failed: {exc}") from exc

        broker_order = self.broker_order_mapper.to_broker_order(
            payload=payload,
            intent_id=_runtime_sync_intent_id(payload),
            run_id=run_id,
            account_id=account_id,
        )

        with SorUnitOfWork(self.session) as uow:
            previous = uow.broker_orders.get_by_broker_order_id(broker_order.broker_order_id)
            _carry_forward_execution_timestamps(broker_order, previous)
            if broker_order.status.value == "filled" and broker_order.first_fill_at is None:
                broker_order.first_fill_at = broker_order.updated_at
            uow.broker_orders.upsert(self.broker_order_mapper.to_orm_row(broker_order))

        return broker_order.broker_order_id

    def reconcile_order_fills(
        self,
        *,
        order_id: str,
        run_id: UUID,
        account_id: str,
    ) -> tuple[str, ...]:
        try:
            payload = self.broker_client.get_order_by_id(order_id)
        except Exception as exc:
            raise BrokerRuntimeSyncError(f"Broker fill reconciliation fetch failed: {exc}") from exc

        broker_order = self.broker_order_mapper.to_broker_order(
            payload=payload,
            intent_id=_runtime_sync_intent_id(payload),
            run_id=run_id,
            account_id=account_id,
        )
        fill_ids: list[str] = []

        with SorUnitOfWork(self.session) as uow:
            previous = uow.broker_orders.get_by_broker_order_id(broker_order.broker_order_id)
            previous_filled_qty = previous.filled_qty if previous is not None else Decimal("0")
            previous_avg_fill_price = previous.avg_fill_price if previous is not None else None
            _carry_forward_execution_timestamps(broker_order, previous)

            fill_result = self.broker_order_mapper.extract_incremental_fill(
                broker_order=broker_order,
                previous_filled_qty=previous_filled_qty,
                previous_avg_fill_price=previous_avg_fill_price,
            )
            if fill_result.fill is not None and broker_order.first_fill_at is None:
                broker_order.first_fill_at = fill_result.fill.timestamp
            uow.broker_orders.upsert(self.broker_order_mapper.to_orm_row(broker_order))

            if fill_result.fill is not None:
                fill_row = self.broker_order_mapper.to_fill_orm_row(fill_result.fill)
                uow.fills.upsert(fill_row)
                fill_ids.append(fill_row.fill_id)
                record_order_execution_latency(
                    logger=logger,
                    component="execution.broker_runtime_sync_service",
                    run_id=str(run_id),
                    symbol=broker_order.symbol,
                    broker=broker_order.broker,
                    broker_order_id=broker_order.broker_order_id,
                    signal_to_submit_seconds=_seconds_between(
                        broker_order.signal_generated_at,
                        broker_order.submitted_to_broker_at,
                    ),
                    submit_to_ack_seconds=_seconds_between(
                        broker_order.submitted_to_broker_at,
                        broker_order.broker_acknowledged_at,
                    ),
                    ack_to_fill_seconds=_seconds_between(
                        broker_order.broker_acknowledged_at,
                        broker_order.first_fill_at,
                    ),
                    total_execution_seconds=_seconds_between(
                        broker_order.signal_generated_at,
                        broker_order.first_fill_at,
                    ),
                )

        return tuple(fill_ids)

    def _fetch_account(self) -> dict[str, Any]:
        try:
            return self.broker_client.get_account()
        except Exception as exc:
            raise BrokerRuntimeSyncError(f"Broker account fetch failed: {exc}") from exc

    def _map_account_snapshot(
        self,
        *,
        account: dict[str, Any],
        observed_at: datetime,
    ) -> BrokerAccountSnapshot:
        account_id = account.get("id")
        if not isinstance(account_id, str) or not account_id.strip():
            raise ValueError("Broker account response is missing account id.")

        return BrokerAccountSnapshot(
            snapshot_id=uuid4(),
            broker="alpaca",
            trading_environment=self.settings.trading_environment.value,
            broker_account_id=account_id,
            account_status=(str(account["status"]) if account.get("status") is not None else None),
            cash=_optional_decimal(account, "cash"),
            buying_power=_optional_decimal(account, "buying_power"),
            equity=_optional_decimal(account, "equity"),
            portfolio_value=_optional_decimal(account, "portfolio_value"),
            observed_at=observed_at,
        )


def _cash_held_back(pending: tuple[PendingFill, ...] | list[PendingFill]) -> Decimal:
    return sum((fill.cash_delta for fill in pending), Decimal("0"))


def _optional_decimal(payload: dict[str, Any], key: str) -> Decimal | None:
    value = payload.get(key)
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Broker account field {key} is not decimal-safe: {value!r}") from exc


def _required_decimal(payload: dict[str, Any], key: str) -> Decimal:
    value = _optional_decimal(payload, key)
    if value is None:
        raise ValueError(f"Broker account response is missing required decimal field {key}.")
    return value


def _compare_required_decimal(
    mismatches: list[str],
    field: str,
    persisted: Decimal,
    broker_value: Decimal,
    tolerance: Decimal,
) -> None:
    if abs(persisted - broker_value) > tolerance:
        mismatches.append(field)


def _compare_optional_decimal(
    mismatches: list[str],
    field: str,
    persisted: Decimal | None,
    broker_value: Decimal | None,
    tolerance: Decimal,
) -> None:
    if persisted is None and broker_value is None:
        return
    if persisted is None or broker_value is None:
        mismatches.append(field)
        return
    _compare_required_decimal(mismatches, field, persisted, broker_value, tolerance)


def _runtime_sync_intent_id(payload: dict[str, Any]) -> UUID:
    broker_order_id = str(payload.get("id") or payload.get("client_order_id") or uuid4())
    return uuid5(NAMESPACE_URL, f"broker-runtime-sync:intent:{broker_order_id}")


def _carry_forward_execution_timestamps(broker_order, previous) -> None:
    if previous is None:
        return
    if broker_order.signal_generated_at is None:
        broker_order.signal_generated_at = previous.signal_generated_at
    if broker_order.submitted_to_broker_at is None:
        broker_order.submitted_to_broker_at = previous.submitted_to_broker_at
    if broker_order.broker_acknowledged_at is None:
        broker_order.broker_acknowledged_at = previous.broker_acknowledged_at
    if broker_order.first_fill_at is None:
        broker_order.first_fill_at = previous.first_fill_at


def _seconds_between(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None:
        return None
    return max(0.0, (end - start).total_seconds())
