"""The broker's book at any moment, rebuilt from its account activity.

The activity file gives changes, not balances: fills move cash and shares,
non-trade activities (dividends, fees, interest, journals) move cash. A balance
needs one fixed point, and the system of record holds several: every
``sync-broker-state`` stored the broker's cash as the broker reported it, and the
end-of-day ``broker_reconciliation`` step stored the broker's cash and share
counts every night. The first of those at or before the start of the replay is
the fixed point; every later one is a checkpoint the activity must reproduce. A
checkpoint that does not close means the file is incomplete, or the account moved
in a way that is not an activity: it is reported, and the book restarts from the
recorded balance so one hole does not colour every later tick.

"At time t" always means: activities that took effect strictly before t.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from autonomous_trading_platform.contracts.accounting.ledger_replay import (
    BrokerActivity,
    BrokerCheckpoint,
    RecordedBrokerObservation,
    ReplayBook,
)
from autonomous_trading_platform.contracts.common.enums import Side

ZERO = Decimal("0")
_NEW_YORK = ZoneInfo("America/New_York")
# A recorded balance carries the time the platform asked, not the broker's clock.
CHECKPOINT_WINDOW = timedelta(seconds=120)
# Non-trade activity types that change share counts; the replay does not model them.
POSITION_ACTIVITY_TYPES = frozenset(
    {"SPLIT", "SPIN", "MA", "REORG", "NC", "JNLS", "ACATS", "ACATC", "TRANS", "SSO", "SSP", "PTC"}
)


@dataclass(frozen=True)
class Execution:
    at: datetime
    quantity: Decimal
    notional: Decimal


class _Series:
    """Running total of timed changes; ``before(t)`` sums changes strictly before t."""

    def __init__(self) -> None:
        self._times: list[datetime] = []
        self._totals: list[Decimal] = []

    def add(self, at: datetime, change: Decimal) -> None:
        # Activities arrive sorted by time.
        self._times.append(at)
        self._totals.append((self._totals[-1] if self._totals else ZERO) + change)

    def before(self, at: datetime) -> Decimal:
        index = bisect_left(self._times, at)
        return self._totals[index - 1] if index else ZERO

    def times_between(self, start: datetime, end: datetime) -> list[datetime]:
        return self._times[bisect_left(self._times, start) : bisect_left(self._times, end)]


@dataclass(frozen=True)
class _Segment:
    starts_at: datetime
    anchor_at: datetime
    value: Decimal


class _Anchored:
    """One balance (cash, or one symbol's shares): fixed points plus a change series."""

    def __init__(self, series: _Series) -> None:
        self.series = series
        self._segments: list[_Segment] = []

    @property
    def anchored(self) -> bool:
        return bool(self._segments)

    def anchor(self, at: datetime, value: Decimal) -> None:
        self._segments.append(_Segment(starts_at=at, anchor_at=at, value=value))

    def at(self, moment: datetime) -> Decimal:
        segment = self._segments[0]
        for candidate in self._segments:
            if candidate.starts_at <= moment:
                segment = candidate
            else:
                break
        return segment.value + self.series.before(moment) - self.series.before(segment.anchor_at)

    def candidates(self, moment: datetime) -> list[Decimal]:
        start, end = moment - CHECKPOINT_WINDOW, moment + CHECKPOINT_WINDOW
        moments = [start, moment, end, *self.series.times_between(start, end)]
        return [self.at(m) for m in moments]


class BrokerBook:
    def __init__(
        self,
        *,
        activities: tuple[BrokerActivity, ...],
        observations: tuple[RecordedBrokerObservation, ...],
        start_at: datetime,
        cash_tolerance: Decimal,
        quantity_tolerance: Decimal,
    ) -> None:
        self._cash_tolerance = cash_tolerance
        self._quantity_tolerance = quantity_tolerance
        self._cash_series = _Series()
        self._non_trade_series = _Series()
        self._quantity_series: dict[str, _Series] = defaultdict(_Series)
        self._executions: dict[str, list[Execution]] = defaultdict(list)
        self._order_symbol: dict[str, str] = {}
        self._order_side: dict[str, Side] = {}
        self._non_trade_by_day: dict[object, Decimal] = defaultdict(lambda: ZERO)
        self.position_activities: list[BrokerActivity] = []
        self.non_trade_cash_activities: list[BrokerActivity] = []

        for activity in activities:
            if activity.is_fill:
                assert activity.order_id and activity.symbol and activity.side
                assert activity.qty is not None and activity.price is not None
                sign = Decimal(1) if activity.side is Side.BUY else Decimal(-1)
                notional = activity.qty * activity.price
                self._cash_series.add(activity.effective_at, -sign * notional)
                self._quantity_series[activity.symbol].add(
                    activity.effective_at, sign * activity.qty
                )
                self._executions[activity.order_id].append(
                    Execution(at=activity.effective_at, quantity=activity.qty, notional=notional)
                )
                self._order_symbol[activity.order_id] = activity.symbol
                self._order_side[activity.order_id] = activity.side
                continue
            if activity.activity_type in POSITION_ACTIVITY_TYPES:
                self.position_activities.append(activity)
            if activity.net_amount is not None and activity.net_amount != 0:
                self._cash_series.add(activity.effective_at, activity.net_amount)
                self._non_trade_series.add(activity.effective_at, activity.net_amount)
                self._non_trade_by_day[activity.activity_date] += activity.net_amount
                self.non_trade_cash_activities.append(activity)

        self._cash = _Anchored(self._cash_series)
        self._quantities: dict[str, _Anchored] = {}
        self._positions_anchored_at: datetime | None = None
        self.checkpoints: list[BrokerCheckpoint] = []
        self.position_checkpoints_passed = 0
        self.cash_anchor: RecordedBrokerObservation | None = None
        self.position_anchor: RecordedBrokerObservation | None = None
        self._anchor(observations, start_at)

    # ------------------------------------------------------------------
    # Fixed points and checkpoints
    # ------------------------------------------------------------------

    def _anchor(
        self, observations: tuple[RecordedBrokerObservation, ...], start_at: datetime
    ) -> None:
        for book in (ReplayBook.CASH, ReplayBook.POSITIONS):
            relevant = [
                o
                for o in observations
                if (o.cash if book is ReplayBook.CASH else o.positions) is not None
            ]
            before = [o for o in relevant if o.at <= start_at]
            usable = ([before[-1]] if before else []) + [o for o in relevant if o.at > start_at]
            for index, observation in enumerate(usable):
                if book is ReplayBook.CASH:
                    self._observe_cash(observation, first=index == 0)
                else:
                    self._observe_positions(observation, first=index == 0)

    def _observe_cash(self, observation: RecordedBrokerObservation, *, first: bool) -> None:
        assert observation.cash is not None
        if first:
            self.cash_anchor = observation
            self._cash.anchor(observation.at, observation.cash)
            return
        recorded_cash = observation.cash
        candidates = self._cash.candidates(observation.at)
        # The broker gives a non-trade activity a date, not a time of day.
        day_total = self._non_trade_by_day.get(observation.at.astimezone(_NEW_YORK).date(), ZERO)
        if day_total:
            candidates += [value - day_total for value in candidates]
        closest = min(candidates, key=lambda value: abs(value - recorded_cash))
        closes = abs(closest - recorded_cash) <= self._cash_tolerance
        self.checkpoints.append(
            BrokerCheckpoint(
                at=observation.at,
                source=observation.source,
                book=ReplayBook.CASH,
                recorded=observation.cash,
                from_activity=observation.cash if closes else self._cash.at(observation.at),
            )
        )
        if not closes:
            self._cash.anchor(observation.at, observation.cash)

    def _observe_positions(self, observation: RecordedBrokerObservation, *, first: bool) -> None:
        assert observation.positions is not None
        symbols = set(observation.positions) | set(self._quantity_series) | set(self._quantities)
        if first:
            self.position_anchor = observation
            self._positions_anchored_at = observation.at
            for symbol in symbols:
                book = _Anchored(self._quantity_series[symbol])
                book.anchor(observation.at, observation.positions.get(symbol, ZERO))
                self._quantities[symbol] = book
            return
        all_close = True
        for symbol in sorted(symbols):
            recorded = observation.positions.get(symbol, ZERO)
            if symbol not in self._quantities:
                fresh = _Anchored(self._quantity_series[symbol])
                fresh.anchor(self._positions_anchored_at or observation.at, ZERO)
                self._quantities[symbol] = fresh
            book = self._quantities[symbol]
            closest = min(book.candidates(observation.at), key=lambda v: abs(v - recorded))
            if abs(closest - recorded) <= self._quantity_tolerance:
                continue
            all_close = False
            self.checkpoints.append(
                BrokerCheckpoint(
                    at=observation.at,
                    source=observation.source,
                    book=ReplayBook.POSITIONS,
                    symbol=symbol,
                    recorded=recorded,
                    from_activity=book.at(observation.at),
                )
            )
            book.anchor(observation.at, recorded)
        if all_close:
            self.position_checkpoints_passed += 1

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    @property
    def has_cash(self) -> bool:
        return self._cash.anchored

    @property
    def has_positions(self) -> bool:
        return self._positions_anchored_at is not None

    def cash_at(self, moment: datetime) -> Decimal:
        return self._cash.at(moment)

    def non_trade_cash_before(self, moment: datetime) -> Decimal:
        return self._non_trade_series.before(moment)

    def quantity_at(self, symbol: str, moment: datetime) -> Decimal:
        book = self._quantities.get(symbol)
        if book is None:
            series = self._quantity_series.get(symbol)
            if series is None:
                return ZERO
            book = _Anchored(series)
            book.anchor(self._positions_anchored_at or moment, ZERO)
            self._quantities[symbol] = book
        return book.at(moment)

    def symbols(self) -> set[str]:
        return set(self._quantities) | set(self._quantity_series)

    def order_ids(self) -> set[str]:
        return set(self._executions)

    def order_symbol(self, order_id: str) -> str | None:
        return self._order_symbol.get(order_id)

    def order_side(self, order_id: str) -> Side | None:
        return self._order_side.get(order_id)

    def executed(self, order_id: str, moment: datetime) -> tuple[Decimal, Decimal]:
        """Quantity and notional the broker had executed on the order before ``moment``."""
        quantity = notional = ZERO
        for execution in self._executions.get(order_id, ()):
            if execution.at >= moment:
                break
            quantity += execution.quantity
            notional += execution.notional
        return quantity, notional

    def executions(self, order_id: str) -> list[Execution]:
        return self._executions.get(order_id, [])
