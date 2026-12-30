# autonomous_trading_platform/contracts/accounting/ledger_replay.py
"""
Ledger replay contracts: the books against the broker, after every recorded tick.

The replay reads two inputs. One is the platform's own system of record (ticks,
fills, cash / position snapshots, sleeve ledger, hand resyncs). The other is the
broker's account activity, one JSON object per line (``BrokerActivity``), in the
shape Alpaca's account-activities endpoint returns.

For every tick the books (account cash, account positions, strategy sleeves) are
compared with the broker's book rebuilt from the activity. Every dollar and every
share of difference is put in exactly one ``DifferenceItem`` with a cause and a
verdict; the pass mark is zero items with the ``UNEXPLAINED`` verdict.
"""

from __future__ import annotations

import enum
from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from autonomous_trading_platform.contracts.accounting.cash_snapshot import CashSnapshot
from autonomous_trading_platform.contracts.accounting.position_snapshot import Position
from autonomous_trading_platform.contracts.accounting.strategy_sleeve import SleeveLedgerEntry
from autonomous_trading_platform.contracts.common.enums import OrderSource, Side
from autonomous_trading_platform.contracts.common.types import Money, Quantity, UTCDateTime
from autonomous_trading_platform.contracts.trading.fill import Fill

# Activity type of a trade execution; every other type is a non-trade activity.
FILL_ACTIVITY_TYPE = "FILL"


