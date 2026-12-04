"""The securities a wider daily history is made of (``atp datasets build-securities``).

The wider bench reads it (direction board, P5, piece 2, step 2b). The bar lookups (step
2a) are the provider's answers as they came, and an answer is not a security: it can
hold two unrelated companies that used one ticker, with the days between them filled
with bars of no volume; the same shares come back under two lookups; and a ticker the
company list names can be letters a filing agent chose. A **security** is what is left
when each answer is cut where trading stops, a piece is kept only when a company was
filing reports under that ticker while it traded, and pieces that hold the same bars are
made one.

Two words used below. A **line** is a piece that traded on the very day its ticker was
looked up: the ticker was in use that day, so the provider's answer is one security's
life. An answer for a day the ticker was not in use is a **tape**: every bar ever
recorded under those letters, which can be two companies end to end.

A version is Parquet files of bars as traded, each row with the security it belongs to
and the lookup it came from, and beside them a manifest: every security, the lookups
its bars come from and the companies that own it, and the settings it was made with.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# ``metadata_json.dataset_lifecycle`` of a securities ``dataset_versions`` row.
SECURITIES_LIFECYCLE = "securities"
# ``source`` of that row, and ``source_manifest.pipeline``.
SECURITIES_SOURCE = "securities_build"

# created: written and registered. planned: everything worked out and counted, nothing
# written. refused: what was asked for cannot be built (see ``errors``).
SecuritiesStatus = Literal["created", "planned", "refused"]


class SecuritiesSettings(BaseModel):
    """The rules' numbers, stored with what is built. Each answers a fault the design
    look of 2026-12-03 found in the provider's answers."""

    # An answer is cut where this many bars running have no volume: the provider fills
    # the days between two companies of one ticker with such bars.
    cut_run: int = Field(default=21, ge=1)
    # And where this many calendar days running hold no bar: the same join, left with
    # nothing between (found on the whole pull, 2026-12-03; about as long as the run).
    hole_days: int = Field(default=30, ge=1)
    # A piece is a company's when at least this many of its traded bars lie between
    # ``lead_days`` before the first report the company filed under the ticker looked
    # up and ``slack_days`` after the last (a company in distress stops filing long
    # before its shares stop trading). Under that ticker, not in the company's whole
    # life: a company that changed ticker does not own who took the old one.
    inside: int = Field(default=20, ge=1)
    lead_days: int = Field(default=120, ge=0)
    slack_days: int = Field(default=400, ge=0)
    # Two pieces are one security when they hold the same close and volume on this
    # share of the days both have.
    agreement: float = Field(default=0.99, gt=0.5, le=1.0)


class SecurityPiece(BaseModel):
    """The bars one lookup gives a security: the days no piece before it gave."""

    symbol: str
    asof: date
    first_session: date
    last_session: date
    bars: int


class SecurityOwner(BaseModel):
    """A company that was filing reports while a security traded, with the first and
    the last day of the reports that say so (those filed under a ticker whose lookup
    gave the security bars; a company named only by the SEC's list of today: all its
    reports)."""

    cik: int
    first_filed: date
    last_filed: date


class Security(BaseModel):
    security_id: int
    # The lookups its bars come from, the one that gives most first.
    pieces: list[SecurityPiece] = Field(default_factory=list)
    # The companies that were filing reports while it traded. More than one when two
    # companies named their files by the same letters: which one it is, is not decided
    # here. None when only the index's member days own it.
    ciks: list[int] = Field(default_factory=list)
    # The same companies, each with its report days: whose dates belong on which of the
    # security's days is read from these.
    owners: list[SecurityOwner] = Field(default_factory=list)
    # Of its owners, the ones the SEC's list of today names for a ticker it trades
    # under at the end of the pull. The SEC's own word, where file letters are a guess.
    named_today: list[int] = Field(default_factory=list)
    # How many of the lookups that returned it are lines (see the top of this file).
    lines: int = 0
    # The index's member days own it (its ticker is one of the index file's).
    in_index: bool = False
    first_session: date
    last_session: date
    bars: int
    traded_bars: int
    # Traded bars on days outside every owner's window (the keeping's own windows). A
    # piece is kept whole, so a company that went on trading long after its last report
    # has many, and so has an answer that joins two companies with no gap between them.
    traded_outside: int = 0


