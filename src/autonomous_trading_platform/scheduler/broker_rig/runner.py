"""Drive many simulated trading sessions through the real trading cycle and report.

A *session* is one trading day. A *world* is a private database plus a scripted broker
that lives for a few consecutive sessions, so what one day leaves behind (an order that
filled after the last tick, an expired remainder, a weekend, a clock change) is the next
day's starting state. Every world has its own seed; a break is reported with that seed,
the session and the tick, and ``replay_command`` prints the command that runs that world
again, exactly.

Tick times come from the platform's own market calendar, laid out the way the soak loop
lays them out: one tick at the open, then one ten seconds after every five-minute
boundary until the close. The broker opens and closes on the exchange's real calendar
(half days and holidays included), so a driver calendar that disagrees with the exchange
shows up as orders sent into a closed market.
"""

from __future__ import annotations

import hashlib
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, fields, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx

from autonomous_trading_platform.execution.clients.scripted_broker_client import (
    BrokerFaultMix,
    OrderScript,
    ScriptedBroker,
)
from autonomous_trading_platform.runtime.clock import (
    HistoricalMarketCalendar,
    MarketCalendar,
    RealMarketCalendar,
)
from autonomous_trading_platform.scheduler.broker_rig.invariants import (
    CheckerOptions,
    InvariantBreak,
    InvariantChecker,
)
from autonomous_trading_platform.scheduler.broker_rig.world import RigWorld, WorldConfig

# Session dates worth starting a world on. Consecutive sessions follow from each.
START_DATES: tuple[tuple[date, str], ...] = (
    (date(2026, 11, 3), "plain week"),
    (date(2026, 9, 15), "plain week"),
    (date(2026, 10, 30), "clocks go back over the weekend (13:30 -> 14:30 UTC open)"),
    (date(2026, 3, 6), "clocks go forward over the weekend (14:30 -> 13:30 UTC open)"),
    (date(2026, 11, 25), "Thanksgiving: closed Thursday, 13:00 close Friday"),
    (date(2026, 12, 23), "Christmas Eve 13:00 close, closed Christmas Day"),
    (date(2026, 7, 2), "Independence Day observed: closed Friday"),
    (date(2026, 9, 4), "Labor Day weekend: closed Monday"),
)

DEV_DUMP_LEDGER_CASH = Decimal("3600000")  # what the first paper day's ledger held


@dataclass(frozen=True)
class RigFaults:
    """The whole fault mix: the broker's faults plus what the runner and operator do."""

    broker: BrokerFaultMix = field(default_factory=BrokerFaultMix)
    kill_switch: float = 0.0  # per session: on before one tick, off a few ticks later
    kill_switch_mid_tick: float = 0.0  # per session: flipped on between two order POSTs
    process_death: float = 0.0  # per session: the process dies inside one tick
    late_tick: float = 0.0  # per tick: starts 70-200 s late (past the ingestion grace)
    double_tick: float = 0.0  # per tick: the same bar is run a second time
    operator_resync: float = 0.0  # per session: the ledger-resync runbook between two ticks
    start_drift: float = 0.0  # per world: ledger starts on other books, then the runbook
    inherited_book: float = 0.0  # per world: the account holds positions no strategy owns
    # Which calendar lays out the ticks: "exchange" (production), "weekday_only" (no
    # holidays or half days), "fixed_utc" (14:30-21:00 UTC all year: ignores clock changes).
    calendar: str = "exchange"

    def describe(self) -> dict[str, Any]:
        out: dict[str, Any] = dict(self.broker.enabled())
        for f in fields(self):
            value = getattr(self, f.name)
            if f.name == "broker" or value in (0.0, "exchange", False):
                continue
            out[f.name] = value
        return out


_FILLS = BrokerFaultMix(partial_fill=0.35, late_fill=0.25, straddle_fill=0.5, cancel_remainder=0.15)
_SUBMIT = BrokerFaultMix(
    reject=0.06,
    submit_5xx_landed=0.05,
    submit_5xx_lost=0.05,
    submit_timeout_landed=0.04,
    submit_timeout_lost=0.04,
    async_reject=0.03,
)
_READS = BrokerFaultMix(
    read_5xx=0.02, read_timeout=0.01, duplicate_ack=0.15, missing_quote=0.04, stale_quote=0.04
)

