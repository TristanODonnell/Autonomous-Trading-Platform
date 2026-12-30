from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import pandas as pd

from autonomous_trading_platform.accounting.corporate_actions import (
    apply_action,
    dividend_cash,
    is_split,
    split_ratio_of,
)
from autonomous_trading_platform.contracts.accounting.cash_snapshot import CashSnapshot
from autonomous_trading_platform.contracts.accounting.position_snapshot import Position
from autonomous_trading_platform.contracts.common.enums import (
    OrderSource,
    OrderType,
    Side,
    TimeInForce,
)
from autonomous_trading_platform.contracts.execution.execution_policy_config import (
    ExecutionPolicyConfig,
)
from autonomous_trading_platform.contracts.market.corporate_action import CorporateAction
from autonomous_trading_platform.contracts.runtime.universe_timeline import UniverseTimeline
from autonomous_trading_platform.contracts.simulation.dividend_event import DividendEvent
from autonomous_trading_platform.contracts.trading.order_intent import OrderIntent
from autonomous_trading_platform.contracts.trading.signal import Signal
from autonomous_trading_platform.execution.services.cash_ledger_service import CashLedgerService
from autonomous_trading_platform.execution.services.position_ledger_service import (
    PositionLedgerService,
)
from autonomous_trading_platform.execution.services.sleeve_sizing import VOL_LOOKBACK_BARS
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.research.simulation.services.lookahead_guard_service import (
    LookaheadGuardService,
)
from autonomous_trading_platform.research.simulation.services.simple_position_sizer import (
    SimplePositionSizer,
)
from autonomous_trading_platform.research.simulation.services.simulation_execution_model import (
    SimulatedExecutionModel,
)
from autonomous_trading_platform.strategy.contexts.strategy_context_builder import (
    StrategyContextBuilder,
)
from autonomous_trading_platform.strategy.implementations.planted_control import (
    PlantedControlStrategy,
)

logger = get_logger(__name__)

# Stable namespace for deterministic intent IDs (P-01).
_INTENT_NS = uuid5(NAMESPACE_URL, "autonomous-trading-platform:intent")

ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class PendingSettlement:
    """A sell-fill's net proceeds awaiting settlement maturation.

    settlement_bar_index is the bar at which the proceeds become settled cash
    (trade_bar_index + settlement_bars).  All arithmetic uses bar indices so
    settlement is deterministic and independent of wall-clock time. The delay is a
    count of bars of the run's timeline, not of days: on five-minute bars, 1 is five
    minutes (backlog [7.10 #8]).
    """

    fill_id: str
    symbol: str
    amount: Decimal
    trade_bar_index: int
    settlement_bar_index: int
    order_id: str = ""


_UNIVERSE_EXIT_LOG_COLUMNS = (
    "run_id",
    "strategy_id",
    "symbol",
    "timestamp",
    "quantity",
    "universe_version_id",
)

_CORPORATE_ACTION_LOG_COLUMNS = (
    "run_id",
    "strategy_id",
    "symbol",
    "timestamp",
    "ex_date",
    "action_id",
    "action_type",
    "split_ratio",
    "quantity_before",
    "quantity_after",
    "avg_cost_before",
    "avg_cost_after",
    "cash_in_lieu",
    "realized_pnl",
)


@dataclass(slots=True)
class SimulationExecutionResult:
    trade_logs: pd.DataFrame
    equity_curve: pd.DataFrame
    per_bar_metrics: pd.DataFrame
    positions: pd.DataFrame
    signal_log: pd.DataFrame
    dividend_log: pd.DataFrame
    # One row per split applied to a held position (plan 5d-E).
    corporate_action_log: pd.DataFrame = field(default_factory=pd.DataFrame)
    # One row per sale ordered because the held name was no longer in the universe.
    # Empty when the run was given no universe timeline.
    universe_exit_log: pd.DataFrame = field(default_factory=pd.DataFrame)


class _UniverseMembership:
    """Which names are in the universe at a bar's time, from a timeline read before
    the run. No database is touched here."""

    def __init__(self, timeline: UniverseTimeline) -> None:
        self._timeline = timeline
        self._members_by_version: dict[str, frozenset[str]] = {}

    def at(self, timestamp: datetime) -> tuple[str, frozenset[str]]:
        """The list in force at ``timestamp``: its version id and its names."""
        period = self._timeline.period_at(timestamp)
        if period is None:
            raise ValueError(
                f"universe timeline {self._timeline.dataset_version_id} has no list in "
                f"force at {timestamp.isoformat()}; a run's bars must lie inside the timeline"
            )
        members = self._members_by_version.get(period.universe_version_id)
        if members is None:
            members = frozenset(member.symbol for member in period.members)
            self._members_by_version[period.universe_version_id] = members
        return period.universe_version_id, members

    def require_window(self, *, window: Any, timeline: list[datetime]) -> None:
        """Refuse a window the timeline does not cover: every bar that can trade needs
        a list in force, and every name of such a list needs its bars loaded. A member
        that was not loaded could never be bought, while sizing still counted it."""
        loaded = set(window.symbols)
        checked: set[str] = set()
        for timestamp in timeline:
            if window.is_warmup(timestamp):
                continue
            version_id, members = self.at(timestamp)
            if version_id in checked:
                continue
            checked.add(version_id)
            if not members:
                raise ValueError(
                    f"universe timeline {self._timeline.dataset_version_id}: the list "
                    f"{version_id} in force at {timestamp.isoformat()} has no names"
                )
            missing = sorted(members - loaded)
            if missing:
                raise ValueError(
                    f"universe timeline {self._timeline.dataset_version_id}: the list "
                    f"{version_id} in force at {timestamp.isoformat()} names symbols the "
                    f"window did not load: {missing}"
                )


