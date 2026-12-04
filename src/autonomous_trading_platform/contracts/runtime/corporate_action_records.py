"""Contracts of the corporate-action records: every record the provider files in a
window, stored as it came (the wider bench; moved up from piece 3 on 2026-12-04).

A version is one pull over the window of one securities version. It is asked by date
with no ticker named, so it holds records of tickers no security here ever used, and it
says nothing about whose a record is: that is read from these rows afterwards.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# ``dataset_versions.metadata_json["dataset_lifecycle"]`` of a records version.
CORPORATE_ACTION_RECORDS_LIFECYCLE = "corporate_action_records"
# ``dataset_versions.source`` of a records version.
CORPORATE_ACTION_RECORDS_SOURCE = "corporate_action_records_pull"

# created: written and registered. up_to_date: the newest registered version already
# holds these records. planned: the months counted, nothing asked. refused: not made
# (nothing was asked, or nothing came back). failed: a request was not answered after
# its tries; nothing is written, and the same command asks again from the start.
CorporateActionRecordsStatus = Literal["created", "up_to_date", "planned", "refused", "failed"]


class CorporateActionRecordsReport(BaseModel):
    """What a pull asked and what came back, in counts."""

    # Months answered, and requests made again before they were answered.
    months_asked: int = 0
    asks_repeated: int = 0
    # Every item of every list the provider returned.
    records_returned: int = 0
    # Returned and not stored: without an id or a day; a second time; with a day before
    # the window's first; with a day after its last.
    not_read: int = 0
    repeated: int = 0
    before_window: int = 0
    after_window: int = 0
    # One row per record stored, and how many of each kind.
    rows: int = 0
    by_kind: dict[str, int] = Field(default_factory=dict)
    # Kinds stored that the platform's own reader of records has no name for.
    kinds_not_named: list[str] = Field(default_factory=list)
    # Stored records that came back in a stretch later than the one their day is in:
    # the provider matches a stretch by the day it processed a record, and it processes
    # a dividend days to weeks after its ex-date.
    day_before_its_ask: int = 0
    tickers: int = 0
    first_record_day: date | None = None
    last_record_day: date | None = None


class CorporateActionRecordsBuildResult(BaseModel):
    status: CorporateActionRecordsStatus
    dataset_version_id: str | None = None
    errors: list[str] = Field(default_factory=list)
    # The securities version whose window is asked for.
    securities: str | None = None
    # The window: a record is stored when its day is in it.
    first_day: date | None = None
    last_day: date | None = None
    # How many days past the window's last the provider is also asked for (records it
    # processed late), and the last day asked for.
    days_after: int | None = None
    asked_through: date | None = None
    months: int | None = None
    content_hash: str | None = None
    report: CorporateActionRecordsReport | None = None