MIXES: dict[str, RigFaults] = {
    # A broker that behaves and an operator who does nothing: the control.
    "none": RigFaults(),
    # Only how orders fill: the Finding 20 / 23 / 25 neighbourhood.
    "fills": RigFaults(broker=_FILLS, inherited_book=0.5),
    # Only what happens on the way in: refusals, 5xx, timeouts.
    "submit": RigFaults(broker=_SUBMIT),
    # Only reads going wrong: 503s, timeouts, repeated acknowledgements, bad quotes.
    "reads": RigFaults(broker=_READS),
    # Only the operator and the process: kill switch, restarts, resyncs, late ticks.
    "operator": RigFaults(
        kill_switch=0.3,
        kill_switch_mid_tick=0.2,
        process_death=0.3,
        late_tick=0.05,
        double_tick=0.05,
        operator_resync=0.3,
        start_drift=0.3,
        inherited_book=0.5,
    ),
    # Everything at once, each at a rate a bad week on the paper account would show.
    "soak": RigFaults(
        broker=BrokerFaultMix(
            partial_fill=0.25,
            late_fill=0.15,
            straddle_fill=0.5,
            cancel_remainder=0.1,
            async_reject=0.02,
            reject=0.03,
            submit_5xx_landed=0.02,
            submit_5xx_lost=0.02,
            submit_timeout_landed=0.015,
            submit_timeout_lost=0.015,
            duplicate_ack=0.08,
            read_5xx=0.01,
            read_timeout=0.005,
            missing_quote=0.02,
            stale_quote=0.02,
        ),
        kill_switch=0.1,
        kill_switch_mid_tick=0.05,
        process_death=0.1,
        late_tick=0.02,
        double_tick=0.02,
        operator_resync=0.15,
        start_drift=0.15,
        inherited_book=0.4,
    ),
}


def parse_fault_mix(text: str) -> RigFaults:
    """``soak``, ``fills,process_death=0.5`` or ``partial_fill=1,late_fill=0.3``.

    Named mixes are taken in order (later ones override), then ``name=value`` pairs.
    """
    mix = RigFaults()
    broker_names = {f.name for f in fields(BrokerFaultMix)}
    own_names = {f.name for f in fields(RigFaults)} - {"broker"}
    for part in [p.strip() for p in text.split(",") if p.strip()]:
        if "=" not in part:
            if part not in MIXES:
                raise ValueError(f"unknown fault mix {part!r}; known: {', '.join(sorted(MIXES))}")
            mix = MIXES[part]
            continue
        name, raw = (piece.strip() for piece in part.split("=", 1))
        if name in broker_names:
            current = getattr(mix.broker, name)
            value: Any = (
                raw.lower() in {"1", "true", "yes"} if isinstance(current, bool) else float(raw)
            )
            mix = replace(mix, broker=replace(mix.broker, **{name: value}))
        elif name in own_names:
            own: dict[str, Any] = {name: raw if name == "calendar" else float(raw)}
            mix = replace(mix, **own)
        else:
            known = ", ".join(sorted(broker_names | own_names))
            raise ValueError(f"unknown fault {name!r}; known: {known}")
    return mix


@dataclass(frozen=True)
class RigRunConfig:
    seed: int = 0
    sessions: int = 4
    faults: RigFaults = field(default_factory=RigFaults)
    fault_text: str = "none"
    # Ticks run per session: the first N-2 from the open, then the last two before the
    # close. None runs every five-minute slot of the day.
    ticks_per_session: int | None = 12
    sessions_per_world: int = 2
    stop_on_first_break: bool = False
    environment: dict[str, str] = field(default_factory=dict)


@dataclass
class BreakRecord:
    seed: int
    session: int
    session_date: date
    tick: int
    at: datetime
    family: str
    code: str
    subject: str
    detail: str


@dataclass
class WorldResult:
    seed: int
    start_date: date
    note: str
    sessions: int = 0
    ticks: int = 0
    orders: int = 0
    order_posts: int = 0
    executions: int = 0
    faults: Counter[str] = field(default_factory=Counter)
    tick_errors: Counter[str] = field(default_factory=Counter)
    breaks: list[BreakRecord] = field(default_factory=list)
    max_cash_gap: Decimal = Decimal("0")
    seconds: float = 0.0


