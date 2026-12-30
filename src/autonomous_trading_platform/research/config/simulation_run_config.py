"""Validated Pydantic model for single simulation run configuration.

Use this to validate inputs before constructing SimulationRunRequest.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from autonomous_trading_platform.contracts.common.enums import PriceBasis
from autonomous_trading_platform.contracts.simulation.dividend_event import DividendEvent


class SimulationRunConfig(BaseModel):
    """Validated configuration for a single simulation run.

    Validates all fields before SimulationRunRequest is constructed.
    Strategy type is checked against the catalog; dates, capital, and
    seed are range-validated.
    """

    model_config = ConfigDict(frozen=True)

    strategy_id: str
    strategy_type: str
    parameters: dict[str, Any] = {}
    dataset_version: str
    random_seed: int
    price_basis: PriceBasis
    symbols: list[str]
    start_date: date
    end_date: date
    initial_cash: float = 100_000.0
    experiment_id: str | None = None
    strict_data_loading: bool = True
    shuffle_timestamp: bool = False
    window_role: str | None = None
    stage_name: str | None = None
    # Settlement delay for a sale's proceeds, in bars of the run's timeline.
    # 0 = immediate (the value of every research run so far). The count is of bars,
    # not days: on five-minute bars 1 holds proceeds back for five minutes, and one
    # full session is BARS_PER_DAY (78) bars only if no bar of the timeline is missing.
    # The field was called settlement_days, with the comment "1 = T+1", until
    # backlog [7.10 #8]. A delay in real sessions (T+1: usable at the next session's
    # open) is not built; decide whether research needs it before switching this on.
    settlement_bars: int = 0
    # Cash dividend events applied during simulation for total-return accuracy.
    # Each event adds (shares_held × cash_amount_per_share) to settled cash on
    # the first bar whose calendar date matches the event's ex_date.
    # Prices are assumed to be split-adjusted when price_basis=ADJUSTED.
    dividend_events: list[DividendEvent] = []

    @field_validator("strategy_id")
    @classmethod
    def _strategy_id_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("strategy_id must not be empty")
        return v

    @field_validator("strategy_type")
    @classmethod
    def _strategy_type_cataloged(cls, v: str) -> str:
        from autonomous_trading_platform.strategy.catalog import (
            list_strategy_types,
            strategy_type_exists,
        )

        if not strategy_type_exists(v):
            raise ValueError(f"Unknown strategy type {v!r}. Known types: {list_strategy_types()}")
        return v

    @field_validator("dataset_version")
    @classmethod
    def _dataset_version_non_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("dataset_version must not be empty")
        return v

    @field_validator("random_seed")
    @classmethod
    def _seed_non_negative(cls, v: int) -> int:
        if v < 0:
            raise ValueError("random_seed must be >= 0")
        return v

    @field_validator("symbols")
    @classmethod
    def _symbols_non_empty(cls, v: list[str]) -> list[str]:
        normalized = [s.strip().upper() for s in v if s.strip()]
        if not normalized:
            raise ValueError("symbols must contain at least one non-empty symbol")
        return normalized

    @field_validator("initial_cash")
    @classmethod
    def _cash_positive(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("initial_cash must be > 0")
        return v

    @model_validator(mode="before")
    @classmethod
    def _refuse_the_old_settlement_name(cls, data: Any) -> Any:
        """``settlement_days`` was renamed ``settlement_bars``. An unknown field is
        dropped in silence, which would switch a configured delay off without a word,
        so the old name is refused unless it asked for nothing (0 or null)."""
        if not isinstance(data, dict) or "settlement_days" not in data:
            return data
        remaining = dict(data)
        old_value = remaining.pop("settlement_days")
        if old_value in (None, 0) and not remaining.get("settlement_bars"):
            return remaining
        raise ValueError(
            "settlement_days was renamed settlement_bars: the delay has always been "
            f"counted in bars, not days (got settlement_days={old_value!r}). Set "
            "settlement_bars to the number of bars to hold a sale's proceeds back."
        )

    @field_validator("settlement_bars")
    @classmethod
    def _settlement_bars_non_negative(cls, v: int) -> int:
        if v < 0:
            raise ValueError("settlement_bars must be >= 0")
        return v

    @field_validator("dividend_events")
    @classmethod
    def _dividend_events_valid(cls, v: list[DividendEvent]) -> list[DividendEvent]:
        return v

    @model_validator(mode="after")
    def _validate_dates(self) -> SimulationRunConfig:
        if self.start_date >= self.end_date:
            raise ValueError(
                f"start_date ({self.start_date}) must be strictly before end_date ({self.end_date})"
            )
        return self
