"""The ledger replay: after every recorded tick, do the books equal the broker?

Inputs are the recorded history (``RecordedLedger``, loaded by
``LedgerReplayRepository`` with the cut-off already applied) and the broker's
account activity. The replay walks every event that changed the books, in time
order: a trading-cycle tick, fills applied outside a tick, a rewrite of the
account books (``sync-broker-state`` / ``sync-position-snapshot``), a rewrite of
the sleeves (``sync-sleeves``, the nightly sleeve resync, an in-tick adoption).

After each event three books are compared with the broker's book rebuilt from
the activity: account cash, account positions, and the strategy sleeves summed
per symbol. The broker's book is taken as of the *next* event, so a fill the
broker made after a tick's poll shows on that tick's row as a fill not yet
applied, which is the truth about that moment.

Every dollar and share of difference is then given a cause:

* per broker order, what the platform booked against what the broker executed
  (a fill not yet applied, a fill a reconciling tick missed, more booked than
  executed, a fill row the ledger refused, a booked fill that never reached a
  sleeve, a fill applied on top of a resync that already contained it);
* a rewrite whose result is not the broker's book net of unapplied fills;
* a movement of the books that the real ledger code does not make of the tick's
  fills (each tick's fills are re-booked by ``ScratchLedger`` from the books
  recorded before the tick, and compared with the books recorded after it);
* broker cash that moved without a trade.

Anything left over is ``unattributed``. Zero unexplained items is the pass mark.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from itertools import combinations
from zoneinfo import ZoneInfo

from autonomous_trading_platform.application.services.ledger_replay.broker_book import BrokerBook
from autonomous_trading_platform.application.services.ledger_replay.scratch_ledger import (
    ScratchLedger,
)
from autonomous_trading_platform.contracts.accounting.cash_snapshot import CashSnapshot
from autonomous_trading_platform.contracts.accounting.ledger_replay import (
    BrokerActivity,
    DifferenceCause,
    DifferenceItem,
    DifferenceVerdict,
    LedgerReplayReport,
    RecordedBrokerObservation,
    RecordedFill,
    RecordedLedger,
    RecordedPositionSnapshot,
    RecordedTick,
    ReplayBook,
    ReplayEventKind,
    ReplayRow,
    SessionSummary,
    verdict_for,
)
from autonomous_trading_platform.contracts.accounting.strategy_sleeve import (
    SleeveEntrySource,
    SleeveLedgerEntry,
)
from autonomous_trading_platform.contracts.common.enums import OrderSource, Side

ZERO = Decimal("0")
NEW_YORK = ZoneInfo("America/New_York")
_SUBSET_SEARCH_LIMIT = 12
# A cash contribution below this is rounding of a stored price, not a difference.
_ROUNDING = Decimal("0.0001")
_RESYNC_AUDIT_WINDOW = timedelta(minutes=10)
_SOURCE_PRIORITY = {OrderSource.LEDGER: 0, OrderSource.BROKER_RECONCILED: 1}
_SLEEVE_ORDER = {
    SleeveEntrySource.ADOPTION: 0,
    SleeveEntrySource.INTERNAL_CROSS: 1,
    SleeveEntrySource.BROKER_FILL: 2,
}


class ReplayInputError(ValueError):
    """The inputs cannot support a replay (no ticks, no broker fixed point)."""


def cutoff_instant(cutoff: date) -> datetime:
    """The first instant after the cut-off session day (midnight New York), in UTC."""
    return datetime.combine(cutoff + timedelta(days=1), time.min, tzinfo=NEW_YORK).astimezone(UTC)


def session_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=NEW_YORK).astimezone(UTC)


@dataclass(frozen=True)
class ReplayConfig:
    cutoff: date
    start: date | None = None
    cash_tolerance: Decimal = Decimal("0.01")
    quantity_tolerance: Decimal = Decimal("0.000000001")
    # A tick that started this long after an execution had the chance to apply it.
    reconcile_grace: timedelta = timedelta(seconds=5)
    # Broker order ids the operator placed by hand at the broker (dashboard trades).
    operator_order_ids: frozenset[str] = frozenset()


# ---------------------------------------------------------------------------
# Recorded account books, as ``get_latest`` would have returned them
# ---------------------------------------------------------------------------


class _RecordedBooks:
    def __init__(self, recorded: RecordedLedger) -> None:
        self._cash = sorted(
            recorded.cash_snapshots,
            key=lambda s: (
                s.timestamp,
                -_SOURCE_PRIORITY.get(s.source, 2),
                s.recorded_at or s.timestamp,
                str(s.snapshot_id),
            ),
        )
        self._cash_times = [s.timestamp for s in self._cash]
        self._positions = sorted(
            recorded.position_snapshots,
            key=lambda s: (s.timestamp, s.recorded_at or s.timestamp, str(s.snapshot_id)),
        )
        self._position_times = [s.timestamp for s in self._positions]

    def cash(self, at: datetime, *, inclusive: bool = True) -> CashSnapshot | None:
        index = (bisect_right if inclusive else bisect_left)(self._cash_times, at)
        return self._cash[index - 1] if index else None

    def positions(self, at: datetime, *, inclusive: bool = True) -> RecordedPositionSnapshot | None:
        index = (bisect_right if inclusive else bisect_left)(self._position_times, at)
        return self._positions[index - 1] if index else None


def _quantities(snapshot: RecordedPositionSnapshot | None) -> dict[str, Decimal]:
    if snapshot is None:
        return {}
    return {p.symbol: p.quantity for p in snapshot.positions if p.quantity != 0}


# ---------------------------------------------------------------------------
# Events and per-order state
# ---------------------------------------------------------------------------


@dataclass
class _Event:
    at: datetime
    tick: RecordedTick | None = None
    fills: list[RecordedFill] = field(default_factory=list)
    cash_anchor: CashSnapshot | None = None
    position_anchor: RecordedPositionSnapshot | None = None
    sleeve_entries: list[SleeveLedgerEntry] = field(default_factory=list)

    @property
    def kind(self) -> ReplayEventKind:
        if self.tick is not None:
            return ReplayEventKind.TICK
        if self.cash_anchor is not None or self.position_anchor is not None:
            return ReplayEventKind.LEDGER_RESYNC
        if self.fills:
            return ReplayEventKind.OFF_TICK_FILLS
        sources = {entry.source for entry in self.sleeve_entries}
        if SleeveEntrySource.RESYNC in sources or SleeveEntrySource.ADOPTION not in sources:
            return ReplayEventKind.SLEEVE_RESYNC
        return ReplayEventKind.SLEEVE_ADOPTION


@dataclass
class _BookState:
    """One order's standing in one book (cash, account positions or sleeves)."""

    quantity: Decimal = ZERO  # booked
    notional: Decimal = ZERO  # booked quantity x price (cash book only)
    base_quantity: Decimal = ZERO  # booked minus executed when a rewrite last absorbed it
    base_notional: Decimal = ZERO
    # A rewrite copied the broker's book while this order had an execution that
    # was not applied yet; applying it afterwards counts it twice.
    absorbed_unapplied: bool = False