@dataclass
class RigReport:
    config: RigRunConfig
    worlds: list[WorldResult] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def sessions(self) -> int:
        return sum(w.sessions for w in self.worlds)

    @property
    def ticks(self) -> int:
        return sum(w.ticks for w in self.worlds)

    @property
    def orders(self) -> int:
        return sum(w.orders for w in self.worlds)

    @property
    def breaks(self) -> list[BreakRecord]:
        return [b for w in self.worlds for b in w.breaks]

    @property
    def faults(self) -> Counter[str]:
        total: Counter[str] = Counter()
        for world in self.worlds:
            total.update(world.faults)
        return total

    @property
    def sessions_per_minute(self) -> float:
        return self.sessions / self.seconds * 60 if self.seconds > 0 else 0.0

    def by_code(self) -> dict[str, list[BreakRecord]]:
        grouped: dict[str, list[BreakRecord]] = {}
        for item in self.breaks:
            grouped.setdefault(item.code, []).append(item)
        return grouped

    def replay_command(self, seed: int) -> str:
        ticks = "all" if self.config.ticks_per_session is None else self.config.ticks_per_session
        return (
            f"atp runtime broker-rig --replay {seed} --faults {self.config.fault_text} "
            f"--ticks-per-session {ticks} --sessions-per-world {self.config.sessions_per_world}"
        )

    def format(self, *, max_examples: int = 2) -> str:
        lines = [
            f"sessions {self.sessions}   ticks {self.ticks}   orders at broker {self.orders}   "
            f"order POSTs {sum(w.order_posts for w in self.worlds)}   "
            f"executions {sum(w.executions for w in self.worlds)}",
            f"worlds {len(self.worlds)} (seeds {self.config.seed}..{self.config.seed + max(len(self.worlds) - 1, 0)})   "
            f"{self.seconds:.1f} s   {self.sessions_per_minute:.0f} sessions/min",
            f"fault mix: {self.config.fault_text}",
        ]
        faults = self.faults
        if faults:
            lines.append(
                "faults thrown: " + ", ".join(f"{k} {v}" for k, v in sorted(faults.items()))
            )
        else:
            lines.append("faults thrown: none")
        errors: Counter[str] = Counter()
        for world in self.worlds:
            errors.update(world.tick_errors)
        if errors:
            lines.append(
                "ticks that raised: " + ", ".join(f"{k} {v}" for k, v in sorted(errors.items()))
            )
        gap = max((w.max_cash_gap for w in self.worlds), default=Decimal("0"))
        lines.append(f"largest ledger-vs-broker cash gap seen: ${gap:.2f}")
        grouped = self.by_code()
        if not grouped:
            lines.append("invariant breaks: none")
            return "\n".join(lines)
        lines.append(f"invariant breaks: {len(self.breaks)} in {len(grouped)} kinds")
        for code in sorted(grouped, key=lambda c: (grouped[c][0].family, c)):
            items = grouped[code]
            seeds = sorted({item.seed for item in items})
            lines.append(
                f"  [{items[0].family}] {code}: {len(items)} in {len(seeds)} of "
                f"{len(self.worlds)} worlds"
            )
            for item in items[:max_examples]:
                lines.append(
                    f"      seed {item.seed} session {item.session} ({item.session_date}) "
                    f"tick {item.tick} {item.at:%H:%M:%S}Z: {item.detail}"
                )
            lines.append(f"      replay: {self.replay_command(items[0].seed)}")
        return "\n".join(lines)


# ----------------------------------------------------------------------
# Calendars and tick times
# ----------------------------------------------------------------------


class _FixedUtcCalendar(HistoricalMarketCalendar):
    """Weekdays 14:30-21:00 UTC all year: a schedule that never heard of clock changes."""

    def market_open(self, value: date) -> datetime:
        return datetime(value.year, value.month, value.day, 14, 30, tzinfo=UTC)

    def market_close(self, value: date) -> datetime:
        return datetime(value.year, value.month, value.day, 21, 0, tzinfo=UTC)


def driver_calendar(name: str) -> MarketCalendar:
    if name == "exchange":
        return RealMarketCalendar()
    if name == "weekday_only":
        return HistoricalMarketCalendar()
    if name == "fixed_utc":
        return _FixedUtcCalendar()
    raise ValueError(f"unknown calendar {name!r}; known: exchange, weekday_only, fixed_utc")


