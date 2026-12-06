"""Contracts of the security adjusted bars: each security's bars as traded with the
adjusted pair beside them (the wider bench, step 2c, third part).

A version is made of versions already stored and nothing else: the security dividends,
and the adjusted bars and the securities those were sorted on. Nothing is asked of
anyone. The rule is said where it is worked out
(``research/event_test/adjusted_pair.py``).
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# ``dataset_versions.metadata_json["dataset_lifecycle"]`` of a version.
SECURITY_ADJUSTED_BARS_LIFECYCLE = "security_adjusted_bars"
# ``dataset_versions.source`` of a version.
SECURITY_ADJUSTED_BARS_SOURCE = "security_adjusted_bars_build"

# created: written and registered. up_to_date: the newest registered version already
# holds these rows. planned: worked out and counted, nothing written. refused: not made.
SecurityAdjustedBarsStatus = Literal["created", "up_to_date", "planned", "refused"]


class SecurityAdjustedBarsPlan(BaseModel):
    """Written beside the parts before the first of them: what the version is made of."""

    dividends: str
    dividends_content_hash: str
    securities: str
    securities_content_hash: str
    adjusted: str
    adjusted_content_hash: str
    rule: dict[str, float | str] = Field(default_factory=dict)


class SecurityAdjustedBarsReport(BaseModel):
    """What a build read and worked out, in counts."""

    # ---- what was read
    securities: int = 0
    bars: int = 0
    # Bars with no adjusted bar of their own lookup and day.
    bars_without_adjusted: int = 0
    # Bars whose two closes are not both readable prices (the ones above among them).
    bars_not_read: int = 0
    # Of those: given the factor of the security's nearest readable bar; and the bars of
    # a security with no readable bar at all, left as traded.
    bars_factor_filled: int = 0
    bars_left_as_traded: int = 0
    securities_left_as_traded: list[int] = Field(default_factory=list)
    # The rows of the security dividends.
    dividend_rows: int = 0

    # ---- the steps that are another security's dividend
    false_steps: int = 0
    # Taken out whole: the step is the owner's own step of that day within rounding
    # (or the owner has no row that day), and the day is left level.
    false_steps_level: int = 0
    # The step is larger than the owner's: the owner's ratio is taken out, and the
    # security's own dividend of that day stays.
    false_steps_leaving_a_step: int = 0
    false_step_securities: int = 0

    # ---- two lookups in one security
    securities_of_several_lookups: int = 0
    # A join is a readable bar whose lookup is not that of the security's readable bar
    # before it. The earlier bars are rescaled by a day both lookups answered: the bar
    # before as the later lookup gives it, else the join's bar as the earlier lookup
    # gives it. With neither, the factor is taken as level across the join.
    joins: int = 0
    joins_by_the_later_lookup: int = 0
    joins_by_the_earlier_lookup: int = 0
    joins_level: int = 0
    # Joins where both days were answered and say different footings.
    joins_views_differ: int = 0

    # ---- the volume
    # Steps the volume is restated across: of a split's size, past rounding, on a day
    # the security dividends have no row for.
    split_steps: int = 0
    bars_volume_restated: int = 0
    # Traded bars the provider's own adjusted volume is zero on.
    traded_bars_provider_volume_zero: int = 0
    # Traded bars the provider's adjusted volume is a hundred shares or more on, and
    # how many of them the adjusted volume here is within 2% of it.
    volume_compared: int = 0
    volume_as_the_providers: int = 0

    # ---- what is left in
    # A step of a quarter or more that the close as traded does not show: left as the
    # provider gave it. The securities that have one, every one of them.
    big_steps_no_price_shows: int = 0
    securities_with_such_a_step: list[int] = Field(default_factory=list)

    # ---- the rows
    rows: int = 0
    parts: int = 0
    # Readable bars whose adjusted close is not the provider's for the bar's own lookup.
    bars_changed: int = 0
    securities_changed: int = 0
    first_day: date | None = None
    last_day: date | None = None


class SecurityAdjustedBarsBuildResult(BaseModel):
    status: SecurityAdjustedBarsStatus
    dataset_version_id: str | None = None
    errors: list[str] = Field(default_factory=list)
    # The versions read: the security dividends, and the securities and the adjusted
    # bars they were sorted on.
    dividends: str | None = None
    securities: str | None = None
    adjusted: str | None = None
    content_hash: str | None = None
    report: SecurityAdjustedBarsReport | None = None