@dataclass
class _Order:
    order_id: str
    symbol: str
    side: Side
    known: bool
    refused_quantity: Decimal = ZERO
    books: dict[ReplayBook, _BookState] = field(
        default_factory=lambda: {book: _BookState() for book in ReplayBook}
    )

    @property
    def sign(self) -> Decimal:
        return Decimal(1) if self.side is Side.BUY else Decimal(-1)


@dataclass
class _Carry:
    """A difference fixed at a rewrite (or at the start) that stays until the next one."""

    amount: Decimal = ZERO
    cause: DifferenceCause = DifferenceCause.RESYNC_RESIDUAL
    detail: str = ""


class LedgerReplayService:
    def __init__(self, config: ReplayConfig) -> None:
        self._config = config

    def replay(
        self,
        recorded: RecordedLedger,
        activities: tuple[BrokerActivity, ...],
        *,
        activities_after_cutoff_ignored: int = 0,
        inputs: dict[str, object] | None = None,
    ) -> LedgerReplayReport:
        run = _Replay(self._config, recorded, activities)
        try:
            return run.report(
                run.run(),
                activities_after_cutoff_ignored=activities_after_cutoff_ignored,
                inputs=dict(inputs or {}),
            )
        finally:
            run.close()


class _Replay:
    def __init__(
        self,
        config: ReplayConfig,
        recorded: RecordedLedger,
        activities: tuple[BrokerActivity, ...],
    ) -> None:
        self._config = config
        self._recorded = recorded
        self._activities = activities
        self._before = cutoff_instant(config.cutoff)
        self._cash_tol = config.cash_tolerance
        self._qty_tol = config.quantity_tolerance
        self._books = _RecordedBooks(recorded)
        self._scratch = ScratchLedger()
        self._warnings: list[str] = []

        self._fills_by_id = {f.fill.fill_id: f for f in recorded.fills}
        self._events = self._build_events()
        if not any(event.tick for event in self._events):
            raise ReplayInputError("no trading-cycle ticks recorded at or before the cut-off")
        self._start_at = (
            session_start(config.start) if config.start is not None else self._events[0].at
        )
        self._window = [event for event in self._events if event.at >= self._start_at]
        if not self._window:
            raise ReplayInputError(f"nothing recorded between {config.start} and the cut-off")

        self._reconciled_ticks = sorted(t.started_at for t in recorded.ticks if t.reconciled)
        self._hand_run_ids = {a.run_id for a in recorded.resync_audits if a.run_id}
        self._sleeve_audit_times = sorted(
            a.at for a in recorded.resync_audits if a.event_type == "execution_sync_sleeves"
        )
        self._known_orders = {o.broker_order_id: o for o in recorded.orders}
        self._broker = self._build_broker_book()

        self._orders: dict[str, _Order] = {}
        self._active: set[str] = set()
        self._execution_queue = sorted(
            (execution.at, order_id)
            for order_id in self._broker.order_ids()
            for execution in self._broker.executions(order_id)
        )
        self._execution_pointer = 0

        self._carry: dict[tuple[ReplayBook, str | None], _Carry] = {}
        self._not_reproduced: dict[tuple[ReplayBook, str | None], Decimal] = defaultdict(
            lambda: ZERO
        )
        self._ledger_error: dict[tuple[ReplayBook, str | None], Decimal] = defaultdict(lambda: ZERO)
        self._rounding_pool = ZERO
        self._rounding_orders = 0
        self._non_trade_base = ZERO
        self._sleeves_started = False
        self._sleeve_recorded: dict[str, Decimal] = defaultdict(lambda: ZERO)
        self._sleeve_refused: list[str] = []
        self._legs_by_cross: dict[str, list[SleeveLedgerEntry]] = defaultdict(list)
        for entry in recorded.sleeve_entries:
            if entry.cross_id:
                self._legs_by_cross[entry.cross_id].append(entry)
        self._crosses_applied: set[str] = set()

    def close(self) -> None:
        self._scratch.close()

    # ------------------------------------------------------------------
    # Set-up
    # ------------------------------------------------------------------

    def _build_events(self) -> list[_Event]:
        events: dict[datetime, _Event] = {}

        def event_at(at: datetime) -> _Event:
            if at not in events:
                events[at] = _Event(at=at)
            return events[at]

        for tick in self._recorded.ticks:
            event = event_at(tick.started_at)
            if event.tick is None or tick.reconciled and not event.tick.reconciled:
                event.tick = tick
        for recorded_fill in self._recorded.fills:
            event_at(recorded_fill.applied_at).fills.append(recorded_fill)
        for cash in self._recorded.cash_snapshots:
            if cash.source is OrderSource.BROKER_RECONCILED:
                event_at(cash.timestamp).cash_anchor = cash
        for positions in self._recorded.position_snapshots:
            if positions.source is OrderSource.BROKER_RECONCILED:
                event_at(positions.timestamp).position_anchor = positions
        for entry in self._recorded.sleeve_entries:
            fill = self._fills_by_id.get(entry.fill_id) if entry.fill_id else None
            event_at(fill.applied_at if fill else entry.timestamp).sleeve_entries.append(entry)
        return [events[at] for at in sorted(events)]

    def _build_broker_book(self) -> BrokerBook:
        observations = list(self._recorded.observations)
        opening = self._window[0].at
        if not any(o.cash is not None for o in observations):
            anchor = self._fallback_anchor(
                [
                    s
                    for s in self._recorded.cash_snapshots
                    if s.source is OrderSource.BROKER_RECONCILED
                ],
                opening,
            )
            if anchor is None:
                raise ReplayInputError(
                    "the database holds no broker cash balance (no broker_account_snapshots, "
                    "no end-of-day reconciliation rows, no resync): the broker's cash cannot "
                    "be fixed"
                )
            self._warnings.append(
                "no broker cash balance recorded; the broker's cash is fixed on the resync "
                f"snapshot of {anchor.timestamp.isoformat()}, which that resync cannot then be "
                "checked against"
            )
            observations.append(
                RecordedBrokerObservation(
                    at=anchor.timestamp, source="cash_snapshots (resync)", cash=anchor.cash
                )
            )
        if not any(o.positions is not None for o in observations):
            anchor_positions = self._fallback_anchor(
                [
                    s
                    for s in self._recorded.position_snapshots
                    if s.source is OrderSource.BROKER_RECONCILED
                ],
                opening,
            )
            if anchor_positions is not None:
                at, positions, source = (
                    anchor_positions.timestamp,
                    _quantities(anchor_positions),
                    "position_snapshots (resync)",
                )
            else:
                at, positions, source = (
                    opening,
                    _quantities(self._books.positions(opening, inclusive=False)),
                    "books at the start (assumed)",
                )
            self._warnings.append(
                "no broker share counts recorded (no end-of-day reconciliation rows); the "
                f"broker's positions are fixed on {source} at {at.isoformat()}"
            )
            observations.append(
                RecordedBrokerObservation(at=at, source=source, positions=positions)
            )
        observations.sort(key=lambda o: o.at)
        return BrokerBook(
            activities=self._activities,
            observations=tuple(observations),
            start_at=opening,
            cash_tolerance=self._cash_tol,
            quantity_tolerance=self._qty_tol,
        )

    @staticmethod
    def _fallback_anchor(snapshots: list, opening: datetime):  # type: ignore[no-untyped-def]
        before = [s for s in snapshots if s.timestamp <= opening]
        after = [s for s in snapshots if s.timestamp > opening]
        if before:
            return max(before, key=lambda s: s.timestamp)
        return min(after, key=lambda s: s.timestamp) if after else None

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------

    def _order(
        self, order_id: str, *, symbol: str | None = None, side: Side | None = None
    ) -> _Order:
        order = self._orders.get(order_id)
        if order is None:
            known = self._known_orders.get(order_id)
            order = _Order(
                order_id=order_id,
                symbol=(
                    symbol
                    or (known.symbol if known else None)
                    or self._broker.order_symbol(order_id)
                    or "?"
                ),
                side=(
                    side
                    or (known.side if known else None)
                    or self._broker.order_side(order_id)
                    or Side.BUY
                ),
                known=known is not None,
            )
            self._orders[order_id] = order
        return order

    def _activate_executions(self, until: datetime) -> None:
        queue = self._execution_queue
        while self._execution_pointer < len(queue) and queue[self._execution_pointer][0] < until:
            order_id = queue[self._execution_pointer][1]
            self._order(order_id)
            self._active.add(order_id)
            self._execution_pointer += 1

    def _gaps(self, order: _Order, book: ReplayBook, at: datetime) -> tuple[Decimal, Decimal]:
        """Booked minus executed (quantity, notional), beyond what a rewrite absorbed."""
        executed_quantity, executed_notional = self._broker.executed(order.order_id, at)
        state = order.books[book]
        return (
            state.quantity - executed_quantity - state.base_quantity,
            state.notional - executed_notional - state.base_notional,
        )

    def _contribution(self, order: _Order, book: ReplayBook, at: datetime) -> Decimal:
        """What the order adds to books-minus-broker in this book."""
        quantity_gap, notional_gap = self._gaps(order, book, at)
        if book is ReplayBook.CASH:
            return -order.sign * notional_gap
        return order.sign * quantity_gap

    def _first_unapplied(self, order: _Order, book: ReplayBook) -> datetime | None:
        state = order.books[book]
        covered = state.quantity - state.base_quantity
        total = ZERO
        for execution in self._broker.executions(order.order_id):
            total += execution.quantity
            if total > covered + self._qty_tol:
                return execution.at
        return None

    def _missed(self, executed_at: datetime, row_at: datetime) -> bool:
        ticks = self._reconciled_ticks
        index = bisect_left(ticks, executed_at + self._config.reconcile_grace)
        return index < len(ticks) and ticks[index] <= row_at

    def _classify(
        self, order: _Order, book: ReplayBook, at: datetime, row_at: datetime
    ) -> DifferenceCause:
        quantity_gap, _ = self._gaps(order, book, at)
        if abs(quantity_gap) <= self._qty_tol:
            return DifferenceCause.FILL_PRICE_MISMATCH
        if order.order_id in self._config.operator_order_ids:
            return DifferenceCause.OPERATOR_TRADE
        if quantity_gap > 0:
            if order.books[book].absorbed_unapplied:
                return DifferenceCause.RESYNC_DOUBLE_COUNT
            return DifferenceCause.OVER_APPLIED_FILL
        if book is ReplayBook.SLEEVES:
            executed, _ = self._broker.executed(order.order_id, at)
            if order.books[ReplayBook.POSITIONS].quantity >= executed - self._qty_tol:
                return DifferenceCause.SLEEVE_FILL_NOT_APPLIED
        if not order.known:
            return DifferenceCause.UNKNOWN_BROKER_ORDER
        if order.refused_quantity > 0:
            return DifferenceCause.FILL_NOT_BOOKED
        executed_at = self._first_unapplied(order, book)
        if executed_at is not None and self._missed(executed_at, row_at):
            return DifferenceCause.MISSED_FILL
        return DifferenceCause.PENDING_FILL

    # ------------------------------------------------------------------
    # Rewrites
    # ------------------------------------------------------------------

    def _anchor(
        self,
        book: ReplayBook,
        symbol: str | None,
        *,
        value: Decimal,
        at: datetime,
        residual_cause: DifferenceCause,
        what: str,
    ) -> None:
        """The book was set to ``value`` at ``at``: decide what that absorbed.

        A correct rewrite leaves the books on the broker's book net of the fills not
        yet applied (they are applied by the next tick). So the books may trail the
        broker by any subset of the unapplied executions; those orders stay open
        items. Every other order's difference is gone: the rewrite absorbed it.
        """
        if book is ReplayBook.CASH:
            broker_value = self._broker.cash_at(at)
            tolerance = self._cash_tol
        else:
            assert symbol is not None
            broker_value = self._broker.quantity_at(symbol, at)
            tolerance = self._qty_tol
        raw = value - broker_value
        affected = [
            self._orders[order_id]
            for order_id in sorted(self._active)
            if book is ReplayBook.CASH or self._orders[order_id].symbol == symbol
        ]
        # Unapplied executions first (the usual case), then orders booked ahead of
        # the broker's clock: either can be why the rewritten books sit off the broker.
        open_orders = sorted(
            (o for o in affected if abs(self._gaps(o, book, at)[0]) > self._qty_tol),
            key=lambda o: self._gaps(o, book, at)[0],
        )
        unapplied = sum(1 for o in open_orders if self._gaps(o, book, at)[0] < 0)
        held = self._held_back(
            raw, [self._contribution(o, book, at) for o in open_orders], unapplied, tolerance
        )
        held_ids = {open_orders[i].order_id for i in held} if held is not None else set()
        for order in affected:
            if order.order_id in held_ids:
                continue
            state = order.books[book]
            quantity_gap, notional_gap = self._gaps(order, book, at)
            state.base_quantity += quantity_gap
            state.base_notional += notional_gap
            if quantity_gap < -self._qty_tol:
                state.absorbed_unapplied = True
        key = (book, symbol)
        self._not_reproduced.pop(key, None)
        self._ledger_error.pop(key, None)
        if held is None and abs(raw) > tolerance:
            unit = "$" if book is ReplayBook.CASH else "shares"
            self._carry[key] = _Carry(
                amount=raw,
                cause=residual_cause,
                detail=f"{what} left the books at {value}, the broker had {broker_value} ({unit})",
            )
        else:
            self._carry.pop(key, None)
        if book is ReplayBook.CASH:
            self._rounding_pool = ZERO
            self._rounding_orders = 0
            self._non_trade_base = self._broker.non_trade_cash_before(at)

    @staticmethod
    def _held_back(
        raw: Decimal, contributions: list[Decimal], unapplied: int, tolerance: Decimal
    ) -> list[int] | None:
        """Which open orders the rewritten books still trail (or lead) the broker by.

        ``contributions`` lists the unapplied orders first (``unapplied`` of them).
        None when no set of open orders accounts for ``raw``.
        """
        if abs(raw) <= tolerance:
            return []
        first = list(range(unapplied))
        if abs(raw - sum((contributions[i] for i in first), ZERO)) <= tolerance:
            return first
        indices = list(range(len(contributions)))
        if len(indices) <= _SUBSET_SEARCH_LIMIT:
            for size in range(1, len(indices) + 1):
                for subset in combinations(indices, size):
                    if abs(raw - sum((contributions[i] for i in subset), ZERO)) <= tolerance:
                        return list(subset)
        return None

    def _anchor_positions(
        self, quantities: dict[str, Decimal], at: datetime, cause: DifferenceCause, what: str
    ) -> None:
        symbols = set(quantities) | self._broker.symbols()
        symbols |= {s for (book, s) in self._carry if book is ReplayBook.POSITIONS and s}
        symbols |= {s for (book, s) in self._not_reproduced if book is ReplayBook.POSITIONS and s}
        symbols |= {s for (book, s) in self._ledger_error if book is ReplayBook.POSITIONS and s}
        symbols |= {self._orders[o].symbol for o in self._active}
        for symbol in sorted(symbols):
            self._anchor(
                ReplayBook.POSITIONS,
                symbol,
                value=quantities.get(symbol, ZERO),
                at=at,
                residual_cause=cause,
                what=what,
            )

    def _open(self, at: datetime) -> None:
        """The start of the replay: whatever the books and the broker differ by is named."""
        self._activate_executions(at)
        cash = self._books.cash(at, inclusive=False)
        if cash is not None:
            self._anchor(
                ReplayBook.CASH,
                None,
                value=cash.cash,
                at=at,
                residual_cause=DifferenceCause.OPENING_DIFFERENCE,
                what="the start of the replay",
            )
        self._anchor_positions(
            _quantities(self._books.positions(at, inclusive=False)),
            at,
            DifferenceCause.OPENING_DIFFERENCE,
            "the start of the replay",
        )
        if self._sleeves_started:
            self._open_sleeves(at)

    def _open_sleeves(self, at: datetime) -> None:
        symbols = set(self._sleeve_recorded) | self._broker.symbols()
        for symbol in sorted(symbols):
            self._anchor(
                ReplayBook.SLEEVES,
                symbol,
                value=self._sleeve_recorded.get(symbol, ZERO),
                at=at,
                residual_cause=DifferenceCause.OPENING_DIFFERENCE,
                what="the start of the sleeve book",
            )

    # ------------------------------------------------------------------
    # The walk
    # ------------------------------------------------------------------

    def run(self) -> list[ReplayRow]:
        rows: list[ReplayRow] = []
        opened = False
        for index, event in enumerate(self._events):
            if event.at < self._start_at:
                self._fold_before_start(event)
                continue
            if not opened:
                self._open(event.at)
                opened = True
            next_at = self._events[index + 1].at if index + 1 < len(self._events) else self._before
            rows.append(self._process(event, next_at, sequence=len(rows) + 1))
        return rows

    def _fold_before_start(self, event: _Event) -> None:
        for recorded_fill in event.fills:
            fill = recorded_fill.fill
            order = self._order(fill.broker_order_id, symbol=fill.symbol, side=fill.side)
            for book in (ReplayBook.CASH, ReplayBook.POSITIONS):
                order.books[book].quantity += fill.quantity
                order.books[book].notional += fill.quantity * fill.price
            self._active.add(order.order_id)
        self._fold_sleeves(event, anchor=False)

    def _process(self, event: _Event, next_at: datetime, *, sequence: int) -> ReplayRow:
        items: list[DifferenceItem] = []
        notes: list[str] = []
        previous_cash = self._books.cash(event.at, inclusive=False)
        previous_quantities = _quantities(self._books.positions(event.at, inclusive=False))
        cash_after = self._books.cash(event.at)
        quantities_after = _quantities(self._books.positions(event.at))
        by_hand: bool | None = None

        # -- account books: fills through the real ledger ----------------------
        model_cash_change = ZERO
        model_quantity_change: dict[str, Decimal] = defaultdict(lambda: ZERO)
        rewrite = event.cash_anchor is not None or event.position_anchor is not None
        if event.fills and not rewrite:
            positions_before = self._books.positions(event.at, inclusive=False)
            replayed = self._scratch.replay_tick(
                cash_before=previous_cash,
                positions_before=positions_before.positions if positions_before else (),
                fills=[f.fill for f in event.fills],
                now_utc=event.at,
            )
            for fill in replayed.booked:
                order = self._order(fill.broker_order_id, symbol=fill.symbol, side=fill.side)
                for book in (ReplayBook.CASH, ReplayBook.POSITIONS):
                    order.books[book].quantity += fill.quantity
                    order.books[book].notional += fill.quantity * fill.price
                self._active.add(order.order_id)
            for refused in replayed.refused:
                fill = refused.fill
                order = self._order(fill.broker_order_id, symbol=fill.symbol, side=fill.side)
                order.refused_quantity += fill.quantity
                self._active.add(order.order_id)
                notes.append(
                    f"the ledger refuses the recorded fill {fill.side.value} {fill.quantity} "
                    f"{fill.symbol} ({refused.reason})"
                )
            if previous_cash is not None and replayed.books.cash is not None:
                model_cash_change = replayed.books.cash - previous_cash.cash
            for symbol in set(replayed.books.quantities) | set(previous_quantities):
                model_quantity_change[symbol] = replayed.books.quantities.get(
                    symbol, ZERO
                ) - previous_quantities.get(symbol, ZERO)
            # What the booked fills add up to, against what the ledger code made of them.
            fills_cash = ZERO
            fills_quantity: dict[str, Decimal] = defaultdict(lambda: ZERO)
            for fill in replayed.booked:
                sign = Decimal(1) if fill.side is Side.BUY else Decimal(-1)
                fills_cash -= sign * fill.quantity * fill.price
                fills_quantity[fill.symbol] += sign * fill.quantity
            if previous_cash is not None and replayed.books.cash is not None:
                self._ledger_error[(ReplayBook.CASH, None)] += model_cash_change - fills_cash
            for symbol in set(model_quantity_change) | set(fills_quantity):
                error = model_quantity_change[symbol] - fills_quantity[symbol]
                if error:
                    self._ledger_error[(ReplayBook.POSITIONS, symbol)] += error
                    notes.append(
                        f"the ledger code books this tick's {symbol} fills as "
                        f"{model_quantity_change[symbol]:+f} shares, they add up to "
                        f"{fills_quantity[symbol]:+f}"
                    )
            cash_error = model_cash_change - fills_cash
            if previous_cash is not None and abs(cash_error) > self._cash_tol:
                notes.append(
                    f"the ledger code books this tick's fills as {model_cash_change:+.2f} cash, "
                    f"they add up to {fills_cash:+.2f}"
                )
        elif event.fills:
            notes.append(
                f"{len(event.fills)} fill(s) recorded at the instant of a rewrite: not replayed"
            )

        # -- account books: rewrites, or the recorded movement against the model --
        if event.cash_anchor is not None:
            by_hand = str(event.cash_anchor.run_id) in self._hand_run_ids
            self._activate_executions(event.at)
            moved = event.cash_anchor.cash - (previous_cash.cash if previous_cash else ZERO)
            if previous_cash is not None and abs(moved) > self._cash_tol:
                items.append(
                    self._rewritten(ReplayBook.CASH, None, moved, "cash rewritten from the broker")
                )
            self._anchor(
                ReplayBook.CASH,
                None,
                value=event.cash_anchor.cash,
                at=event.at,
                residual_cause=DifferenceCause.RESYNC_RESIDUAL,
                what="the resync",
            )
            notes.append("cash rewritten from the broker")
        elif cash_after is not None and previous_cash is not None:
            self._not_reproduced[(ReplayBook.CASH, None)] += (
                cash_after.cash - previous_cash.cash - model_cash_change
            )
        if event.position_anchor is not None:
            by_hand = bool(by_hand) or str(event.position_anchor.run_id) in self._hand_run_ids
            self._activate_executions(event.at)
            anchored = _quantities(event.position_anchor)
            for symbol in sorted(set(anchored) | set(previous_quantities)):
                moved = anchored.get(symbol, ZERO) - previous_quantities.get(symbol, ZERO)
                if abs(moved) > self._qty_tol:
                    items.append(
                        self._rewritten(
                            ReplayBook.POSITIONS,
                            symbol,
                            moved,
                            "positions rewritten from the broker",
                        )
                    )
            self._anchor_positions(
                anchored, event.at, DifferenceCause.RESYNC_RESIDUAL, "the resync"
            )
            notes.append("positions rewritten from the broker")
        else:
            for symbol in (
                set(quantities_after) | set(previous_quantities) | set(model_quantity_change)
            ):
                delta = (
                    quantities_after.get(symbol, ZERO)
                    - previous_quantities.get(symbol, ZERO)
                    - model_quantity_change[symbol]
                )
                if delta:
                    self._not_reproduced[(ReplayBook.POSITIONS, symbol)] += delta
        if rewrite and by_hand is False:
            notes.append("no audit row for this rewrite")

        # -- sleeves -------------------------------------------------------------
        sleeve_notes, sleeve_items, sleeves_by_hand = self._fold_sleeves(event, anchor=True)
        notes.extend(sleeve_notes)
        items.extend(sleeve_items)
        if sleeves_by_hand is not None and not rewrite:
            by_hand = sleeves_by_hand

        # -- compare with the broker as of the next event -------------------------
        self._activate_executions(next_at)
        ledger_cash = cash_after.cash if cash_after is not None else None
        broker_cash = self._broker.cash_at(next_at)
        cash_difference = (ledger_cash - broker_cash) if ledger_cash is not None else ZERO
        symbols = set(quantities_after) | self._broker.symbols() | set(self._sleeve_recorded)
        position_differences: dict[str, Decimal] = {}
        sleeve_differences: dict[str, Decimal] = {}
        for symbol in sorted(symbols):
            broker_quantity = self._broker.quantity_at(symbol, next_at)
            difference = quantities_after.get(symbol, ZERO) - broker_quantity
            if abs(difference) > self._qty_tol:
                position_differences[symbol] = difference
            if self._sleeves_started:
                difference = self._sleeve_recorded.get(symbol, ZERO) - broker_quantity
                if abs(difference) > self._qty_tol:
                    sleeve_differences[symbol] = difference

        items.extend(
            self._explain(
                next_at=next_at,
                row_at=event.at,
                cash_difference=cash_difference if ledger_cash is not None else None,
                position_differences=position_differences,
                sleeve_differences=sleeve_differences,
            )
        )
        self._settle(next_at)

        return ReplayRow(
            sequence=sequence,
            kind=event.kind,
            at=event.at,
            session_date=event.at.astimezone(NEW_YORK).date(),
            run_id=event.tick.run_id if event.tick else None,
            tick_status=event.tick.status if event.tick else None,
            reconciled=event.tick.reconciled if event.tick else None,
            by_hand=by_hand,
            fills_applied=len(event.fills),
            ledger_cash=ledger_cash,
            broker_cash=broker_cash,
            cash_difference=cash_difference if abs(cash_difference) > self._cash_tol else ZERO,
            position_differences=position_differences,
            sleeve_differences=sleeve_differences,
            items=tuple(items),
            note="; ".join(notes),
        )

    @staticmethod
    def _rewritten(
        book: ReplayBook, symbol: str | None, moved: Decimal, what: str
    ) -> DifferenceItem:
        return DifferenceItem(
            book=book,
            symbol=symbol,
            cause=DifferenceCause.BOOKS_REWRITTEN,
            verdict=DifferenceVerdict.HAND_REPAIR,
            amount=moved,
            detail=f"{what}: the books moved by this much with no fill (after minus before)",
        )

    # ------------------------------------------------------------------
    # Sleeves
    # ------------------------------------------------------------------

    def _fold_sleeves(
        self, event: _Event, *, anchor: bool
    ) -> tuple[list[str], list[DifferenceItem], bool | None]:
        notes: list[str] = []
        items: list[DifferenceItem] = []
        if not event.sleeve_entries:
            return notes, items, None
        if not self._sleeves_started:
            if anchor:
                self._activate_executions(event.at)
                self._open_sleeves(event.at)
            self._sleeves_started = True
        entries = sorted(
            event.sleeve_entries,
            key=lambda e: (_SLEEVE_ORDER.get(e.source, 3), e.timestamp, e.entry_id),
        )
        rewritten: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for entry in entries:
            signed = entry.quantity if entry.side is Side.BUY else -entry.quantity
            if entry.source is SleeveEntrySource.CORPORATE_ACTION and entry.price != 0:
                continue  # a dividend: income on the sleeve, no share change
            self._sleeve_recorded[entry.symbol] += signed
            if entry.source in (SleeveEntrySource.ADOPTION, SleeveEntrySource.RESYNC):
                rewritten[entry.symbol] += signed
            fill = self._fills_by_id.get(entry.fill_id) if entry.fill_id else None
            if entry.source is SleeveEntrySource.BROKER_FILL and fill is not None:
                order = self._order(fill.fill.broker_order_id, symbol=entry.symbol, side=entry.side)
                order.books[ReplayBook.SLEEVES].quantity += entry.quantity
                self._active.add(order.order_id)

        waiting = entries
        while waiting:
            refused: list[tuple[SleeveLedgerEntry, str]] = []
            for entry in waiting:
                if entry.source is SleeveEntrySource.CORPORATE_ACTION and entry.price != 0:
                    continue
                if entry.cross_id:
                    if entry.cross_id in self._crosses_applied:
                        continue
                    self._crosses_applied.add(entry.cross_id)
                error = self._scratch.apply_sleeve_entry(
                    entry, self._legs_by_cross.get(entry.cross_id or "", [])
                )
                if error is not None:
                    if entry.cross_id:
                        self._crosses_applied.discard(entry.cross_id)
                    refused.append((entry, error))
            if len(refused) == len(waiting):
                for entry, error in refused:
                    self._sleeve_refused.append(entry.entry_id)
                    notes.append(
                        f"the sleeve ledger refuses the recorded entry {entry.source.value} "
                        f"{entry.side.value} {entry.quantity} {entry.symbol} for "
                        f"{entry.strategy_id} ({error})"
                    )
                break
            waiting = [entry for entry, _ in refused]

        by_hand: bool | None = None
        if rewritten:
            index = bisect_left(self._sleeve_audit_times, event.at - _RESYNC_AUDIT_WINDOW)
            by_hand = (
                index < len(self._sleeve_audit_times)
                and self._sleeve_audit_times[index] <= event.at + _RESYNC_AUDIT_WINDOW
            )
        if anchor:
            for symbol, moved in sorted(rewritten.items()):
                if abs(moved) > self._qty_tol:
                    items.append(
                        self._rewritten(
                            ReplayBook.SLEEVES,
                            symbol,
                            moved,
                            "sleeves rewritten (adoption or resync"
                            + (", by hand)" if by_hand else ", by the platform)"),
                        )
                    )
                self._anchor(
                    ReplayBook.SLEEVES,
                    symbol,
                    value=self._sleeve_recorded.get(symbol, ZERO),
                    at=event.at,
                    residual_cause=DifferenceCause.RESYNC_RESIDUAL,
                    what="the sleeve adoption or resync",
                )
        return notes, items, by_hand

    # ------------------------------------------------------------------
    # Explaining a row
    # ------------------------------------------------------------------

    def _explain(
        self,
        *,
        next_at: datetime,
        row_at: datetime,
        cash_difference: Decimal | None,
        position_differences: dict[str, Decimal],
        sleeve_differences: dict[str, Decimal],
    ) -> list[DifferenceItem]:
        items: list[DifferenceItem] = []
        explained_cash = ZERO
        explained: dict[tuple[ReplayBook, str], Decimal] = defaultdict(lambda: ZERO)
        books = [ReplayBook.POSITIONS]
        if cash_difference is not None:
            books.append(ReplayBook.CASH)
        if self._sleeves_started:
            books.append(ReplayBook.SLEEVES)

        small_cash = ZERO
        small_orders = 0
        for order_id in sorted(self._active):
            order = self._orders[order_id]
            for book in books:
                amount = self._contribution(order, book, next_at)
                if book is ReplayBook.CASH:
                    explained_cash += amount
                    quantity_gap, _ = self._gaps(order, book, next_at)
                    if abs(quantity_gap) <= self._qty_tol and abs(amount) < self._cash_tol:
                        if amount:
                            small_cash += amount
                            small_orders += 1
                        continue
                elif abs(amount) <= self._qty_tol:
                    continue
                else:
                    explained[(book, order.symbol)] += amount
                cause = self._classify(order, book, next_at, row_at)
                items.append(
                    DifferenceItem(
                        book=book,
                        symbol=order.symbol,
                        cause=cause,
                        verdict=verdict_for(cause),
                        amount=amount,
                        broker_order_id=order.order_id,
                        detail=self._order_detail(order, book, next_at),
                    )
                )

        # Carried differences: a rewrite that missed the broker, the opening balance.
        for (book, symbol), carry in sorted(
            self._carry.items(), key=lambda kv: (kv[0][0].value, kv[0][1] or "")
        ):
            if book is ReplayBook.CASH:
                if cash_difference is None:
                    continue
                explained_cash += carry.amount
            elif book is ReplayBook.SLEEVES and not self._sleeves_started:
                continue
            else:
                assert symbol is not None
                explained[(book, symbol)] += carry.amount
            items.append(
                DifferenceItem(
                    book=book,
                    symbol=symbol,
                    cause=carry.cause,
                    verdict=verdict_for(carry.cause),
                    amount=carry.amount,
                    detail=carry.detail,
                )
            )

        # Movements of the recorded books that the ledger code does not make.
        for (book, symbol), amount in sorted(
            self._not_reproduced.items(), key=lambda kv: (kv[0][0].value, kv[0][1] or "")
        ):
            tolerance = self._cash_tol if book is ReplayBook.CASH else self._qty_tol
            if book is ReplayBook.CASH:
                explained_cash += amount
            else:
                assert symbol is not None
                explained[(book, symbol)] += amount
            if abs(amount) > tolerance:
                items.append(
                    DifferenceItem(
                        book=book,
                        symbol=symbol,
                        cause=DifferenceCause.LEDGER_NOT_REPRODUCED,
                        verdict=DifferenceVerdict.UNEXPLAINED,
                        amount=amount,
                        detail=(
                            "the recorded books moved by this much more than the ledger code "
                            "makes of the recorded fills since the last rewrite"
                        ),
                    )
                )

        # Fills the ledger code accepted and then did not carry into the books.
        for (book, symbol), amount in sorted(
            self._ledger_error.items(), key=lambda kv: (kv[0][0].value, kv[0][1] or "")
        ):
            tolerance = self._cash_tol if book is ReplayBook.CASH else self._qty_tol
            if book is ReplayBook.CASH:
                explained_cash += amount
            else:
                assert symbol is not None
                explained[(book, symbol)] += amount
            if abs(amount) > tolerance:
                items.append(
                    DifferenceItem(
                        book=book,
                        symbol=symbol,
                        cause=DifferenceCause.LEDGER_DROPS_FILL,
                        verdict=DifferenceVerdict.UNEXPLAINED,
                        amount=amount,
                        detail=(
                            "re-booking the recorded fills with the ledger code moves the books "
                            "by this much more than the fills add up to (since the last rewrite)"
                        ),
                    )
                )

        if cash_difference is not None:
            # Broker cash that moved without a trade; the account book never books it.
            non_trade = self._broker.non_trade_cash_before(next_at) - self._non_trade_base
            if non_trade:
                explained_cash -= non_trade
                items.append(
                    DifferenceItem(
                        book=ReplayBook.CASH,
                        cause=DifferenceCause.CASH_ACTIVITY_NOT_BOOKED,
                        verdict=DifferenceVerdict.UNEXPLAINED,
                        amount=-non_trade,
                        detail=(
                            "broker cash moved without a trade (dividend, fee, interest, "
                            "journal) since the last rewrite; the account book has no entry"
                        ),
                    )
                )
            explained_cash += self._rounding_pool
            pooled = self._rounding_pool + small_cash
            if abs(pooled) > self._cash_tol:
                items.append(
                    DifferenceItem(
                        book=ReplayBook.CASH,
                        cause=DifferenceCause.FILL_PRICE_MISMATCH,
                        verdict=DifferenceVerdict.UNEXPLAINED,
                        amount=pooled,
                        detail=(
                            f"booked notional differs from the broker's by under a cent on "
                            f"each of {self._rounding_orders + small_orders} orders"
                        ),
                    )
                )
            left = cash_difference - explained_cash
            if abs(left) > self._cash_tol:
                items.append(self._unattributed(ReplayBook.CASH, None, left, next_at))

        for book, differences in (
            (ReplayBook.POSITIONS, position_differences),
            (ReplayBook.SLEEVES, sleeve_differences),
        ):
            if book is ReplayBook.SLEEVES and not self._sleeves_started:
                continue
            symbols = set(differences) | {s for (b, s) in explained if b is book}
            for symbol in sorted(symbols):
                left = differences.get(symbol, ZERO) - explained.get((book, symbol), ZERO)
                if abs(left) > self._qty_tol:
                    items.append(self._unattributed(book, symbol, left, next_at))
        return items

    def _unattributed(
        self, book: ReplayBook, symbol: str | None, amount: Decimal, next_at: datetime
    ) -> DifferenceItem:
        cause = DifferenceCause.UNATTRIBUTED
        detail = "no recorded fill, rewrite or broker activity accounts for this"
        if symbol is not None and any(
            activity.symbol == symbol and activity.effective_at < next_at
            for activity in self._broker.position_activities
        ):
            cause = DifferenceCause.POSITION_ACTIVITY_NOT_MODELLED
            detail = (
                "the broker changed this share count without a trade (split, transfer, "
                "reorganisation); check the books by hand"
            )
        return DifferenceItem(
            book=book,
            symbol=symbol,
            cause=cause,
            verdict=DifferenceVerdict.UNEXPLAINED,
            amount=amount,
            detail=detail,
        )

    def _order_detail(self, order: _Order, book: ReplayBook, at: datetime) -> str:
        executed, _ = self._broker.executed(order.order_id, at)
        state = order.books[book]
        text = (
            f"{order.side.value} {order.symbol}: broker executed {_plain(executed)}, "
            f"booked {_plain(state.quantity)}"
        )
        if order.refused_quantity:
            text += f", ledger refused {_plain(order.refused_quantity)}"
        if state.base_quantity:
            text += f" (a rewrite absorbed {_plain(-state.base_quantity)})"
        first = self._first_unapplied(order, book)
        if first is not None:
            text += f"; first unapplied execution {first.isoformat()}"
        return text

    def _settle(self, at: datetime) -> None:
        """Drop orders that are square in every book; keep cent rounding in the pool."""
        for order_id in list(self._active):
            order = self._orders[order_id]
            square = True
            for book in ReplayBook:
                if book is ReplayBook.SLEEVES and not self._sleeves_started:
                    continue
                quantity_gap, _ = self._gaps(order, book, at)
                if abs(quantity_gap) > self._qty_tol:
                    square = False
            cash = self._contribution(order, ReplayBook.CASH, at)
            if not square or abs(cash) >= _ROUNDING:
                continue
            if self._broker.executions(order_id) and self._broker.executions(order_id)[-1].at >= at:
                continue
            if cash:
                self._rounding_pool += cash
                self._rounding_orders += 1
                _, notional_gap = self._gaps(order, ReplayBook.CASH, at)
                order.books[ReplayBook.CASH].base_notional += notional_gap
            self._active.discard(order_id)

    # ------------------------------------------------------------------
    # Report
    # ------------------------------------------------------------------

    def report(
        self,
        rows: list[ReplayRow],
        *,
        activities_after_cutoff_ignored: int,
        inputs: dict[str, object],
    ) -> LedgerReplayReport:
        versions: dict[date, set[str]] = defaultdict(set)
        for tick in self._recorded.ticks:
            if tick.code_version:
                versions[tick.started_at.astimezone(NEW_YORK).date()].add(tick.code_version[:9])
        by_day: dict[date, list[ReplayRow]] = defaultdict(list)
        for row in rows:
            by_day[row.session_date].append(row)
        sessions = []
        for day in sorted(by_day):
            ticks = [r for r in by_day[day] if r.kind is ReplayEventKind.TICK]
            sessions.append(
                SessionSummary(
                    session_date=day,
                    ticks=len(ticks),
                    clean=sum(1 for r in ticks if r.verdict is None),
                    explained=sum(1 for r in ticks if r.verdict is DifferenceVerdict.EXPLAINED),
                    hand_repair=sum(1 for r in ticks if r.verdict is DifferenceVerdict.HAND_REPAIR),
                    unexplained=sum(1 for r in ticks if r.verdict is DifferenceVerdict.UNEXPLAINED),
                    fills_applied=sum(r.fills_applied for r in by_day[day]),
                    resyncs=sum(
                        1
                        for r in by_day[day]
                        if r.kind in (ReplayEventKind.LEDGER_RESYNC, ReplayEventKind.SLEEVE_RESYNC)
                    ),
                    code_versions=tuple(sorted(versions.get(day, ()))),
                )
            )
        unexplained_by_cause: dict[str, int] = defaultdict(int)
        for row in rows:
            for cause in sorted(
                {i.cause.value for i in row.items if i.verdict is DifferenceVerdict.UNEXPLAINED}
            ):
                unexplained_by_cause[cause] += 1
        gaps = [c for c in self._broker.checkpoints if c.gap != 0]
        if gaps:
            unexplained_by_cause[DifferenceCause.BROKER_ACTIVITY_GAP.value] = len(gaps)
        if self._sleeve_refused:
            unexplained_by_cause[DifferenceCause.SLEEVE_NOT_REPRODUCED.value] = len(
                self._sleeve_refused
            )
        scratch_sleeves = self._scratch.sleeve_totals()
        for symbol in sorted(set(scratch_sleeves) | set(self._sleeve_recorded)):
            recorded = self._sleeve_recorded.get(symbol, ZERO)
            if abs(recorded - scratch_sleeves.get(symbol, ZERO)) > self._qty_tol:
                self._warnings.append(
                    f"sleeves, {symbol}: the recorded entries add up to {recorded}, the sleeve "
                    f"ledger code makes {scratch_sleeves.get(symbol, ZERO)} of them"
                )
        ticks = [r for r in rows if r.kind is ReplayEventKind.TICK]
        inputs = {
            **inputs,
            "broker_cash_fixed_on": _describe(self._broker.cash_anchor),
            "broker_positions_fixed_on": _describe(self._broker.position_anchor),
            "position_checkpoints_passed": self._broker.position_checkpoints_passed,
            "non_trade_cash_activities": len(self._broker.non_trade_cash_activities),
            "sleeve_entries": len(self._recorded.sleeve_entries),
            "resync_audit_rows": len(self._recorded.resync_audits),
        }
        return LedgerReplayReport(
            cutoff=self._config.cutoff,
            start=self._start_at.astimezone(NEW_YORK).date(),
            first_tick_at=ticks[0].at if ticks else None,
            last_tick_at=ticks[-1].at if ticks else None,
            cash_tolerance=self._cash_tol,
            activities_read=len(self._activities),
            activities_after_cutoff_ignored=activities_after_cutoff_ignored,
            fills_read=len(self._recorded.fills),
            rows=tuple(rows),
            sessions=tuple(sessions),
            checkpoints=tuple(self._broker.checkpoints),
            unexplained_by_cause=dict(unexplained_by_cause),
            sleeve_entries_refused=tuple(self._sleeve_refused),
            warnings=tuple(self._warnings),
            inputs=inputs,
        )


def _plain(value: Decimal) -> str:
    return f"{value.normalize():f}"


def _describe(observation: RecordedBrokerObservation | None) -> str | None:
    if observation is None:
        return None
    return f"{observation.source} at {observation.at.isoformat()}"