def session_tick_times(calendar: MarketCalendar, day: date) -> list[datetime]:
    """The soak loop's ticks for one session: the open, then every 5-minute slot + 10 s."""
    market_open = calendar.market_open(day)
    market_close = calendar.market_close(day)
    ticks = [market_open]
    slot = market_open.replace(second=0, microsecond=0) - timedelta(minutes=market_open.minute % 5)
    slot += timedelta(minutes=5, seconds=10)
    while slot < market_close:
        ticks.append(slot)
        slot += timedelta(minutes=5)
    return ticks


def _thin(ticks: list[datetime], count: int | None) -> list[datetime]:
    if count is None or count >= len(ticks):
        return ticks
    if count <= 2:
        return ticks[:count]
    return ticks[: count - 2] + ticks[-2:]


def _trading_days(calendar: MarketCalendar, start: date, count: int) -> list[date]:
    days: list[date] = []
    day = start
    while len(days) < count:
        if calendar.is_trading_day(day):
            days.append(day)
        day += timedelta(days=1)
    return days


# ----------------------------------------------------------------------
# Running
# ----------------------------------------------------------------------


def _draw(seed: int, kind: str, *key: Any) -> float:
    text = f"{seed}|{kind}|" + "|".join(str(part) for part in key)
    return int.from_bytes(hashlib.blake2b(text.encode(), digest_size=8).digest(), "big") / 2**64


def world_config_for(
    seed: int, faults: RigFaults, environment: dict[str, str]
) -> tuple[WorldConfig, date, str]:
    start_date, note = START_DATES[int(_draw(seed, "start_date") * len(START_DATES))]
    inherited: dict[str, tuple[int, str]] = {}
    starting_cash = Decimal("100000")
    if _draw(seed, "inherited_book") < faults.inherited_book:
        # The single-strategy book the portfolio inherited (Finding 19): about $45k of it.
        inherited = {"TLT": (120, "124"), "QQQ": (170, "87"), "SPY": (300, "50")}
        starting_cash = Decimal("55000")
    ledger_cash: Decimal | None = None
    ledger_positions: dict[str, tuple[int, str]] | None = None
    if _draw(seed, "start_drift") < faults.start_drift:
        ledger_cash = DEV_DUMP_LEDGER_CASH
        ledger_positions = {"AAPL": (7, "161"), "MSFT": (3, "198")}
    config = WorldConfig(
        seed=seed,
        faults=faults.broker,
        environment=environment,
        starting_cash=starting_cash,
        inherited_positions=inherited,
        ledger_cash=ledger_cash,
        ledger_positions=ledger_positions,
        start=datetime(start_date.year, start_date.month, start_date.day, 12, 0, tzinfo=UTC),
    )
    return config, start_date, note


def run_world(
    seed: int,
    config: RigRunConfig,
    *,
    sessions: int | None = None,
    on_break: Callable[[BreakRecord], None] | None = None,
) -> WorldResult:
    faults = config.faults
    world_config, start_date, note = world_config_for(seed, faults, config.environment)
    calendar = driver_calendar(faults.calendar)
    exchange = RealMarketCalendar()
    days = _trading_days(calendar, start_date, sessions or config.sessions_per_world)
    result = WorldResult(seed=seed, start_date=start_date, note=note)
    started = time.perf_counter()

    with RigWorld(world_config) as world:
        checker = InvariantChecker(world, CheckerOptions())
        broker = world.broker
        broker.market_open = False
        if world_config.ledger_cash is not None or world_config.inherited_positions:
            # A new account, or books known to be off: the runbook's resync comes first.
            world.resync_ledgers(calendar.market_open(days[0]) - timedelta(minutes=30))

        stop = False
        for session_index, day in enumerate(days):
            if stop:
                break
            result.sessions += 1
            ticks = _thin(session_tick_times(calendar, day), config.ticks_per_session)
            plan = _SessionPlan(seed, session_index, len(ticks), faults)
            market = _ExchangeDay(exchange, day)

            for position, at in enumerate(ticks):
                if _draw(seed, "late_tick", session_index, position) < faults.late_tick:
                    at += timedelta(
                        seconds=70 + int(130 * _draw(seed, "late_by", session_index, position))
                    )
                    result.faults["late_tick"] += 1
                market.catch_up(broker, at)
                broker.step_prices()
                plan.before_tick(world, position, at, result)
                outcome = world.tick(at)
                broker.on_request = None
                stop = _after_tick(
                    world, checker, outcome, result, session_index, day, config, on_break
                )
                if stop:
                    break
                if _draw(seed, "double_tick", session_index, position) < faults.double_tick:
                    result.faults["double_tick"] += 1
                    outcome = world.tick(at + timedelta(seconds=20))
                    stop = _after_tick(
                        world, checker, outcome, result, session_index, day, config, on_break
                    )
                    if stop:
                        break
            market.finish(broker)

        result.orders = len(broker.orders)
        result.order_posts = len(broker.submissions())
        result.executions = len(broker.executions)
        result.faults.update(broker.fault_counts)
        result.max_cash_gap = checker.max_cash_gap
    result.seconds = time.perf_counter() - started
    return result


