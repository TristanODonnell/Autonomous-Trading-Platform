from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class TradingFreezeState(BaseModel):
    """The trading freeze: set by the platform when it cannot vouch for its own books
    or its own safety, cleared only by a person (safety doctrine 7 and 9).

    One row (``id`` is always ``current``). While ``is_frozen`` is true no order is
    sent. ``reason`` and ``source`` are those of the first freeze since the last
    reset; later freeze calls do not overwrite them.
    """

    model_config = ConfigDict(frozen=True, from_attributes=True)

    id: str
    is_frozen: bool
    reason: str | None = None
    source: str | None = None
    frozen_at: datetime | None = None
    cleared_by: str | None = None
    cleared_reason: str | None = None
    cleared_at: datetime | None = None
    created_at: datetime
