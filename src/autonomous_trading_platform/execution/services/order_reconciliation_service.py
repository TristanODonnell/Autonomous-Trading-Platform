from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx

from autonomous_trading_platform.contracts.common.enums import OrderEvent, OrderStatus
from autonomous_trading_platform.contracts.trading.broker_order import BrokerOrder
from autonomous_trading_platform.contracts.trading.fill import Fill
from autonomous_trading_platform.execution.mappers.broker_order_mapper import (
    BrokerOrderMapper,
)
from autonomous_trading_platform.execution.services.order_state_machine_service import (
    OrderStateMachineService,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.observability.swallowed_faults import record_swallowed_fault

logger = get_logger(__name__)

_TERMINAL_STATUSES = frozenset(
    {
        OrderStatus.FILLED,
        OrderStatus.CANCELED,
        OrderStatus.REJECTED,
        OrderStatus.EXPIRED,
    }
)

# Statuses from which a missing broker order (404) should trigger an EXPIRED transition.
_EXPIRABLE_STATUSES = frozenset(
    {
        OrderStatus.PENDING_NEW,
        OrderStatus.SUBMITTED,
        OrderStatus.PARTIALLY_FILLED,
        OrderStatus.PENDING_CANCEL,
    }
)


@dataclass(frozen=True)
class ReconciliationInput:
    order_id: UUID
    broker_order_id: str
    intent_id: UUID
    run_id: UUID
    account_id: str
    current_status: OrderStatus
    previous_filled_qty: Decimal
    previous_avg_fill_price: Decimal | None


@dataclass(frozen=True)
class ReconciliationResult:
    order_id: UUID
    broker_order: BrokerOrder | None
    next_status: OrderStatus
    event_applied: OrderEvent | None
    fill: Fill | None
    broker_not_found: bool = field(default=False)
    # The broker reports this much filled with no price to book it at. Nothing of the
    # update is taken: ``next_status`` is the order's current status, and the tracked
    # quantity must stay where it is until a later look brings the price.
    unpriced_filled_qty: Decimal = field(default=Decimal("0"))


@dataclass(frozen=True)
class UnconfirmedSubmission:
    """A tracked order the platform sent (or was sending) without getting the broker's
    answer: PENDING_NEW, no broker order id. Only its client order id can find it."""

    order_id: UUID
    intent_id: UUID
    run_id: UUID
    account_id: str
    client_order_id: str
    symbol: str
    recorded_at: datetime


@dataclass(frozen=True)
class UnconfirmedResolution:
    order_id: UUID
    # "found": the broker has the order (``broker_order`` set), now SUBMITTED.
    # "not_found": the broker answered that it has none, now REJECTED.
    # "waiting": the broker has none yet, and it is too early to call it gone.
    outcome: str
    next_status: OrderStatus
    broker_order: BrokerOrder | None = None


class OrderReconciliationService:
    def __init__(
        self,
        *,
        order_execution_service: Any,
        broker_order_mapper: BrokerOrderMapper,
        order_state_machine_service: OrderStateMachineService,
    ) -> None:
        self.order_execution_service = order_execution_service
        self.broker_order_mapper = broker_order_mapper
        self.order_state_machine_service = order_state_machine_service

    def reconcile_order(
        self,
        tracked_order: ReconciliationInput,
        *,
        now: datetime | None = None,
    ) -> ReconciliationResult:
        timestamp = now or datetime.now(UTC)

        try:
            raw_payload = self.order_execution_service.get_order(tracked_order.broker_order_id)
        except httpx.HTTPStatusError as exc:
            if (
                exc.response.status_code == 404
                and tracked_order.current_status in _EXPIRABLE_STATUSES
            ):
                return self._handle_broker_order_not_found(tracked_order, timestamp=timestamp)
            raise

        # Simulated broker returns {"status": "not_found"} instead of raising HTTP 404.
        if (
            raw_payload.get("status") == "not_found"
            and tracked_order.current_status in _EXPIRABLE_STATUSES
        ):
            return self._handle_broker_order_not_found(tracked_order, timestamp=timestamp)

        broker_order = self.broker_order_mapper.to_broker_order(
            payload=raw_payload,
            intent_id=tracked_order.intent_id,
            run_id=tracked_order.run_id,
            account_id=tracked_order.account_id,
        )

        fill_result = self.broker_order_mapper.extract_incremental_fill(
            broker_order=broker_order,
            previous_filled_qty=tracked_order.previous_filled_qty,
            previous_avg_fill_price=tracked_order.previous_avg_fill_price,
            received_at=timestamp,
        )

        if fill_result.unpriced_qty > Decimal("0"):
            # No fill can be booked from this update, so none of it is applied: not the
            # quantity, not the status (a FILLED here would close the order with
            # nothing in the books). The order stays open and is read again.
            record_swallowed_fault(
                logger,
                "reconciliation.filled_quantity_without_price",
                component="execution.order_reconciliation",
                level=logging.ERROR,
                broker_order_id=broker_order.broker_order_id,
                intent_id=str(tracked_order.intent_id),
                symbol=broker_order.symbol,
                unpriced_qty=str(fill_result.unpriced_qty),
                broker_status=broker_order.status.value,
                fallback="order_left_open_for_the_next_reconciliation",
            )
            return ReconciliationResult(
                order_id=tracked_order.order_id,
                broker_order=broker_order,
                next_status=tracked_order.current_status,
                event_applied=None,
                fill=None,
                unpriced_filled_qty=fill_result.unpriced_qty,
            )

        event = self.broker_order_mapper.to_order_event(broker_order)

        # Detect status regressions (e.g. FILLED → PARTIALLY_FILLED).
        prev_status = tracked_order.current_status
        if prev_status in _TERMINAL_STATUSES and broker_order.status not in _TERMINAL_STATUSES:
            logger.warning(
                "reconciliation.status_regression_detected",
                extra={
                    "broker_order_id": broker_order.broker_order_id,
                    "intent_id": str(tracked_order.intent_id),
                    "symbol": broker_order.symbol,
                    "previous_status": prev_status.value,
                    "broker_status": broker_order.status.value,
                },
            )

        next_status = tracked_order.current_status
        if event is not None and broker_order.status != tracked_order.current_status:
            next_status = self.order_state_machine_service.apply_event(
                order_id=tracked_order.order_id,
                current_status=tracked_order.current_status,
                event=event,
                event_timestamp=timestamp,
                run_id=str(tracked_order.run_id),
                metadata={
                    "broker_order_id": broker_order.broker_order_id,
                    "broker_status": broker_order.status.value,
                    "filled_qty": str(broker_order.filled_qty),
                    "avg_fill_price": (
                        str(broker_order.avg_fill_price)
                        if broker_order.avg_fill_price is not None
                        else None
                    ),
                },
            )

        return ReconciliationResult(
            order_id=tracked_order.order_id,
            broker_order=broker_order,
            next_status=next_status,
            event_applied=event,
            fill=fill_result.fill,
        )

    def resolve_unconfirmed_submission(
        self,
        pending: UnconfirmedSubmission,
        *,
        now: datetime | None = None,
    ) -> UnconfirmedResolution:
        """Ask the broker for an order we could not confirm, by its client order id.

        Found: it becomes an ordinary SUBMITTED order (the caller stores the broker id
        and reconciles it like any other, which books its fills). Not found: the
        broker never took it, so it is closed as REJECTED; except in the tick that
        recorded it, where "not there" seconds after a timeout proves nothing yet.
        A lookup that fails raises, and the order stays unconfirmed.
        """
        timestamp = now or datetime.now(UTC)
        raw_payload = self.order_execution_service.get_order_by_client_order_id(
            pending.client_order_id
        )
        metadata = {"client_order_id": pending.client_order_id, "symbol": pending.symbol}

        if raw_payload is None or raw_payload.get("status") == "not_found":
            if _as_utc(pending.recorded_at) >= _as_utc(timestamp):
                return UnconfirmedResolution(
                    order_id=pending.order_id,
                    outcome="waiting",
                    next_status=OrderStatus.PENDING_NEW,
                )
            next_status = self.order_state_machine_service.apply_event(
                order_id=pending.order_id,
                current_status=OrderStatus.PENDING_NEW,
                event=OrderEvent.REJECT,
                event_timestamp=timestamp,
                run_id=str(pending.run_id),
                metadata={**metadata, "reason": "unconfirmed_order_not_at_broker"},
            )
            logger.warning(
                "reconciliation.unconfirmed_order_not_at_broker",
                extra={**metadata, "intent_id": str(pending.intent_id), "action": "reject"},
            )
            return UnconfirmedResolution(
                order_id=pending.order_id, outcome="not_found", next_status=next_status
            )

        broker_order = self.broker_order_mapper.to_broker_order(
            payload=raw_payload,
            intent_id=pending.intent_id,
            run_id=pending.run_id,
            account_id=pending.account_id,
        )
        next_status = self.order_state_machine_service.apply_event(
            order_id=pending.order_id,
            current_status=OrderStatus.PENDING_NEW,
            event=OrderEvent.SUBMIT,
            event_timestamp=timestamp,
            run_id=str(pending.run_id),
            metadata={
                **metadata,
                "broker_order_id": broker_order.broker_order_id,
                "broker_status": broker_order.status.value,
                "reason": "unconfirmed_order_found_at_broker",
            },
        )
        logger.warning(
            "reconciliation.unconfirmed_order_found_at_broker",
            extra={
                **metadata,
                "intent_id": str(pending.intent_id),
                "broker_order_id": broker_order.broker_order_id,
                "broker_status": broker_order.status.value,
            },
        )
        return UnconfirmedResolution(
            order_id=pending.order_id,
            outcome="found",
            next_status=next_status,
            broker_order=broker_order,
        )

    def _handle_broker_order_not_found(
        self,
        tracked_order: ReconciliationInput,
        *,
        timestamp: datetime,
    ) -> ReconciliationResult:
        logger.warning(
            "reconciliation.broker_order_not_found",
            extra={
                "broker_order_id": tracked_order.broker_order_id,
                "intent_id": str(tracked_order.intent_id),
                "current_status": tracked_order.current_status.value,
                "action": "expire",
            },
        )

        next_status = self.order_state_machine_service.apply_event(
            order_id=tracked_order.order_id,
            current_status=tracked_order.current_status,
            event=OrderEvent.EXPIRE,
            event_timestamp=timestamp,
            run_id=str(tracked_order.run_id),
            metadata={
                "broker_order_id": tracked_order.broker_order_id,
                "reason": "broker_order_not_found_404",
            },
        )

        return ReconciliationResult(
            order_id=tracked_order.order_id,
            broker_order=None,
            next_status=next_status,
            event_applied=OrderEvent.EXPIRE,
            fill=None,
            broker_not_found=True,
        )


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
