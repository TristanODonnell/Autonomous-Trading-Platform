"""The daily bars each lookup of a ticker returned (``atp datasets build-bar-lookups``).

The wider bench reads it (direction board, P5, piece 2, step 2a): a wider daily history
is made of the bars of every company that was listed, the dead ones among them, and the
data provider's answer for a dead ticker cannot be taken as it comes. So the answers are
first kept whole, one file a request, and judged afterwards (step 2b).

A **lookup** is a ticker and the day it is looked up on: the provider is asked what the
ticker meant that day, and returns that security's bars. A version is many Parquet files
(one a request, so a build that stops goes on where it stopped), a plan beside them that
says which lookups each file holds and where each lookup came from, and a registration
under the lifecycle below once every file is there.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# ``metadata_json.dataset_lifecycle`` of a bar lookups ``dataset_versions`` row.
BAR_LOOKUPS_LIFECYCLE = "bar_lookups"
# ``source`` of that row, and ``source_manifest.pipeline``.
BAR_LOOKUPS_SOURCE = "bar_lookups_build"

# Where a lookup comes from: a row of the company list (the ticker a company named its
# data files by, on the first or the last day it did); the SEC's list of tickers of
# today, for a company the list holds; an index's member file.
FROM_THE_LIST = "listed_companies"
FROM_TODAY = "tickers_of_today"
FROM_THE_INDEX = "index_members"
# A lookup of the pull of adjusted bars: one that gives a securities version its bars.
FROM_SECURITIES = "securities"

# created: every part is on disk and the version is registered. planned: what would be
# asked for, nothing asked. refused: the settings or what came back cannot be used (see
# ``errors``). incomplete: some requests failed; their parts are missing, the version is
# not registered, and the same command asks again for the missing parts only.
BarLookupsStatus = Literal["created", "planned", "refused", "incomplete"]


class BarLookup(BaseModel):
    symbol: str
    # The day the ticker is looked up on.
    asof: date
    # Where it comes from (the constants above), in order.
    sources: list[str] = Field(default_factory=list)
    # The company numbers that named it: of the list's rows and of the SEC's list of
    # today. None for a lookup that comes from the index alone.
    ciks: list[int] = Field(default_factory=list)


class BarLookupsPart(BaseModel):
    """One request and the file its answer is written to."""

    name: str
    asof: date
    symbols: list[str] = Field(default_factory=list)


class BarLookupsPlan(BaseModel):
    """What a build asks for, written beside the parts before the first request. A build
    that finds it goes on from it: the SEC's list of today is not asked again."""

    listed_companies: str
    listed_companies_content_hash: str
    start: date
    end: date
    feed: str
    index_name: str
    batch_size: int
    # Tickers the SEC's list of today held when the plan was made.
    tickers_of_today: int = 0
    # How the provider restates the prices asked: "raw" is as traded, "all" is adjusted
    # for splits, dividends and spin-offs.
    adjustment: str = "raw"
    # Set on the pull of adjusted bars: the securities version whose lookups are asked
    # (those that give it its bars) and its content hash. The company list and the
    # index above are then the ones the securities were made with.
    securities: str | None = None
    securities_content_hash: str | None = None
    lookups: list[BarLookup] = Field(default_factory=list)
    parts: list[BarLookupsPart] = Field(default_factory=list)


class BarLookupsReport(BaseModel):
    lookups: int = 0
    # Lookups by where they come from; one from two places is counted in both.
    by_source: dict[str, int] = Field(default_factory=dict)
    tickers: int = 0
    lookup_days: int = 0
    parts: int = 0
    lookups_with_bars: int = 0
    tickers_with_bars: int = 0
    bars: int = 0
    # Bars with no volume: the provider fills days a ticker did not trade.
    bars_without_volume: int = 0
    first_session: date | None = None
    last_session: date | None = None


class BarLookupsBuildResult(BaseModel):
    status: BarLookupsStatus
    dataset_version_id: str | None = None
    errors: list[str] = Field(default_factory=list)
    listed_companies: str | None = None
    start: date | None = None
    end: date | None = None
    feed: str | None = None
    index_name: str | None = None
    # As in the plan: how the prices are restated, and the securities version the
    # lookups are of (the pull of adjusted bars).
    adjustment: str | None = None
    securities: str | None = None
    # A build that goes on from parts already on disk names the version it goes on.
    resumed: bool = False
    lookups: int = 0
    lookup_days: int = 0
    parts: int = 0
    # Parts on disk before this run asked for anything.
    parts_on_disk: int = 0
    # Requests made of the provider by this run, and how many parts had to be asked one
    # ticker at a time because the request for all of them failed.
    requests: int = 0
    asked_one_at_a_time: int = 0
    # The kind of error the last failed request raised (its class's name), if one failed.
    last_failure: str | None = None
    # Parts still missing after this run.
    parts_missing: int = 0
    content_hash: str | None = None
    report: BarLookupsReport | None = None
