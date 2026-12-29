from __future__ import annotations

from datetime import UTC, datetime
from typing import cast

from sqlalchemy import select

from autonomous_trading_platform.storage.sor.models.trading_freeze_state import (
    TRADING_FREEZE_SINGLETON_ID,
    TradingFreezeStateRow,
)
from autonomous_trading_platform.storage.sor.repositories.base import BaseRepository


class TradingFreezeStateRepository(BaseRepository):
    def read_current_state(self) -> TradingFreezeStateRow | None:
        """The row as the database has it now, or None when trading was never frozen.

        Read over whatever this session loaded earlier (another process clears the
        freeze), and without creating the row: asking must not write.
        """
        stmt = (
            select(TradingFreezeStateRow)
            .where(TradingFreezeStateRow.id == TRADING_FREEZE_SINGLETON_ID)
            .execution_options(populate_existing=True)
        )
        return cast(TradingFreezeStateRow | None, self.session.scalars(stmt).one_or_none())

    def freeze(self, *, reason: str, source: str, frozen_at: datetime) -> bool:
        """Freeze trading. Returns whether this call set the freeze: a freeze already
        in place keeps its first reason, source and time."""
        row = self.read_current_state()
        if row is None:
            row = TradingFreezeStateRow(
                id=TRADING_FREEZE_SINGLETON_ID,
                is_frozen=False,
                created_at=datetime.now(UTC),
            )
            self.session.add(row)
        newly_frozen = row.is_frozen is not True
        if newly_frozen:
            row.is_frozen = True
            row.reason = reason
            row.source = source
            row.frozen_at = frozen_at
            row.cleared_by = None
            row.cleared_reason = None
            row.cleared_at = None
        self.session.flush()
        return newly_frozen

    def clear(
        self, *, cleared_by: str, reason: str | None, cleared_at: datetime
    ) -> TradingFreezeStateRow | None:
        """Clear the freeze (a person's reset). Returns the row, or None if never frozen."""
        row = self.read_current_state()
        if row is None or not row.is_frozen:
            return row
        row.is_frozen = False
        row.cleared_by = cleared_by
        row.cleared_reason = reason
        row.cleared_at = cleared_at
        self.session.flush()
        return row
