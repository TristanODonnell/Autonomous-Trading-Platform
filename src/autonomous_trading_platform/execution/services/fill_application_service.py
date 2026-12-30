"""Applying saved fills to the books, each exactly once.

A fill reaches the platform in two steps: it is saved (``fills``), then positions,
cash and the owning sleeve are moved for it. The second step used to be a call whose
failure was logged as one warning: the fill stayed saved and out of the books for
good, and trading went on from the wrong positions and cash.

Now the fill is saved together with an ``unapplied_fills`` row, and the second step is
one transaction that deletes that row and moves the books. So:

* a fill is in the books if and only if its row is gone: a failed or interrupted
  application leaves the row, and nothing half-written (the transaction is rolled back);
* a fill cannot be applied twice: the application that finds no row to delete does
  nothing;
* what is still waiting is retried by every reconciliation, oldest fill first, and
  nothing is applied past a fill that fails (the ledgers are chains);
* while any fill waits, no order is sent (``trading_halt_reason`` asks
  ``has_unapplied_fills``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.trading.fill import Fill
from autonomous_trading_platform.execution.mappers.broker_order_mapper import BrokerOrderMapper
from autonomous_trading_platform.execution.services.post_fill_accounting_service import (
    PostFillAccountingService,
)
from autonomous_trading_platform.execution.services.strategy_sleeve_ledger_service import (
    SleeveAccountingError,
    StrategySleeveLedgerService,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.observability.swallowed_faults import record_swallowed_fault
from autonomous_trading_platform.storage.sor.repositories.core.unapplied_fill_repository import (
    UnappliedFillRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

logger = get_logger(__name__)

COMPONENT = "execution.fill_application"

# The reason ``trading_halt_reason`` gives while a saved fill is not in the books.
FILL_NOT_APPLIED_HALT_REASON = "fill_not_applied"


class SavedFillMissingError(RuntimeError):
    """An ``unapplied_fills`` row names a fill that is not in ``fills``."""


@dataclass(frozen=True)
class FillApplicationSummary:
    """One pass over the waiting fills."""

    applied: int
    # 1 when the pass stopped at a fill whose application raised, else 0.
    failed: int
    # Fills still saved and not in the books after the pass.
    waiting: int


def has_unapplied_fills(session: Session) -> bool:
    """Whether any saved fill is not in the books yet, as the database has it now."""
    return UnappliedFillRepository(session).count_waiting() > 0


def apply_fill_to_sleeve_ledger(*, uow: SorUnitOfWork, fill: Fill, strategy_id: str) -> None:
    """Attribute a fill to the owning strategy's sleeve.

    Never fails the fill: a sleeve that refuses it shows up in the next sleeve
    reconciliation as a mismatch instead. Whatever the refused update had written is
    undone (it runs in a savepoint of the caller's transaction).
    """
    try:
        with SorUnitOfWork(uow.session) as inner:
            StrategySleeveLedgerService().apply_fill(inner, fill=fill, strategy_id=strategy_id)
    except SleeveAccountingError as exc:
        logger.error(
            "sleeve_ledger.fill_not_applied",
            extra={"fill_id": fill.fill_id, "strategy_id": strategy_id, "error": str(exc)},
        )
    except Exception:
        logger.exception(
            "sleeve_ledger.fill_apply_failed",
            extra={"fill_id": fill.fill_id, "strategy_id": strategy_id},
        )


class FillApplicationService:
    def __init__(
        self,
        *,
        post_fill_accounting_service: PostFillAccountingService,
        broker_order_mapper: BrokerOrderMapper | None = None,
    ) -> None:
        self._accounting = post_fill_accounting_service
        self._mapper = broker_order_mapper or BrokerOrderMapper()

    def record_unapplied(
        self,
        *,
        uow: SorUnitOfWork,
        fill: Fill,
        strategy_id: str | None,
        now_utc: datetime,
    ) -> None:
        """Mark ``fill`` as saved and not yet in the books. Call it in the unit of work
        that saves the fill, so the two are committed together or not at all.
        ``strategy_id``: the sleeve the fill belongs to, None for no sleeve."""
        uow.unapplied_fills.record(
            fill_id=fill.fill_id,
            strategy_id=strategy_id,
            fill_timestamp=fill.timestamp,
            recorded_at=now_utc,
        )

    def apply_waiting(self, *, session: Session, now_utc: datetime) -> FillApplicationSummary:
        """Apply every waiting fill, oldest first, each in a transaction of its own.

        Stops at the first fill whose application raises: that fill and everything
        after it stay waiting for the next call. Never raises for a failed application;
        it is reported (CRITICAL log, swallowed-fault counter, the attempt on the row)
        and shows in the summary.
        """
        with SorUnitOfWork(session) as uow:
            waiting = uow.unapplied_fills.list_waiting()

        applied = 0
        failed = 0
        for item in waiting:
            outcome = self._apply_one(session=session, fill_id=item.fill_id, now_utc=now_utc)
            if outcome == "applied":
                applied += 1
            elif outcome == "failed":
                failed = 1
                break

        with SorUnitOfWork(session) as uow:
            still_waiting = uow.unapplied_fills.count_waiting()
        return FillApplicationSummary(applied=applied, failed=failed, waiting=still_waiting)

    def _apply_one(self, *, session: Session, fill_id: str, now_utc: datetime) -> str:
        """ "applied", "not_waiting" (applied already, or claimed elsewhere) or "failed"."""
        try:
            with SorUnitOfWork(session) as uow:
                claimed = uow.unapplied_fills.claim(fill_id)
                if claimed is None:
                    return "not_waiting"
                row = uow.fills.get_by_fill_id(fill_id)
                if row is None:
                    raise SavedFillMissingError(
                        f"unapplied fill {fill_id} has no row in fills; nothing to apply"
                    )
                fill = self._mapper.to_fill(row)
                self._accounting.apply_fill(uow=uow, fill=fill, now_utc=now_utc)
                if claimed.strategy_id is not None:
                    apply_fill_to_sleeve_ledger(uow=uow, fill=fill, strategy_id=claimed.strategy_id)
            return "applied"
        except Exception as exc:
            # The unit of work has rolled back: the claim, and anything the ledger
            # update had written, are undone. The fill is still waiting.
            self._report_failure(session=session, fill_id=fill_id, exc=exc, now_utc=now_utc)
            return "failed"

    def _report_failure(
        self, *, session: Session, fill_id: str, exc: Exception, now_utc: datetime
    ) -> None:
        record_swallowed_fault(
            logger,
            "fill_application.failed",
            component=COMPONENT,
            level=logging.CRITICAL,
            exc=exc,
            fill_id=fill_id,
            fallback="fill_left_unapplied_and_orders_blocked",
        )
        try:
            with SorUnitOfWork(session) as uow:
                uow.unapplied_fills.record_failed_attempt(
                    fill_id=fill_id,
                    error=f"{type(exc).__name__}: {exc}",
                    attempted_at=now_utc,
                )
        except Exception as bookkeeping_exc:
            record_swallowed_fault(
                logger,
                "fill_application.attempt_not_recorded",
                component=COMPONENT,
                level=logging.ERROR,
                exc=bookkeeping_exc,
                fill_id=fill_id,
                fallback="fill_still_waiting",
            )
