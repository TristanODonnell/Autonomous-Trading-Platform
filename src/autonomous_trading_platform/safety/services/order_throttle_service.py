import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import Lock
from typing import Any
from uuid import UUID

from autonomous_trading_platform.config.settings import Settings
from autonomous_trading_platform.contracts.common.enums import Side
from autonomous_trading_platform.safety.errors import (
    OrdersPerBarLimitExceededError,
    OrdersPerHourLimitExceededError,
    RepeatedOrderInBarError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _RepeatedOrderReservationKey:
    # Scoped per strategy: in portfolio mode two strategies may legitimately trade the
    # same symbol and side in one bar. A repeat from the *same* strategy is still blocked.
    strategy_id: str | None
    symbol: str
    side: object
    bar_timestamp: datetime


class OrderThrottleService:
    """Order-frequency caps and the one-order-per-bar rule.

    Each check adds two sources: what the order activity reader finds in the database
    (orders of *other* runs) and what this instance has let through itself (its
    reservations). The runs this instance has reserved for are left out of the database
    side, or an order would be counted twice: once as a reservation and again as a row.

    The hourly cap limits orders that add risk. An order that only reduces a position
    the account holds (``position_reader`` says so) still counts toward the hour but is
    never refused by it: with real counts from earlier ticks the hour can fill up with
    entries, and holding back exits behind them is Finding 19 again. Exits stay subject
    to the per-bar cap and the repeat rule.
    """

    def __init__(
        self,
        settings: Settings,
        order_activity_reader,
        *,
        position_reader: Any | None = None,
    ) -> None:
        self.settings = settings
        self.order_activity_reader = order_activity_reader
        # Anything with get_position_qty(symbol) -> signed quantity held by the account.
        self._position_reader = position_reader
        self._lock = Lock()
        self._reserved_orders_by_bar: defaultdict[datetime, int] = defaultdict(int)
        self._reserved_orders_by_timestamp: defaultdict[datetime, int] = defaultdict(int)
        self._reserved_repeat_keys: set[_RepeatedOrderReservationKey] = set()
        self._reserved_run_ids: set[UUID] = set()
        self._reducing_qty_let_through: defaultdict[str, float] = defaultdict(float)

    def assert_order_allowed_for_submission(
        self,
        order_intent,
        now: datetime,
        bar_timestamp: datetime,
    ) -> None:
        with self._lock:
            own_runs = self._runs_counted_as_reservations(order_intent)
            reduces_position = self._only_reduces_held_position(order_intent)

            if not reduces_position:
                self._assert_hourly_order_limit(now, exclude_run_ids=own_runs)
            self._assert_bar_order_limit(bar_timestamp, exclude_run_ids=own_runs)

            if self.settings.block_repeat_orders_same_bar:
                self._assert_not_repeated_within_bar(
                    order_intent, bar_timestamp, exclude_run_ids=own_runs
                )

            self._reserve_submission(
                order_intent=order_intent,
                now=now,
                bar_timestamp=bar_timestamp,
            )
            if reduces_position:
                self._reducing_qty_let_through[_symbol_key(order_intent.symbol)] += abs(
                    float(order_intent.qty)
                )

    def _runs_counted_as_reservations(self, order_intent) -> frozenset[UUID]:
        """Runs whose orders this instance already holds as reservations, plus the run
        of the intent being checked (its own row is recorded before the throttle runs)."""
        runs = set(self._reserved_run_ids)
        own_run = getattr(order_intent, "run_id", None)
        if own_run is not None:
            runs.add(own_run)
        return frozenset(runs)

    def _only_reduces_held_position(self, order_intent) -> bool:
        """True when the order sells part or all of a long the account holds (or buys
        back part or all of a short). Unknown position, no reader or a reader that
        fails means "no": the order is then capped like any other."""
        if self._position_reader is None:
            return False
        qty = getattr(order_intent, "qty", None)
        if qty is None:
            return False
        try:
            held = float(self._position_reader.get_position_qty(order_intent.symbol))
        except Exception:
            logger.warning(
                "order_throttle.position_unavailable",
                extra={"symbol": order_intent.symbol},
                exc_info=True,
            )
            return False

        order_qty = abs(float(qty))
        if order_qty <= 0:
            return False
        # Reductions already let through in this tick are not in the position yet.
        remaining = abs(held) - self._reducing_qty_let_through[_symbol_key(order_intent.symbol)]
        if order_qty > remaining:
            return False
        if order_intent.side == Side.SELL:
            return held > 0
        if order_intent.side == Side.BUY:
            return held < 0
        return False

    def _assert_hourly_order_limit(
        self, now: datetime, *, exclude_run_ids: frozenset[UUID] = frozenset()
    ) -> None:
        hour_start = now - timedelta(hours=1)
        orders_this_hour = self.order_activity_reader.count_orders_between(
            hour_start, now, exclude_run_ids=exclude_run_ids
        )
        reserved_this_hour = self._count_reserved_orders_between(hour_start, now)
        effective_orders_this_hour = orders_this_hour + reserved_this_hour

        if effective_orders_this_hour >= self.settings.max_orders_per_hour:
            raise OrdersPerHourLimitExceededError(
                f"Orders in trailing hour {effective_orders_this_hour} reached limit "
                f"{self.settings.max_orders_per_hour}."
            )

    def _assert_bar_order_limit(
        self, bar_timestamp: datetime, *, exclude_run_ids: frozenset[UUID] = frozenset()
    ) -> None:
        orders_this_bar = self.order_activity_reader.count_orders_for_bar(
            bar_timestamp, exclude_run_ids=exclude_run_ids
        )
        reserved_this_bar = self._reserved_orders_by_bar.get(bar_timestamp, 0)
        effective_orders_this_bar = orders_this_bar + reserved_this_bar

        if effective_orders_this_bar >= self.settings.max_orders_per_bar:
            raise OrdersPerBarLimitExceededError(
                f"Orders for bar {bar_timestamp.isoformat()} reached limit "
                f"{self.settings.max_orders_per_bar}."
            )

    def _assert_not_repeated_within_bar(
        self,
        order_intent,
        bar_timestamp: datetime,
        *,
        exclude_run_ids: frozenset[UUID] = frozenset(),
    ) -> None:
        strategy_id = getattr(order_intent, "strategy_id", None)
        repeat_key = _RepeatedOrderReservationKey(
            strategy_id=strategy_id,
            symbol=order_intent.symbol,
            side=order_intent.side,
            bar_timestamp=bar_timestamp,
        )

        # Scoped per strategy, like the reservation key. Another run that already
        # recorded an intent for this strategy, symbol, side and bar is a repeat: order
        # IDs are seeded with run_id, so this is the check that recognises a second run
        # of the same bar.
        repeated_in_persisted_state = self.order_activity_reader.has_matching_order_in_bar(
            symbol=order_intent.symbol,
            side=order_intent.side,
            bar_timestamp=bar_timestamp,
            strategy_id=strategy_id,
            exclude_run_ids=exclude_run_ids,
        )
        repeated_in_reserved_state = repeat_key in self._reserved_repeat_keys

        if repeated_in_persisted_state or repeated_in_reserved_state:
            raise RepeatedOrderInBarError(
                f"Repeated order blocked for {order_intent.symbol} in "
                f"bar {bar_timestamp.isoformat()}."
            )

    def _reserve_submission(
        self,
        *,
        order_intent,
        now: datetime,
        bar_timestamp: datetime,
    ) -> None:
        self._prune_expired_hour_reservations(now)

        self._reserved_orders_by_bar[bar_timestamp] += 1
        self._reserved_orders_by_timestamp[now] += 1
        own_run = getattr(order_intent, "run_id", None)
        if own_run is not None:
            self._reserved_run_ids.add(own_run)

        if self.settings.block_repeat_orders_same_bar:
            self._reserved_repeat_keys.add(
                _RepeatedOrderReservationKey(
                    strategy_id=getattr(order_intent, "strategy_id", None),
                    symbol=order_intent.symbol,
                    side=order_intent.side,
                    bar_timestamp=bar_timestamp,
                )
            )

    def _count_reserved_orders_between(self, start: datetime, end: datetime) -> int:
        self._prune_expired_hour_reservations(end)

        total = 0
        for timestamp, count in self._reserved_orders_by_timestamp.items():
            if start <= timestamp <= end:
                total += count
        return total

    def _prune_expired_hour_reservations(self, now: datetime) -> None:
        cutoff = now - timedelta(hours=1)
        expired_timestamps = [
            timestamp for timestamp in self._reserved_orders_by_timestamp if timestamp < cutoff
        ]
        for timestamp in expired_timestamps:
            del self._reserved_orders_by_timestamp[timestamp]


def _symbol_key(symbol: str) -> str:
    return symbol.strip().upper()
