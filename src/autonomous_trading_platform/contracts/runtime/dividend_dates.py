"""The dividend dates of a daily history (``atp datasets build-dividend-dates``).

The event test reads it (direction board, P1): every name's ex-dividend dates over a
daily history, each read from two sources that have to agree, the step in the history's
two closes and the provider's own record. A version is one Parquet file, registered under
the lifecycle below, and what the build found is kept beside it as a report a person
reads before any test is run on it.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# ``metadata_json.dataset_lifecycle`` of a dividend dates table's ``dataset_versions`` row.
DIVIDEND_DATES_LIFECYCLE = "dividend_dates"
# ``source`` of that row, and ``source_manifest.pipeline``.
DIVIDEND_DATES_SOURCE = "dividend_dates_build"

# What a date is read as (``research/event_test/dividend_dates.py``).
# confirmed: a record, and a step of its amount on the day.
# price_only: a step of a dividend's size and no record of any kind that day.
# too_small: a record whose amount cannot be told from rounding; the step does not
#   contradict it.
# disagrees: a record, and the step is not its amount. Not a dividend of this price
#   series: another company's record under the same ticker, or a series restated wrongly.
DividendDateVerdict = Literal["confirmed", "price_only", "too_small", "disagrees"]

# created: a new version was written. up_to_date: the newest version already holds
# these dates, nothing written. planned: what would be asked for, no record read.
# refused: the history or what came back cannot be used (see ``errors``), nothing written.
DividendDatesStatus = Literal["created", "up_to_date", "planned", "refused"]


class DividendDatesYear(BaseModel):
    year: int
    confirmed: int = 0
    price_only: int = 0
    too_small: int = 0
    disagrees: int = 0


class DividendDatesName(BaseModel):
    """One ticker's dates of one verdict: how many, the first and the last."""

    symbol: str
    dates: int
    first: date
    last: date


class DividendDatesStep(BaseModel):
    """One step of the ratio: the part of the price before that it took."""

    symbol: str
    session: date
    part: float


class DividendDatesReport(BaseModel):
    # Tickers of the history, and its rows that have a row of the ticker before them.
    names: int
    sessions_read: int
    # Rows whose two closes are not both positive numbers.
    rows_not_read: int = 0
    # Cash dividends the provider gave for these tickers in the history's window, one an
    # id, and the ticker-days they fall on (two records of one day are one day).
    records: int
    record_days: int
    # Record-days with no row of the ticker to step from: before its first bar, after its
    # last, or a day without a bar.
    record_days_outside: int = 0
    # Record-days that also have a record of another kind (a split, a spin-off): the step
    # is the two together, so the day is not judged.
    record_days_with_another_record: int = 0
    # Records the provider gave that could not be read, and of a kind not known.
    records_not_read: int = 0
    records_outside_window: int = 0

    confirmed: int
    price_only: int
    too_small: int
    disagrees: int
    # Tickers with one date or more that is confirmed, price only or too small.
    names_with_dates: int
    special_days: int = 0
    by_year: list[DividendDatesYear] = Field(default_factory=list)

    # Every ticker with a record that disagrees: where to look before its bars are read.
    disagreeing: list[DividendDatesName] = Field(default_factory=list)
    # The tickers with the most price-only dates (a company that changed ticker has them
    # all here), and how many tickers have any.
    price_only_name_count: int = 0
    price_only_names: list[DividendDatesName] = Field(default_factory=list)
    # Price-only dates a session from a record that disagrees: a record a day off.
    price_only_near_a_record: int = 0
    # Price-only steps too large for a usual dividend: a look is owed.
    large_price_only_count: int = 0
    large_price_only: list[DividendDatesStep] = Field(default_factory=list)

    # Steps past the allowance that are not read as a dividend.
    # On a day with a record of another kind:
    other_record_steps: int = 0
    # A tenth of the price or more with no record: a split or a spin-off.
    split_like_count: int = 0
    split_like_steps: list[DividendDatesStep] = Field(default_factory=list)
    # The other way (the restated close gains on the close as traded). Rounding goes both
    # ways and a dividend one way, so this count is the control on the allowance.
    other_way_count: int = 0
    other_way_steps: list[DividendDatesStep] = Field(default_factory=list)


class DividendDatesBuildResult(BaseModel):
    status: DividendDatesStatus
    dataset_version_id: str | None = None
    errors: list[str] = Field(default_factory=list)
    # The daily history the dates were read from, and its window.
    daily_history: str | None = None
    first_day: date | None = None
    last_day: date | None = None
    tickers: int = 0
    # Batches of tickers asked of the provider. The provider answers a batch in pages
    # of up to 1,000 records, so there are more calls over the wire than batches.
    requests: int = 0
    content_hash: str | None = None
    report: DividendDatesReport | None = None