def _after_tick(
    world: RigWorld,
    checker: InvariantChecker,
    outcome: Any,
    result: WorldResult,
    session_index: int,
    day: date,
    config: RigRunConfig,
    on_break: Callable[[BreakRecord], None] | None,
) -> bool:
    result.ticks += 1
    if outcome.error is not None:
        result.tick_errors[type(outcome.error).__name__] += 1
    found: list[InvariantBreak] = checker.check(outcome)
    for item in found:
        record = BreakRecord(
            seed=world.config.seed,
            session=session_index,
            session_date=day,
            tick=item.tick,
            at=item.at,
            family=item.family,
            code=item.code,
            subject=item.subject,
            detail=item.detail,
        )
        result.breaks.append(record)
        if on_break is not None:
            on_break(record)
    return bool(found) and config.stop_on_first_break


class _ExchangeDay:
    """Opens and closes the broker on the exchange's real hours for one calendar day."""

    def __init__(self, exchange: MarketCalendar, day: date) -> None:
        self._is_session = exchange.is_trading_day(day)
        self._open = exchange.market_open(day) if self._is_session else None
        self._close = exchange.market_close(day) if self._is_session else None
        self._opened = False
        self._closed = False

    def catch_up(self, broker: ScriptedBroker, at: datetime) -> None:
        if not self._is_session:
            return
        assert self._open is not None and self._close is not None
        if not self._opened and at >= self._open:
            broker.open_market(self._open)
            self._opened = True
        if self._opened and not self._closed and at >= self._close:
            broker.close_market(self._close)
            self._closed = True

    def finish(self, broker: ScriptedBroker) -> None:
        if not self._is_session:
            return
        assert self._open is not None and self._close is not None
        if not self._opened:
            broker.open_market(max(self._open, broker.now))
            self._opened = True
        if not self._closed:
            broker.close_market(max(self._close, broker.now))
            self._closed = True


class _SessionPlan:
    """What the operator and the process do in one session, drawn from the seed."""

    def __init__(self, seed: int, session_index: int, tick_count: int, faults: RigFaults) -> None:
        def pick(kind: str) -> int:
            return int(_draw(seed, kind, session_index) * max(tick_count, 1))

        def happens(kind: str, probability: float) -> bool:
            return _draw(seed, f"{kind}?", session_index) < probability

        self.kill_on = pick("kill_at") if happens("kill", faults.kill_switch) else None
        self.kill_for = 1 + int(_draw(seed, "kill_for", session_index) * 3)
        self.kill_mid = (
            pick("kill_mid_at") if happens("kill_mid", faults.kill_switch_mid_tick) else None
        )
        self.death_at = pick("death_at") if happens("death", faults.process_death) else None
        self.death_on_post = 1 + int(_draw(seed, "death_post", session_index) * 3)
        self.death_after = _draw(seed, "death_after", session_index) < 0.5
        self.resync_at = pick("resync_at") if happens("resync", faults.operator_resync) else None
        self._kill_off: int | None = None

    def before_tick(
        self, world: RigWorld, position: int, at: datetime, result: WorldResult
    ) -> None:
        if self._kill_off is not None and position >= self._kill_off:
            world.kill_switch_off()
            self._kill_off = None
        if self.resync_at == position and position > 0:
            # Mid-session, after the previous bar's orders have had time to fill: fills
            # may be open in the platform's table, which is what Finding 25 was about.
            try:
                world.resync_ledgers(at - timedelta(seconds=45))
                result.faults["operator_resync"] += 1
            except Exception as exc:  # a broker read failed under the runbook: it stops
                result.faults[f"operator_resync_failed:{type(exc).__name__}"] += 1
        if self.kill_on == position:
            world.kill_switch_on("rig: operator halt")
            result.faults["kill_switch"] += 1
            self._kill_off = position + self.kill_for

        hooks: list[Callable[[ScriptedBroker, httpx.Request], None]] = []
        if self.kill_mid == position and self._kill_off is None:
            hooks.append(_flip_kill_switch_after_first_post(world, result))
            self._kill_off = position + 1
        if self.death_at == position:
            hooks.append(_die_on_post(self.death_on_post, self.death_after, result))
        if hooks:

            def run_hooks(broker: ScriptedBroker, request: httpx.Request) -> None:
                for hook in hooks:
                    hook(broker, request)

            world.broker.on_request = run_hooks


