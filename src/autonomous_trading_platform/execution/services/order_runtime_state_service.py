from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from autonomous_trading_platform.contracts.common.enums import OrderStatus
from autonomous_trading_platform.execution.services.order_reconciliation_service import (
    ReconciliationInput,
    ReconciliationResult,
    UnconfirmedResolution,
    UnconfirmedSubmission,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.storage.sor.models.tracked_orders import TrackedOrder
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

logger = get_logger(__name__)


class OrderRuntimeStateService:
    """Coordinates persisted runtime order state across submission and reconciliation."""

    def record_submitted_order(
        self,
        *,
        uow: SorUnitOfWork,
        intent,
        broker_order,
        run_id: UUID,
        strategy_id: str,
        account_id: str,
        now_utc: datetime,
        booked_filled_qty: Decimal = Decimal("0"),
    ) -> TrackedOrder:
        """Track an order the broker has accepted.

        ``booked_filled_qty`` is how much of the broker's answer the caller books as a
        fill in the same unit of work. The tracked quantity is what has been booked,
        never what the broker's answer says: reconciliation books the difference
        between the two, so a quantity recorded here without a fill is never booked.
        """
        row = TrackedOrder(
            order_id=intent.intent_id,
            intent_id=intent.intent_id,
            run_id=run_id,
            strategy_id=strategy_id,
            account_id=account_id,
            symbol=intent.symbol,
            broker_order_id=broker_order.broker_order_id,
            current_status=OrderStatus.SUBMITTED,
            previous_filled_qty=booked_filled_qty,
            previous_avg_fill_price=(
                broker_order.avg_fill_price if booked_filled_qty > Decimal("0") else None
            ),
            is_open=True,
            created_at=now_utc,
            updated_at=now_utc,
        )
        return uow.tracked_orders.upsert(row)

    def record_rejected_order(
        self,
        *,
        uow: SorUnitOfWork,
        intent,
        run_id: UUID,
        strategy_id: str,
        account_id: str,
        now_utc: datetime,
    ) -> TrackedOrder:
        row = TrackedOrder(
            order_id=intent.intent_id,
            intent_id=intent.intent_id,
            run_id=run_id,
            strategy_id=strategy_id,
            account_id=account_id,
            symbol=intent.symbol,
            broker_order_id=None,
            current_status=OrderStatus.REJECTED,
            previous_filled_qty=Decimal("0"),
            previous_avg_fill_price=None,
            is_open=False,
            created_at=now_utc,
            updated_at=now_utc,
        )
        return uow.tracked_orders.upsert(row)

    def record_unconfirmed_order(
        self,
        *,
        uow: SorUnitOfWork,
        intent,
        run_id: UUID,
        strategy_id: str,
        account_id: str,
        now_utc: datetime,
    ) -> TrackedOrder:
        """An order sent to the broker whose fate is not known: PENDING_NEW, open, no
        broker order id. Open, so the symbol takes no new order; not rejected, so
        nothing treats it as dead. Reconciliation finds it by its client order id."""
        row = TrackedOrder(
            order_id=intent.intent_id,
            intent_id=intent.intent_id,
            run_id=run_id,
            strategy_id=strategy_id,
            account_id=account_id,
            symbol=intent.symbol,
            broker_order_id=None,
            current_status=OrderStatus.PENDING_NEW,
            previous_filled_qty=Decimal("0"),
            previous_avg_fill_price=None,
            is_open=True,
            created_at=now_utc,
            updated_at=now_utc,
        )
        return uow.tracked_orders.upsert(row)

    def list_unconfirmed_submissions(
        self,
        *,
        uow: SorUnitOfWork,
    ) -> list[UnconfirmedSubmission]:
        """Tracked orders waiting for the broker's answer, with the client order id
        that finds them. A row whose intent is gone cannot be looked up; it is logged
        and stays open (it blocks its symbol until someone looks)."""
        pending: list[UnconfirmedSubmission] = []
        for row in uow.tracked_orders.list_reconcilable_orders():
            if row.broker_order_id is not None or row.current_status != OrderStatus.PENDING_NEW:
                continue
            intent_row = uow.order_intents.get_by_intent_id(row.intent_id)
            client_order_id = getattr(intent_row, "client_order_id", None)
            if not client_order_id:
                logger.error(
                    "runtime_state.unconfirmed_order_without_client_order_id",
                    extra={"intent_id": str(row.intent_id), "symbol": row.symbol},
                )
                continue
            pending.append(
                UnconfirmedSubmission(
                    order_id=row.order_id,
                    intent_id=row.intent_id,
                    run_id=row.run_id,
                    account_id=row.account_id,
                    client_order_id=str(client_order_id),
                    symbol=row.symbol,
                    recorded_at=row.created_at,
                )
            )
        return pending

    def apply_unconfirmed_resolution(
        self,
        *,
        uow: SorUnitOfWork,
        resolution: UnconfirmedResolution,
        now_utc: datetime,
    ) -> ReconciliationInput | None:
        """Store what the broker said about an unconfirmed order. Returns the order as
        a reconciliation input when the broker has it, so its fills are booked."""
        existing = uow.tracked_orders.get_by_order_id(resolution.order_id)
        if existing is None or resolution.outcome == "waiting":
            return None
        existing.current_status = resolution.next_status
        existing.updated_at = now_utc
        if resolution.broker_order is None:
            existing.is_open = False
            return None
        existing.broker_order_id = resolution.broker_order.broker_order_id
        existing.is_open = True
        existing.previous_filled_qty = Decimal("0")
        existing.previous_avg_fill_price = None
        return ReconciliationInput(
            order_id=existing.order_id,
            broker_order_id=resolution.broker_order.broker_order_id,
            intent_id=existing.intent_id,
            run_id=existing.run_id,
            account_id=existing.account_id,
            current_status=existing.current_status,
            previous_filled_qty=existing.previous_filled_qty,
            previous_avg_fill_price=existing.previous_avg_fill_price,
        )

    def list_reconciliation_inputs(
        self,
        *,
        uow: SorUnitOfWork,
    ) -> list[ReconciliationInput]:
        rows = uow.tracked_orders.list_reconcilable_orders()
        return [
            ReconciliationInput(
                order_id=row.order_id,
                broker_order_id=row.broker_order_id,
                intent_id=row.intent_id,
                run_id=row.run_id,
                account_id=row.account_id,
                current_status=row.current_status,
                previous_filled_qty=row.previous_filled_qty,
                previous_avg_fill_price=row.previous_avg_fill_price,
            )
            for row in rows
            if row.broker_order_id is not None
        ]

    def apply_reconciliation_result(
        self,
        *,
        uow: SorUnitOfWork,
        result: ReconciliationResult,
        now_utc: datetime,
    ) -> None:
        existing = uow.tracked_orders.get_by_order_id(result.order_id)
        if existing is None:
            return

        if result.broker_order is None:
            existing.current_status = result.next_status
            existing.is_open = result.next_status in {
                OrderStatus.SUBMITTED,
                OrderStatus.PARTIALLY_FILLED,
            }
            existing.updated_at = now_utc
            uow.tracked_orders.upsert(existing)
            return

        broker_order = result.broker_order

        if result.unpriced_filled_qty > Decimal("0"):
            # The broker's update could not be booked (a filled quantity, no price):
            # the order keeps its status, its quantity and its place among the open
            # orders, so the next reconciliation reads it again and books the fill.
            existing.broker_order_id = broker_order.broker_order_id
            existing.updated_at = now_utc
            uow.tracked_orders.upsert(existing)
            return

        existing.broker_order_id = broker_order.broker_order_id
        existing.current_status = result.next_status

        # Monotonic guard: never rewind filled_qty to a stale lower value from
        # an out-of-order broker snapshot. Quantity can only progress forward.
        broker_filled_qty = broker_order.filled_qty
        if broker_filled_qty < existing.previous_filled_qty:
            logger.warning(
                "runtime_state.monotonic_qty_guard_triggered",
                extra={
                    "broker_order_id": broker_order.broker_order_id,
                    "intent_id": str(result.order_id),
                    "previous_filled_qty": str(existing.previous_filled_qty),
                    "broker_filled_qty": str(broker_filled_qty),
                },
            )
            broker_filled_qty = existing.previous_filled_qty

        existing.previous_filled_qty = broker_filled_qty
        existing.previous_avg_fill_price = broker_order.avg_fill_price
        existing.is_open = result.next_status in {
            OrderStatus.SUBMITTED,
            OrderStatus.PARTIALLY_FILLED,
        }
        existing.updated_at = now_utc

        uow.tracked_orders.upsert(existing)