# What said whose a shared block's days are, in the order asked: a line that holds them
# on one side only; else the reports; else which security holds more bars; else the
# lower number.
BlockSettledBy = Literal["line", "reports", "bars", "number"]


class SharedBlock(BaseModel):
    """Two securities that are not one and held the same bars on some days (a company
    that took another's ticker, or a tape that runs through two companies). The days
    stay with one and are taken out of the other.

    Asked in this order: the security a line gives the days to, when only one has such
    a line; the one whose company was filing reports on more of the days; the one that
    holds more bars in all; the one numbered lower."""

    kept_by: int
    taken_from: int
    days: int
    first_day: date
    last_day: date
    settled_by: BlockSettledBy
    # Of the block's days, how many lie between the first and the last report of a
    # company that owns each (or in the index's member days).
    kept_by_inside: int
    taken_from_inside: int


class SecuritiesManifest(BaseModel):
    """Written beside the bars: what the version holds and how it was made."""

    bar_lookups: str
    bar_lookups_content_hash: str
    listed_companies: str
    index_name: str
    start: date
    end: date
    settings: SecuritiesSettings
    securities: list[Security] = Field(default_factory=list)
    shared_blocks: list[SharedBlock] = Field(default_factory=list)
    # Numbers with no security: once its blocks went to another it held no bar, or too
    # few for any owner to keep it. A shared block may name one.
    left_out: list[int] = Field(default_factory=list)


class SecuritiesReport(BaseModel):
    # What was read.
    lookups: int = 0
    lookups_with_bars: int = 0
    bars_read: int = 0
    # The cut and the keeping. A piece is a stretch of one answer between two cuts.
    pieces: int = 0
    pieces_kept: int = 0
    pieces_left_out: int = 0
    # Lookups with bars of which no piece is any company's.
    lookups_left_out: int = 0
    # Pairs of kept pieces compared and found to be one security.
    pairs_made_one: int = 0
    # Pairs of securities that share only a block of days, by what said whose the days
    # are (a line, the reports, the bars each holds; tied: nothing but the number), and
    # the bars taken out of the ones that lost them.
    shared_blocks: int = 0
    shared_blocks_by_line: int = 0
    shared_blocks_by_reports: int = 0
    shared_blocks_by_bars: int = 0
    shared_blocks_tied: int = 0
    bars_taken_out: int = 0
    # Groups of pieces that are no security once their blocks were taken out (no bar
    # left, or too few for any owner), and the bars they were left with.
    securities_left_out: int = 0
    bars_left_out: int = 0
    # What is built.
    securities: int = 0
    securities_of_several_lookups: int = 0
    securities_of_several_companies: int = 0
    securities_of_the_index_alone: int = 0
    # Securities that a line returned; that trade in the pull's last week; and of
    # those, the ones the SEC's list of today names a company for.
    securities_with_a_line: int = 0
    securities_at_the_end: int = 0
    securities_named_today: int = 0
    # Securities with 20 traded bars or more outside every owner's window, and those
    # bars: where to look for a wrong match or two companies joined.
    securities_with_bars_outside: int = 0
    traded_bars_outside: int = 0
    # Of the index's tickers that were looked up: how many are in a security.
    index_tickers: int = 0
    index_tickers_kept: int = 0
    bars: int = 0
    traded_bars: int = 0
    first_session: date | None = None
    last_session: date | None = None


class SecuritiesBuildResult(BaseModel):
    status: SecuritiesStatus
    dataset_version_id: str | None = None
    errors: list[str] = Field(default_factory=list)
    bar_lookups: str | None = None
    listed_companies: str | None = None
    index_name: str | None = None
    settings: SecuritiesSettings | None = None
    parts: int = 0
    content_hash: str | None = None
    report: SecuritiesReport | None = None
