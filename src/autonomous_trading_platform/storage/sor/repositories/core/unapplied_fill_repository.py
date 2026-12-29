from __future__ import annotations

from datetime import datetime
from typing import Any, cast

from sqlalchemy import delete, func, select
from sqlalchemy.engine import CursorResult

from autonomous_trading_platform.contracts.trading.unapplied_fill import UnappliedFill
from autonomous_trading_platform.storage.sor.models.fills import Fill as FillRow
from autonomous_trading_platform.storage.sor.models.unapplied_fills import UnappliedFillRow
from autonomous_trading_platform.storage.sor.repositories.base import BaseRepository

_MAX_ERROR_LENGTH = 2000


class UnappliedFillRepository(BaseRepository):
    """Fills that are saved and not yet in the books. See ``UnappliedFillRow``."""

    def record(
        self,
        *,
        fill_id: str,
        strategy_id: str | None,
        fill_timestamp: datetime,
        recorded_at: datetime,
    ) -> None:
        """Mark a fill as saved and not yet applied. Call it in the transaction that
        saves the fill. A fill already marked keeps its first row."""
        if self.session.get(UnappliedFillRow, fill_id) is not None:
            return
        self.session.add(
            UnappliedFillRow(
                fill_id=fill_id,
                strategy_id=strategy_id,
                fill_timestamp=fill_timestamp,
                recorded_at=recorded_at,
                attempts=0,
            )
        )

    def claim(self, fill_id: str) -> UnappliedFill | None:
        """Take the fill for application, or None when it is not waiting (applied
        already, or another transaction holds the claim and commits it).

        The claim is the row's deletion, inside the caller's transaction: it stands
        only if that transaction commits, with the ledger writes made after it. A
        second transaction's DELETE waits for the first and then deletes nothing.
        """
        self.session.flush()
        stmt = (
            select(UnappliedFillRow)
            .where(UnappliedFillRow.fill_id == fill_id)
            .execution_options(populate_existing=True)
        )
        row = self.session.scalars(stmt).one_or_none()
        if row is None:
            return None
        claimed: UnappliedFill = UnappliedFill.model_validate(row)
        self.session.expunge(row)
        result = cast(
            "CursorResult[Any]",
            self.session.execute(
                delete(UnappliedFillRow).where(UnappliedFillRow.fill_id == fill_id)
            ),
        )
        if result.rowcount != 1:
            return None
        return claimed

    def list_waiting(self) -> list[UnappliedFill]:
        """Every unapplied fill as the database has it now, oldest fill first."""
        stmt = (
            select(UnappliedFillRow)
            .order_by(
                UnappliedFillRow.fill_timestamp,
                UnappliedFillRow.recorded_at,
                UnappliedFillRow.fill_id,
            )
            .execution_options(populate_existing=True)
        )
        return [UnappliedFill.model_validate(row) for row in self.session.scalars(stmt).all()]

    def list_waiting_fill_rows(self) -> list[FillRow]:
        """The saved fills that are still waiting (their ``fills`` rows), oldest first."""
        stmt = (
            select(FillRow)
            .join(UnappliedFillRow, UnappliedFillRow.fill_id == FillRow.fill_id)
            .order_by(
                UnappliedFillRow.fill_timestamp,
                UnappliedFillRow.recorded_at,
                UnappliedFillRow.fill_id,
            )
        )
        return list(self.session.scalars(stmt).all())

    def count_waiting(self) -> int:
        stmt = select(func.count()).select_from(UnappliedFillRow)
        return int(cast(int, self.session.execute(stmt).scalar_one()))

    def record_failed_attempt(self, *, fill_id: str, error: str, attempted_at: datetime) -> None:
        row = self.session.get(UnappliedFillRow, fill_id, populate_existing=True)
        if row is None:
            return
        row.attempts = int(row.attempts or 0) + 1
        row.last_error = error[:_MAX_ERROR_LENGTH]
        row.last_attempt_at = attempted_at
