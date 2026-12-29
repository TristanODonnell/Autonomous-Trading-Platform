"""The soak findings as named replay cases.

Each paper-account finding from ``docs/roadmaps/pre-launch-deployment-plan.md`` that
involves the broker, the ledgers or the safety layer is written here as the smallest
world that reproduces the conditions of that day. A scenario runs the real trading
cycle, checks the invariants after every tick and says whether any break in its
``watch`` list appeared: if so, the finding is back.

Findings about the data pipeline, the EOD chain or research hand-offs have no broker
in them; ``NOT_MODELLED`` says why for each.

``sabotage`` lets a test put a fixed bug back (a patch active for the scenario's world
only) to prove the scenario goes red on it. Nothing here reverts a fix by itself.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager, ExitStack
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from autonomous_trading_platform.execution.clients.scripted_broker_client import (
    IN_SUBMIT_ANSWER,
    NEXT_TICK,
    BrokerFaultMix,
    Execution,
    OrderScript,
)
from autonomous_trading_platform.scheduler.broker_rig.invariants import (
    CheckerOptions,
    InvariantBreak,
    InvariantChecker,
)
from autonomous_trading_platform.scheduler.broker_rig.world import (
    UNATTRIBUTED,
    RigWorld,
    WorldConfig,
)

# Tuesday 2026-11-03, 09:30 ET: the week the multi-strategy portfolio first traded.
OPEN = datetime(2026, 11, 3, 14, 30, tzinfo=UTC)
CLOSE = datetime(2026, 11, 3, 21, 0, tzinfo=UTC)

Sabotage = Callable[[RigWorld], AbstractContextManager[object]]
Plan = Mapping[int, Mapping[str, Sequence[tuple[str, str]]]]


def tick_time(index: int) -> datetime:
    """The soak loop's slots: the open, then every five minutes plus ten seconds."""
    return OPEN if index == 0 else OPEN + timedelta(minutes=5 * index, seconds=10)


@dataclass
class ScenarioResult:
    name: str
    breaks: list[InvariantBreak] = field(default_factory=list)
    ticks: int = 0
    orders: int = 0
    notes: dict[str, object] = field(default_factory=dict)

    def codes(self) -> set[str]:
        return {item.code for item in self.breaks}


@dataclass(frozen=True)
class Scenario:
    name: str
    findings: tuple[str, ...]
    summary: str
    watch: tuple[str, ...]
    run: Callable[..., ScenarioResult]
    # A defect that is open on this branch (with its backlog label, or "new"): the
    # scenario is expected to be caught until it is fixed.
    open_defect: str | None = None

    def caught(self, result: ScenarioResult) -> list[InvariantBreak]:
        return [item for item in result.breaks if item.code in self.watch]