class BrokerActivity(BaseModel):
    """One broker account activity (one line of the activity file).

    Trade activities (``activity_type == "FILL"``) carry ``transaction_time``,
    ``order_id``, ``side``, ``qty``, ``price`` and the order's cumulative quantity.
    Non-trade activities (dividends, fees, interest, journals, splits) carry a
    ``date`` and a signed ``net_amount``; they have no time of day.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    activity_type: str
    # When the activity took effect at the broker. For a non-trade activity this is
    # the start of its ``date`` in New York, since the broker gives no time.
    effective_at: UTCDateTime

    # Trade activity
    order_id: str | None = None
    symbol: str | None = None
    side: Side | None = None
    qty: Quantity | None = None
    price: Money | None = None
    cum_qty: Quantity | None = None
    leaves_qty: Quantity | None = None
    fill_type: str | None = None  # "fill" | "partial_fill"
    order_status: str | None = None

    # Non-trade activity
    activity_date: date | None = None
    net_amount: Money | None = None
    description: str | None = None

    @property
    def is_fill(self) -> bool:
        return self.activity_type == FILL_ACTIVITY_TYPE


class ReplayBook(enum.StrEnum):
    CASH = "cash"
    POSITIONS = "positions"
    SLEEVES = "sleeves"


class DifferenceVerdict(enum.StrEnum):
    # A fill the broker has made that no tick has yet applied.
    EXPLAINED = "explained"
    # The books were rewritten by hand (a recorded resync), or the operator traded
    # at the broker directly and declared the order.
    HAND_REPAIR = "hand_repair"
    # Anything else: the books are wrong, or an input does not add up.
    UNEXPLAINED = "unexplained"


class DifferenceCause(enum.StrEnum):
    # --- explained -----------------------------------------------------------
    PENDING_FILL = "pending_fill"
    # --- hand repair ---------------------------------------------------------
    OPERATOR_TRADE = "operator_trade"
    # Not a difference against the broker: a recorded rewrite of the books (a resync
    # command, the nightly sleeve resync, an adoption) moved them with no fill.
    BOOKS_REWRITTEN = "books_rewritten"
    # --- unexplained ---------------------------------------------------------
    # The broker filled an order; a tick that reconciled afterwards did not apply it.
    MISSED_FILL = "missed_fill"
    # More was applied on an order than the broker had executed at that time
    # (a partial fill applied as full, a fill applied twice, a fill never made).
    OVER_APPLIED_FILL = "over_applied_fill"
    # Quantity agrees, the booked notional does not.
    FILL_PRICE_MISMATCH = "fill_price_mismatch"
    # A fill row was recorded but the ledger refused to book it (e.g. a sell
    # through zero), so the books did not move.
    FILL_NOT_BOOKED = "fill_not_booked"
    # A fill was booked to the account but never reached a strategy sleeve.
    SLEEVE_FILL_NOT_APPLIED = "sleeve_fill_not_applied"
    # A resync copied the broker book without holding back a fill that a later
    # tick then applied on top of it.
    RESYNC_DOUBLE_COUNT = "resync_double_count"
    # A resync snapshot that is not the broker's book net of pending fills.
    RESYNC_RESIDUAL = "resync_residual"
    # The books differed from the broker before the first replayed tick.
    OPENING_DIFFERENCE = "opening_difference"
    # The ledger code itself, given a tick's fills, ends on books that are not the
    # books before plus those fills: a ledger bug the current code still has.
    LEDGER_DROPS_FILL = "ledger_drops_fill"
    # The recorded books moved differently from what the ledger code makes of the
    # recorded fills (older code, a hand edit, a change with no fill behind it).
    LEDGER_NOT_REPRODUCED = "ledger_not_reproduced"
    # A broker execution on an order the platform has no record of.
    UNKNOWN_BROKER_ORDER = "unknown_broker_order"
    # Broker cash moved without a trade (dividend, fee, interest, journal) and the
    # account book has no entry for it.
    CASH_ACTIVITY_NOT_BOOKED = "cash_activity_not_booked"
    # A non-trade activity that changes share counts (split, spin-off, transfer):
    # the replay does not model it; the books need a hand check.
    POSITION_ACTIVITY_NOT_MODELLED = "position_activity_not_modelled"
    # The activity file does not reproduce a broker balance recorded in the
    # system of record: the file is incomplete, or something moved the account
    # that is not an activity.
    BROKER_ACTIVITY_GAP = "broker_activity_gap"
    # A recorded sleeve ledger entry the sleeve ledger code cannot apply.
    SLEEVE_NOT_REPRODUCED = "sleeve_not_reproduced"
    # Arithmetic that does not close; a defect in the replay itself.
    UNATTRIBUTED = "unattributed"


VERDICT_BY_CAUSE: dict[DifferenceCause, DifferenceVerdict] = {
    DifferenceCause.PENDING_FILL: DifferenceVerdict.EXPLAINED,
    DifferenceCause.OPERATOR_TRADE: DifferenceVerdict.HAND_REPAIR,
    DifferenceCause.BOOKS_REWRITTEN: DifferenceVerdict.HAND_REPAIR,
}


def verdict_for(cause: DifferenceCause) -> DifferenceVerdict:
    return VERDICT_BY_CAUSE.get(cause, DifferenceVerdict.UNEXPLAINED)


class DifferenceItem(BaseModel):
    """One named reason why a book differs from the broker, with its size.

    ``amount`` is books minus broker: dollars for the cash book, shares for the
    position and sleeve books.
    """

    model_config = ConfigDict(frozen=True)

    book: ReplayBook
    symbol: str | None = None
    cause: DifferenceCause
    verdict: DifferenceVerdict
    amount: Money
    broker_order_id: str | None = None
    detail: str = ""


class ReplayEventKind(enum.StrEnum):
    TICK = "tick"
    # Fills applied outside a trading-cycle tick (``atp execution reconcile-order``).
    OFF_TICK_FILLS = "off_tick_fills"
    # ``sync-broker-state`` / ``sync-position-snapshot``: account books rewritten.
    LEDGER_RESYNC = "ledger_resync"
    # ``sync-sleeves`` by hand, or the nightly ``sleeve_resync`` step.
    SLEEVE_RESYNC = "sleeve_resync"
    # Unowned account shares adopted into the unattributed sleeve inside a tick.
    SLEEVE_ADOPTION = "sleeve_adoption"


class ReplayRow(BaseModel):
    """The state after one event that changed the books: a tick, or a rewrite."""

    model_config = ConfigDict(frozen=True)

    sequence: int
    kind: ReplayEventKind
    at: UTCDateTime
    session_date: date
    run_id: str | None = None
    tick_status: str | None = None
    reconciled: bool | None = None
    by_hand: bool | None = None
    fills_applied: int = 0

    ledger_cash: Money | None = None
    broker_cash: Money | None = None
    cash_difference: Money = Field(default_factory=lambda: Money("0"))
    # Symbols whose ledger quantity differs from the broker's, books minus broker.
    position_differences: dict[str, Quantity] = Field(default_factory=dict)
    # Symbols whose summed sleeve quantity differs from the broker's.
    sleeve_differences: dict[str, Quantity] = Field(default_factory=dict)

    items: tuple[DifferenceItem, ...] = ()
    note: str = ""

    @property
    def verdict(self) -> DifferenceVerdict | None:
        """The worst verdict among this row's items; None when the books equal the broker."""
        verdicts = {item.verdict for item in self.items}
        for verdict in (
            DifferenceVerdict.UNEXPLAINED,
            DifferenceVerdict.HAND_REPAIR,
            DifferenceVerdict.EXPLAINED,
        ):
            if verdict in verdicts:
                return verdict
        return None


class BrokerCheckpoint(BaseModel):
    """A broker balance recorded in the system of record, against the activity file."""

    model_config = ConfigDict(frozen=True)

    at: UTCDateTime
    source: str
    book: ReplayBook
    symbol: str | None = None
    recorded: Money
    from_activity: Money

    @property
    def gap(self) -> Money:
        return self.recorded - self.from_activity


class SessionSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    session_date: date
    ticks: int
    clean: int
    explained: int
    hand_repair: int
    unexplained: int
    fills_applied: int
    resyncs: int
    code_versions: tuple[str, ...] = ()


class LedgerReplayReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    cutoff: date
    start: date
    first_tick_at: UTCDateTime | None = None
    last_tick_at: UTCDateTime | None = None
    cash_tolerance: Money
    activities_read: int
    activities_after_cutoff_ignored: int
    fills_read: int
    rows: tuple[ReplayRow, ...]
    sessions: tuple[SessionSummary, ...]
    checkpoints: tuple[BrokerCheckpoint, ...]
    # Count of rows (ticks and rewrites) by cause, unexplained causes only.
    unexplained_by_cause: dict[str, int] = Field(default_factory=dict)
    # Recorded sleeve ledger entries the sleeve ledger code refuses to apply.
    sleeve_entries_refused: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    inputs: dict[str, Any] = Field(default_factory=dict)

    @property
    def tick_rows(self) -> tuple[ReplayRow, ...]:
        return tuple(row for row in self.rows if row.kind is ReplayEventKind.TICK)

    @property
    def unexplained_rows(self) -> tuple[ReplayRow, ...]:
        return tuple(row for row in self.rows if row.verdict is DifferenceVerdict.UNEXPLAINED)

    @property
    def checkpoint_gaps(self) -> tuple[BrokerCheckpoint, ...]:
        return tuple(c for c in self.checkpoints if c.gap != 0)

    @property
    def passed(self) -> bool:
        """Zero unexplained differences, and the broker's book itself adds up."""
        return not (self.unexplained_rows or self.checkpoint_gaps or self.sleeve_entries_refused)


# ---------------------------------------------------------------------------
# What the replay reads from the system of record
# ---------------------------------------------------------------------------


class RecordedTick(BaseModel):
    """One trading-cycle run (``runtime_job_runs``, job ``trading_cycle``)."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    started_at: UTCDateTime
    status: str
    skip_reason: str | None = None
    # The tick wrote a RECONCILIATION_COMPLETED audit row: it polled every open order.
    reconciled: bool = False
    code_version: str | None = None


class RecordedFill(BaseModel):
    """A ``fills`` row and the moment the platform applied it to the books."""

    model_config = ConfigDict(frozen=True)

    fill: Fill
    # ``metadata.received_at`` (the applying tick's time); the fill's own broker
    # timestamp when the row carries none.
    applied_at: UTCDateTime
    applied_at_recorded: bool = True


class RecordedPositionSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    snapshot_id: UUID
    run_id: UUID
    timestamp: UTCDateTime
    source: OrderSource
    recorded_at: UTCDateTime | None = None
    positions: tuple[Position, ...] = ()


class RecordedOrder(BaseModel):
    """An order the platform knows: a ``tracked_orders`` and/or ``broker_orders`` row."""

    model_config = ConfigDict(frozen=True)

    broker_order_id: str
    symbol: str
    side: Side | None = None
    strategy_id: str | None = None
    submitted_at: UTCDateTime | None = None


class RecordedBrokerObservation(BaseModel):
    """What the broker itself reported at one moment, as stored by the platform.

    ``cash`` comes from ``broker_account_snapshots`` (every ``sync-broker-state``)
    and from the end-of-day ``broker_reconciliation`` cash check; ``positions``
    from that step's per-symbol checks (every symbol held on either side).
    """

    model_config = ConfigDict(frozen=True)

    at: UTCDateTime
    source: str
    cash: Money | None = None
    positions: dict[str, Quantity] | None = None


class RecordedResyncAudit(BaseModel):
    """An ``audit_logs`` row written by a hand resync command."""

    model_config = ConfigDict(frozen=True)

    at: UTCDateTime
    event_type: str
    run_id: str | None = None


class RecordedAccountAdjustment(BaseModel):
    """A corporate action booked to the account ledger (backtests only)."""

    model_config = ConfigDict(frozen=True)

    at: UTCDateTime
    symbol: str
    quantity_delta: Quantity
    cash_delta: Money


class RecordedLedger(BaseModel):
    """Everything the replay reads from the database, none of it after the cut-off."""

    model_config = ConfigDict(frozen=True)

    ticks: tuple[RecordedTick, ...]
    fills: tuple[RecordedFill, ...]
    cash_snapshots: tuple[CashSnapshot, ...]
    position_snapshots: tuple[RecordedPositionSnapshot, ...]
    sleeve_entries: tuple[SleeveLedgerEntry, ...]
    orders: tuple[RecordedOrder, ...]
    observations: tuple[RecordedBrokerObservation, ...]
    resync_audits: tuple[RecordedResyncAudit, ...]
    account_adjustments: tuple[RecordedAccountAdjustment, ...] = ()
