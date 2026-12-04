"""Contracts of the security dividends: the provider's dividend records sorted to the
securities that paid them, and each security's days read from them (the wider bench,
step 2c).

A version is made of three versions already stored and nothing else: the
corporate-action records, the adjusted bars pulled for a securities version, and that
securities version. Nothing is asked of anyone. The rule, and what each verdict means,
are said where they are worked out (``research/event_test/security_dividends.py``).
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# ``dataset_versions.metadata_json["dataset_lifecycle"]`` of a security dividends version.
SECURITY_DIVIDENDS_LIFECYCLE = "security_dividends"
# ``dataset_versions.source`` of a security dividends version.
SECURITY_DIVIDENDS_SOURCE = "security_dividends_build"

# created: written and registered. up_to_date: the newest registered version already
# holds these rows. planned: worked out and counted, nothing written. refused: not made.
SecurityDividendsStatus = Literal["created", "up_to_date", "planned", "refused"]


class SecurityFalseSteps(BaseModel):
    """A security whose restated closes carry another security's dividends."""

    security_id: int
    steps: int


class SecurityDividendsYear(BaseModel):
    year: int
    confirmed: int = 0
    too_small: int = 0
    disagrees: int = 0
    price_only: int = 0
    another_security: int = 0


class SecurityDividendsReport(BaseModel):
    """What a build read and worked out, in counts."""

    # ---- what was read
    securities: int = 0
    bars: int = 0
    # Bars with no adjusted bar of their own lookup and day.
    bars_without_adjusted: int = 0
    # Bars whose two closes are not both readable prices (the ones above among them).
    bars_not_read: int = 0
    # Bars with a readable bar before them from the same lookup: where a step is read.
    step_rows: int = 0
    # Step rows whose step is past what rounding can leave.
    steps: int = 0
    records: int = 0
    cash_dividends: int = 0
    # Cash dividends with no ticker or no amount above zero: not sorted.
    cash_dividends_not_read: int = 0
    # A ticker-day is the cash dividends under one ticker on one ex-date.
    ticker_days: int = 0
    tickers: int = 0
    # Split and stock-dividend records with a ratio; changes of name with both tickers.
    splits: int = 0
    name_changes: int = 0

    # ---- the sorting
    # A pair is a security and a ticker.
    pairs_looked_up: int = 0
    pairs_of_other_letters: int = 0
    # A step row and a ticker-day of its day that fit, and how many of them were not
    # offered (the security's own looked-up letters have a dividend that day).
    fits: int = 0
    fits_not_offered: int = 0
    stretches_found: int = 0
    left_out_inside_a_stronger: int = 0
    left_out_for_few_fits: int = 0
    stretches: int = 0
    # By how the owner holds the letters: looked up under them; a change of name on
    # record; or by the fits alone.
    stretches_looked_up: int = 0
    stretches_on_record: int = 0
    stretches_by_fits_alone: int = 0
    ticker_days_owned: int = 0
    tickers_with_one_owner: int = 0
    tickers_with_two_owners: int = 0
    tickers_with_more_owners: int = 0
    # Owned ticker-days whose owner has no step row that day: no row is written.
    owned_without_a_bar: int = 0

    # ---- the rows
    rows: int = 0
    confirmed: int = 0
    too_small: int = 0
    disagrees: int = 0
    price_only: int = 0
    another_security: int = 0
    # Of the first three, the rows held by a stretch (the rest: looked up, no owner).
    by_stretch: dict[str, int] = Field(default_factory=dict)
    securities_with_rows: int = 0
    # Securities with a confirmed, price-only or too-small day.
    securities_with_dividends: int = 0
    confirmed_by_the_largest_record: int = 0
    price_only_fitting_other_letters: int = 0
    # Days a record under looked-up letters has no owner and two securities looked up
    # under them have a bar: whose it is cannot be said, and no row is written.
    unowned_with_two_holders: int = 0
    false_step_securities: int = 0
    # ``another_security`` rows whose step is the size of the owner's own that day.
    false_steps_of_the_owners_size: int = 0
    most_false_steps: list[SecurityFalseSteps] = Field(default_factory=list)
    # Every step past rounding, by what it was read as (rows and what makes none).
    steps_read_as: dict[str, int] = Field(default_factory=dict)
    by_year: list[SecurityDividendsYear] = Field(default_factory=list)
    first_day: date | None = None
    last_day: date | None = None


class SecurityDividendsBuildResult(BaseModel):
    status: SecurityDividendsStatus
    dataset_version_id: str | None = None
    errors: list[str] = Field(default_factory=list)
    # The versions read: the corporate-action records, the adjusted bars, and the
    # securities both were pulled for.
    records: str | None = None
    adjusted: str | None = None
    securities: str | None = None
    # What a change of a ticker's owner must pay for, in ticker-days.
    change: float | None = None
    content_hash: str | None = None
    report: SecurityDividendsReport | None = None
