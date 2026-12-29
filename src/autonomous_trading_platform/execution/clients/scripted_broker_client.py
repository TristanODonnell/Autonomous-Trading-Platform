"""Scripted stand-in for the Alpaca paper broker: the broker rig's counterparty.

``SimulatedBrokerClient`` beside this file fills every order at once and reads its cash
and positions back out of the platform's own ledger, so it can never disagree with the
books. This one is the opposite on both counts:

- ``ScriptedBroker`` keeps its **own** books (cash, positions, orders, executions) and
  never reads the platform's database, so the platform's ledgers can be compared with
  the broker's truth after every tick.
- It misbehaves the way the real broker did during the paper soak: partial fills, fills
  that land after the tick has moved on, 5xx and timeouts on submit where the order did
  or did not reach the broker, stale order snapshots, refusals, cancelled remainders,
  stale or missing quotes, read failures, orders queued while the market is closed, and
  a process death in the middle of a request.

It stands in at the same seam as the real client. ``ScriptedBrokerClient`` *is* an
``AlpacaBrokerClient``: the real request code, status handling and error mapping run
unchanged, against an in-process ``httpx.MockTransport`` that speaks Alpaca's REST shapes.
No socket is ever opened.

Every fault is switchable (``BrokerFaultMix``) and decided by a keyed hash of the seed,
not by a shared random stream, so the same seed throws the same faults at the same orders
even if the platform asks its questions in a different order. Scenarios that need one
exact behaviour (Finding 23: 304 shares now, 2 after the next tick's first
reconciliation) script it with ``ScriptedBroker.script_order``.
"""

from __future__ import annotations

import contextlib
import hashlib
import heapq
import json
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import httpx

from autonomous_trading_platform.config.broker_config_validator import ALPACA_PAPER_BASE_URL
from autonomous_trading_platform.execution.clients.alpaca_broker_client import AlpacaBrokerClient

ZERO = Decimal("0")
_CENT = Decimal("0.01")
_OPEN_STATUSES = frozenset({"accepted", "pending_new", "new", "partially_filled"})

# Marks an execution that is released at the start of the next tick (plus its delay)
# instead of a fixed number of seconds after the order was accepted.
NEXT_TICK = "next_tick"
IN_SUBMIT_ANSWER = "in_submit_answer"


class SimulatedProcessDeath(BaseException):
    """The platform process dies here (kill -9, OOM, host reboot).

    A ``BaseException`` on purpose: it passes every ``except Exception`` in the cycle the
    way a dead process would, so nothing gets to tidy up on the way out.
    """


@dataclass(frozen=True)
class BrokerFaultMix:
    """Probability of each fault, 0.0 (never) to 1.0 (always). All default to off."""

    # --- how an accepted order fills -------------------------------------------------
    partial_fill: float = 0.0  # fills in two or three executions at different prices
    late_fill: float = 0.0  # first execution lands after the tick has finished
    straddle_fill: float = 0.0  # given partial: the last piece lands inside the next tick
    cancel_remainder: float = 0.0  # given partial: the broker cancels what is left
    async_reject: float = 0.0  # accepted, then rejected by the broker a moment later
    # --- submit failures -------------------------------------------------------------
    reject: float = 0.0  # 4xx: the broker refuses the order outright
    submit_5xx_landed: float = 0.0  # 5xx, but the order DID reach the broker
    submit_5xx_lost: float = 0.0  # 5xx, and it did not
    submit_timeout_landed: float = 0.0  # read timeout after the broker took the order
    submit_timeout_lost: float = 0.0  # connect timeout: nothing reached the broker
    # --- reads -----------------------------------------------------------------------
    duplicate_ack: float = 0.0  # an order GET repeats the previous acknowledgement
    read_5xx: float = 0.0  # account / positions / order reads fail with 503
    read_timeout: float = 0.0  # ... or time out
    missing_quote: float = 0.0  # a symbol is absent from latest trades
    stale_quote: float = 0.0  # a symbol's latest trade is the previous bar's
    # --- the client-order-id lookup route --------------------------------------------
    # Alpaca's documented route is GET /v2/orders:by_client_order_id?client_order_id=...
    # and the platform asks that one since backlog [3.8 #2]; before, it asked
    # GET /v2/orders/{client_order_id}?by=client_order_id. When true the stand-in
    # answers only the documented one (which of the two a real account serves is
    # unverified, so this is a switch, not the default).
    documented_lookup_route_only: bool = False

    def enabled(self) -> dict[str, float]:
        return {
            f.name: getattr(self, f.name)
            for f in fields(self)
            if isinstance(getattr(self, f.name), float) and getattr(self, f.name) > 0
        }

    @classmethod
    def names(cls) -> list[str]:
        return [f.name for f in fields(cls) if f.type == "float"]


