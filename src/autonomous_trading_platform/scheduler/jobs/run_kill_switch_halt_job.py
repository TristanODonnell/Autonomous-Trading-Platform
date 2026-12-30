"""What a tick does about open orders while the kill switch is on.

A halted tick sends no order, but orders sent before the halt can still be working at
the broker. Skipping the whole tick (as the cycle did) left them to fill unseen: the
fills were booked only after the switch was released. This job, run by the trading
cycle on every tick the kill switch blocks:

1. reconciles, so fills that already happened are booked and orders sent without an
   answer are found by client order id;
2. asks the broker to cancel every order of ours still working (the halt itself may
   have had no broker access, or its request may have failed);
3. reconciles again, so each order's row says what the broker answered: cancelled, or
   filled before the cancel arrived.

No step submits anything. A step that fails is logged at error level and counted, and
the next halted tick runs all three again; the halt itself is never undone here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from autonomous_trading_platform.execution.services.kill_switch_cancel_service import (
    KillSwitchCancelService,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.observability.swallowed_faults import record_swallowed_fault
from autonomous_trading_platform.scheduler.common.trading_cycle_common import (
    build_trading_cycle_dependencies,
)
from autonomous_trading_platform.scheduler.jobs.run_order_reconciliation_job import (
    run_order_reconciliation_job,
)

logger = get_logger(__name__)

_COMPONENT = "scheduler.jobs.kill_switch_halt_job"


@dataclass(frozen=True)
class KillSwitchHaltSummary:
    open_order_count: int = 0
    cancel_requested_count: int = 0
    cancel_failed_count: int = 0
    unconfirmed_order_count: int = 0
    reconciliation_failed: bool = False
    cancel_step_failed: bool = False

    def to_metadata(self) -> dict[str, object]:
        return {
            "open_order_count": self.open_order_count,
            "cancel_requested_count": self.cancel_requested_count,
            "cancel_failed_count": self.cancel_failed_count,
            "unconfirmed_order_count": self.unconfirmed_order_count,
            "reconciliation_failed": self.reconciliation_failed,
            "cancel_step_failed": self.cancel_step_failed,
        }


def run_kill_switch_halt_job(
    *,
    run_id: str,
    now_utc: datetime | None = None,
    broker_client: object | None = None,
) -> KillSwitchHaltSummary:
    resolved_now = now_utc or datetime.now(UTC)

    reconciliation_failed = not _reconcile(run_id, resolved_now, broker_client, "before_cancel")

    open_order_count = 0
    cancel_requested_count = 0
    cancel_failed_count = 0
    unconfirmed_order_count = 0
    cancel_step_failed = False
    try:
        dependencies = build_trading_cycle_dependencies(
            broker_client=broker_client, resolve_strategies=False
        )
        session = dependencies.session
        try:
            outcome = KillSwitchCancelService(
                session=session,
                broker_client=dependencies.execution_context.broker_client,
            ).cancel_open_orders(
                reason="kill switch is on", actor="scheduler", now_utc=resolved_now
            )
            session.commit()
        finally:
            session.close()
        open_order_count = outcome.open_order_count
        cancel_requested_count = outcome.cancel_requested_count
        cancel_failed_count = outcome.cancel_failed_count
        unconfirmed_order_count = outcome.unconfirmed_order_count
    except Exception as exc:
        cancel_step_failed = True
        record_swallowed_fault(
            logger,
            "kill_switch_halt.cancel_step_failed",
            component=_COMPONENT,
            level=logging.ERROR,
            exc=exc,
            run_id=run_id,
            fallback="the next halted tick asks again",
        )

    if open_order_count and not _reconcile(run_id, resolved_now, broker_client, "after_cancel"):
        reconciliation_failed = True

    return KillSwitchHaltSummary(
        open_order_count=open_order_count,
        cancel_requested_count=cancel_requested_count,
        cancel_failed_count=cancel_failed_count,
        unconfirmed_order_count=unconfirmed_order_count,
        reconciliation_failed=reconciliation_failed,
        cancel_step_failed=cancel_step_failed,
    )


def _reconcile(run_id: str, now_utc: datetime, broker_client: object | None, phase: str) -> bool:
    try:
        run_order_reconciliation_job(run_id=run_id, now_utc=now_utc, broker_client=broker_client)
    except Exception as exc:
        record_swallowed_fault(
            logger,
            "kill_switch_halt.reconciliation_failed",
            component=_COMPONENT,
            level=logging.ERROR,
            exc=exc,
            run_id=run_id,
            phase=phase,
            fallback="the next halted tick reconciles again",
        )
        return False
    return True