class SimulationExecutionEngine:
    def __init__(
        self,
        *,
        cash_ledger_service: CashLedgerService,
        position_ledger_service: PositionLedgerService,
        lookahead_guard_service: LookaheadGuardService,
        position_sizer: SimplePositionSizer,
        simulated_execution_model: SimulatedExecutionModel | None = None,
    ):
        self.cash_ledger_service = cash_ledger_service
        self.position_ledger_service = position_ledger_service
        self.lookahead_guard_service = lookahead_guard_service
        self.position_sizer = position_sizer
        self.simulated_execution_model = simulated_execution_model or SimulatedExecutionModel()

    def execute(
        self,
        *,
        run_id: UUID,
        strategy: Any,
        window: Any,
        context_builder: StrategyContextBuilder,
        simulated_execution_service: Any,
        initial_cash: float,
        execution_policy_config: ExecutionPolicyConfig | None = None,
        settlement_bars: int = 0,
        dividend_events: list[DividendEvent] | None = None,
        corporate_actions: list[CorporateAction] | None = None,
        universe_timeline: UniverseTimeline | None = None,
    ) -> SimulationExecutionResult:
        """Run one simulation over ``window``.

        With ``universe_timeline`` the universe follows the timeline bar by bar, by the
        rule of the trading platform (``PortfolioConstructionService.
        generate_order_intents``): the strategy is asked only about names in the list
        in force at the bar's time; a held name that is in that list and gave no signal
        is kept; a held name that is not in it is sold in full; the budget is split by
        the number of names in that list. Without it the whole of ``window.symbols`` is
        the universe for the whole run, as before.
        """
        settled_cash = Decimal(str(initial_cash))
        unsettled_cash = ZERO
        # Aggregate cash reserved for all pending buy orders.
        reserved_cash: Decimal = ZERO
        pending_settlements: list[PendingSettlement] = []
        positions: dict[str, Position] = {}
        realized_pnl_by_symbol: dict[str, Decimal] = {}

        trade_rows: list[dict[str, Any]] = []
        signal_rows: list[dict[str, Any]] = []
        equity_rows: list[dict[str, Any]] = []
        metric_rows: list[dict[str, Any]] = []
        position_rows: list[dict[str, Any]] = []
        dividend_rows: list[dict[str, Any]] = []

        # Index dividend events by ex_date for O(1) per-bar lookup.
        # pop() ensures each ex_date fires exactly once (first bar of that date).
        dividend_by_date: dict[date, list[DividendEvent]] = defaultdict(list)
        for _evt in dividend_events or []:
            dividend_by_date[_evt.ex_date].append(_evt)

        # Splits by ex-date: applied to held positions on the first bar of the ex-date
        # through the shared accounting rule, as the trading cycle does (plan 5d, D7).
        splits_by_date: dict[date, list[CorporateAction]] = defaultdict(list)
        for _action in corporate_actions or []:
            if is_split(_action):
                splits_by_date[_action.effective_date].append(_action)
        corporate_action_rows: list[dict[str, Any]] = []

        strategy_state: dict[str, Any] = {}
        timeline = list(window.timeline)

        self.lookahead_guard_service.assert_timeline_strictly_increasing(timeline=timeline)

        # Planted controls (research plan, "Planted controls, M1") are the one kind of
        # strategy handed the run's whole window: their edge is the future, on purpose.
        # Every other strategy is given nothing here and reads its bars through the
        # context builder and the lookahead guard below.
        if isinstance(strategy, PlantedControlStrategy):
            strategy.bind_run_window(window)

        membership = (
            _UniverseMembership(universe_timeline) if universe_timeline is not None else None
        )
        if membership is not None:
            membership.require_window(window=window, timeline=timeline)
        universe_exit_rows: list[dict[str, Any]] = []

        latency_bars = simulated_execution_service.fill_model_config.latency_bars
        # Execution scheduler: maps target_bar_index → orders to execute on that bar.
        scheduled: dict[int, list[OrderIntent]] = {}

        # Closes of the bars before the current one (warmup included) for the sizer's
        # volatility scalar — the trading cycle reads the same closes from Parquet.
        close_history: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=VOL_LOOKBACK_BARS)
        )
        previous_bars: dict[str, Any] | None = None

        for bar_index, timestamp in enumerate(timeline):
            bars_at_timestamp = window.bars_by_timestamp[timestamp]
            is_warmup = window.is_warmup(timestamp)
            if previous_bars is not None:
                for symbol, close in self._extract_prices(previous_bars).items():
                    close_history[symbol].append(close)
            previous_bars = bars_at_timestamp

            # Splits first: this bar's prices are post-split, so the position (and the
            # sizer's close history) must be in post-split terms before anything is
            # marked, filled or sized on this bar.
            bar_splits = splits_by_date.pop(timestamp.date(), [])
            if bar_splits:
                settled_cash = self._apply_splits_for_bar(
                    run_id=run_id,
                    strategy_id=strategy.strategy_id,
                    timestamp=timestamp,
                    splits=bar_splits,
                    positions=positions,
                    settled_cash=settled_cash,
                    realized_pnl_by_symbol=realized_pnl_by_symbol,
                    prices=self._extract_prices(bars_at_timestamp),
                    close_history=close_history,
                    rows=corporate_action_rows,
                )

            # Mature pending settlements before processing this bar's fills.
            # Settlement matures when bar_index >= settlement_bar_index so proceeds
            # become available at the open of the settlement bar.
            if pending_settlements and not is_warmup:
                settled_cash, unsettled_cash, pending_settlements = self._mature_settlements(
                    bar_index=bar_index,
                    settled_cash=settled_cash,
                    unsettled_cash=unsettled_cash,
                    pending_settlements=pending_settlements,
                )

            # Phase 1: Execute any orders scheduled for this bar index (latency>=1 only).
            deferred_fills: list[Any] = []
            if not is_warmup and bar_index in scheduled:
                deferred_intents = scheduled.pop(bar_index)
                deferred_fills, deferred_carry_forward = self._simulate_fills(
                    order_intents=deferred_intents,
                    bars_at_timestamp=bars_at_timestamp,
                    simulated_execution_service=simulated_execution_service,
                )
                reserved_cash = self._release_lost_intents(
                    deferred_intents, deferred_fills, deferred_carry_forward, reserved_cash
                )
                if deferred_carry_forward:
                    scheduled.setdefault(bar_index + 1, []).extend(deferred_carry_forward)

            # The list in force on this bar. Warmup bars trade nothing and may lie
            # before the timeline's first list, so they are left as they were.
            universe_version_id: str | None = None
            members: frozenset[str] | None = None
            if membership is not None and not is_warmup:
                universe_version_id, members = membership.at(timestamp)

            signals = self._evaluate_signals(
                run_id=run_id,
                strategy=strategy,
                window=window,
                context_builder=context_builder,
                timestamp=timestamp,
                positions=positions,
                strategy_state=strategy_state,
                members=members,
            )
            signal_rows.extend(
                self._build_signal_rows(
                    run_id=run_id,
                    strategy_id=strategy.strategy_id,
                    timestamp=timestamp,
                    signals=signals,
                )
            )

            if is_warmup:
                continue

            prices = self._extract_prices(bars_at_timestamp)

            # Mark held positions at this bar's close. After the strategy was evaluated
            # (it must not see this bar), before anything below values a position.
            self._mark_positions(positions=positions, prices=prices)

            # Apply deferred fills so positions are current before mark-to-market.
            if deferred_fills:
                settled_cash, unsettled_cash, reserved_cash = self._apply_fills(
                    run_id=run_id,
                    timestamp=timestamp,
                    fills=deferred_fills,
                    positions=positions,
                    settled_cash=settled_cash,
                    unsettled_cash=unsettled_cash,
                    reserved_cash=reserved_cash,
                    prices=prices,
                    realized_pnl_by_symbol=realized_pnl_by_symbol,
                    settlement_bars=settlement_bars,
                    bar_index=bar_index,
                    pending_settlements=pending_settlements,
                )

            # Apply cash dividends for positions held on the ex_date bar.
            # Dividend cash is added to settled_cash immediately (no T+N delay).
            # pop() ensures each ex_date fires once even with intraday bars.
            bar_date = timestamp.date()
            bar_dividend_events = dividend_by_date.pop(bar_date, [])
            dividend_cash_this_bar: Decimal = ZERO
            if bar_dividend_events:
                settled_cash, new_dividend_rows, dividend_cash_this_bar = (
                    self._apply_dividends_for_bar(
                        run_id=run_id,
                        strategy_id=strategy.strategy_id,
                        timestamp=timestamp,
                        dividend_events=bar_dividend_events,
                        positions=positions,
                        settled_cash=settled_cash,
                    )
                )
                dividend_rows.extend(new_dividend_rows)

            exit_symbols = (
                self._universe_exit_symbols(
                    positions=positions, members=members, scheduled=scheduled
                )
                if members is not None
                else []
            )

            order_intents = self._construct_orders(
                signals=signals,
                positions=positions,
                prices=prices,
                run_id=run_id,
                strategy_id=strategy.strategy_id,
                timestamp=timestamp,
                recent_closes=close_history,
                exit_symbols=exit_symbols,
                symbol_count=len(members) if members is not None else None,
                # Size from equity marked at the previous bar, as the trading cycle
                # sizes from the account equity of its last snapshot.
                capital_scale=(
                    Decimal(str(equity_rows[-1]["equity"])) / Decimal(str(initial_cash))
                    if equity_rows
                    else Decimal("1")
                ),
            )

            if exit_symbols:
                leaving = set(exit_symbols)
                for intent in order_intents:
                    if intent.symbol in leaving:
                        universe_exit_rows.append(
                            {
                                "run_id": str(run_id),
                                "strategy_id": strategy.strategy_id,
                                "symbol": intent.symbol,
                                "timestamp": timestamp,
                                "quantity": float(intent.qty or 0),
                                "universe_version_id": universe_version_id,
                            }
                        )

            child_pairs = self._plan_child_orders(
                order_intents=order_intents,
                execution_policy_config=execution_policy_config,
                prices=prices,
            )

            immediate_fills: list[Any] = []
            if latency_bars == 0:
                immediate_intents: list[Any] = []
                for off, ci in child_pairs:
                    if off == 0:
                        reserved_cash, accepted = self._try_reserve(ci, settled_cash, reserved_cash)
                        if accepted:
                            immediate_intents.append(ci)

                if immediate_intents:
                    immediate_fills, immediate_carry_forward = self._simulate_fills(
                        order_intents=immediate_intents,
                        bars_at_timestamp=bars_at_timestamp,
                        simulated_execution_service=simulated_execution_service,
                    )
                    reserved_cash = self._release_lost_intents(
                        immediate_intents, immediate_fills, immediate_carry_forward, reserved_cash
                    )
                    settled_cash, unsettled_cash, reserved_cash = self._apply_fills(
                        run_id=run_id,
                        timestamp=timestamp,
                        fills=immediate_fills,
                        positions=positions,
                        settled_cash=settled_cash,
                        unsettled_cash=unsettled_cash,
                        reserved_cash=reserved_cash,
                        prices=prices,
                        realized_pnl_by_symbol=realized_pnl_by_symbol,
                        settlement_bars=settlement_bars,
                        bar_index=bar_index,
                        pending_settlements=pending_settlements,
                    )
                    if immediate_carry_forward:
                        scheduled.setdefault(bar_index + 1, []).extend(immediate_carry_forward)

                for off, ci in child_pairs:
                    if off > 0:
                        reserved_cash, accepted = self._try_reserve(ci, settled_cash, reserved_cash)
                        if accepted:
                            scheduled.setdefault(bar_index + off, []).append(ci)
            else:
                for off, ci in child_pairs:
                    target = bar_index + latency_bars + off
                    reserved_cash, accepted = self._try_reserve(ci, settled_cash, reserved_cash)
                    if accepted:
                        scheduled.setdefault(target, []).append(ci)

            fills = deferred_fills + immediate_fills

            position_rows.extend(
                self._build_position_rows(
                    run_id=run_id,
                    strategy_id=strategy.strategy_id,
                    timestamp=timestamp,
                    positions=positions,
                    prices=prices,
                    realized_pnl_by_symbol=realized_pnl_by_symbol,
                )
            )

            trade_rows.extend(
                self._build_trade_rows(
                    fills=fills,
                    strategy_id=strategy.strategy_id,
                )
            )

            equity_rows.append(
                self._build_equity_row(
                    run_id=run_id,
                    strategy_id=strategy.strategy_id,
                    timestamp=timestamp,
                    settled_cash=settled_cash,
                    unsettled_cash=unsettled_cash,
                    reserved_cash=reserved_cash,
                    positions=positions,
                    prices=prices,
                    pending_settlement_count=len(pending_settlements),
                    dividend_cash_bar=dividend_cash_this_bar,
                )
            )

            metric_rows.extend(
                self._record_metrics(
                    run_id=run_id,
                    strategy_id=strategy.strategy_id,
                    timestamp=timestamp,
                    cash=settled_cash + unsettled_cash,
                    positions=positions,
                    prices=prices,
                    bars_at_timestamp=bars_at_timestamp,
                    signals=signals,
                    fills=fills,
                    realized_pnl_by_symbol=realized_pnl_by_symbol,
                )
            )

        # Release reservations for all orders that remained pending at simulation end.
        for pending_intents in scheduled.values():
            for intent in pending_intents:
                released = self._estimate_reservation(intent)
                if released > ZERO:
                    reserved_cash = max(ZERO, reserved_cash - released)
                    logger.debug(
                        "reserved_cash.released_on_simulation_end",
                        extra={
                            "intent_id": str(getattr(intent, "intent_id", "?")),
                            "symbol": str(getattr(intent, "symbol", "?")),
                            "released": str(released),
                        },
                    )

        if pending_settlements:
            logger.debug(
                "settlement.pending_at_simulation_end",
                extra={
                    "count": len(pending_settlements),
                    "total_unsettled": str(unsettled_cash),
                },
            )

        return SimulationExecutionResult(
            trade_logs=pd.DataFrame(trade_rows)
            if trade_rows
            else pd.DataFrame(
                columns=[
                    "run_id",
                    "strategy_id",
                    "symbol",
                    "timestamp",
                    "side",
                    "quantity",
                    "price",
                    "notional",
                    "fees",
                    "slippage",
                ]
            ),
            equity_curve=pd.DataFrame(equity_rows),
            per_bar_metrics=pd.DataFrame(metric_rows),
            positions=pd.DataFrame(position_rows)
            if position_rows
            else pd.DataFrame(
                columns=[
                    "run_id",
                    "strategy_id",
                    "symbol",
                    "timestamp",
                    "quantity",
                    "avg_cost",
                    "market_price",
                    "market_value",
                    "unrealized_pnl",
                    "realized_pnl",
                ]
            ),
            signal_log=pd.DataFrame(signal_rows)
            if signal_rows
            else pd.DataFrame(
                columns=[
                    "run_id",
                    "strategy_id",
                    "symbol",
                    "timestamp",
                    "direction",
                    "strength",
                    "signal_type",
                ]
            ),
            dividend_log=pd.DataFrame(dividend_rows)
            if dividend_rows
            else pd.DataFrame(
                columns=[
                    "run_id",
                    "strategy_id",
                    "symbol",
                    "timestamp",
                    "ex_date",
                    "shares_held",
                    "dividend_per_share",
                    "cash_applied",
                    "currency",
                ]
            ),
            corporate_action_log=pd.DataFrame(corporate_action_rows)
            if corporate_action_rows
            else pd.DataFrame(columns=list(_CORPORATE_ACTION_LOG_COLUMNS)),
            universe_exit_log=pd.DataFrame(
                universe_exit_rows, columns=list(_UNIVERSE_EXIT_LOG_COLUMNS)
            ),
        )

    # ------------------------------------------------------------------
    # Corporate actions
    # ------------------------------------------------------------------

    def _apply_splits_for_bar(
        self,
        *,
        run_id: UUID,
        strategy_id: str,
        timestamp: datetime,
        splits: list[CorporateAction],
        positions: dict[str, Position],
        settled_cash: Decimal,
        realized_pnl_by_symbol: dict[str, Decimal],
        prices: dict[str, float],
        close_history: dict[str, deque[float]],
        rows: list[dict[str, Any]],
    ) -> Decimal:
        """Apply this bar's splits: held shares × ratio (whole shares; the fraction is
        paid in cash at this bar's price), cost ÷ ratio, and the close history the
        volatility scalar reads expressed in post-split terms. Returns settled cash."""
        updated_settled = settled_cash
        for action in splits:
            ratio = split_ratio_of(action)
            history = close_history.get(action.symbol)
            if history:
                scaled = [close / float(ratio) for close in history]
                history.clear()
                history.extend(scaled)

            position = positions.get(action.symbol)
            if position is None or Decimal(str(position.quantity)) <= ZERO:
                continue
            price = prices.get(action.symbol)
            market_price = Decimal(str(price)) if price is not None else None
            adjustment = apply_action(
                action,
                quantity=Decimal(str(position.quantity)),
                avg_cost=Decimal(str(position.avg_cost if position.avg_cost is not None else ZERO)),
                cash_in_lieu_price=market_price,
            )
            mark = market_price if market_price is not None else adjustment.avg_cost_after
            positions[action.symbol] = Position(
                symbol=action.symbol,
                quantity=adjustment.quantity_after,
                avg_cost=adjustment.avg_cost_after,
                market_price=mark,
                market_value=adjustment.quantity_after * mark,
                unrealized_pnl=(mark - adjustment.avg_cost_after) * adjustment.quantity_after,
            )
            updated_settled += adjustment.cash_delta
            realized_pnl_by_symbol[action.symbol] = (
                realized_pnl_by_symbol.get(action.symbol, ZERO) + adjustment.realized_pnl
            )
            rows.append(
                {
                    "run_id": str(run_id),
                    "strategy_id": strategy_id,
                    "symbol": action.symbol,
                    "timestamp": timestamp,
                    "ex_date": action.effective_date,
                    "action_id": action.action_id,
                    "action_type": action.action_type.value,
                    "split_ratio": float(ratio),
                    "quantity_before": float(adjustment.quantity_before),
                    "quantity_after": float(adjustment.quantity_after),
                    "avg_cost_before": float(adjustment.avg_cost_before),
                    "avg_cost_after": float(adjustment.avg_cost_after),
                    "cash_in_lieu": float(adjustment.cash_delta),
                    "realized_pnl": float(adjustment.realized_pnl),
                }
            )
            logger.debug(
                "corporate_action.split_applied",
                extra={
                    "symbol": action.symbol,
                    "ex_date": str(action.effective_date),
                    "split_ratio": str(ratio),
                    "quantity_before": str(adjustment.quantity_before),
                    "quantity_after": str(adjustment.quantity_after),
                    "cash_in_lieu": str(adjustment.cash_delta),
                },
            )
        return updated_settled

    # ------------------------------------------------------------------
    # Settlement
    # ------------------------------------------------------------------

    def _mature_settlements(
        self,
        *,
        bar_index: int,
        settled_cash: Decimal,
        unsettled_cash: Decimal,
        pending_settlements: list[PendingSettlement],
    ) -> tuple[Decimal, Decimal, list[PendingSettlement]]:
        """Move pending settlements whose settlement_bar_index has arrived into settled cash."""
        matured = ZERO
        remaining: list[PendingSettlement] = []
        for ps in pending_settlements:
            if bar_index >= ps.settlement_bar_index:
                matured += ps.amount
                logger.debug(
                    "settlement.matured",
                    extra={
                        "fill_id": ps.fill_id,
                        "symbol": ps.symbol,
                        "amount": str(ps.amount),
                        "trade_bar_index": ps.trade_bar_index,
                        "settlement_bar_index": ps.settlement_bar_index,
                        "bar_index": bar_index,
                    },
                )
            else:
                remaining.append(ps)

        if matured > ZERO:
            new_settled = settled_cash + matured
            new_unsettled = unsettled_cash - matured
            logger.debug(
                "settlement.maturation_batch",
                extra={
                    "matured_total": str(matured),
                    "settled_cash_after": str(new_settled),
                    "unsettled_cash_after": str(new_unsettled),
                    "remaining_pending": len(remaining),
                },
            )
            return new_settled, new_unsettled, remaining

        return settled_cash, unsettled_cash, remaining

    # ------------------------------------------------------------------
    # Dividend processing
    # ------------------------------------------------------------------

    def _apply_dividends_for_bar(
        self,
        *,
        run_id: UUID,
        strategy_id: str,
        timestamp: datetime,
        dividend_events: list[DividendEvent],
        positions: dict[str, Position],
        settled_cash: Decimal,
    ) -> tuple[Decimal, list[dict[str, Any]], Decimal]:
        """Apply cash dividends to settled_cash for all eligible positions.

        Returns (updated_settled_cash, dividend_rows, total_cash_applied_this_bar).

        Only positions with quantity > 0 receive the dividend.  Dividend cash
        is added to settled_cash immediately without settlement delay.
        Multiple events for the same symbol on the same ex_date are each
        processed independently (e.g. regular + special dividend).
        """
        updated_settled = settled_cash
        total_cash_applied = ZERO
        rows: list[dict[str, Any]] = []

        for event in dividend_events:
            position = positions.get(event.symbol)
            if position is None:
                logger.debug(
                    "dividend.no_position",
                    extra={
                        "symbol": event.symbol,
                        "ex_date": str(event.ex_date),
                        "cash_per_share": str(event.cash_amount_per_share),
                    },
                )
                continue

            shares = Decimal(str(position.quantity))
            if shares <= ZERO:
                logger.debug(
                    "dividend.zero_shares",
                    extra={
                        "symbol": event.symbol,
                        "ex_date": str(event.ex_date),
                    },
                )
                continue

            cash_applied = dividend_cash(shares, event.cash_amount_per_share)
            updated_settled += cash_applied
            total_cash_applied += cash_applied

            logger.debug(
                "dividend.applied",
                extra={
                    "symbol": event.symbol,
                    "ex_date": str(event.ex_date),
                    "shares_held": str(shares),
                    "dividend_per_share": str(event.cash_amount_per_share),
                    "cash_applied": str(cash_applied),
                    "settled_cash_after": str(updated_settled),
                    "currency": event.currency,
                },
            )
            rows.append(
                {
                    "run_id": str(run_id),
                    "strategy_id": strategy_id,
                    "symbol": event.symbol,
                    "timestamp": timestamp,
                    "ex_date": event.ex_date,
                    "shares_held": float(shares),
                    "dividend_per_share": float(event.cash_amount_per_share),
                    "cash_applied": float(cash_applied),
                    "currency": event.currency,
                }
            )

        return updated_settled, rows, total_cash_applied

    # ------------------------------------------------------------------
    # Order planning and filling
    # ------------------------------------------------------------------

    def _plan_child_orders(
        self,
        *,
        order_intents: list[OrderIntent],
        execution_policy_config: ExecutionPolicyConfig | None,
        prices: dict[str, float],
    ) -> list[tuple[int, OrderIntent]]:
        pairs: list[tuple[int, OrderIntent]] = []
        for intent in order_intents:
            if execution_policy_config is None:
                pairs.append((0, intent))
            else:
                ref = prices.get(intent.symbol)
                ref_price = Decimal(str(ref)) if ref is not None else None
                pairs.extend(
                    self.simulated_execution_model.plan(
                        intent=intent,
                        config=execution_policy_config,
                        reference_price=ref_price,
                    )
                )
        return pairs

    def _evaluate_signals(
        self,
        *,
        run_id: UUID,
        strategy: Any,
        window: Any,
        context_builder: Any,
        timestamp: datetime,
        positions: dict[str, Position],
        strategy_state: dict[str, Any],
        members: frozenset[str] | None = None,
    ) -> list[Signal]:
        signals: list[Signal] = []

        for symbol in window.symbols:
            # A name outside the list in force is not asked for a signal, as on the
            # platform (StrategyEvaluationService walks the universe's members).
            if members is not None and symbol not in members:
                continue
            context = context_builder.build_from_window(
                run_id=run_id,
                strategy_id=strategy.strategy_id,
                symbol=symbol,
                timestamp=timestamp,
                window=window,
                positions=positions,
                state=strategy_state,
            )

            if context is None:
                continue

            self.lookahead_guard_service.assert_historical_only(
                symbol=symbol,
                simulation_timestamp=timestamp,
                bars=context.bars,
            )

            signal = strategy.evaluate_symbol(context)

            if signal is not None:
                signals.append(signal)

        return signals

    def _construct_orders(
        self,
        *,
        signals: list[Signal],
        positions: dict[str, Position],
        prices: dict[str, float],
        run_id: UUID,
        strategy_id: str,
        timestamp: datetime,
        recent_closes: dict[str, deque[float]] | None = None,
        capital_scale: Decimal = Decimal("1"),
        exit_symbols: list[str] | None = None,
        symbol_count: int | None = None,
    ) -> list[OrderIntent]:
        closes = (
            {s.symbol: list(recent_closes.get(s.symbol, ())) for s in signals}
            if recent_closes is not None
            else None
        )
        targets = self.position_sizer.compute_targets(
            signals=signals,
            prices=prices,
            recent_closes=closes,
            capital_scale=capital_scale,
            symbol_count=symbol_count,
        )
        # A held name that left the universe has no signal, so no target: its target
        # is zero. With no price on this bar no order is built below, and the name is
        # tried again on the next bar, as the platform skips an order it cannot price.
        for symbol in exit_symbols or ():
            targets.setdefault(symbol, 0)
        order_intents: list[OrderIntent] = []

        for symbol, target_qty in targets.items():
            current_qty = 0
            existing = positions.get(symbol)
            if existing is not None:
                current_qty = int(existing.quantity)

            delta = target_qty - current_qty
            if delta == 0:
                continue

            side = Side.BUY if delta > 0 else Side.SELL
            qty = abs(delta)
            price = prices.get(symbol)
            if price is None:
                continue

            _intent_key = (
                f"{run_id}:{strategy_id}:{symbol}:{timestamp.isoformat()}:{side.value}:{delta}"
            )
            order_intents.append(
                OrderIntent(
                    intent_id=uuid5(_INTENT_NS, _intent_key),
                    idempotency_key=f"{run_id}-{strategy_id}-{symbol}-{timestamp.isoformat()}",
                    run_id=run_id,
                    strategy_id=strategy_id,
                    timestamp=timestamp,
                    bar_timestamp=timestamp,
                    symbol=symbol,
                    side=side,
                    qty=qty,
                    notional=None,
                    order_type=OrderType.MARKET,
                    limit_price=Decimal(str(price)),
                    stop_price=None,
                    time_in_force=TimeInForce.DAY,
                    extended_hours=False,
                    client_order_id=f"{strategy_id}-{symbol}-{timestamp.isoformat()}-{side.value}",
                    metadata=None,
                )
            )

        return order_intents

    @staticmethod
    def _universe_exit_symbols(
        *,
        positions: dict[str, Position],
        members: frozenset[str],
        scheduled: dict[int, list[OrderIntent]],
    ) -> list[str]:
        """Held names that are not in the list in force, in a fixed order.

        A name with an order still waiting to fill is left out until that order is
        done: an exit can fill over several bars, and a second exit for the same
        shares would sell them twice. The platform waits in the same way while a
        broker order on the name is open.
        """
        left = sorted(
            symbol
            for symbol, position in positions.items()
            if symbol not in members and position.quantity != 0
        )
        if not left:
            return []
        waiting = {intent.symbol for intents in scheduled.values() for intent in intents}
        return [symbol for symbol in left if symbol not in waiting]

    def _simulate_fills(
        self,
        *,
        order_intents: list[Any],
        bars_at_timestamp: dict[str, Any],
        simulated_execution_service: Any,
    ) -> tuple[list[Any], list[Any]]:
        batch = simulated_execution_service.fill(
            order_intents=order_intents,
            bars_at_timestamp=bars_at_timestamp,
        )
        return batch.fills, batch.carry_forward

    @staticmethod
    def _estimate_reservation(intent: Any) -> Decimal:
        """Estimate the cash notional to reserve for a pending buy order.

        Uses intent.limit_price as the reference price.  Sell orders return zero.
        """
        side = getattr(intent, "side", None)
        side_val = getattr(side, "value", str(side)).lower() if side is not None else ""
        if side_val != "buy":
            return ZERO
        qty = intent.qty if intent.qty is not None else ZERO
        limit_price = getattr(intent, "limit_price", None)
        price = limit_price if limit_price is not None else ZERO
        return Decimal(str(qty)) * Decimal(str(price))

    def _try_reserve(
        self,
        intent: Any,
        settled_cash: Decimal,
        reserved_cash: Decimal,
    ) -> tuple[Decimal, bool]:
        """Attempt to reserve cash for a buy order.

        Returns (reserved_cash, accepted).  reserved_cash increases by the estimated
        notional on success.  Buying power is settled_cash - reserved_cash; unsettled
        proceeds cannot be reserved.  Sell orders are always accepted with no reservation.
        """
        estimated = self._estimate_reservation(intent)
        if estimated == ZERO:
            return reserved_cash, True

        buying_power = settled_cash - reserved_cash
        if estimated > buying_power:
            logger.warning(
                "reserved_cash.insufficient_buying_power",
                extra={
                    "intent_id": str(getattr(intent, "intent_id", "?")),
                    "symbol": str(getattr(intent, "symbol", "?")),
                    "estimated_notional": str(estimated),
                    "available_buying_power": str(buying_power),
                    "settled_cash": str(settled_cash),
                    "reserved_cash": str(reserved_cash),
                },
            )
            return reserved_cash, False

        new_reserved = reserved_cash + estimated
        logger.debug(
            "reserved_cash.reserved_for_order",
            extra={
                "intent_id": str(getattr(intent, "intent_id", "?")),
                "symbol": str(getattr(intent, "symbol", "?")),
                "reserved_amount": str(estimated),
                "total_reserved_cash": str(new_reserved),
                "buying_power_after": str(settled_cash - new_reserved),
            },
        )
        return new_reserved, True

    def _release_lost_intents(
        self,
        intents: list[Any],
        fills: list[Any],
        carry_forward: list[Any],
        reserved_cash: Decimal,
    ) -> Decimal:
        """Release reservation for intents that produced neither a fill nor a carry-forward."""
        covered = {getattr(f, "intent_id", None) for f in fills} | {
            getattr(cf, "intent_id", None) for cf in carry_forward
        }
        updated = reserved_cash
        for intent in intents:
            if getattr(intent, "intent_id", None) not in covered:
                released = self._estimate_reservation(intent)
                if released > ZERO:
                    updated = max(ZERO, updated - released)
                    logger.debug(
                        "reserved_cash.released_on_lost_intent",
                        extra={
                            "intent_id": str(getattr(intent, "intent_id", "?")),
                            "symbol": str(getattr(intent, "symbol", "?")),
                            "released": str(released),
                            "remaining_reserved": str(updated),
                        },
                    )
        return updated

    def _apply_fills(
        self,
        *,
        run_id: UUID,
        timestamp: datetime,
        fills: list[Any],
        positions: dict[str, Position],
        settled_cash: Decimal,
        unsettled_cash: Decimal,
        reserved_cash: Decimal,
        prices: dict[str, float],
        realized_pnl_by_symbol: dict[str, Decimal],
        settlement_bars: int = 0,
        bar_index: int = 0,
        pending_settlements: list[PendingSettlement],
    ) -> tuple[Decimal, Decimal, Decimal]:
        """Apply fills to cash and position ledgers.

        Returns (settled_cash, unsettled_cash, reserved_cash) after all fills.
        For SELL fills with settlement_bars > 0, proceeds are added to unsettled_cash
        and a PendingSettlement record is appended to pending_settlements.
        """
        updated_settled = settled_cash
        updated_unsettled = unsettled_cash
        updated_reserved = reserved_cash

        for fill in fills:
            cash_snapshot = CashSnapshot(
                snapshot_id=uuid4(),
                run_id=run_id,
                timestamp=timestamp,
                currency="USD",
                cash=updated_settled + updated_unsettled,
                buying_power=updated_settled - updated_reserved,
                reserved_cash=updated_reserved,
                settled_cash=updated_settled,
                unsettled_cash=updated_unsettled,
                equity=self._calculate_equity(
                    settled_cash=updated_settled,
                    unsettled_cash=updated_unsettled,
                    positions=positions,
                    prices=prices,
                ),
                source=OrderSource.SIMULATION,
                capital_bucket=None,
            )

            # The ledger only asks whether proceeds are delayed at all (its argument
            # keeps its old name); when they mature is counted here, in bars.
            cash_result = self.cash_ledger_service.apply_fill(
                existing_snapshot=cash_snapshot,
                fill=fill,
                settlement_days=settlement_bars,
            )

            prev_unsettled = updated_unsettled
            updated_settled = cash_result.settled_cash
            updated_unsettled = cash_result.unsettled_cash
            updated_reserved = cash_result.reserved_cash

            # For SELL fills with settlement_bars > 0, record a pending settlement.
            if fill.side == Side.SELL and settlement_bars > 0:
                new_pending_amount = updated_unsettled - prev_unsettled
                if new_pending_amount > ZERO:
                    ps = PendingSettlement(
                        fill_id=str(getattr(fill, "fill_id", uuid4())),
                        symbol=fill.symbol,
                        amount=new_pending_amount,
                        trade_bar_index=bar_index,
                        settlement_bar_index=bar_index + settlement_bars,
                        order_id=str(getattr(fill, "intent_id", "")),
                    )
                    pending_settlements.append(ps)
                    logger.debug(
                        "settlement.pending_created",
                        extra={
                            "fill_id": ps.fill_id,
                            "symbol": ps.symbol,
                            "amount": str(ps.amount),
                            "settlement_bar_index": ps.settlement_bar_index,
                            "settled_cash": str(updated_settled),
                            "unsettled_cash": str(updated_unsettled),
                            "reserved_cash": str(updated_reserved),
                            "buying_power": str(updated_settled - updated_reserved),
                        },
                    )

            market_price = Decimal(str(prices.get(fill.symbol, fill.price)))
            position_result = self.position_ledger_service.apply_fill(
                existing_position=positions.get(fill.symbol),
                fill=fill,
                market_price=market_price,
            )

            if position_result.updated_position is None:
                positions.pop(fill.symbol, None)
            else:
                positions[fill.symbol] = position_result.updated_position

            realized_pnl_by_symbol[fill.symbol] = (
                realized_pnl_by_symbol.get(fill.symbol, ZERO) + position_result.realized_pnl
            )

        return updated_settled, updated_unsettled, updated_reserved

    # ------------------------------------------------------------------
    # Row builders and helpers
    # ------------------------------------------------------------------

    def _record_metrics(
        self,
        *,
        run_id: UUID,
        strategy_id: str,
        timestamp: datetime,
        cash: Decimal,
        positions: dict[str, Position],
        prices: dict[str, float],
        bars_at_timestamp: dict[str, Any],
        signals: list[Signal],
        fills: list[Any],
        realized_pnl_by_symbol: dict[str, Decimal],
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for symbol in bars_at_timestamp:
            position = positions.get(symbol)
            position_qty = Decimal(position.quantity) if position else ZERO
            unrealized_pnl = (
                Decimal(position.unrealized_pnl)
                if position is not None and position.unrealized_pnl is not None
                else ZERO
            )
            realized_pnl = realized_pnl_by_symbol.get(symbol, ZERO)

            rows.append(
                {
                    "run_id": str(run_id),
                    "strategy_id": strategy_id,
                    "symbol": symbol,
                    "timestamp": timestamp,
                    "bar_return": 0.0,
                    "position_size": float(position_qty),
                    "unrealized_pnl": float(unrealized_pnl),
                    "realized_pnl": float(realized_pnl),
                }
            )
        return rows

    def _extract_prices(self, bars_at_timestamp: dict[str, Any]) -> dict[str, float]:
        return {symbol: float(bar.close) for symbol, bar in bars_at_timestamp.items()}

    def _mark_positions(
        self,
        *,
        positions: dict[str, Position],
        prices: dict[str, float],
    ) -> None:
        """Re-mark every held position that has a bar at this timestamp, in place.

        A position's price, value and unrealized P&L are otherwise written only when
        a fill is applied. A symbol with no bar here keeps its previous mark, so
        `position.market_price` is always the latest close seen: the price the
        valuation code falls back to when a bar is missing. Without this the fallback
        was the price at the last fill, and equity jumped for one bar every time a
        held symbol had no bar (research plan R10). The platform backtest's broker
        marks at the last close before the tick in the same way.
        """
        for symbol, position in list(positions.items()):
            price = prices.get(symbol)
            if price is None:
                continue
            mark = Decimal(str(price))
            quantity = Decimal(str(position.quantity))
            avg_cost = Decimal(str(position.avg_cost)) if position.avg_cost is not None else None
            positions[symbol] = Position(
                symbol=symbol,
                quantity=quantity,
                avg_cost=avg_cost,
                market_price=mark,
                market_value=quantity * mark,
                unrealized_pnl=(mark - avg_cost) * quantity if avg_cost is not None else None,
            )

    def _calculate_equity(
        self,
        *,
        settled_cash: Decimal,
        unsettled_cash: Decimal,
        positions: dict[str, Position],
        prices: dict[str, float],
    ) -> Decimal:
        # Total economic value includes both settled and unsettled cash.
        return (
            settled_cash
            + unsettled_cash
            + self._calculate_positions_value(positions=positions, prices=prices)
        )

    def _build_equity_row(
        self,
        *,
        run_id: UUID,
        strategy_id: str,
        timestamp: datetime,
        settled_cash: Decimal,
        unsettled_cash: Decimal,
        reserved_cash: Decimal,
        positions: dict[str, Position],
        prices: dict[str, float],
        pending_settlement_count: int = 0,
        dividend_cash_bar: Decimal = ZERO,
    ) -> dict[str, Any]:
        positions_value = self._calculate_positions_value(positions=positions, prices=prices)
        cash = settled_cash + unsettled_cash
        equity = cash + positions_value
        buying_power = settled_cash - reserved_cash

        return {
            "run_id": str(run_id),
            "strategy_id": strategy_id,
            "timestamp": timestamp,
            "equity": float(equity),
            "cash": float(cash),
            "settled_cash": float(settled_cash),
            "unsettled_cash": float(unsettled_cash),
            "reserved_cash": float(reserved_cash),
            "buying_power": float(buying_power),
            "positions_value": float(positions_value),
            "pending_settlement_count": pending_settlement_count,
            "dividend_cash_bar": float(dividend_cash_bar),
            "drawdown": 0.0,
        }

    def _calculate_positions_value(
        self,
        *,
        positions: dict[str, Position],
        prices: dict[str, float],
    ) -> Decimal:
        positions_value = ZERO
        for position in positions.values():
            price = Decimal(str(prices.get(position.symbol, position.market_price)))
            positions_value += Decimal(position.quantity) * price
        return positions_value

    def _build_trade_rows(
        self,
        *,
        fills: list[Any],
        strategy_id: str,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for fill in fills:
            rows.append(
                {
                    "run_id": str(fill.run_id),
                    "strategy_id": strategy_id,
                    "symbol": fill.symbol,
                    "timestamp": fill.timestamp,
                    "side": fill.side.value,
                    "quantity": float(fill.quantity),
                    "price": float(fill.price),
                    "notional": float(Decimal(str(fill.quantity)) * Decimal(str(fill.price))),
                    "fees": float(fill.fees or 0),
                    "slippage": 0.0,
                }
            )
        return rows

    def _build_position_rows(
        self,
        *,
        run_id: UUID,
        strategy_id: str,
        timestamp: datetime,
        positions: dict[str, Position],
        prices: dict[str, float],
        realized_pnl_by_symbol: dict[str, Decimal],
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for symbol, position in positions.items():
            market_price = Decimal(str(prices.get(symbol, position.market_price)))
            quantity = Decimal(position.quantity)
            market_value = quantity * market_price

            rows.append(
                {
                    "run_id": str(run_id),
                    "strategy_id": strategy_id,
                    "symbol": symbol,
                    "timestamp": timestamp,
                    "quantity": float(quantity),
                    "avg_cost": float(position.avg_cost or 0),
                    "market_price": float(market_price),
                    "market_value": float(market_value),
                    "unrealized_pnl": float(position.unrealized_pnl or 0),
                    "realized_pnl": float(realized_pnl_by_symbol.get(symbol, ZERO)),
                }
            )
        return rows

    def _build_signal_rows(
        self,
        *,
        run_id: UUID,
        strategy_id: str,
        timestamp: datetime,
        signals: list[Signal],
    ) -> list[dict[str, Any]]:
        rows = []
        for signal in signals:
            rows.append(
                {
                    "run_id": str(run_id),
                    "strategy_id": strategy_id,
                    "symbol": signal.symbol,
                    "timestamp": timestamp,
                    "direction": signal.direction.value,
                    "signal_type": signal.signal_type if hasattr(signal, "signal_type") else None,
                }
            )
        return rows