@dataclass(frozen=True)
class Execution:
    """One piece of a fill plan.

    ``delay_seconds`` counts from the order's acceptance, or from the start of the next
    tick when ``anchor`` is ``NEXT_TICK``. With ``anchor`` ``IN_SUBMIT_ANSWER`` the piece
    fills before the broker answers the submit, so the answer itself says
    ``partially_filled`` (or ``filled``) with a quantity and a price. ``quantity`` is in shares; ``fraction`` (of the
    order) is used when quantity is None. ``price_offset_bps`` moves the price off the
    quote so the pieces of one order fill at different prices, as they do for real.
    """

    delay_seconds: float = 0.5
    quantity: Decimal | None = None
    fraction: Decimal | None = None
    price_offset_bps: Decimal = ZERO
    anchor: str = "accept"


@dataclass(frozen=True)
class OrderScript:
    """What the broker does with one order.

    submit_fault: None | "reject" | "5xx_landed" | "5xx_lost" | "timeout_landed" |
    "timeout_lost" | "death_before" | "death_after" (process dies before / after the
    broker has taken the order).
    then: what happens to quantity the executions leave unfilled: "open" (stays open
    until the close, then expires), "cancel", "reject".
    reads_without_price: the first that many reads of the order that show a filled
    quantity come back with no ``filled_avg_price`` (a quantity the platform cannot
    book yet).
    """

    executions: tuple[Execution, ...] = (Execution(),)
    submit_fault: str | None = None
    then: str = "open"
    reject_status: int = 403
    reject_message: str = "insufficient buying power"
    reads_without_price: int = 0


FULL_FILL = OrderScript()


@dataclass
class _ScriptRule:
    script: OrderScript
    symbol: str | None
    side: str | None
    times: int | None  # None: applies to every matching order


@dataclass
class BrokerExecution:
    """One execution in the broker's own activity log (the truth the checker reads)."""

    execution_id: str
    order_id: str
    client_order_id: str
    symbol: str
    side: str
    quantity: Decimal
    price: Decimal
    at: datetime

    @property
    def cash_delta(self) -> Decimal:
        gross = self.quantity * self.price
        return -gross if self.side == "buy" else gross

    @property
    def quantity_delta(self) -> Decimal:
        return self.quantity if self.side == "buy" else -self.quantity


@dataclass
class BrokerOrderRecord:
    order_id: str
    client_order_id: str
    symbol: str
    side: str
    quantity: Decimal
    order_type: str
    time_in_force: str
    limit_price: str | None
    submitted_at: datetime
    updated_at: datetime
    status: str = "accepted"
    filled_quantity: Decimal = ZERO
    filled_notional: Decimal = ZERO
    filled_at: datetime | None = None
    reject_reason: str | None = None
    # Tick during which the order was accepted (set by the runner through begin_tick).
    tick_index: int = -1
    # The snapshot handed out last time, replayed by the duplicate-acknowledgement fault.
    last_snapshot: dict[str, Any] | None = None
    then: str = "open"
    # Orders in the same symbol that were still open when this one was accepted.
    open_in_symbol_at_accept: tuple[str, ...] = ()
    accepted_while_closed: bool = False
    # Reads still to answer with a filled quantity and no price (OrderScript).
    reads_without_price_left: int = 0

    @property
    def is_open(self) -> bool:
        return self.status in _OPEN_STATUSES

    @property
    def filled_avg_price(self) -> Decimal | None:
        if self.filled_quantity <= ZERO:
            return None
        return self.filled_notional / self.filled_quantity


@dataclass
class _Position:
    quantity: Decimal = ZERO
    avg_entry_price: Decimal = ZERO


@dataclass(order=True)
class _Event:
    at: datetime
    seq: int
    kind: str = field(compare=False)
    order_id: str = field(compare=False)
    execution: Execution | None = field(compare=False, default=None)


@dataclass
class RequestRecord:
    """One request the platform made, kept so the invariant checker can read the tick."""

    tick_index: int
    method: str
    path: str
    status: int | None  # None: no response came back (timeout or process death)
    at: datetime
    order_id: str | None = None
    client_order_id: str | None = None
    symbol: str | None = None
    fault: str | None = None