class _Stage:
    """A world plus a checker, on the 2026-11-03 session, ticked by index."""

    def __init__(
        self,
        name: str,
        config: WorldConfig,
        *,
        plan: Plan | None = None,
        sabotage: Sequence[Sabotage] = (),
        options: CheckerOptions | None = None,
    ) -> None:
        self.result = ScenarioResult(name=name)
        self._config = config
        self._plan = plan or {}
        self._sabotage = sabotage
        self._options = options or CheckerOptions()
        self._stack = ExitStack()
        self.world: RigWorld
        self.checker: InvariantChecker

    def __enter__(self) -> _Stage:
        self.world = self._stack.enter_context(RigWorld(self._config))
        for sabotage in self._sabotage:
            self._stack.enter_context(sabotage(self.world))
        self.world.signal_plan = self._signals
        self.checker = InvariantChecker(self.world, self._options)
        self.world.broker.open_market(OPEN)
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.result.orders = len(self.world.broker.orders)
        self._stack.close()

    def _signals(self, strategy_id: str, bar_timestamp: datetime) -> Sequence[tuple[str, str]]:
        index = int((bar_timestamp - OPEN).total_seconds() // 300)
        return self._plan.get(index, {}).get(strategy_id, ())

    def tick(self, index: int, *, at: datetime | None = None) -> list[InvariantBreak]:
        outcome = self.world.tick(at or tick_time(index))
        found = self.checker.check(outcome)
        self.result.breaks.extend(found)
        self.result.ticks += 1
        return found


def _config(**overrides: object) -> WorldConfig:
    base: dict[str, object] = {
        "seed": 0,
        "start": OPEN - timedelta(hours=2),
        "entry_rate": 0.0,
        "exit_rate": 0.0,
    }
    base.update(overrides)
    return WorldConfig(**base)  # type: ignore[arg-type]


# ----------------------------------------------------------------------
# Finding 7: shadow mode was on
# ----------------------------------------------------------------------


def finding_07_shadow_mode(
    sabotage: Sequence[Sabotage] = (), *, shadow: bool = False
) -> ScenarioResult:
    """A BUY decision must end as an order at the broker or as a recorded refusal.

    On Box A, ``SHADOW_MODE_ENABLED`` was unset (default true): every tick completed and
    nothing ever reached Alpaca. Run with ``shadow=True`` the scenario shows the rig
    reporting exactly that (an intent with no outcome and no order at the broker).
    """
    config = _config(environment={"SHADOW_MODE_ENABLED": "true" if shadow else "false"})
    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    with _Stage("finding_07_shadow_mode", config, plan=plan, sabotage=sabotage) as stage:
        stage.tick(0)
        stage.tick(1)
        stage.result.notes["orders_at_broker"] = len(stage.world.broker.orders)
    return stage.result


# ----------------------------------------------------------------------
# Findings 8 and 11: one refused order must not take the tick down
# ----------------------------------------------------------------------


def finding_08_throttle_rejection(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """Three BUYs in one bar under ``MAX_ORDERS_PER_BAR=2``: two go out, one is refused
    on record, the tick completes (it used to end ``cycle_failed`` with none sent)."""
    config = _config(environment={"MAX_ORDERS_PER_BAR": "2"})
    plan = {0: {"rig_momentum": [("SPY", "buy"), ("QQQ", "buy"), ("TLT", "buy")]}}
    with _Stage("finding_08_throttle_rejection", config, plan=plan, sabotage=sabotage) as stage:
        stage.tick(0)
        stage.tick(1)
        stage.result.notes["orders_at_broker"] = len(stage.world.broker.orders)
        if len(stage.world.broker.orders) != 2:
            stage.result.breaks.append(
                InvariantBreak(
                    "nothing_skipped",
                    "allowed_orders_not_sent",
                    "tick0",
                    f"{len(stage.world.broker.orders)} orders reached the broker; the cap allows 2",
                    0,
                    tick_time(0),
                )
            )
    return stage.result


def finding_11_broker_refusal(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The broker refuses one order of three with a 403: the other two still go out
    and the tick completes (an Alpaca 403 used to fail the whole tick)."""
    plan = {0: {"rig_momentum": [("SPY", "buy"), ("QQQ", "buy"), ("TLT", "buy")]}}
    with _Stage("finding_11_broker_refusal", _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(OrderScript(submit_fault="reject"), symbol="QQQ")
        stage.tick(0)
        stage.tick(1)
        accepted = len(stage.world.broker.orders)
        stage.result.notes["orders_at_broker"] = accepted
        if accepted != 2:
            stage.result.breaks.append(
                InvariantBreak(
                    "nothing_skipped",
                    "allowed_orders_not_sent",
                    "tick0",
                    f"{accepted} orders reached the broker; two of the three were acceptable",
                    0,
                    tick_time(0),
                )
            )
    return stage.result


# ----------------------------------------------------------------------
# Findings 9 and 12: the caps hold against the account, not a lagging ledger
# ----------------------------------------------------------------------


def finding_12_caps_against_live_account(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """Buys whose fills land after the tick has moved on, bar after bar, under a small
    gross cap: the cap must hold at the broker (it was checked against a ledger one
    tick behind: $112.5k gross on a $100k cap)."""
    config = _config(
        environment={"MAX_GROSS_EXPOSURE": "20000", "MAX_SYMBOL_EXPOSURE": "20000"},
        faults=BrokerFaultMix(late_fill=1.0),
    )
    buys = [("SPY", "buy"), ("QQQ", "buy"), ("TLT", "buy"), ("AAPL", "buy"), ("MSFT", "buy")]
    plan = {
        0: {"rig_momentum": buys[:2], "rig_reversion": buys[2:4]},
        1: {"rig_momentum": buys[2:], "rig_reversion": [buys[0], buys[4]]},
        2: {"rig_momentum": [("AMD", "buy")], "rig_reversion": [("AMD", "buy"), buys[1]]},
    }
    name = "finding_12_caps_against_live_account"
    with _Stage(name, config, plan=plan, sabotage=sabotage) as stage:
        for index in range(4):
            stage.tick(index)
        stage.result.notes["gross_at_broker"] = float(stage.world.broker.gross_exposure())
    return stage.result


# ----------------------------------------------------------------------
# Finding 10 (inferred) and 18: the books and the peak a new account starts with
# ----------------------------------------------------------------------


def finding_10_dev_dump_ledger(
    sabotage: Sequence[Sabotage] = (), *, resync: bool = True
) -> ScenarioResult:
    """The ledger starts on another account's books ($3.6M of cash against a $100k
    account, as on the first paper day). The runbook's resync must leave the books equal
    to the broker; without it the rig is red from the first tick."""
    config = _config(
        ledger_cash=Decimal("3600000"),
        ledger_positions={"AAPL": (7, "161"), "MSFT": (3, "198")},
    )
    plan = {0: {"rig_momentum": [("SPY", "buy")]}, 1: {"rig_reversion": [("QQQ", "buy")]}}
    with _Stage("finding_10_dev_dump_ledger", config, plan=plan, sabotage=sabotage) as stage:
        if resync:
            stage.world.resync_ledgers(OPEN - timedelta(minutes=30))
        for index in range(3):
            stage.tick(index)
    return stage.result


def finding_18_stale_drawdown_peak(
    sabotage: Sequence[Sabotage] = (), *, reset_peak: bool = True
) -> ScenarioResult:
    """The drawdown ladder's peak is carried over from other data ($117,955 against a
    $100k account, read as 18% down). After the runbook's peak reset the ladder must
    measure this account; without it the rig flags a peak the account never reached."""
    from autonomous_trading_platform.storage.sor.repositories.core.portfolio_drawdown_governance_repository import (  # noqa: PLC0415
        PortfolioDrawdownGovernanceRepository,
    )

    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    name = "finding_18_stale_drawdown_peak"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        session = stage.world.session()
        try:
            PortfolioDrawdownGovernanceRepository(session).update(peak_equity_usd=117955.0)
            session.commit()
        finally:
            session.close()
        if reset_peak:
            stage.world.resync_ledgers(OPEN - timedelta(minutes=30))
        for index in range(2):
            stage.tick(index)
    return stage.result


# ----------------------------------------------------------------------
# Finding 13 (inferred): the last tick's fill is booked by the next session
# ----------------------------------------------------------------------


def finding_13_last_fill_of_the_day(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """An order from the last tick of the day fills after that tick's reconciliation and
    sits SUBMITTED overnight. The next session's first tick must book it once."""
    plan = {0: {"rig_momentum": [("AAPL", "buy")]}}
    name = "finding_13_last_fill_of_the_day"
    with _Stage(
        name, _config(start=CLOSE - timedelta(hours=8)), plan={}, sabotage=sabotage
    ) as stage:
        last = CLOSE - timedelta(minutes=5) + timedelta(seconds=10)
        stage.world.signal_plan = lambda strategy_id, _bar: plan[0].get(strategy_id, ())
        stage.world.broker.script_order(OrderScript(executions=(Execution(delay_seconds=45),)))
        stage.result.breaks.extend(stage.checker.check(stage.world.tick(last)))
        stage.world.signal_plan = lambda _strategy_id, _bar: ()
        stage.world.broker.close_market(CLOSE)
        next_open = OPEN + timedelta(days=1)
        stage.world.broker.open_market(next_open)
        stage.result.breaks.extend(stage.checker.check(stage.world.tick(next_open)))
        stage.result.ticks = 2
    return stage.result


# ----------------------------------------------------------------------
# Finding 19: the throttle starves exits
# ----------------------------------------------------------------------


def finding_19_exits_before_entries(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """An inherited DIA / QQQ / TLT book must get out while the active strategies want
    in, under two order slots a bar. On 2026-11-03 the slots went to the first two
    intents every bar (the members' buys) and the orphan sleeve's sells were refused 78
    times a name."""
    symbols = ("DIA", "QQQ", "TLT", "AAPL", "MSFT", "AMD", "NVDA", "META", "AMZN", "TSLA")
    config = _config(
        symbols=symbols,
        environment={"MAX_ORDERS_PER_BAR": "2"},
        starting_cash=Decimal("25000"),
        inherited_positions={"DIA": (60, "420"), "QQQ": (50, "500"), "TLT": (306, "88")},
        start_prices={"DIA": "420", "QQQ": "500", "TLT": "88"},
    )
    entries = [("AAPL", "buy"), ("MSFT", "buy"), ("AMD", "buy"), ("NVDA", "buy")]
    more = [("META", "buy"), ("AMZN", "buy"), ("TSLA", "buy")]
    plan = {
        0: {"rig_momentum": entries[:2], "rig_reversion": entries[2:]},
        1: {"rig_momentum": more[:2], "rig_reversion": more[2:]},
        2: {"rig_momentum": entries[2:], "rig_reversion": entries[:2]},
    }
    name = "finding_19_exits_before_entries"
    with _Stage(name, config, plan=plan, sabotage=sabotage) as stage:
        for index in range(4):
            stage.tick(index)
        left = {
            symbol: str(quantity)
            for symbol, quantity in stage.world.broker.position_quantities().items()
            if symbol in {"DIA", "QQQ", "TLT"}
        }
        stage.result.notes["inherited_book_left"] = left
        if left:
            stage.result.breaks.append(
                InvariantBreak(
                    "nothing_skipped",
                    "inherited_book_not_exited",
                    "orphan",
                    f"after 4 bars with 2 slots each the inherited book still holds {left}",
                    3,
                    tick_time(3),
                )
            )
    return stage.result


# ----------------------------------------------------------------------
# Finding 20: sleeves drift when a fill is applied after the next evaluation
# ----------------------------------------------------------------------


def finding_20_fill_before_evaluation(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """Momentum sells AAPL late in bar T (the fill lands after that tick's
    reconciliation); at T+1 momentum still signals the exit and mean reversion buys
    AAPL. The sold shares must leave momentum's sleeve before T+1 is evaluated, or they
    are crossed to mean reversion and the broker ends up holding fewer shares than the
    sleeves say.

    The fix has two halves (reconcile before evaluating; no crossing on a symbol with
    an open order). Either one alone keeps this scenario green; it goes red only with
    both taken out."""
    plan = {
        0: {"rig_momentum": [("AAPL", "buy")]},
        1: {"rig_momentum": [("AAPL", "sell")]},
        2: {"rig_momentum": [("AAPL", "sell")], "rig_reversion": [("AAPL", "buy")]},
    }
    name = "finding_20_fill_before_evaluation"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.tick(0)
        stage.world.broker.script_order(
            OrderScript(executions=(Execution(delay_seconds=60),)), symbol="AAPL", side="sell"
        )
        for index in range(1, 5):
            stage.tick(index)
    return stage.result


# ----------------------------------------------------------------------
# Finding 21: the ledger is off the broker and the drawdown ladder reads it
# ----------------------------------------------------------------------


def finding_21_ladder_reads_broker_equity(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The ledger says $121,007 of equity, the broker $97,215 (2026-11-03). The
    drawdown ladder must measure the broker: its peak may never exceed an equity the
    account really had. Then the runbook's resync must bring the books back to the
    broker."""
    config = _config(
        starting_cash=Decimal("97215"),
        ledger_cash=Decimal("121007"),
        environment={"INITIAL_CAPITAL": "100000"},
    )
    plan = {0: {"rig_momentum": [("SPY", "buy")]}, 3: {"rig_reversion": [("QQQ", "buy")]}}
    name = "finding_21_ladder_reads_broker_equity"
    drifted = CheckerOptions(books=False)
    with _Stage(name, config, plan=plan, sabotage=sabotage, options=drifted) as stage:
        stage.tick(0)
        stage.tick(1)
        stage.world.resync_ledgers(tick_time(2) - timedelta(seconds=60), reset_peak=False)
        stage.checker.options = CheckerOptions()
        stage.tick(2)
        stage.tick(3)
        stage.tick(4)
    return stage.result


# ----------------------------------------------------------------------
# Finding 23: a partial fill across a tick boundary left the account short
# ----------------------------------------------------------------------


def finding_23_partial_fill_across_tick(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The orphan sleeve's 306-share TLT sell fills 304 before the next tick and 2 just
    after that tick has reconciled. The tick in between sees 2 shares left in the sleeve
    and 2 in the account; a second 2-share sell left the paper account short 2 TLT."""
    config = _config(
        starting_cash=Decimal("70000"),
        inherited_positions={"TLT": (306, "88")},
        start_prices={"TLT": "88"},
    )
    name = "finding_23_partial_fill_across_tick"
    with _Stage(name, config, sabotage=sabotage) as stage:
        stage.world.broker.script_order(
            OrderScript(
                executions=(
                    Execution(delay_seconds=280, quantity=Decimal(304)),
                    # 14:35:50 on the day: forty seconds into the next tick, after its
                    # reconciliation and its evaluation.
                    Execution(delay_seconds=40, quantity=Decimal(2), anchor=NEXT_TICK),
                )
            ),
            symbol="TLT",
            side="sell",
        )
        for index in range(4):
            stage.tick(index)
        stage.result.notes["tlt_at_broker"] = str(
            stage.world.broker.position_quantities().get("TLT", Decimal(0))
        )
    return stage.result


# ----------------------------------------------------------------------
# Finding 24: the ledger resync must also bring the sleeves back
# ----------------------------------------------------------------------


def finding_24_resync_covers_sleeves(
    sabotage: Sequence[Sabotage] = (), *, sleeves: bool = True
) -> ScenarioResult:
    """The sleeves claim AMZN 8 and AAPL 4 that the account does not hold (2026-11-03).
    The resync must write the sleeves down to the account; the account-only resync of
    that day left them warning all session."""
    from autonomous_trading_platform.storage.sor.models.strategy_sleeves import (  # noqa: PLC0415
        StrategySleevePositionRow,
    )

    config = _config(symbols=("SPY", "QQQ", "TLT", "AAPL", "MSFT", "AMZN"))
    name = "finding_24_resync_covers_sleeves"
    with _Stage(name, config, sabotage=sabotage) as stage:
        session = stage.world.session()
        try:
            for strategy_id, symbol, quantity, cost in (
                ("rig_momentum", "AMZN", 8, "190"),
                (UNATTRIBUTED, "AAPL", 4, "161"),
            ):
                session.add(
                    StrategySleevePositionRow(
                        strategy_id=strategy_id,
                        symbol=symbol,
                        quantity=Decimal(quantity),
                        avg_cost=Decimal(cost),
                        updated_at=OPEN - timedelta(days=1),
                    )
                )
            session.commit()
        finally:
            session.close()
        stage.world.resync_ledgers(OPEN - timedelta(minutes=30), sleeves=sleeves)
        stage.tick(0)
        stage.tick(1)
    return stage.result


# ----------------------------------------------------------------------
# Finding 25: the resync double-counts fills still open in our table
# ----------------------------------------------------------------------


def finding_25_resync_with_open_fill(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """A 3-share AAPL buy fills a minute after its tick's reconciliation, so the tracked
    order is still SUBMITTED when the operator resyncs the ledger from the broker (which
    already holds the 3 shares). The next tick applies the open order: the ledger must
    land on the broker, not on AAPL 6 and $995 short of cash."""
    plan = {0: {"rig_momentum": [("AAPL", "buy")]}}
    name = "finding_25_resync_with_open_fill"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(
            OrderScript(executions=(Execution(delay_seconds=60),)), symbol="AAPL"
        )
        stage.tick(0)
        stage.world.resync_ledgers(tick_time(1) - timedelta(seconds=90))
        stage.tick(1)
        stage.tick(2)
    return stage.result


# ----------------------------------------------------------------------
# Defects open on this branch (the rig is red on them today)
# ----------------------------------------------------------------------


def open_5xx_where_the_order_landed(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The broker answers 504 to a submit it did accept. The platform must end up
    tracking that order (backlog [3.8 #8], fixed: it retried blind, the broker refused
    the copy, and the live order was recorded REJECTED; now it looks the order up)."""
    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    name = "open_5xx_where_the_order_landed"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(OrderScript(submit_fault="5xx_landed"), symbol="SPY")
        for index in range(3):
            stage.tick(index)
    return stage.result


def open_timeout_documented_lookup_route(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """A submit times out after the broker took the order, and the broker serves only
    Alpaca's documented lookup route (backlog [3.8 #2], fixed: the client asked a
    different one; it now asks the documented one. Which route the real paper API
    serves still needs the owner's key to settle)."""
    config = _config(faults=BrokerFaultMix(documented_lookup_route_only=True))
    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    name = "open_timeout_documented_lookup_route"
    with _Stage(name, config, plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(OrderScript(submit_fault="timeout_landed"), symbol="SPY")
        for index in range(3):
            stage.tick(index)
    return stage.result


def open_partial_fill_prices(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """One order fills in two pieces at two prices. The ledger must move by what the
    broker executed (fixed: the second piece was booked at the order's running average
    price, so cash drifted by the difference on every partial fill)."""
    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    name = "open_partial_fill_prices"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(
            OrderScript(
                executions=(
                    # In before the tick's own reconciliation looks, so the platform
                    # sees the order twice: 40% filled, then all of it.
                    Execution(delay_seconds=0.2, fraction=Decimal("0.4")),
                    Execution(delay_seconds=90, fraction=Decimal(1), price_offset_bps=Decimal(40)),
                )
            ),
            symbol="SPY",
        )
        for index in range(3):
            stage.tick(index)
    return stage.result


def submit_answer_already_partly_filled(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The broker's answer to the submit already says ``partially_filled``: 40% of the
    order filled before the answer left. Those shares must be booked like any other
    fill (replay finding 3: the tracked order started from the answer's filled quantity
    while the submit step booked a fill only when the answer said ``filled``, so the
    first piece was never booked and the books stayed short of the broker by it)."""
    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    name = "submit_answer_already_partly_filled"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(
            OrderScript(
                executions=(
                    Execution(fraction=Decimal("0.4"), anchor=IN_SUBMIT_ANSWER),
                    Execution(delay_seconds=90, fraction=Decimal(1), price_offset_bps=Decimal(40)),
                )
            ),
            symbol="SPY",
        )
        for index in range(3):
            stage.tick(index)
        stage.result.notes["executions_at_broker"] = len(stage.world.broker.executions)
    return stage.result


def submit_answer_already_filled(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The broker's answer to the submit says ``filled``. The fill is booked once, by
    the submit step, and reconciliation does not book it again."""
    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    name = "submit_answer_already_filled"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(
            OrderScript(executions=(Execution(anchor=IN_SUBMIT_ANSWER),)), symbol="SPY"
        )
        for index in range(3):
            stage.tick(index)
        stage.result.notes["executions_at_broker"] = len(stage.world.broker.executions)
    return stage.result


def fill_reported_without_a_price(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The first read of a filled order says ``filled``, the quantity, and no average
    price. Without a price there is no fill to book; the order must stay open and be
    booked when the price is there (it used to be closed as FILLED with the broker's
    quantity recorded and nothing booked, for good)."""
    plan = {
        0: {"rig_momentum": [("SPY", "buy")]},
        1: {"rig_reversion": [("QQQ", "buy")]},
    }
    name = "fill_reported_without_a_price"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(OrderScript(reads_without_price=1), symbol="SPY")
        for index in range(3):
            stage.tick(index)
        stage.result.notes["reads_without_price"] = stage.world.broker.fault_counts.get(
            "read_without_price", 0
        )
        stage.result.notes["order_posts"] = _order_posts_by_tick(stage)
    return stage.result


def ledger_update_fails_once_in_reconciliation(
    sabotage: Sequence[Sabotage] = (),
) -> ScenarioResult:
    """Reconciliation sees an order filled, saves the fill, and the ledger update for
    it raises once (a database error, a ledger rule). The fill must still reach the
    books, once (it used to be saved, logged as one warning and never applied: cash
    and positions stayed wrong and the platform went on trading on them)."""
    plan = {
        0: {"rig_momentum": [("SPY", "buy")]},
        1: {"rig_reversion": [("QQQ", "buy")]},
    }
    name = "ledger_update_fails_once_in_reconciliation"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.fail_ledger_updates(1)
        for index in range(3):
            stage.tick(index)
        stage.result.notes["ledger_faults"] = list(stage.world.ledger_faults)
        stage.result.notes["order_posts"] = _order_posts_by_tick(stage)
    return stage.result


def ledger_update_fails_once_at_submit(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The broker's answer to the submit carries the fill, and the ledger update for it
    raises once. The fill must reach the books, once, and the order planned after it
    must not go out while the books are short of it."""
    plan = {
        0: {"rig_momentum": [("SPY", "buy")]},
        1: {"rig_reversion": [("QQQ", "buy")]},
    }
    name = "ledger_update_fails_once_at_submit"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(
            OrderScript(executions=(Execution(anchor=IN_SUBMIT_ANSWER),)), symbol="SPY"
        )
        stage.world.fail_ledger_updates(1)
        for index in range(3):
            stage.tick(index)
        stage.result.notes["ledger_faults"] = list(stage.world.ledger_faults)
        stage.result.notes["order_posts"] = _order_posts_by_tick(stage)
    return stage.result


def ledger_update_fails_after_writing(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The ledger update for a fill writes positions and cash inside its transaction
    and then raises. Nothing half-written may be kept, and when the update is tried
    again the fill must be in the books once, not twice."""
    plan = {
        0: {"rig_momentum": [("SPY", "buy")]},
        1: {"rig_reversion": [("QQQ", "buy")]},
    }
    name = "ledger_update_fails_after_writing"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.fail_ledger_updates(1, where="after")
        for index in range(3):
            stage.tick(index)
        stage.result.notes["ledger_faults"] = list(stage.world.ledger_faults)
        stage.result.notes["order_posts"] = _order_posts_by_tick(stage)
    return stage.result


def open_two_runs_fill_in_one_tick(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """One tick books late fills of the previous bar's orders and fills of its own.
    The cash ledger must stay one chain (fixed: the tick writes two cash snapshots with
    one timestamp, an update cleared ``recorded_at``, and the next fill could chain from
    the older one)."""
    plan = {
        0: {"rig_momentum": [("SPY", "buy"), ("QQQ", "buy")]},
        1: {"rig_reversion": [("TLT", "buy"), ("AAPL", "buy")]},
        2: {"rig_momentum": [("MSFT", "buy")]},
    }
    name = "open_two_runs_fill_in_one_tick"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        late = OrderScript(executions=(Execution(delay_seconds=60),))
        stage.world.broker.script_order(late, symbol="SPY")
        stage.world.broker.script_order(late, symbol="QQQ")
        for index in range(4):
            stage.tick(index)
    return stage.result


def open_freeze_does_not_stop_orders(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """Reconciliation fails (the broker does not answer an order read), the cycle calls
    ``freeze_trading``, and the next tick must not send orders until someone resets it
    (fixed: the freeze service only printed and ``is_trading_frozen`` was always False;
    the freeze is now stored and read by the cycle's gates)."""
    plan = {
        0: {"rig_momentum": [("SPY", "buy")]},
        1: {"rig_reversion": [("QQQ", "buy")]},
        2: {"rig_momentum": [("TLT", "buy")]},
    }
    name = "open_freeze_does_not_stop_orders"
    options = CheckerOptions(tick_failures_are_breaks=False)
    with _Stage(name, _config(), plan=plan, sabotage=sabotage, options=options) as stage:
        stage.world.broker.script_order(
            OrderScript(executions=(Execution(delay_seconds=60),)), symbol="SPY"
        )
        stage.tick(0)
        failing = {"left": 1}

        def fail_order_read(broker: object, request: object) -> None:
            path = getattr(getattr(request, "url", None), "path", "")
            if failing["left"] and path.startswith("/v2/orders/"):
                failing["left"] -= 1
                raise _read_failure(request)

        stage.world.broker.on_request = fail_order_read
        stage.tick(1)
        stage.world.broker.on_request = None
        stage.tick(2)
        stage.result.notes["freeze_calls"] = len(stage.world.freeze_calls)
        stage.result.notes["order_posts"] = _order_posts_by_tick(stage)
    return stage.result


def freeze_reset_by_the_operator(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """Trading freezes on a failed reconciliation while an order is working. Nothing is
    sent while frozen; after the operator's reset the platform trades again and its
    books say what the broker did in the meantime."""
    plan = {
        0: {"rig_momentum": [("SPY", "buy")]},
        1: {"rig_reversion": [("QQQ", "buy")]},
        2: {"rig_momentum": [("TLT", "buy")]},
        3: {"rig_reversion": [("AAPL", "buy")]},
    }
    name = "freeze_reset_by_the_operator"
    options = CheckerOptions(tick_failures_are_breaks=False)
    with _Stage(name, _config(), plan=plan, sabotage=sabotage, options=options) as stage:
        # Fills while the platform is frozen (between ticks 1 and 2).
        stage.world.broker.script_order(
            OrderScript(executions=(Execution(delay_seconds=400),)), symbol="SPY"
        )
        stage.tick(0)
        failing = {"left": 1}

        def fail_order_read(broker: object, request: object) -> None:
            path = getattr(getattr(request, "url", None), "path", "")
            if failing["left"] and path.startswith("/v2/orders/"):
                failing["left"] -= 1
                raise _read_failure(request)

        stage.world.broker.on_request = fail_order_read
        stage.tick(1)
        stage.world.broker.on_request = None
        stage.tick(2)
        stage.result.notes["frozen_before_reset"] = bool(stage.world.freeze_calls)
        stage.world.clear_freeze()
        stage.tick(3)
        stage.tick(4)
        stage.result.notes["order_posts"] = _order_posts_by_tick(stage)
    return stage.result


def _order_posts_by_tick(stage: _Stage) -> dict[int, int]:
    posts: dict[int, int] = {}
    for record in stage.world.broker.requests:
        if record.method == "POST" and record.path == "/v2/orders":
            posts[record.tick_index] = posts.get(record.tick_index, 0) + 1
    return posts


def open_kill_switch_between_orders(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The operator hits the kill switch while a tick is sending its orders. No order
    may be sent after it (fixed: the switch was read between steps, not between
    orders; it is now read again right before each order goes out)."""
    plan = {0: {"rig_momentum": [("SPY", "buy"), ("QQQ", "buy"), ("TLT", "buy")]}}
    name = "open_kill_switch_between_orders"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        state = {"posts": 0, "done": False}

        def halt_after_first_order(broker: object, request: object) -> None:
            if state["done"]:
                return
            if getattr(request, "method", "") == "POST":
                state["posts"] += 1
            elif state["posts"] >= 1:
                # The first order is out and the platform is pricing the second: the
                # halt lands here, before the second order is sent.
                state["done"] = True
                stage.world.kill_switch_on("operator halt between two orders")

        stage.world.broker.on_request = halt_after_first_order
        stage.tick(0)
        stage.world.broker.on_request = None
        stage.tick(1)
        stage.result.notes["orders_at_broker"] = len(stage.world.broker.orders)
    return stage.result


def kill_switch_during_a_submit_retry(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The broker answers 503 to a submit it did not take; while the platform is looking
    the order up before trying again, the operator hits the kill switch. The second
    try must not go out (found by the soak, seed 40: the controls were read before the
    order's first try only, and the retry was sent with the switch on)."""
    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    name = "kill_switch_during_a_submit_retry"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(OrderScript(submit_fault="5xx_lost"), symbol="SPY")
        state = {"posts": 0, "done": False}

        def halt_during_the_lookup(broker: object, request: object) -> None:
            if state["done"]:
                return
            if getattr(request, "method", "") == "POST":
                state["posts"] += 1
            elif state["posts"] >= 1:
                state["done"] = True
                stage.world.kill_switch_on("operator halt while a submit is being retried")

        stage.world.broker.on_request = halt_during_the_lookup
        stage.tick(0)
        stage.world.broker.on_request = None
        stage.tick(1)
        stage.world.kill_switch_off("operator resumes")
        stage.tick(2)
        stage.result.notes["orders_at_broker"] = len(stage.world.broker.orders)
        stage.result.notes["order_posts"] = _order_posts_by_tick(stage)
    return stage.result


def open_kill_switch_with_an_order_working(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The operator hits the kill switch while an order is still working at the broker.
    What the platform says about that order must be true (fixed: it marked its
    ``broker_orders`` row canceled and reported a cancelled-order count, but sent no
    cancel, and the order filled anyway. Now the halt sends the cancel and the row
    says what the broker answered)."""
    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    name = "open_kill_switch_with_an_order_working"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(
            OrderScript(executions=(Execution(delay_seconds=200),)), symbol="SPY"
        )
        stage.tick(0)
        stage.world.kill_switch_on("operator halt with an order working")
        stage.tick(1)
        stage.world.kill_switch_off()
        stage.tick(2)
        _note_orders(stage)
    return stage.result


def kill_switch_without_broker_access(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The halt comes from a process with no broker access (the API without broker
    keys, or the platform tripping its own switch). The scheduler's next tick, itself
    halted, must send the cancel and record the broker's answer."""
    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    name = "kill_switch_without_broker_access"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(
            # Would fill between the second and the third tick if nobody cancelled it.
            OrderScript(executions=(Execution(delay_seconds=400),)),
            symbol="SPY",
        )
        stage.tick(0)
        stage.world.kill_switch_on("halt from a process with no broker", broker_access=False)
        for index in (1, 2):
            stage.tick(index)
        stage.world.kill_switch_off()
        stage.tick(3)
        _note_orders(stage)
    return stage.result


def kill_switch_order_filled_before_the_halt_tick(
    sabotage: Sequence[Sabotage] = (),
) -> ScenarioResult:
    """The halt has no broker access and the order fills before the scheduler's next
    tick. There is nothing left to cancel: the fill must be booked while the switch is
    still on, and the order must not be recorded as cancelled."""
    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    name = "kill_switch_order_filled_before_the_halt_tick"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(
            OrderScript(executions=(Execution(delay_seconds=200),)), symbol="SPY"
        )
        stage.tick(0)
        stage.world.kill_switch_on(
            "halt, the order fills before the next tick", broker_access=False
        )
        for index in (1, 2):
            stage.tick(index)
        _note_orders(stage)
    return stage.result


def _note_orders(stage: _Stage) -> None:
    broker = stage.world.broker
    stage.result.notes["cancel_requests"] = sum(
        1 for request in broker.requests if request.method == "DELETE"
    )
    stage.result.notes["broker_statuses"] = sorted(order.status for order in broker.orders.values())
    stage.result.notes["filled_at_broker"] = str(
        sum((order.filled_quantity for order in broker.orders.values()), Decimal(0))
    )


def open_process_death_after_submit(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The process dies after the broker took an order and before the platform recorded
    it. After the restart the platform must find that order (it has the client order id
    in ``order_intents``). Fixed: nothing looked, and its fill was never booked. Now the
    order is written down as sent-and-unanswered before it is sent, and reconciliation
    finds it by its client order id."""
    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    name = "open_process_death_after_submit"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(OrderScript(submit_fault="death_after"), symbol="SPY")
        for index in range(3):
            stage.tick(index)
    return stage.result


def process_death_before_submit(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The process dies after the order is written down and before it reaches the
    broker. After the restart the platform must not treat the order as live for ever:
    the broker does not have it, so its row is closed and the symbol trades again."""
    plan = {
        0: {"rig_momentum": [("SPY", "buy")]},
        2: {"rig_momentum": [("SPY", "buy")]},
    }
    name = "process_death_before_submit"
    with _Stage(name, _config(), plan=plan, sabotage=sabotage) as stage:
        stage.world.broker.script_order(OrderScript(submit_fault="death_before"), symbol="SPY")
        for index in range(4):
            stage.tick(index)
        stage.result.notes["orders_at_broker"] = len(stage.world.broker.orders)
    return stage.result


def open_equity_read_failure_moves_the_peak(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """The ledger has drifted ($121k against a $97k account) and one account read times
    out. The drawdown guard must not take the ledger's number for the account's (fixed:
    it fell back to the ledger for that tick and its peak, which only ratchets up,
    kept the $121k; now that tick is skipped)."""
    config = _config(starting_cash=Decimal("97215"), ledger_cash=Decimal("121007"))
    name = "open_equity_read_failure_moves_the_peak"
    options = CheckerOptions(books=False)
    with _Stage(name, config, sabotage=sabotage, options=options) as stage:
        stage.tick(0)
        failing = {"left": 1}

        def fail_account_read(broker: object, request: object) -> None:
            path = getattr(getattr(request, "url", None), "path", "")
            if failing["left"] and path == "/v2/account":
                failing["left"] -= 1
                raise _read_failure(request)

        stage.world.broker.on_request = fail_account_read
        stage.tick(1)
        stage.world.broker.on_request = None
        stage.tick(2)
    return stage.result


# ----------------------------------------------------------------------
# An order whose state at the broker is not known
# ----------------------------------------------------------------------


def _lookups_down(switch: dict[str, bool]) -> Callable[[object, object], None]:
    """Fail every client-order-id lookup while ``switch["on"]`` is true."""

    def fail_lookup(broker: object, request: object) -> None:
        path = getattr(getattr(request, "url", None), "path", "")
        if switch["on"] and path == "/v2/orders:by_client_order_id":
            raise _read_failure(request)

    return fail_lookup


def unknown_order_state_found_next_tick(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """A submit times out after the broker took the order, and the lookup that should
    settle it fails too: the platform does not know whether the order is live. It must
    not book it rejected, must not send it again, and must find it and book its fill
    once the broker answers."""
    plan = {
        0: {"rig_momentum": [("SPY", "buy")]},
        1: {"rig_momentum": [("SPY", "buy")]},
    }
    name = "unknown_order_state_found_next_tick"
    options = CheckerOptions(tick_failures_are_breaks=False)
    with _Stage(name, _config(), plan=plan, sabotage=sabotage, options=options) as stage:
        stage.world.broker.script_order(
            OrderScript(submit_fault="timeout_landed", executions=(Execution(delay_seconds=60),)),
            symbol="SPY",
        )
        down = {"on": True}
        stage.world.broker.on_request = _lookups_down(down)
        stage.tick(0)
        down["on"] = False
        for index in (1, 2):
            stage.tick(index)
        stage.world.broker.on_request = None
        stage.result.notes["orders_at_broker"] = len(stage.world.broker.orders)
        stage.result.notes["spy_at_broker"] = str(
            stage.world.broker.position_quantities().get("SPY", Decimal(0))
        )
    return stage.result


def unknown_order_state_never_landed(sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    """A submit times out before the broker took the order and the lookup fails too.
    Once the broker answers that it has no such order, the platform closes it as
    rejected, and the next decision on the symbol goes out as a new order."""
    plan = {
        0: {"rig_momentum": [("SPY", "buy")]},
        2: {"rig_momentum": [("SPY", "buy")]},
    }
    name = "unknown_order_state_never_landed"
    options = CheckerOptions(tick_failures_are_breaks=False)
    with _Stage(name, _config(), plan=plan, sabotage=sabotage, options=options) as stage:
        stage.world.broker.script_order(OrderScript(submit_fault="timeout_lost"), symbol="SPY")
        down = {"on": True}
        stage.world.broker.on_request = _lookups_down(down)
        stage.tick(0)
        down["on"] = False
        for index in (1, 2, 3):
            stage.tick(index)
        stage.world.broker.on_request = None
        stage.result.notes["orders_at_broker"] = len(stage.world.broker.orders)
    return stage.result


def _read_failure(request: object) -> Exception:
    import httpx  # noqa: PLC0415

    error: Exception = httpx.ReadTimeout("scripted read timeout", request=request)  # type: ignore[arg-type]
    return error


_BOOKS = (
    "cash_ledger_differs_from_broker",
    "position_ledger_differs_from_broker",
    "sleeves_differ_from_broker",
)

SCENARIOS: dict[str, Scenario] = {
    s.name: s
    for s in (
        Scenario(
            "finding_07_shadow_mode",
            ("7",),
            "a decision ends as a broker order or a recorded refusal (shadow mode off)",
            ("intent_without_outcome", "tick_failed"),
            finding_07_shadow_mode,
        ),
        Scenario(
            "finding_08_throttle_rejection",
            ("8",),
            "a throttled intent is refused on record; the tick and the allowed orders go on",
            ("tick_failed", "allowed_orders_not_sent", "intent_without_outcome"),
            finding_08_throttle_rejection,
        ),
        Scenario(
            "finding_11_broker_refusal",
            ("11",),
            "one 403 from the broker does not fail the tick or the other orders",
            ("tick_failed", "allowed_orders_not_sent", "intent_without_outcome"),
            finding_11_broker_refusal,
        ),
        Scenario(
            "finding_12_caps_against_live_account",
            ("9", "12"),
            "the gross and symbol caps hold at the broker while fills arrive late",
            ("gross_exposure_over_cap_after_buy", "symbol_exposure_over_cap_after_buy"),
            finding_12_caps_against_live_account,
        ),
        Scenario(
            "finding_10_dev_dump_ledger",
            ("10 (inferred)",),
            "a ledger that starts on other books equals the broker after the runbook resync",
            _BOOKS,
            finding_10_dev_dump_ledger,
        ),
        Scenario(
            "finding_13_last_fill_of_the_day",
            ("13 (inferred)",),
            "a fill after the day's last reconciliation is booked once by the next session",
            (*_BOOKS, "fill_never_booked", "fill_booked_twice"),
            finding_13_last_fill_of_the_day,
        ),
        Scenario(
            "finding_18_stale_drawdown_peak",
            ("18",),
            "after the peak reset the drawdown ladder measures this account",
            ("drawdown_peak_above_any_real_equity",),
            finding_18_stale_drawdown_peak,
        ),
        Scenario(
            "finding_19_exits_before_entries",
            ("19",),
            "exits take the order slots before entries; the inherited book gets out",
            ("exit_refused_while_entry_sent", "inherited_book_not_exited"),
            finding_19_exits_before_entries,
        ),
        Scenario(
            "finding_20_fill_before_evaluation",
            ("20",),
            "a late fill is in the sleeve before the next bar is evaluated and crossed",
            ("sleeves_differ_from_broker", "fill_received_but_not_booked", "short_at_broker"),
            finding_20_fill_before_evaluation,
        ),
        Scenario(
            "finding_21_ladder_reads_broker_equity",
            ("21",),
            "the drawdown ladder reads broker equity; the resync brings the books back",
            ("drawdown_peak_above_any_real_equity", *_BOOKS),
            finding_21_ladder_reads_broker_equity,
        ),
        Scenario(
            "finding_23_partial_fill_across_tick",
            ("23",),
            "no second sell while the first is still filling; the account never goes short",
            ("short_at_broker", "order_stacked_on_own_open_order"),
            finding_23_partial_fill_across_tick,
        ),
        Scenario(
            "finding_24_resync_covers_sleeves",
            ("24",),
            "the ledger resync writes the sleeves down to the account as well",
            ("sleeves_differ_from_broker",),
            finding_24_resync_covers_sleeves,
        ),
        Scenario(
            "finding_25_resync_with_open_fill",
            ("25",),
            "a resync with a fill still open in our table does not double-count it",
            (*_BOOKS, "fill_booked_twice"),
            finding_25_resync_with_open_fill,
        ),
        Scenario(
            "open_5xx_where_the_order_landed",
            (),
            "a 5xx on a submit the broker accepted ends with the order tracked",
            ("live_order_recorded_as_rejected", "order_sent_again_after_broker_had_it", *_BOOKS),
            open_5xx_where_the_order_landed,
        ),
        Scenario(
            "open_timeout_documented_lookup_route",
            (),
            "a timed-out submit is found again when the broker serves the documented route",
            ("live_order_recorded_as_rejected", "broker_order_unknown_to_platform", *_BOOKS),
            open_timeout_documented_lookup_route,
        ),
        Scenario(
            "open_partial_fill_prices",
            (),
            "a two-piece fill moves the cash ledger by what the broker executed",
            ("fill_booked_at_wrong_price", "cash_ledger_differs_from_broker"),
            open_partial_fill_prices,
        ),
        Scenario(
            "open_two_runs_fill_in_one_tick",
            (),
            "fills of two ticks' orders booked in one tick keep the cash ledger one chain",
            ("cash_ledger_does_not_sum_its_own_fills", "cash_ledger_differs_from_broker"),
            open_two_runs_fill_in_one_tick,
        ),
        Scenario(
            "open_freeze_does_not_stop_orders",
            (),
            "after a reconciliation failure freezes trading, no order goes out",
            ("order_sent_after_trading_freeze",),
            open_freeze_does_not_stop_orders,
        ),
        Scenario(
            "freeze_reset_by_the_operator",
            (),
            "after the operator resets a freeze the platform trades again and its books are right",
            ("order_sent_after_trading_freeze", *_BOOKS, "fill_received_but_not_booked"),
            freeze_reset_by_the_operator,
        ),
        Scenario(
            "kill_switch_during_a_submit_retry",
            (),
            "a submit that failed is not tried again once the kill switch is on",
            ("order_sent_with_kill_switch_on",),
            kill_switch_during_a_submit_retry,
        ),
        Scenario(
            "submit_answer_already_partly_filled",
            (),
            "shares filled before the broker answered the submit are booked",
            (
                "fill_received_but_not_booked",
                "position_ledger_differs_from_broker",
                "cash_ledger_differs_from_broker",
            ),
            submit_answer_already_partly_filled,
        ),
        Scenario(
            "submit_answer_already_filled",
            (),
            "an order filled in the broker's answer to the submit is booked once",
            (
                "fill_received_but_not_booked",
                "position_ledger_differs_from_broker",
                "cash_ledger_differs_from_broker",
            ),
            submit_answer_already_filled,
        ),
        Scenario(
            "fill_reported_without_a_price",
            (),
            "a filled quantity reported without a price is booked when the price comes",
            (
                "fill_never_booked",
                "cash_ledger_differs_from_broker",
                "position_ledger_differs_from_broker",
                "sleeves_differ_from_broker",
                "fill_booked_twice",
            ),
            fill_reported_without_a_price,
        ),
        Scenario(
            "ledger_update_fails_once_in_reconciliation",
            (),
            "a fill whose ledger update failed once still reaches the books, once",
            (
                "cash_ledger_differs_from_broker",
                "position_ledger_differs_from_broker",
                "cash_ledger_does_not_sum_its_own_fills",
                "sleeves_differ_from_broker",
                "fill_booked_twice",
            ),
            ledger_update_fails_once_in_reconciliation,
        ),
        Scenario(
            "ledger_update_fails_once_at_submit",
            (),
            "a fill in the submit answer whose ledger update failed still reaches the books",
            (
                "cash_ledger_differs_from_broker",
                "position_ledger_differs_from_broker",
                "cash_ledger_does_not_sum_its_own_fills",
                "sleeves_differ_from_broker",
                "fill_booked_twice",
            ),
            ledger_update_fails_once_at_submit,
        ),
        Scenario(
            "ledger_update_fails_after_writing",
            (),
            "a ledger update that raised after writing is undone and applied once",
            (
                "cash_ledger_differs_from_broker",
                "position_ledger_differs_from_broker",
                "cash_ledger_does_not_sum_its_own_fills",
                "sleeves_differ_from_broker",
                "fill_booked_twice",
            ),
            ledger_update_fails_after_writing,
        ),
        Scenario(
            "open_kill_switch_between_orders",
            (),
            "no order is sent after the kill switch goes on, even mid-tick",
            ("order_sent_with_kill_switch_on",),
            open_kill_switch_between_orders,
        ),
        Scenario(
            "open_kill_switch_with_an_order_working",
            (),
            "an order the kill switch reports as cancelled is cancelled at the broker",
            ("order_marked_cancelled_but_not_cancelled_at_broker",),
            open_kill_switch_with_an_order_working,
        ),
        Scenario(
            "kill_switch_without_broker_access",
            (),
            "a halt made without broker access is followed by a cancel at the next tick",
            ("order_marked_cancelled_but_not_cancelled_at_broker", *_BOOKS),
            kill_switch_without_broker_access,
        ),
        Scenario(
            "kill_switch_order_filled_before_the_halt_tick",
            (),
            "an order that fills before the halt reaches it is booked while trading is halted",
            ("order_marked_cancelled_but_not_cancelled_at_broker", *_BOOKS),
            kill_switch_order_filled_before_the_halt_tick,
        ),
        Scenario(
            "open_equity_read_failure_moves_the_peak",
            (),
            "one failed account read does not hand the drawdown guard the ledger's equity",
            ("drawdown_peak_above_any_real_equity",),
            open_equity_read_failure_moves_the_peak,
        ),
        Scenario(
            "open_process_death_after_submit",
            (),
            "an order the broker took just before a crash is found after the restart",
            ("broker_order_unknown_to_platform", *_BOOKS),
            open_process_death_after_submit,
        ),
        Scenario(
            "process_death_before_submit",
            (),
            "an order written down and never sent (the process died first) is closed "
            "after the restart and its symbol trades again",
            (
                "live_order_recorded_as_rejected",
                "broker_order_unknown_to_platform",
                "order_stacked_on_own_open_order",
                *_BOOKS,
            ),
            process_death_before_submit,
        ),
        Scenario(
            "unknown_order_state_found_next_tick",
            (),
            "an order whose submit and lookup both failed is not booked rejected, not sent "
            "again, and is found and booked once the broker answers",
            (
                "live_order_recorded_as_rejected",
                "broker_order_unknown_to_platform",
                "order_sent_again_after_broker_had_it",
                "order_stacked_on_own_open_order",
                "fill_received_but_not_booked",
                *_BOOKS,
            ),
            unknown_order_state_found_next_tick,
        ),
        Scenario(
            "unknown_order_state_never_landed",
            (),
            "an order the broker never took is closed once the broker says so, and the "
            "symbol trades again",
            ("live_order_recorded_as_rejected", "intent_without_outcome", *_BOOKS),
            unknown_order_state_never_landed,
        ),
    )
}

# Findings with no broker, ledger or safety layer in them: outside what this rig drives.
NOT_MODELLED: dict[str, str] = {
    "14": "raw-bars dataset versions were one session each: Parquet versioning in the EOD "
    "chain; the rig scripts the strategy decision and never reads bars",
    "15": "the rolling_raw_bars EOD step failed after deploy: EOD chain, no broker call",
    "16": "the first month-end universe rotation proposed an empty universe: universe "
    "governance at EOD; the rig's universe is fixed",
    "17": "`atp settings set` operator CLI behaviour: no trading cycle involved",
    "22": "bench/active membership cadence (a strategy moved BENCH -> ACTIVE late): "
    "nightly portfolio review, a governance timing question, no broker interaction",
    "26": "the rolling build dropped the backfill: Parquet dataset build",
    "27": "each backfill chunk lost its last session: ingestion backfill",
    "28": "live sessions never stored the last five-minute bar: ingestion; the rig's "
    "ingestion-readiness step is the real one but it only looks at the clock",
    "29": "the Saturday re-sim's dataset pull failed without a publish index: worker box",
}


def run_scenario(name: str, sabotage: Sequence[Sabotage] = ()) -> ScenarioResult:
    return SCENARIOS[name].run(sabotage)
