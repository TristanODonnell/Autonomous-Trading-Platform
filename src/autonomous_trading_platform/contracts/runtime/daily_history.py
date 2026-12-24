"""A long history of daily bars for every index member (``atp datasets build-daily-history``).

The stage 2 signal screen reads it: years of daily bars, for every ticker that was an
index member at some time in the window, the ones that later left included. A version is
one Parquet file, registered under the lifecycle below, and what the build found in the
bars is kept beside it as a report a person reads before any screen is run on it.

A fixed list of names is a daily history too (``--names``; Lane 1's funds are the
first): the same file, registered under the list's name where an index's history
carries the index's, with every name counted as a member on every day.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# ``metadata_json.dataset_lifecycle`` of a daily history's ``dataset_versions`` row.
DAILY_HISTORY_LIFECYCLE = "daily_history"
# ``source`` of that row, and ``source_manifest.pipeline``.
DAILY_HISTORY_SOURCE = "daily_history_build"

# created: a new version was written. up_to_date: the newest version already holds
# these bars, nothing written. planned: what would be asked for, no bar read. refused:
# the window or what came back cannot be used (see ``errors``), nothing written.
DailyHistoryStatus = Literal["created", "up_to_date", "planned", "refused"]


class DailyHistoryCoverage(BaseModel):
    """One ticker: of the sessions it was an index member on, how many have a bar with
    trades."""

    symbol: str
    member_sessions: int
    with_bar: int
    share: float


class DailyHistoryEnding(BaseModel):
    """A ticker whose bars with trades end before the window does."""

    symbol: str
    last_bar: date
    last_close: float
    # Sessions of the window after its last bar.
    sessions_after: int
    # Its close 21 sessions before the last one, and the change from there to the last.
    close_21_sessions_before: float | None = None
    change: float | None = None
    # The day it left the index, when it did inside the window.
    left_index: date | None = None
    # Named as a failure: a holding still open after ``last_bar`` is valued at nothing.
    # Every other ending is valued at ``last_close``.
    named_failure: bool = False


class DailyHistoryFlatRun(BaseModel):
    """Bars with trades whose close did not move for several sessions running."""

    symbol: str
    first: date
    last: date
    sessions: int
    close: float


class DailyHistoryMove(BaseModel):
    """A change of the adjusted close in one session large enough to look at."""

    symbol: str
    session: date
    raw_change: float
    adjusted_change: float


class DailyHistoryFailure(BaseModel):
    """A named failure against the bars: the screen refuses to run when they disagree."""

    symbol: str
    named_last_day: date
    last_bar_with_trades: date | None = None
    agrees: bool


class DailyHistoryNoTrades(BaseModel):
    symbol: str
    rows: int


class DailyHistoryReport(BaseModel):
    sessions: int
    tickers: int
    tickers_with_bars: int
    tickers_without_bars: list[str] = Field(default_factory=list)
    rows: int
    rows_with_trades: int
    # Rows the feed filled with a last price and a volume of zero: not read by the screen.
    rows_without_trades: int
    no_trade_tickers: list[DailyHistoryNoTrades] = Field(default_factory=list)
    # Days one of the two fetches (as traded, adjusted) has and the other lacks: left out.
    days_in_one_fetch_only: int = 0
    # Over every ticker and the sessions it was a member on.
    member_sessions: int
    member_sessions_with_bar: int
    coverage: float
    # Members with a bar, per session: the fewest, the middle and the most.
    members_with_bar_min: int
    members_with_bar_median: float
    members_with_bar_max: int
    under_covered: list[DailyHistoryCoverage] = Field(default_factory=list)
    ends_early: list[DailyHistoryEnding] = Field(default_factory=list)
    flat_runs: list[DailyHistoryFlatRun] = Field(default_factory=list)
    large_moves: list[DailyHistoryMove] = Field(default_factory=list)
    # Sessions where the price as traded moved a quarter or more and the adjusted price
    # under a tenth: a split or a spin-off the adjustment took out.
    moves_adjusted_away: int = 0
    failures: list[DailyHistoryFailure] = Field(default_factory=list)
    more_than_one_spell: list[str] = Field(default_factory=list)


class DailyHistoryBuildResult(BaseModel):
    status: DailyHistoryStatus
    dataset_version_id: str | None = None
    errors: list[str] = Field(default_factory=list)
    start: date | None = None
    end: date | None = None
    feed: str | None = None
    index_name: str | None = None
    tickers: int = 0
    # One request per distinct look-up day and adjustment, in batches.
    lookup_days: int = 0
    content_hash: str | None = None
    report: DailyHistoryReport | None = None