class ScriptedBroker:
    """The broker's side of the account: its books, its clock, its faults."""

    account_id = "paper"

    def __init__(
        self,
        *,
        seed: int,
        starting_cash: Decimal | str | float = Decimal("100000"),
        symbols: Sequence[str] = (),
        faults: BrokerFaultMix | None = None,
        start_prices: dict[str, Decimal | str | float] | None = None,
        now: datetime | None = None,
        request_latency_seconds: float = 0.25,
        allow_short: bool = True,
        margin_multiplier: Decimal | str = Decimal("2"),
        bar_volatility_bps: float = 15.0,
    ) -> None:
        self.seed = seed
        self.faults = faults or BrokerFaultMix()
        self.cash = Decimal(str(starting_cash))
        self.positions: dict[str, _Position] = {}
        self.orders: dict[str, BrokerOrderRecord] = {}
        self._by_client_order_id: dict[str, str] = {}
        self.executions: list[BrokerExecution] = []
        self.requests: list[RequestRecord] = []
        self.fault_counts: Counter[str] = Counter()
        self.now = now or datetime(2026, 1, 5, 14, 30, tzinfo=UTC)
        self.market_open = True
        self.tick_index = -1
        self.allow_short = allow_short
        self.margin_multiplier = Decimal(str(margin_multiplier))
        self.request_latency = timedelta(seconds=request_latency_seconds)
        self.bar_volatility_bps = bar_volatility_bps
        self._symbols = [s.upper() for s in symbols]
        self._prices: dict[str, Decimal] = {
            s.upper(): Decimal(str(p)) for s, p in (start_prices or {}).items()
        }
        for index, symbol in enumerate(self._symbols):
            self._prices.setdefault(symbol, Decimal(50 + 37 * index))
        self._previous_prices: dict[str, Decimal] = dict(self._prices)
        self._price_step = 0
        self._events: list[_Event] = []
        self._seq = 0
        self._order_seq = 0
        self._key_counts: Counter[str] = Counter()
        self._scripts: list[_ScriptRule] = []
        self._next_tick_queue: list[tuple[str, Execution]] = []
        self._queued_for_open: list[str] = []
        self._calm = 0
        # Called before a request is answered; scenarios use it to flip the kill switch
        # or kill the process at an exact point in the tick.
        self.on_request: Callable[[ScriptedBroker, httpx.Request], None] | None = None
        # The highest equity the account has ever really had (marked at every change).
        self.max_equity = self.cash

    # ------------------------------------------------------------------
    # Scripting and seeding
    # ------------------------------------------------------------------

    def script_order(
        self,
        script: OrderScript,
        *,
        symbol: str | None = None,
        side: str | None = None,
        times: int | None = 1,
        first: bool = False,
    ) -> None:
        """The next ``times`` matching orders (None: all of them) follow ``script``.

        Rules are tried in the order they were added; ``first`` puts this one in front.
        """
        rule = _ScriptRule(
            script=script, symbol=symbol.upper() if symbol else None, side=side, times=times
        )
        if first:
            self._scripts.insert(0, rule)
        else:
            self._scripts.append(rule)

    def seed_position(
        self, symbol: str, quantity: Decimal | int | str, avg_entry_price: Decimal | str | float
    ) -> None:
        """A holding the account already has (does not move cash)."""
        self.positions[symbol.upper()] = _Position(
            quantity=Decimal(str(quantity)), avg_entry_price=Decimal(str(avg_entry_price))
        )
        self._prices.setdefault(symbol.upper(), Decimal(str(avg_entry_price)))
        self._previous_prices.setdefault(symbol.upper(), Decimal(str(avg_entry_price)))
        if symbol.upper() not in self._symbols:
            self._symbols.append(symbol.upper())
        self.mark_equity()

    def set_price(self, symbol: str, price: Decimal | str | float) -> None:
        key = symbol.upper()
        self._previous_prices[key] = self._prices.get(key, Decimal(str(price)))
        self._prices[key] = Decimal(str(price))
        if key not in self._symbols:
            self._symbols.append(key)
        self.mark_equity()

    def price(self, symbol: str) -> Decimal:
        return self._prices[symbol.upper()]

    # ------------------------------------------------------------------
    # Clock (driven by the runner)
    # ------------------------------------------------------------------

    def begin_tick(self, at: datetime, tick_index: int) -> None:
        """A tick starts: catch the clock up and release executions anchored to it."""
        self.advance_to(at)
        self.tick_index = tick_index
        released, self._next_tick_queue = self._next_tick_queue, []
        for order_id, execution in released:
            self._schedule(
                "execution",
                order_id,
                self.now + timedelta(seconds=execution.delay_seconds),
                execution,
            )

    def advance_to(self, at: datetime) -> None:
        """Move the broker's clock forward, applying everything due on the way."""
        while self._events and self._events[0].at <= at:
            event = heapq.heappop(self._events)
            if event.at > self.now:
                self.now = event.at
            self._apply_event(event)
        if at > self.now:
            self.now = at

    def step_prices(self) -> None:
        """Move every symbol one bar along its seeded path."""
        self._price_step += 1
        for symbol in self._symbols:
            previous = self._prices[symbol]
            self._previous_prices[symbol] = previous
            draw = self._draw("price", symbol, self._price_step)
            move_bps = Decimal(str(round((draw * 2 - 1) * self.bar_volatility_bps, 4)))
            moved = (previous * (Decimal(1) + move_bps / Decimal(10000))).quantize(
                _CENT, rounding=ROUND_HALF_UP
            )
            self._prices[symbol] = max(moved, Decimal("1.00"))
        self.mark_equity()

    def open_market(self, at: datetime) -> None:
        """The session opens: orders queued while closed start to work."""
        self.advance_to(at)
        self.market_open = True
        queued, self._queued_for_open = self._queued_for_open, []
        for order_id in queued:
            order = self.orders[order_id]
            if order.is_open:
                self._start_working(order, self._script_for_queued(order))

    def close_market(self, at: datetime) -> None:
        """The session closes: every day order still open expires with what it filled."""
        self.advance_to(at)
        self.market_open = False
        self._events.clear()
        self._next_tick_queue.clear()
        for order in self.orders.values():
            if order.is_open:
                order.status = "expired"
                order.updated_at = self.now

    # ------------------------------------------------------------------
    # The truth the invariant checker reads (never through the faulty HTTP surface)
    # ------------------------------------------------------------------

    def position_quantities(self) -> dict[str, Decimal]:
        return {s: p.quantity for s, p in self.positions.items() if p.quantity != ZERO}

    def mark_equity(self) -> Decimal:
        equity = self.equity()
        if equity > self.max_equity:
            self.max_equity = equity
        return equity

    def equity(self) -> Decimal:
        return self.cash + sum(
            (p.quantity * self._prices[s] for s, p in self.positions.items()), ZERO
        )

    def gross_exposure(self) -> Decimal:
        return sum((abs(p.quantity) * self._prices[s] for s, p in self.positions.items()), ZERO)

    def open_orders(self) -> list[BrokerOrderRecord]:
        return [o for o in self.orders.values() if o.is_open]

    def submissions(self, tick_index: int | None = None) -> list[RequestRecord]:
        """POST /v2/orders requests (every attempt, whatever came back)."""
        return [
            r
            for r in self.requests
            if r.method == "POST"
            and r.path == "/v2/orders"
            and (tick_index is None or r.tick_index == tick_index)
        ]

    # ------------------------------------------------------------------
    # HTTP surface
    # ------------------------------------------------------------------

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.advance_to(self.now + self.request_latency)
        if self.on_request is not None:
            self.on_request(self, request)
        method = request.method.upper()
        path = request.url.path
        record = RequestRecord(
            tick_index=self.tick_index, method=method, path=path, status=None, at=self.now
        )
        self.requests.append(record)
        try:
            response = self._route(request, method, path, record)
        except _StatusFault as fault:
            response = fault.response
        except httpx.HTTPError as exc:
            record.fault = record.fault or type(exc).__name__
            raise
        record.status = response.status_code
        return response

    def _route(
        self, request: httpx.Request, method: str, path: str, record: RequestRecord
    ) -> httpx.Response:
        params = request.url.params
        if path == "/v2/orders" and method == "POST":
            return self._post_order(request, record)
        if path == "/v2/orders:by_client_order_id" and method == "GET":
            return self._get_order_by_client_id(params.get("client_order_id", ""), record)
        if path == "/v2/orders" and method == "GET":
            self._maybe_fail_read(request, "orders.list", record)
            return _json(200, [self._order_json(o) for o in self.open_orders()])
        if path.startswith("/v2/orders/"):
            key = path[len("/v2/orders/") :]
            if method == "DELETE":
                return self._cancel_order(key, record)
            if params.get("by") == "client_order_id":
                if self.faults.documented_lookup_route_only:
                    self._count("lookup_route_not_served", record)
                    return _error(404, 40410000, "order not found")
                return self._get_order_by_client_id(key, record)
            return self._get_order(request, key, record)
        if path == "/v2/account":
            self._maybe_fail_read(request, "account", record)
            return _json(200, self._account_json())
        if path == "/v2/positions":
            self._maybe_fail_read(request, "positions", record)
            return _json(200, [self._position_json(s) for s in sorted(self.position_quantities())])
        if path.startswith("/v2/positions/"):
            symbol = path[len("/v2/positions/") :].upper()
            if symbol not in self.position_quantities():
                return _error(404, 40410000, "position does not exist")
            return _json(200, self._position_json(symbol))
        if path == "/v2/stocks/trades/latest":
            return _json(200, {"trades": self._latest_trades(params.get("symbols", ""), record)})
        if path == "/v2/stocks/quotes/latest":
            return _json(200, {"quotes": self._latest_quotes(params.get("symbols", ""))})
        if path == "/v2/clock":
            return _json(200, {"timestamp": self.now.isoformat(), "is_open": self.market_open})
        return _error(404, 40410000, f"no such route: {method} {path}")

    # --- orders -------------------------------------------------------------------

    def _post_order(self, request: httpx.Request, record: RequestRecord) -> httpx.Response:
        payload = json.loads(request.content.decode() or "{}")
        symbol = str(payload.get("symbol", "")).upper()
        side = str(payload.get("side", "")).lower()
        client_order_id = str(payload.get("client_order_id") or "")
        record.symbol = symbol
        record.client_order_id = client_order_id
        try:
            quantity = Decimal(str(payload["qty"]))
        except Exception:
            return _error(422, 40010001, "qty is required")
        if quantity <= ZERO or side not in {"buy", "sell"} or symbol not in self._prices:
            return _error(422, 40010001, "invalid order")

        # Alpaca refuses a second order with a client_order_id it has already seen. This
        # is what turns a blind retry after a 5xx into "rejected" on the platform's side
        # while the first order is live.
        if client_order_id and client_order_id in self._by_client_order_id:
            self._count("duplicate_client_order_id_refused", record)
            return _error(422, 40010001, "client_order_id must be unique")

        script = self._script_for(symbol, side, quantity)
        fault = script.submit_fault
        if fault == "death_before":
            self._count("process_death_before_submit", record)
            raise SimulatedProcessDeath(f"process died before the {symbol} order was sent")
        if fault == "reject":
            self._count("reject", record)
            return _error(script.reject_status, 40310000, script.reject_message)
        if fault == "5xx_lost":
            self._count("submit_5xx_lost", record)
            return _error(503, 50310000, "service unavailable")
        if fault == "timeout_lost":
            self._count("submit_timeout_lost", record)
            raise httpx.ConnectTimeout("scripted connect timeout", request=request)

        refusal = self._natural_refusal(symbol, side, quantity)
        if refusal is not None:
            self._count("natural_refusal", record)
            return _error(403, 40310000, refusal)

        order = self._accept(payload, symbol, side, quantity, client_order_id, script)
        record.order_id = order.order_id
        if fault == "death_after":
            self._count("process_death_after_submit", record)
            raise SimulatedProcessDeath(f"process died after the broker took the {symbol} order")
        if fault == "5xx_landed":
            self._count("submit_5xx_landed", record)
            return _error(504, 50410000, "gateway timeout")
        if fault == "timeout_landed":
            self._count("submit_timeout_landed", record)
            raise httpx.ReadTimeout("scripted read timeout", request=request)
        return _json(200, self._order_json(order))

    def _natural_refusal(self, symbol: str, side: str, quantity: Decimal) -> str | None:
        held = self.positions.get(symbol, _Position()).quantity
        if side == "buy":
            if held < ZERO and quantity > -held:
                # Seen on the paper account while it was short 2 TLT (Finding 23).
                return "cannot open a long buy while a short sell order is open"
            open_buys = sum(
                (
                    (o.quantity - o.filled_quantity) * self._prices[o.symbol]
                    for o in self.open_orders()
                    if o.side == "buy"
                ),
                ZERO,
            )
            buying_power = (
                self.margin_multiplier * self.equity() - self.gross_exposure() - open_buys
            )
            if quantity * self._prices[symbol] > buying_power:
                return "insufficient buying power"
            return None
        if not self.allow_short:
            committed = sum(
                (
                    o.quantity - o.filled_quantity
                    for o in self.open_orders()
                    if o.side == "sell" and o.symbol == symbol
                ),
                ZERO,
            )
            if quantity > held - committed:
                return (
                    f"insufficient qty available for order (requested: {quantity}, "
                    f"available: {max(held - committed, ZERO)})"
                )
        return None

    def _accept(
        self,
        payload: dict[str, Any],
        symbol: str,
        side: str,
        quantity: Decimal,
        client_order_id: str,
        script: OrderScript,
    ) -> BrokerOrderRecord:
        self._order_seq += 1
        order_id = str(UUID(int=(self.seed % 2**32) << 96 | self._order_seq))
        order = BrokerOrderRecord(
            order_id=order_id,
            client_order_id=client_order_id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            order_type=str(payload.get("type", "market")),
            time_in_force=str(payload.get("time_in_force", "day")),
            limit_price=payload.get("limit_price"),
            submitted_at=self.now,
            updated_at=self.now,
            tick_index=self.tick_index,
            then=script.then,
            open_in_symbol_at_accept=tuple(
                o.order_id for o in self.orders.values() if o.is_open and o.symbol == symbol
            ),
            accepted_while_closed=not self.market_open,
            reads_without_price_left=script.reads_without_price,
        )
        self.orders[order_id] = order
        if client_order_id:
            self._by_client_order_id[client_order_id] = order_id
        if self.market_open:
            self._start_working(order, script)
        else:
            # Alpaca takes a day market order outside hours and works it at the open.
            self._count("queued_while_closed", None)
            self._queued_for_open.append(order_id)
        return order

    def _start_working(self, order: BrokerOrderRecord, script: OrderScript) -> None:
        order.then = script.then
        if script.then == "reject" and not script.executions:
            self._schedule("reject", order.order_id, self.now + timedelta(seconds=0.4))
            return
        last = self.now
        for execution in script.executions:
            if execution.anchor == NEXT_TICK:
                self._next_tick_queue.append((order.order_id, execution))
                continue
            if execution.anchor == IN_SUBMIT_ANSWER:
                self._seq += 1
                self._apply_event(
                    _Event(
                        at=self.now,
                        seq=self._seq,
                        kind="execution",
                        order_id=order.order_id,
                        execution=execution,
                    )
                )
                continue
            at = self.now + timedelta(seconds=execution.delay_seconds)
            last = max(last, at)
            self._schedule("execution", order.order_id, at, execution)
        if script.then == "cancel":
            self._schedule("cancel", order.order_id, last + timedelta(seconds=0.4))

    def _apply_event(self, event: _Event) -> None:
        order = self.orders.get(event.order_id)
        if order is None or not order.is_open:
            return
        if event.kind == "reject":
            order.status = "rejected"
            order.reject_reason = "rejected by the exchange"
            order.updated_at = event.at
            return
        if event.kind == "cancel":
            if order.quantity - order.filled_quantity > ZERO:
                order.status = "canceled"
                order.updated_at = event.at
            return
        execution = event.execution
        assert execution is not None
        remaining = order.quantity - order.filled_quantity
        quantity = execution.quantity
        if quantity is None:
            fraction = execution.fraction if execution.fraction is not None else Decimal(1)
            quantity = (order.quantity * fraction).to_integral_value(rounding=ROUND_HALF_UP)
        quantity = min(max(quantity, ZERO), remaining)
        if quantity <= ZERO:
            return
        price = (
            self._prices[order.symbol] * (Decimal(1) + execution.price_offset_bps / Decimal(10000))
        ).quantize(_CENT, rounding=ROUND_HALF_UP)
        self._book(order, quantity, price, event.at)

    def _book(
        self, order: BrokerOrderRecord, quantity: Decimal, price: Decimal, at: datetime
    ) -> None:
        execution = BrokerExecution(
            execution_id=f"exec-{len(self.executions) + 1:07d}",
            order_id=order.order_id,
            client_order_id=order.client_order_id,
            symbol=order.symbol,
            side=order.side,
            quantity=quantity,
            price=price,
            at=at,
        )
        self.executions.append(execution)
        self.cash += execution.cash_delta
        position = self.positions.setdefault(order.symbol, _Position())
        before = position.quantity
        after = before + execution.quantity_delta
        if before == ZERO or (before > ZERO) == (execution.quantity_delta > ZERO):
            # Opening or adding: weighted average entry.
            position.avg_entry_price = (
                abs(before) * position.avg_entry_price + quantity * price
            ) / abs(after)
        elif (before > ZERO) != (after > ZERO) and after != ZERO:
            position.avg_entry_price = price  # crossed through zero
        position.quantity = after
        if after == ZERO:
            del self.positions[order.symbol]
        order.filled_quantity += quantity
        order.filled_notional += quantity * price
        order.updated_at = at
        if order.filled_quantity >= order.quantity:
            order.status = "filled"
            order.filled_at = at
        else:
            order.status = "partially_filled"
        self.mark_equity()

    def _get_order(
        self, request: httpx.Request, order_id: str, record: RequestRecord
    ) -> httpx.Response:
        record.order_id = order_id
        self._maybe_fail_read(request, f"order:{order_id}", record)
        order = self.orders.get(order_id)
        if order is None:
            return _error(404, 40410000, "order not found")
        record.symbol = order.symbol
        fresh = self._order_json(order)
        if order.reads_without_price_left > 0 and order.filled_quantity > ZERO:
            order.reads_without_price_left -= 1
            self._count("read_without_price", record)
            return _json(200, {**fresh, "filled_avg_price": None})
        previous = order.last_snapshot
        if (
            previous is not None
            and previous != fresh
            and self._hit(
                self.faults.duplicate_ack, "duplicate_ack", order_id, self._bump(order_id)
            )
        ):
            # The acknowledgement the platform already had, delivered again: an older
            # snapshot of an order that has since moved on.
            self._count("duplicate_ack", record)
            return _json(200, previous)
        order.last_snapshot = fresh
        return _json(200, fresh)

    def _get_order_by_client_id(
        self, client_order_id: str, record: RequestRecord
    ) -> httpx.Response:
        record.client_order_id = client_order_id
        order_id = self._by_client_order_id.get(client_order_id)
        if order_id is None:
            return _error(404, 40410000, "order not found")
        record.order_id = order_id
        return _json(200, self._order_json(self.orders[order_id]))

    def _cancel_order(self, order_id: str, record: RequestRecord) -> httpx.Response:
        record.order_id = order_id
        order = self.orders.get(order_id)
        if order is None:
            return _error(404, 40410000, "order not found")
        if not order.is_open:
            return _error(422, 42210000, f"order is already {order.status}")
        order.status = "canceled"
        order.updated_at = self.now
        return httpx.Response(204)

    # --- quotes -------------------------------------------------------------------

    def _latest_trades(self, raw_symbols: str, record: RequestRecord) -> dict[str, Any]:
        trades: dict[str, Any] = {}
        for symbol in [s.strip().upper() for s in raw_symbols.split(",") if s.strip()]:
            if symbol not in self._prices:
                continue
            key = (symbol, self.tick_index)
            if self._hit(self.faults.missing_quote, "missing_quote", *key):
                self._count("missing_quote", record)
                continue
            if self._hit(self.faults.stale_quote, "stale_quote", *key):
                self._count("stale_quote", record)
                trades[symbol] = {
                    "p": float(self._previous_prices[symbol]),
                    "s": 100,
                    "t": (self.now - timedelta(minutes=5)).isoformat(),
                }
                continue
            trades[symbol] = {"p": float(self._prices[symbol]), "s": 100, "t": self.now.isoformat()}
        return trades

    def _latest_quotes(self, raw_symbols: str) -> dict[str, Any]:
        quotes: dict[str, Any] = {}
        for symbol in [s.strip().upper() for s in raw_symbols.split(",") if s.strip()]:
            if symbol in self._prices:
                price = float(self._prices[symbol])
                quotes[symbol] = {
                    "ap": price,
                    "bp": price,
                    "as": 100,
                    "bs": 100,
                    "t": self.now.isoformat(),
                }
        return quotes

    # --- JSON shapes --------------------------------------------------------------

    def _order_json(self, order: BrokerOrderRecord) -> dict[str, Any]:
        avg = order.filled_avg_price
        return {
            "id": order.order_id,
            "client_order_id": order.client_order_id,
            "created_at": order.submitted_at.isoformat(),
            "submitted_at": order.submitted_at.isoformat(),
            "updated_at": order.updated_at.isoformat(),
            "filled_at": order.filled_at.isoformat() if order.filled_at else None,
            "symbol": order.symbol,
            "asset_class": "us_equity",
            "qty": str(order.quantity),
            "notional": None,
            "filled_qty": str(order.filled_quantity),
            "filled_avg_price": str(avg.quantize(Decimal("0.000000001")))
            if avg is not None
            else None,
            "order_type": order.order_type,
            "type": order.order_type,
            "side": order.side,
            "time_in_force": order.time_in_force,
            "limit_price": order.limit_price,
            "stop_price": None,
            "status": order.status,
            "extended_hours": False,
            "reject_reason": order.reject_reason,
        }

    def _account_json(self) -> dict[str, Any]:
        equity = self.equity()
        buying_power = max(self.margin_multiplier * equity - self.gross_exposure(), ZERO)
        return {
            "id": self.account_id,
            "account_number": "RIG000001",
            "status": "ACTIVE",
            "currency": "USD",
            "cash": str(self.cash.quantize(_CENT)),
            "equity": str(equity.quantize(_CENT)),
            "portfolio_value": str(equity.quantize(_CENT)),
            "buying_power": str(buying_power.quantize(_CENT)),
            "pattern_day_trader": False,
            "trading_blocked": False,
            "account_blocked": False,
        }

    def _position_json(self, symbol: str) -> dict[str, Any]:
        position = self.positions[symbol]
        price = self._prices[symbol]
        return {
            "symbol": symbol,
            "qty": str(position.quantity),
            "side": "long" if position.quantity > ZERO else "short",
            "avg_entry_price": str(position.avg_entry_price.quantize(Decimal("0.000001"))),
            "current_price": str(price),
            "market_value": str((position.quantity * price).quantize(_CENT)),
            "unrealized_pl": str(
                ((price - position.avg_entry_price) * position.quantity).quantize(_CENT)
            ),
        }

    # ------------------------------------------------------------------
    # Fault decisions
    # ------------------------------------------------------------------

    def _script_for(self, symbol: str, side: str, quantity: Decimal) -> OrderScript:
        for rule in self._scripts:
            if rule.symbol is not None and rule.symbol != symbol:
                continue
            if rule.side is not None and rule.side != side:
                continue
            if rule.times is not None:
                if rule.times <= 0:
                    continue
                rule.times -= 1
            return rule.script
        return self._seeded_script(symbol, side, quantity)

    def _script_for_queued(self, order: BrokerOrderRecord) -> OrderScript:
        """An order queued while closed fills at the open; keep it simple and whole."""
        return FULL_FILL

    def _seeded_script(self, symbol: str, side: str, quantity: Decimal) -> OrderScript:
        mix = self.faults
        key = (
            symbol,
            side,
            str(quantity),
            self.tick_index,
            self._bump(f"{symbol}|{side}|{quantity}|{self.tick_index}"),
        )
        for name, fault in (
            ("reject", "reject"),
            ("submit_5xx_landed", "5xx_landed"),
            ("submit_5xx_lost", "5xx_lost"),
            ("submit_timeout_landed", "timeout_landed"),
            ("submit_timeout_lost", "timeout_lost"),
        ):
            if self._hit(getattr(mix, name), name, *key):
                return OrderScript(submit_fault=fault, executions=FULL_FILL.executions)
        if self._hit(mix.async_reject, "async_reject", *key):
            self._count("async_reject", None)
            return OrderScript(executions=(), then="reject")

        late = self._hit(mix.late_fill, "late_fill", *key)
        first_delay = 20.0 + 200.0 * self._draw("late_delay", *key) if late else 0.5
        if late:
            self._count("late_fill", None)
        if quantity >= 2 and self._hit(mix.partial_fill, "partial_fill", *key):
            self._count("partial_fill", None)
            first = Decimal(str(round(0.3 + 0.6 * self._draw("partial_first", *key), 2)))
            pieces = [
                Execution(delay_seconds=first_delay, fraction=first, price_offset_bps=Decimal("-3"))
            ]
            if self._hit(mix.cancel_remainder, "cancel_remainder", *key):
                self._count("cancel_remainder", None)
                return OrderScript(executions=tuple(pieces), then="cancel")
            if self._hit(mix.straddle_fill, "straddle_fill", *key):
                # The rest lands a moment into the next tick: before or after that tick's
                # first reconciliation, by the draw.
                self._count("straddle_fill", None)
                pieces.append(
                    Execution(
                        delay_seconds=round(4.0 * self._draw("straddle_delay", *key), 2),
                        fraction=Decimal(1),
                        price_offset_bps=Decimal("6"),
                        anchor=NEXT_TICK,
                    )
                )
            else:
                pieces.append(
                    Execution(
                        delay_seconds=first_delay + 0.3 + 90.0 * self._draw("partial_gap", *key),
                        fraction=Decimal(1),
                        price_offset_bps=Decimal("6"),
                    )
                )
            return OrderScript(executions=tuple(pieces))
        return OrderScript(executions=(Execution(delay_seconds=first_delay),))

    def _maybe_fail_read(
        self, request: httpx.Request, resource: str, record: RequestRecord
    ) -> None:
        key = (resource, self.tick_index, self._bump(f"read|{resource}|{self.tick_index}"))
        if self._hit(self.faults.read_5xx, "read_5xx", *key):
            self._count("read_5xx", record)
            raise _StatusFault(_error(503, 50310000, "service unavailable"))
        if self._hit(self.faults.read_timeout, "read_timeout", *key):
            self._count("read_timeout", record)
            raise httpx.ReadTimeout("scripted read timeout", request=request)

    def _bump(self, key: str) -> int:
        self._key_counts[key] += 1
        return self._key_counts[key]

    def _draw(self, kind: str, *key: Any) -> float:
        text = f"{self.seed}|{kind}|" + "|".join(str(part) for part in key)
        digest = hashlib.blake2b(text.encode(), digest_size=8).digest()
        return int.from_bytes(digest, "big") / 2**64

    @contextlib.contextmanager
    def calm(self) -> Iterator[None]:
        """No seeded faults inside the block (scripted orders still apply).

        For operator procedures: a person running the resync runbook retries a failed
        read until it works, so the rig does not model the half-run.
        """
        self._calm += 1
        try:
            yield
        finally:
            self._calm -= 1

    def _hit(self, probability: float, kind: str, *key: Any) -> bool:
        if probability <= 0.0 or self._calm:
            return False
        return self._draw(kind, *key) < probability

    def _count(self, name: str, record: RequestRecord | None) -> None:
        self.fault_counts[name] += 1
        if record is not None:
            record.fault = name

    def _schedule(
        self, kind: str, order_id: str, at: datetime, execution: Execution | None = None
    ) -> None:
        self._seq += 1
        heapq.heappush(
            self._events,
            _Event(at=at, seq=self._seq, kind=kind, order_id=order_id, execution=execution),
        )