def _is_order_post(request: httpx.Request) -> bool:
    is_order_post: bool = request.method == "POST" and request.url.path == "/v2/orders"
    return is_order_post


def _flip_kill_switch_after_first_post(
    world: RigWorld, result: WorldResult
) -> Callable[[ScriptedBroker, httpx.Request], None]:
    state = {"posts": 0, "done": False}

    def hook(_broker: ScriptedBroker, request: httpx.Request) -> None:
        if state["done"]:
            return
        if _is_order_post(request):
            state["posts"] += 1
            return
        if state["posts"] >= 1:
            # The first order of the tick is out; the operator halts before the second.
            state["done"] = True
            world.kill_switch_on("rig: operator halt between two orders")
            result.faults["kill_switch_mid_tick"] += 1

    return hook


def _die_on_post(
    nth: int, after_landing: bool, result: WorldResult
) -> Callable[[ScriptedBroker, httpx.Request], None]:
    """Kill the process on the tick's nth order: before it is sent, or after the broker
    has taken it and before the platform hears back."""
    state = {"posts": 0, "done": False}

    def hook(broker: ScriptedBroker, request: httpx.Request) -> None:
        if state["done"] or not _is_order_post(request):
            return
        state["posts"] += 1
        if state["posts"] < nth:
            return
        state["done"] = True
        fault = "death_after" if after_landing else "death_before"
        broker.script_order(OrderScript(submit_fault=fault), times=1, first=True)

    return hook


def _world_job(job: tuple[int, RigRunConfig, int]) -> WorldResult:
    seed, config, sessions = job
    return run_world(seed, config, sessions=sessions)


def run_rig(
    config: RigRunConfig,
    *,
    on_world: Callable[[WorldResult], None] | None = None,
    workers: int = 1,
) -> RigReport:
    """Run ``config.sessions`` sessions in worlds of ``sessions_per_world``.

    World ``i`` has seed ``config.seed + i``. With ``workers`` above one the worlds run
    in separate processes; each world is still exactly its seed.
    """
    report = RigReport(config=config)
    started = time.perf_counter()
    per_world = max(config.sessions_per_world, 1)
    jobs: list[tuple[int, RigRunConfig, int]] = []
    remaining = config.sessions
    seed = config.seed
    while remaining > 0:
        jobs.append((seed, config, min(per_world, remaining)))
        remaining -= per_world
        seed += 1

    def collect(result: WorldResult) -> bool:
        report.worlds.append(result)
        if on_world is not None:
            on_world(result)
        return bool(config.stop_on_first_break and result.breaks)

    if workers <= 1 or len(jobs) <= 1:
        for job in jobs:
            if collect(_world_job(job)):
                break
    else:
        import multiprocessing  # noqa: PLC0415
        from concurrent.futures import ProcessPoolExecutor  # noqa: PLC0415

        context = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=workers, mp_context=context) as pool:
            for result in pool.map(_world_job, jobs):
                if collect(result):
                    pool.shutdown(cancel_futures=True)
                    break
    report.seconds = time.perf_counter() - started
    return report
