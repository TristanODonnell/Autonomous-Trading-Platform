from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class KillSwitchRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class KillSwitchResponse(BaseModel):
    status: Literal["halted"]
    kill_switch_active: bool
    # Orders confirmed cancelled by the broker: always 0 here (the halt cannot know).
    canceled_order_count: int
    reason: str
    triggered_by: str
    triggered_at: datetime
    # Open orders when the switch went on; cancel requests the broker accepted at once
    # (0 when the API has no broker access: the scheduler sends them at its next tick).
    orders_to_cancel_count: int = 0
    cancel_requested_count: int = 0
    cancel_failed_count: int = 0


class RuntimeControlActionRequest(BaseModel):
    rationale: str = Field(min_length=1, max_length=500)


class RuntimeControlActionResponse(BaseModel):
    status: Literal["paused", "resumed"]
    trading_paused: bool
    rationale: str
    updated_by: str
    updated_at: datetime


class StrategyControlStateResponse(BaseModel):
    strategy_id: str
    enabled: bool
    status: Literal["live", "paper", "off"]
    reason: str | None
    updated_by: str | None
    updated_at: datetime | None


class ControlsStateResponse(BaseModel):
    kill_switch_active: bool
    trading_enabled: bool
    trading_paused: bool
    trading_mode: Literal["simulation", "paper", "live"]
    reason: str | None
    updated_by: str | None
    updated_at: datetime
    strategies: list[StrategyControlStateResponse]
    # The platform's own freeze. While it is on, trading_paused is true and reason
    # carries the freeze; resume clears it.
    trading_frozen: bool = False
    freeze_reason: str | None = None
    frozen_by: str | None = None
    frozen_at: datetime | None = None