class _StatusFault(Exception):
    """Carries a scripted error response out of a read helper."""

    def __init__(self, response: httpx.Response) -> None:
        super().__init__(response.status_code)
        self.response = response


def _json(status: int, body: Any) -> httpx.Response:
    return httpx.Response(status, json=body)


def _error(status: int, code: int, message: str) -> httpx.Response:
    return httpx.Response(status, json={"code": code, "message": message})


class ScriptedBrokerClient(AlpacaBrokerClient):
    """The real Alpaca client, pointed at a ``ScriptedBroker`` instead of the network.

    Nothing of ``AlpacaBrokerClient`` is overridden except where its HTTP client comes
    from, so its error mapping (4xx -> ``BrokerOrderRejectedError``, 404 -> None on the
    lookups, ``raise_for_status`` on 5xx) is exercised exactly as in production.
    """

    def __init__(self, broker: ScriptedBroker) -> None:
        super().__init__(
            SimpleNamespace(  # type: ignore[arg-type]
                broker_api_key="scripted-broker-key",
                broker_api_secret="scripted-broker-secret",
                alpaca_base_url=ALPACA_PAPER_BASE_URL,
            )
        )
        self.client.close()
        self.broker = broker
        self.client = httpx.Client(
            base_url=self.base_url,
            transport=httpx.MockTransport(broker.handle),
        )
