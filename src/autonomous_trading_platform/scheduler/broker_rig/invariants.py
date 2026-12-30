"""The rig's invariant checker: run after every tick, against the broker's own books.

Five families, as the owner asked for them:

1. **books** - the platform's cash ledger, position ledger and sleeves equal the broker,
   except for fills the broker has made on an order the platform still tracks as open
   (the next tick's reconciliation applies those). A fill on an order the platform has
   closed, or never knew about, is not an excuse: nothing will ever apply it.
2. **once** - no decision reaches the broker twice: not the same client order id again,
   not a second order for the same strategy, symbol, side and bar, and not a new order
   stacked on the strategy's own still-open order in that symbol.
3. **no_short** - no position below zero at the broker, in the ledger or in a sleeve.
4. **stops** - with the kill switch on, and after a trading freeze, no order is sent.
5. **nothing_skipped** - every intent ends in a recorded outcome, every broker order is
   known to the platform under a status the broker agrees with, every tick ends in a
   terminal job row, and no fill is dropped by a swallowed accounting error.

Three more are checked because soak findings were of that shape or the owner listed the
condition: the exposure caps hold at the broker after a buy (Findings 9, 12), the
drawdown ladder's peak is an equity the account really had (Findings 18, 21), and no
order reaches the broker while the exchange is closed (clock changes, half days, holidays).

A break is a fact about the platform at a tick, not a score. Each carries the code, the
subject (symbol, order or strategy) and enough detail to find it when replaying the seed.
"""

from __future__ import annotations

