"""The earnings dates of a daily history (``atp datasets build-earnings-dates``).

The event test reads it (direction board, idea 6, the earnings month): every name's
results announcements over a daily history, each the first session the news could be
traded on. The dates are read from the SEC's public filing lists: an announcement is a
form 8-K that reports under item 2.02, "Results of Operations and Financial Condition".
A version is one Parquet file, registered under the lifecycle below, and what the build
found is kept beside it as a report a person reads before any test is run on it.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

# ``metadata_json.dataset_lifecycle`` of an earnings dates table's ``dataset_versions`` row.
EARNINGS_DATES_LIFECYCLE = "earnings_dates"
# ``source`` of that row, and ``source_manifest.pipeline``.
EARNINGS_DATES_SOURCE = "earnings_dates_build"

# created: a new version was written. up_to_date: the newest version already holds
# these dates, nothing written. planned: what would be asked for, nothing asked.
# refused: the history or what came back cannot be used (see ``errors``), nothing written.
EarningsDatesStatus = Literal["created", "up_to_date", "planned", "refused"]


class CompanyFiling(BaseModel):
    """One filing of a company's list, as the SEC gives it."""

    form: str
    # The items a form 8-K reports under ("2.02", "9.01"); empty for another form.
    items: list[str] = Field(default_factory=list)
    # When the SEC accepted it, in UTC: from then on it is public.
    accepted_at: datetime
    accession: str


class CompanyFilings(BaseModel):
    """A company's filings of the forms asked for, from a day on."""

    cik: int
    # The day of the company's first filing of any form; None when its list is empty.
    first_filed: date | None = None
    filings: list[CompanyFiling] = Field(default_factory=list)
    # Requests the answer took: the company's list, and each older part of it.
    requests: int = 1


class EarningsDatesYear(BaseModel):
    year: int
    announcements: int = 0
    # Tickers with one announcement or more in the year.
    names: int = 0


class EarningsDatesReport(BaseModel):
    # Tickers of the history.
    tickers: int
    # Tickers given a company by the SEC's list of current tickers, and the companies
    # they are (two share classes are one company).
    matched: int
    companies: int
    # Tickers the list does not hold: a ticker a company no longer has, or a company
    # that no longer files.
    not_on_the_list: int = 0
    not_on_the_list_tickers: list[str] = Field(default_factory=list)
    # Tickers the list gives to a company with no filing by the day the history looked
    # the ticker up on: the ticker has since passed to another company.
    later_company: int = 0
    later_company_tickers: list[str] = Field(default_factory=list)

    # Forms 8-K under item 2.02 that the matched companies filed, and those of them
    # first traded on a session of the history.
    filings: int = 0
    filings_in_window: int = 0
    # Rows of the table: a ticker and a session with one such filing or more.
    announcements: int = 0
    # Filings on a session the ticker already has one on.
    filings_on_a_counted_session: int = 0
    names_with_dates: int = 0
    # When the filings in the window were accepted, New York time.
    before_the_open: int = 0
    in_the_session: int = 0
    after_the_close: int = 0
    by_year: list[EarningsDatesYear] = Field(default_factory=list)
    # Matched tickers by announcements in a whole calendar year of the history: "0" to
    # "6", and "7+". Four is a company that announces each quarter and nothing else.
    name_years: dict[str, int] = Field(default_factory=dict)


class EarningsDatesBuildResult(BaseModel):
    status: EarningsDatesStatus
    dataset_version_id: str | None = None
    errors: list[str] = Field(default_factory=list)
    # The daily history the dates are laid on, and its window.
    daily_history: str | None = None
    first_day: date | None = None
    last_day: date | None = None
    tickers: int = 0
    # Requests made of the SEC: its list of tickers, each company's list, and the older
    # parts of the lists that do not reach back to the history's first day.
    requests: int = 0
    content_hash: str | None = None
    report: EarningsDatesReport | None = None
