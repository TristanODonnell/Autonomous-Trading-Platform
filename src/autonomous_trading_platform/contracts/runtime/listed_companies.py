"""The companies that filed a report with the SEC, by ticker
(``atp datasets build-listed-companies``).

The wider bench reads it (direction board, P5): a list of companies by date has to hold
the ones that died, and the data plan's own list does not name them. Each quarter the SEC
publishes the list of the reports filed with it; a row names the company, its number, and
the data file that came with the report, which a company names by its ticker. A version
is one Parquet file, registered under the lifecycle below, and what the build found is
kept beside it as a report a person reads before anything is built on it.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# ``metadata_json.dataset_lifecycle`` of a company list's ``dataset_versions`` row.
LISTED_COMPANIES_LIFECYCLE = "listed_companies"
# ``source`` of that row, and ``source_manifest.pipeline``.
LISTED_COMPANIES_SOURCE = "listed_companies_build"

# created: a new version was written. up_to_date: the newest version already holds
# these rows, nothing written. planned: what would be asked for, nothing asked.
# refused: the quarters or what came back cannot be used (see ``errors``), nothing written.
ListedCompaniesStatus = Literal["created", "up_to_date", "planned", "refused"]


class ListedCompaniesQuarter(BaseModel):
    quarter: str
    # Rows of the SEC's list for the quarter: one a filing.
    filings: int = 0
    # Of them, annual and quarterly reports.
    reports: int = 0
    # Of those, reports whose data file is named by a ticker.
    named: int = 0
    # Of those, filed before the holdout: what the table is made of.
    kept: int = 0
    # Companies among the kept.
    companies: int = 0


class ListedCompaniesYear(BaseModel):
    """How many of an index's members the list names in a year."""

    year: int
    # The day the members are taken on: the middle of the year, inside the list's days.
    day: date
    # Members that day with a plain ticker (one to six letters).
    members: int = 0
    # Of them, tickers the list holds in a row whose company's days, first report to
    # last under any file name, reach into the year.
    named: int = 0
    # Of those, tickers whose own reports (the files named by the ticker) reach into it.
    named_in_the_year: int = 0
    # Members not named.
    not_named: list[str] = Field(default_factory=list)


class ListedCompaniesReport(BaseModel):
    quarters: list[ListedCompaniesQuarter] = Field(default_factory=list)
    # Rows of the table: a ticker and a company.
    rows: int = 0
    tickers: int = 0
    companies: int = 0
    # The first and the last day a kept report was filed.
    first_filed: date | None = None
    last_filed: date | None = None
    # Tickers with two companies or more: a ticker passed on, a company given a new
    # number, or first letters that are not a ticker.
    tickers_of_two_companies: int = 0
    tickers_of_two_companies_named: list[str] = Field(default_factory=list)
    # Companies with two tickers or more: a ticker changed.
    companies_with_two_tickers: int = 0
    # Companies by the size class of their last report, as the SEC writes it
    # ("1-LAF": a large accelerated filer); "not given" where the report has none.
    by_size_class: dict[str, int] = Field(default_factory=dict)
    # Named reports filed on the holdout's first day or later: left out.
    dropped_in_the_holdout: int = 0
    # The index the list is graded against, and the grade year by year.
    graded_against: str | None = None
    by_year: list[ListedCompaniesYear] = Field(default_factory=list)


class ListedCompaniesBuildResult(BaseModel):
    status: ListedCompaniesStatus
    dataset_version_id: str | None = None
    errors: list[str] = Field(default_factory=list)
    first_quarter: str | None = None
    last_quarter: str | None = None
    # Quarters asked for (or, for a plan, that would be).
    quarters: int = 0
    # Requests made of the SEC: one a quarter.
    requests: int = 0
    content_hash: str | None = None
    report: ListedCompaniesReport | None = None
