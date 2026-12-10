"""Contracts of a bench (the wider bench, step 2d): each month's most traded
securities among those who count, in the shape the tests already read.

A bench is two versions of kinds the tests read as they are, and a manifest:

- a **daily history** (``daily_history``): every bar of every security that is ever a
  member, under a name of its own;
- its **dividend dates** (``dividend_dates``), tied to that history by its id and its
  content hash, as the 500's are;
- the **manifest**, written beside the history's bars: who is a member and when, the
  ends written off and the days left out. On the 500 these three come from a member
  file and two lists made by hand; a bench brings its own.

A bench is made of versions already stored and nothing else. Nothing is asked of
anyone. The rules are said where they are worked out
(``universe/services/bench_members.py`` and ``bench_bars.py``).
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# ``dataset_versions.source`` of both versions of a bench. The 500's builders find
# their own earlier build by theirs, so a bench is never taken for one.
BENCH_SOURCE = "bench_build"

# created: written and registered. up_to_date: a registered bench already holds these
# rows and this manifest. planned: worked out and counted, nothing written. refused:
# not made.
BenchStatus = Literal["created", "up_to_date", "planned", "refused"]


class BenchSettings(BaseModel):
    """Every number a bench is cut by. Another bench is another set of these."""

    # The securities a bench takes in each rank day, and the rank a member stays to.
    top: int
    margin_percent: int
    # Who counts (``bench_members.py``).
    slack_days: int
    span_days: int
    yearly_at_most: float
    left_out_codes: list[str] = Field(default_factory=list)
    # A day left out (``bench_bars.py``).
    move: float
    apart: float
    # An end written off (``bench_bars.py``).
    fall: float
    last_bars: int
    end_slack_days: int


class BenchMember(BaseModel):
    """One security that is ever a member: its name in the history, and its spells."""

    name: str
    security_id: int
    # (the rank day it came in, the rank day it left or None while still a member).
    spells: list[tuple[date, date | None]] = Field(default_factory=list)


class BenchEnd(BaseModel):
    """An end written off: a holding still open after ``last_bar`` has lost everything."""

    name: str
    last_bar: date


class BenchLeftOutDay(BaseModel):
    """A day whose adjusted move the close as traded does not show: the name is not
    counted while anything read for a holding could touch it."""

    name: str
    day: date


class BenchManifest(BaseModel):
    """Written beside the history's bars: what the bench is made of and what a test
    reads beside the bars."""

    # The bench's own name, registered as the history's ``index``.
    name: str
    adjusted_bars: str
    adjusted_bars_content_hash: str
    securities: str
    securities_content_hash: str
    ranks: str
    ranks_content_hash: str
    dividends: str
    dividends_content_hash: str
    listed_companies: str
    listed_companies_content_hash: str
    settings: BenchSettings
    # The window of the bars, both days included.
    first_day: date
    last_day: date
    members: list[BenchMember] = Field(default_factory=list)
    written_off: list[BenchEnd] = Field(default_factory=list)
    left_out: list[BenchLeftOutDay] = Field(default_factory=list)


class BenchReport(BaseModel):
    """What a build read and worked out, in counts."""

    # ---- what was read
    securities: int = 0
    companies: int = 0
    companies_once_a_year: int = 0
    companies_not_told: int = 0
    companies_with_a_code_left_out: int = 0
    rank_days: int = 0
    first_rank_day: date | None = None
    last_rank_day: date | None = None
    rank_rows: int = 0
    bars_read: int = 0
    # ---- the members
    members_ever: int = 0
    members_a_day_fewest: int = 0
    members_a_day_most: int = 0
    members_on_the_last_rank_day: int = 0
    spells: int = 0
    names_with_their_number: int = 0
    # ---- the history
    bars: int = 0
    # Bars a test does not read: no trades, or no price.
    bars_not_traded: int = 0
    first_bar: date | None = None
    last_bar: date | None = None
    # ---- beside the bars
    ends_inside_the_window: int = 0
    ends_written_off: int = 0
    days_left_out: int = 0
    names_with_a_day_left_out: int = 0
    # ---- the dividend dates
    dividend_dates: int = 0
    dividend_dates_confirmed: int = 0
    dividend_dates_price_only: int = 0
    dividend_dates_too_small: int = 0
    names_with_dividend_dates: int = 0


class BenchBuildResult(BaseModel):
    status: BenchStatus
    errors: list[str] = Field(default_factory=list)
    name: str | None = None
    # What the bench is made of.
    adjusted_bars: str | None = None
    ranks: str | None = None
    securities: str | None = None
    dividends: str | None = None
    listed_companies: str | None = None
    settings: BenchSettings | None = None
    # What was made: the two versions, and what each holds.
    daily_history: str | None = None
    daily_history_content_hash: str | None = None
    manifest_sha256: str | None = None
    dividend_dates: str | None = None
    dividend_dates_content_hash: str | None = None
    report: BenchReport | None = None
