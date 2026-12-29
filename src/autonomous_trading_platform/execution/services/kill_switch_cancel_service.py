"""Cancel requests for the orders still working at the broker when trading is halted.

The kill switch used to mark the platform's ``broker_orders`` rows CANCELED and send
nothing to the broker: the operator was told N orders were cancelled and those orders
went on to fill. This service sends the cancel. It only asks. What each order then is
(cancelled, or filled before the cancel arrived) is recorded by the order
reconciliation job from the broker's own answer, so the platform never says
"cancelled" on its own word.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.common.enums import OrderStatus
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.observability.swallowed_faults import record_swallowed_fault
from autonomous_trading_platform.storage.sor.repositories.core.audit_logs_repository import (
    AuditLogRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.tracked_order_repository import (
    TrackedOrderRepository,
)

logger = get_logger(__name__)

# Working at the broker and not yet asked to cancel.
_CANCELLABLE = frozenset({OrderStatus.SUBMITTED, OrderStatus.PARTIALLY_FILLED})


@dataclass(frozen=True)
class OpenOrderCancelOutcome:
    # Orders working at the broker when the halt looked.
    open_order_count: int
    # Cancel requests the broker accepted (the order may still have filled first).
    cancel_requested_count: int
    cancel_failed_count: int
    # Orders sent with no broker answer yet: no broker order id to cancel by.
    unconfirmed_order_count: int
    requested_broker_order_ids: tuple[str, ...] = ()
    failed_broker_order_ids: tuple[str, ...] = ()


class KillSwitchCancelService:
    def __init__(
        self,
        *,
        session: Session,
        broker_client: Any,
        audit_log_repo: AuditLogRepository | None = None,
    ) -> None:
        self._session = session
        self._broker_client = broker_client
        self._tracked_orders = TrackedOrderRepository(session)
        self._audit_log_repo = audit_log_repo or AuditLogRepository(session=session)

    def cancel_open_orders(
        self, *, reason: str, actor: str, now_utc: datetime
    ) -> OpenOrderCancelOutcome:
        """Ask the broker to cancel every order of ours still working there.

        One failed request does not stop the rest; each failure is logged at error
        level and counted. Nothing is written to the order tables.
        """
        rows = self._tracked_orders.list_reconcilable_orders()
        working = [
            str(row.broker_order_id)
            for row in rows
            if row.broker_order_id is not None and row.current_status in _CANCELLABLE
        ]
        unconfirmed = sum(1 for row in rows if row.broker_order_id is None)

        requested: list[str] = []
        failed: dict[str, str] = {}
        for broker_order_id in working:
            try:
                self._broker_client.cancel_order(broker_order_id)
            except Exception as exc:
                failed[broker_order_id] = f"{type(exc).__name__}: {exc}"
                record_swallowed_fault(
                    logger,
                    "kill_switch.cancel_request_failed",
                    component="execution.kill_switch_cancel",
                    level=logging.ERROR,
                    exc=exc,
                    broker_order_id=broker_order_id,
                    fallback="reconciliation records what the broker has; the next "
                    "halted tick asks again",
                )
            else:
                requested.append(broker_order_id)

        if working:
            self._audit_log_repo.record_operator_action(
                action="KILL_SWITCH_CANCELS_REQUESTED",
                actor=actor,
                reason=reason,
                occurred_at=now_utc,
                metadata={
                    "cancel_requested": requested,
                    "cancel_failed": failed,
                    "unconfirmed_order_count": unconfirmed,
                    "severity": "critical" if failed else "warning",
                },
            )

        return OpenOrderCancelOutcome(
            open_order_count=len(working),
            cancel_requested_count=len(requested),
            cancel_failed_count=len(failed),
            unconfirmed_order_count=unconfirmed,
            requested_broker_order_ids=tuple(requested),
            failed_broker_order_ids=tuple(failed),
        )
