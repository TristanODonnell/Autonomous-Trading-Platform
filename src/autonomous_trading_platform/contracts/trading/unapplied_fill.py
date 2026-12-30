from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class UnappliedFill(BaseModel):
    """A fill that is saved and not yet in the books.

    A row exists from the moment a fill is saved until the transaction that moves
    positions, cash and the sleeve for it commits; that transaction removes the row.
    So a row that is still there after a tick is a fill the books are short of:
    because the ledger update failed (``attempts`` and ``last_error`` say so) or
    because the process stopped between the two steps. Reconciliation applies every
    such fill, oldest first, and no order is sent while one exists.
    """

    model_config = ConfigDict(frozen=True, from_attributes=True)

    fill_id: str
    # The strategy whose sleeve the fill belongs to; None when no sleeve is kept for it.
    strategy_id: str | None = None
    # The fill's own time: unapplied fills are applied in this order.
    fill_timestamp: datetime
    recorded_at: datetime
    attempts: int = 0
    last_error: str | None = None
    last_attempt_at: datetime | None = None