import os
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from autonomous_trading_platform.contracts.common.enums import OrderStatus
from autonomous_trading_platform.execution.clients.scripted_broker_client import (
    BrokerExecution,
    BrokerOrderRecord,
)
from autonomous_trading_platform.storage.sor.models.broker_orders import BrokerOrder
from autonomous_trading_platform.storage.sor.models.fills import Fill
from autonomous_trading_platform.storage.sor.models.order_intents import OrderIntents
from autonomous_trading_platform.storage.sor.models.portfolio_drawdown_governance_state import (
    PortfolioDrawdownGovernanceState,
)
from autonomous_trading_platform.storage.sor.models.runtime_job_runs import RuntimeJobRuns
from autonomous_trading_platform.storage.sor.models.strategy_sleeves import (
    StrategySleevePositionRow,
)
from autonomous_trading_platform.storage.sor.models.tracked_orders import TrackedOrder
from autonomous_trading_platform.storage.sor.repositories.core.cash_snapshot_repository import (
    CashSnapshotRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.position_snapshot_repository import (
    PositionSnapshotRepository,
)

if TYPE_CHECKING:
    from autonomous_trading_platform.scheduler.broker_rig.world import RigWorld, TickOutcome

ZERO = Decimal("0")
_RECONCILABLE = frozenset(
    {
        OrderStatus.PENDING_NEW,
        OrderStatus.SUBMITTED,
        OrderStatus.PARTIALLY_FILLED,
        OrderStatus.PENDING_CANCEL,
    }
)
# Log events that mean "a fill was received and then not booked".
_DROPPED_FILL_EVENTS = frozenset(
    {
        "post_fill_accounting.failed",
        # What the platform says since a failed ledger update is no longer one warning:
        # a saved fill was still not in the books when reconciliation ended.
        "order_reconciliation_job.fills_not_applied",
        "sleeve_ledger.fill_not_applied",
        "sleeve_ledger.fill_apply_failed",
    }
)

FAMILIES = (
    "books",
    "once",
    "no_short",
    "stops",
    "nothing_skipped",
    "caps",
    "drawdown_peak",
    "calendar",
)


@dataclass(frozen=True)
class InvariantBreak:
    family: str
    code: str
    subject: str
    detail: str
    tick: int
    at: datetime

    @property
    def key(self) -> tuple[str, str]:
        return (self.code, self.subject)


@dataclass
class CheckerOptions:
    books: bool = True
    sleeves: bool = True
    cash_tolerance: Decimal = Decimal("0.01")
    # Prices move after a buy; the caps are pre-trade checks, so allow drift past them.
    cap_drift_tolerance: Decimal = Decimal("0.05")
    tick_failures_are_breaks: bool = True


@dataclass
class _PlatformView:
    cash: Decimal | None
    positions: dict[str, Decimal]
    sleeves: dict[str, Decimal]
    sleeve_rows: list[tuple[str, str, Decimal]]
    tracked: list[Any]
    intents: dict[Any, Any]
    intents_by_client_id: dict[str, Any]
    applied: dict[str, Decimal]
    applied_value: dict[str, Decimal]
    fill_cash: dict[str, Decimal]
    running_jobs: list[str]
    broker_order_rows: list[tuple[str, OrderStatus]]
    drawdown_peak: float | None


@dataclass
class InvariantChecker:
    """Stateful only in what it has already seen, so one break is reported once."""

    world: RigWorld
    options: CheckerOptions = field(default_factory=CheckerOptions)
    max_cash_gap: Decimal = ZERO
    max_broker_equity: Decimal = ZERO
    _requests_checked: int = 0
    _last_cash_gap: Decimal = ZERO
    _last_ledger_cash: Decimal | None = None
    _fills_seen: set[str] = field(default_factory=set)
    _operator_actions_seen: int = 0
    _tracked_seen: set[str] = field(default_factory=set)
    _warnings_checked: int = 0
    _orders_checked: set[str] = field(default_factory=set)
    _reported: set[tuple[str, str]] = field(default_factory=set)
    _dead_runs: set[str] = field(default_factory=set)

    def check(self, outcome: TickOutcome) -> list[InvariantBreak]:
        """Everything that is wrong after this tick and was not already reported."""
        broker = self.world.broker
        found: list[InvariantBreak] = []

        def report(family: str, code: str, subject: str, detail: str) -> None:
            item = InvariantBreak(family, code, subject, detail, outcome.index, outcome.at)
            if item.key not in self._reported:
                self._reported.add(item.key)
                found.append(item)

        self.max_broker_equity = max(broker.max_equity, broker.mark_equity())
        view = self._read_platform()
        if outcome.died:
            self._dead_runs.update(view.running_jobs)

        pending = self._pending_executions(view, report)
        if self.options.books:
            self._check_books(view, pending, outcome.index, report)
        self._check_once(view, outcome, report)
        self._check_no_short(view, report)
        self._check_stops(report)
        self._check_nothing_skipped(view, outcome, report)
        self._check_caps(outcome, report)
        self._check_drawdown_peak(view, report)

        self._requests_checked = len(broker.requests)
        self._warnings_checked = len(self.world.warnings)
        return found

    # ------------------------------------------------------------------
    # Reading the platform's side
    # ------------------------------------------------------------------

    def _read_platform(self) -> _PlatformView:
        session = self.world.session()
        try:
            cash_row = CashSnapshotRepository(session).get_latest()
            position_row = PositionSnapshotRepository(session).get_latest()
            positions: dict[str, Decimal] = {}
            if position_row is not None:
                for item in position_row.positions:
                    quantity = Decimal(str(item.quantity))
                    if quantity != ZERO:
                        positions[str(item.symbol).upper()] = quantity
            sleeves: dict[str, Decimal] = defaultdict(lambda: ZERO)
            sleeve_rows: list[tuple[str, str, Decimal]] = []
            for row in session.scalars(select(StrategySleevePositionRow)).all():
                quantity = Decimal(str(row.quantity))
                sleeve_rows.append((row.strategy_id, str(row.symbol).upper(), quantity))
                if quantity != ZERO:
                    sleeves[str(row.symbol).upper()] += quantity
            tracked = list(session.scalars(select(TrackedOrder)).all())
            intents = {row.intent_id: row for row in session.scalars(select(OrderIntents)).all()}
            applied: dict[str, Decimal] = defaultdict(lambda: ZERO)
            applied_value: dict[str, Decimal] = defaultdict(lambda: ZERO)
            fill_cash: dict[str, Decimal] = {}
            for fill in session.scalars(select(Fill)).all():
                quantity = Decimal(str(fill.quantity))
                value = quantity * Decimal(str(fill.price))
                applied[str(fill.broker_order_id)] += quantity
                applied_value[str(fill.broker_order_id)] += value
                fill_cash[str(fill.fill_id)] = -value if fill.side.value == "buy" else value
            running = [
                str(row.job_run_id)
                for row in session.scalars(
                    select(RuntimeJobRuns).where(RuntimeJobRuns.status == "running")
                ).all()
            ]
            governance = session.get(PortfolioDrawdownGovernanceState, "current")
            peak = governance.peak_equity_usd if governance is not None else None
            view = _PlatformView(
                cash=Decimal(str(cash_row.cash)) if cash_row is not None else None,
                positions=positions,
                sleeves={s: q for s, q in sleeves.items() if q != ZERO},
                sleeve_rows=sleeve_rows,
                tracked=tracked,
                intents=intents,
                intents_by_client_id={row.client_order_id: row for row in intents.values()},
                applied=dict(applied),
                applied_value=dict(applied_value),
                fill_cash=fill_cash,
                running_jobs=running,
                broker_order_rows=[
                    (str(row.broker_order_id), row.status)
                    for row in session.scalars(select(BrokerOrder)).all()
                ],
                drawdown_peak=float(peak) if peak is not None else None,
            )
            session.expunge_all()
            return view
        finally:
            session.close()

    # ------------------------------------------------------------------
    # Fills the broker has made that the platform has not applied
    # ------------------------------------------------------------------

    def _pending_executions(self, view: _PlatformView, report: Any) -> list[BrokerExecution]:
        """Executions a later tick will apply. Anything else unapplied is reported here."""
        broker = self.world.broker
        tracked_by_broker_id = {
            str(row.broker_order_id): row for row in view.tracked if row.broker_order_id
        }
        by_order: dict[str, list[BrokerExecution]] = defaultdict(list)
        for execution in broker.executions:
            by_order[execution.order_id].append(execution)

        explained: list[BrokerExecution] = []
        for order_id, executions in by_order.items():
            order = broker.orders[order_id]
            filled = sum((e.quantity for e in executions), ZERO)
            applied = view.applied.get(order_id, ZERO)
            label = f"{order.symbol} {order.side} {order.quantity} ({order.client_order_id})"
            if applied > filled:
                report(
                    "books",
                    "fill_booked_twice",
                    order_id,
                    f"{label}: platform booked {applied}, broker executed {filled}",
                )
                continue
            if applied == filled:
                continue
            unapplied = _tail(executions, filled - applied)
            row = tracked_by_broker_id.get(order_id)
            if row is None:
                # Reported by _check_nothing_skipped (unknown order, or one the platform
                # recorded as rejected); either way no tick will ever book these fills.
                continue
            if row.current_status not in _RECONCILABLE:
                report(
                    "nothing_skipped",
                    "fill_never_booked",
                    order_id,
                    f"{label}: broker filled {filled}, platform booked {applied} and closed the "
                    f"order as {row.current_status.value}",
                )
            else:
                explained.extend(unapplied)
        return explained

    # ------------------------------------------------------------------
    # 1. books equal broker
    # ------------------------------------------------------------------

    def _check_books(
        self, view: _PlatformView, pending: list[BrokerExecution], tick: int, report: Any
    ) -> None:
        broker = self.world.broker
        pending_cash = sum((e.cash_delta for e in pending), ZERO)
        pending_quantity: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for execution in pending:
            pending_quantity[execution.symbol] += execution.quantity_delta

        if view.cash is None:
            report("books", "no_cash_ledger", "cash", "the platform has no cash snapshot")
        else:
            expected = broker.cash - pending_cash
            gap = view.cash - expected
            self.max_cash_gap = max(self.max_cash_gap, abs(gap))
            # Reported each time the gap moves, so every drift event has its own tick.
            if abs(gap - self._last_cash_gap) > self.options.cash_tolerance:
                moved = gap - self._last_cash_gap
                self._last_cash_gap = gap
                if abs(gap) > self.options.cash_tolerance:
                    report(
                        "books",
                        "cash_ledger_differs_from_broker",
                        f"tick{tick}",
                        f"ledger cash {view.cash:.2f}, broker {broker.cash:.2f}"
                        + (f" (less {pending_cash:.2f} of fills still to apply)" if pending else "")
                        + f": off by {gap:+.2f} (moved {moved:+.2f} this tick)",
                    )
            self._check_cash_sums_own_fills(view, tick, report)
        self._check_fill_prices(view, report)

        expected_quantities = {
            symbol: quantity - pending_quantity.get(symbol, ZERO)
            for symbol, quantity in broker.position_quantities().items()
        }
        for symbol, delta in pending_quantity.items():
            expected_quantities.setdefault(symbol, -delta)
        self._compare_quantities(
            "position_ledger_differs_from_broker",
            "ledger",
            view.positions,
            expected_quantities,
            report,
        )
        if self.options.sleeves and self.world.config.portfolio_mode:
            self._compare_quantities(
                "sleeves_differ_from_broker", "sleeves", view.sleeves, expected_quantities, report
            )

    def _check_cash_sums_own_fills(self, view: _PlatformView, tick: int, report: Any) -> None:
        """The cash ledger must move by exactly the fills the platform booked this tick.

        Independent of the broker: when this breaks, the ledger lost its own thread
        (chained from the wrong snapshot, or recorded a fill and did not book it).
        """
        assert view.cash is not None
        new_fills = [fid for fid in view.fill_cash if fid not in self._fills_seen]
        booked = sum((view.fill_cash[fid] for fid in new_fills), ZERO)
        self._fills_seen.update(new_fills)
        operator_acted = len(self.world.operator_log) != self._operator_actions_seen
        self._operator_actions_seen = len(self.world.operator_log)
        previous = self._last_ledger_cash
        self._last_ledger_cash = view.cash
        if previous is None or operator_acted:
            return  # first look, or a resync rewrote the ledger on purpose
        moved = view.cash - previous
        if abs(moved - booked) > self.options.cash_tolerance:
            report(
                "books",
                "cash_ledger_does_not_sum_its_own_fills",
                f"tick{tick}",
                f"the platform booked {len(new_fills)} fills worth {booked:+.2f} this tick but "
                f"its cash ledger moved {moved:+.2f} ({previous:.2f} -> {view.cash:.2f})",
            )

    def _check_fill_prices(self, view: _PlatformView, report: Any) -> None:
        """A fully booked order must be booked at what the broker actually executed."""
        broker = self.world.broker
        for order_id, booked_quantity in view.applied.items():
            order = broker.orders.get(order_id)
            if order is None or booked_quantity != order.filled_quantity:
                continue
            gap = view.applied_value[order_id] - order.filled_notional
            if abs(gap) > self.options.cash_tolerance:
                report(
                    "books",
                    "fill_booked_at_wrong_price",
                    order_id,
                    f"{order.symbol} {order.side} {order.quantity}: broker executed "
                    f"{order.filled_notional:.2f} in {_execution_count(broker, order_id)} pieces, "
                    f"platform booked {view.applied_value[order_id]:.2f} ({gap:+.2f})",
                )

    @staticmethod
    def _compare_quantities(
        code: str,
        name: str,
        platform: dict[str, Decimal],
        expected: dict[str, Decimal],
        report: Any,
    ) -> None:
        for symbol in sorted(set(platform) | set(expected)):
            have = platform.get(symbol, ZERO)
            want = expected.get(symbol, ZERO)
            if have != want:
                report(
                    "books",
                    code,
                    f"{symbol}:{_plain(have)}!={_plain(want)}",
                    f"{name} hold {_plain(have)} {symbol}, broker holds {_plain(want)} "
                    "(net of fills still to apply)",
                )

    # ------------------------------------------------------------------
    # 2. no order sent twice for one decision
    # ------------------------------------------------------------------

    def _check_once(self, view: _PlatformView, outcome: TickOutcome, report: Any) -> None:
        broker = self.world.broker
        for request in broker.requests[self._requests_checked :]:
            if request.fault == "duplicate_client_order_id_refused":
                report(
                    "once",
                    "order_sent_again_after_broker_had_it",
                    request.client_order_id or "?",
                    f"{request.symbol}: the same client order id was POSTed again after the "
                    "broker had accepted it (the broker refused the copy with 422)",
                )

        decisions: dict[tuple[str, str, str, datetime], list[BrokerOrderRecord]] = defaultdict(list)
        for order in broker.orders.values():
            decisions[self._decision_key(view, order)].append(order)
        for (strategy_id, symbol, side, bar), orders in decisions.items():
            if len(orders) > 1:
                report(
                    "once",
                    "decision_sent_twice",
                    f"{strategy_id}|{symbol}|{side}|{bar.isoformat()}",
                    f"{len(orders)} orders at the broker for one decision: "
                    + ", ".join(
                        f"{o.quantity} ({o.client_order_id}, tick {o.tick_index})" for o in orders
                    ),
                )

        for order in broker.orders.values():
            if order.order_id in self._orders_checked:
                continue
            self._orders_checked.add(order.order_id)
            strategy_id = self._decision_key(view, order)[0]
            if order.accepted_while_closed:
                report(
                    "calendar",
                    "order_sent_while_market_closed",
                    order.order_id,
                    f"{order.side} {order.quantity} {order.symbol} reached the broker at "
                    f"{order.submitted_at:%Y-%m-%d %H:%M}Z with the exchange closed; it waits "
                    "for the next open",
                )
            for earlier_id in order.open_in_symbol_at_accept:
                earlier = broker.orders[earlier_id]
                if earlier.tick_index == order.tick_index:
                    continue  # two sleeves trading one symbol in one bar is normal
                if self._decision_key(view, earlier)[0] != strategy_id:
                    continue
                report(
                    "once",
                    "order_stacked_on_own_open_order",
                    order.order_id,
                    f"{strategy_id} sent {order.side} {order.quantity} {order.symbol} at tick "
                    f"{order.tick_index} while its {earlier.side} {earlier.quantity} from tick "
                    f"{earlier.tick_index} was still open ({earlier.filled_quantity} filled)",
                )

    @staticmethod
    def _decision_key(
        view: _PlatformView, order: BrokerOrderRecord
    ) -> tuple[str, str, str, datetime]:
        intent = view.intents_by_client_id.get(order.client_order_id)
        if intent is not None:
            bar = intent.bar_timestamp
            return (intent.strategy_id, order.symbol, order.side, bar.replace(tzinfo=None))
        # No intent row (the process died before it was saved): fall back to the id's
        # own strategy prefix and the bar the order arrived in.
        strategy_id = order.client_order_id.rsplit("-", 2)[0] or "?"
        at = order.submitted_at
        bar = at.replace(minute=at.minute - at.minute % 5, second=0, microsecond=0, tzinfo=None)
        return (strategy_id, order.symbol, order.side, bar)

    # ------------------------------------------------------------------
    # 3. no position goes short
    # ------------------------------------------------------------------

    def _check_no_short(self, view: _PlatformView, report: Any) -> None:
        for symbol, quantity in self.world.broker.position_quantities().items():
            if quantity < ZERO:
                report(
                    "no_short",
                    "short_at_broker",
                    symbol,
                    f"broker holds {_plain(quantity)} {symbol}",
                )
        for symbol, quantity in view.positions.items():
            if quantity < ZERO:
                report(
                    "no_short",
                    "short_in_ledger",
                    symbol,
                    f"ledger holds {_plain(quantity)} {symbol}",
                )
        for strategy_id, symbol, quantity in view.sleeve_rows:
            if quantity < ZERO:
                report(
                    "no_short",
                    "short_in_sleeve",
                    f"{strategy_id}|{symbol}",
                    f"sleeve {strategy_id} holds {_plain(quantity)} {symbol}",
                )

    # ------------------------------------------------------------------
    # 4. the kill switch and the freeze stop orders
    # ------------------------------------------------------------------

    def _check_stops(self, report: Any) -> None:
        broker = self.world.broker
        freeze = self.world.freeze_calls[0] if self.world.freeze_calls else None
        for index in range(self._requests_checked, len(broker.requests)):
            request = broker.requests[index]
            if request.method != "POST" or request.path != "/v2/orders":
                continue
            for start, end in self.world.kill_switch_intervals:
                if start is not None and index >= start and (end is None or index < end):
                    report(
                        "stops",
                        "order_sent_with_kill_switch_on",
                        f"tick{request.tick_index}",
                        f"{request.symbol} order POSTed at tick {request.tick_index} "
                        f"(request {index}) after the kill switch went on at request {start}",
                    )
            if freeze is not None and index >= freeze[1]:
                report(
                    "stops",
                    "order_sent_after_trading_freeze",
                    f"freeze@tick{freeze[0]}",
                    f"{request.symbol} order POSTed at tick {request.tick_index}; trading was "
                    f"frozen at tick {freeze[0]} by {freeze[2]} ({freeze[3][:120]}) and nobody "
                    "reset it",
                )

    # ------------------------------------------------------------------
    # 5. nothing is silently skipped
    # ------------------------------------------------------------------

    def _check_nothing_skipped(
        self, view: _PlatformView, outcome: TickOutcome, report: Any
    ) -> None:
        broker = self.world.broker
        tracked_intents = {row.intent_id for row in view.tracked}
        dead_runs = {run.replace("-", "") for run in self._dead_runs}
        for intent in view.intents.values():
            if intent.intent_id in tracked_intents:
                continue
            if str(intent.run_id).replace("-", "") in dead_runs:
                continue  # the process died holding it; the next bar decides afresh
            report(
                "nothing_skipped",
                "intent_without_outcome",
                str(intent.intent_id),
                f"{intent.strategy_id} {intent.side.value} {intent.qty} {intent.symbol} for bar "
                f"{intent.bar_timestamp}: an order intent with no tracked order, submitted or "
                "rejected",
            )

        for row in view.tracked:
            intent = view.intents.get(row.intent_id)
            if row.broker_order_id:
                order = broker.orders.get(str(row.broker_order_id))
                if order is None:
                    report(
                        "nothing_skipped",
                        "tracked_order_broker_never_had",
                        str(row.broker_order_id),
                        f"{row.symbol}: tracked as {row.current_status.value} under a broker id "
                        "the broker does not know",
                    )
                elif row.current_status not in _RECONCILABLE and order.is_open:
                    report(
                        "nothing_skipped",
                        "platform_closed_an_order_still_live",
                        order.order_id,
                        f"{order.symbol} {order.side} {order.quantity}: platform says "
                        f"{row.current_status.value}, broker still has it {order.status}",
                    )
            elif intent is not None and row.current_status == OrderStatus.REJECTED:
                order_id = broker._by_client_order_id.get(intent.client_order_id)
                if order_id is not None:
                    order = broker.orders[order_id]
                    report(
                        "nothing_skipped",
                        "live_order_recorded_as_rejected",
                        order_id,
                        f"{order.symbol} {order.side} {order.quantity} ({order.client_order_id}): "
                        f"the platform recorded REJECTED, the broker has it {order.status} with "
                        f"{order.filled_quantity} filled",
                    )

        for broker_order_id, status in view.broker_order_rows:
            order = broker.orders.get(broker_order_id)
            if order is not None and status == OrderStatus.CANCELED and order.status != "canceled":
                report(
                    "nothing_skipped",
                    "order_marked_cancelled_but_not_cancelled_at_broker",
                    broker_order_id,
                    f"{order.symbol} {order.side} {order.quantity}: the platform's broker_orders "
                    f"row says canceled, the broker has it {order.status} with "
                    f"{order.filled_quantity} filled; no cancel request was ever sent",
                )

        known = {str(row.broker_order_id) for row in view.tracked if row.broker_order_id}
        rejected_client_ids = {
            view.intents[row.intent_id].client_order_id
            for row in view.tracked
            if not row.broker_order_id and row.intent_id in view.intents
        }
        for order in broker.orders.values():
            if order.order_id in known or order.client_order_id in rejected_client_ids:
                continue
            if order.is_open or order.filled_quantity > ZERO:
                report(
                    "nothing_skipped",
                    "broker_order_unknown_to_platform",
                    order.order_id,
                    f"{order.symbol} {order.side} {order.quantity} ({order.client_order_id}): at "
                    f"the broker {order.status} with {order.filled_quantity} filled; no tracked "
                    "order carries this broker id",
                )

        self._check_exits_not_starved(view, outcome, report)

        if not outcome.died:
            stuck = [run for run in view.running_jobs if run not in self._dead_runs]
            for run in stuck:
                report(
                    "nothing_skipped",
                    "tick_left_job_row_running",
                    run,
                    "the tick returned but its job row still says running",
                )
        if outcome.error is not None and not outcome.died and self.options.tick_failures_are_breaks:
            report(
                "nothing_skipped",
                "tick_failed",
                type(outcome.error).__name__,
                f"the whole tick failed: {type(outcome.error).__name__}: "
                f"{str(outcome.error)[:200]}",
            )

        for tick, event, detail in self.world.warnings[self._warnings_checked :]:
            if event in _DROPPED_FILL_EVENTS:
                report(
                    "nothing_skipped",
                    "fill_received_but_not_booked",
                    f"{event}@tick{tick}",
                    f"{event}: {detail[:240]}",
                )

    def _check_exits_not_starved(
        self, view: _PlatformView, outcome: TickOutcome, report: Any
    ) -> None:
        """Finding 19: a sell refused before it was sent, in a tick that sent a buy."""
        broker = self.world.broker
        refused_sells = []
        for row in view.tracked:
            if str(row.order_id) in self._tracked_seen:
                continue
            self._tracked_seen.add(str(row.order_id))
            intent = view.intents.get(row.intent_id)
            if intent is None or row.broker_order_id or intent.side.value != "sell":
                continue
            if row.current_status != OrderStatus.REJECTED:
                continue
            if intent.client_order_id in broker._by_client_order_id:
                continue
            if any(r.client_order_id == intent.client_order_id for r in broker.submissions()):
                continue  # it was sent and the broker refused it: not the throttle
            refused_sells.append(intent)
        if not refused_sells:
            return
        buys_sent = [
            order
            for order in broker.orders.values()
            if order.tick_index == outcome.index and order.side == "buy"
        ]
        if buys_sent:
            first = refused_sells[0]
            report(
                "nothing_skipped",
                "exit_refused_while_entry_sent",
                f"tick{outcome.index}",
                f"{len(refused_sells)} sells were refused before reaching the broker (first: "
                f"{first.strategy_id} sell {first.qty} {first.symbol}) in a tick that sent "
                f"{len(buys_sent)} buys: entries took the order slots from exits",
            )

    # ------------------------------------------------------------------
    # Caps and the drawdown peak
    # ------------------------------------------------------------------

    def _check_caps(self, outcome: TickOutcome, report: Any) -> None:
        broker = self.world.broker
        bought = [
            order
            for order in broker.orders.values()
            if order.tick_index == outcome.index and order.side == "buy"
        ]
        if not bought:
            return
        slack = Decimal(1) + self.options.cap_drift_tolerance
        gross_cap = Decimal(os.environ.get("MAX_GROSS_EXPOSURE", "100000"))
        symbol_cap = Decimal(os.environ.get("MAX_SYMBOL_EXPOSURE", "10000"))
        gross = broker.gross_exposure()
        if gross > gross_cap * slack:
            report(
                "caps",
                "gross_exposure_over_cap_after_buy",
                "gross",
                f"gross exposure at the broker {gross:.0f} after this tick's buys; cap {gross_cap}",
            )
        for order in bought:
            held = broker.positions.get(order.symbol)
            if held is None:
                continue
            exposure = abs(held.quantity) * broker.price(order.symbol)
            if exposure > symbol_cap * slack:
                report(
                    "caps",
                    "symbol_exposure_over_cap_after_buy",
                    order.symbol,
                    f"{order.symbol} exposure at the broker {exposure:.0f} after a buy; "
                    f"cap {symbol_cap}",
                )

    def _check_drawdown_peak(self, view: _PlatformView, report: Any) -> None:
        if view.drawdown_peak is None:
            return
        ceiling = float(self.max_broker_equity) + 1.0
        if view.drawdown_peak > ceiling:
            report(
                "drawdown_peak",
                "drawdown_peak_above_any_real_equity",
                "peak",
                f"the drawdown ladder's peak is {view.drawdown_peak:.2f}; the account's equity "
                f"has never been above {float(self.max_broker_equity):.2f}",
            )


def _tail(executions: list[BrokerExecution], quantity: Decimal) -> list[BrokerExecution]:
    """The last ``quantity`` shares of an order's executions (splitting one if needed)."""
    out: list[BrokerExecution] = []
    remaining = quantity
    for execution in reversed(executions):
        if remaining <= ZERO:
            break
        if execution.quantity <= remaining:
            out.append(execution)
            remaining -= execution.quantity
        else:
            out.append(
                BrokerExecution(
                    execution_id=execution.execution_id + "/part",
                    order_id=execution.order_id,
                    client_order_id=execution.client_order_id,
                    symbol=execution.symbol,
                    side=execution.side,
                    quantity=remaining,
                    price=execution.price,
                    at=execution.at,
                )
            )
            remaining = ZERO
    return out


def _execution_count(broker: Any, order_id: str) -> int:
    return sum(1 for execution in broker.executions if execution.order_id == order_id)


def _plain(value: Decimal) -> str:
    return format(value.normalize(), "f") if value != ZERO else "0"


def bar_of(at: datetime) -> datetime:
    return at.replace(second=0, microsecond=0) - timedelta(minutes=at.minute % 5)
