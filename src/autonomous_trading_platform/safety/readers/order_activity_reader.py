from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.common.enums import (
    Side,
)
from autonomous_trading_platform.storage.sor.repositories.core.order_intent_repository import (
    OrderIntentRepository,
)


class OrderActivityReader(Protocol):
    """What the idempotency window and the order throttle ask about earlier orders."""

    def idempotency_key_exists_between(
        self,
        idempotency_key: str,
        start_time: datetime,
        end_time: datetime,
    ) -> bool: ...

    def count_orders_between(
        self,
        start_time: datetime,
        end_time: datetime,
        *,
        exclude_run_ids: Collection[UUID] = (),
    ) -> int: ...

    def count_orders_for_bar(
        self,
        bar_timestamp: datetime,
        *,
        exclude_run_ids: Collection[UUID] = (),
    ) -> int: ...

    def has_matching_order_in_bar(
        self,
        *,
        symbol: str,
        side: Side,
        bar_timestamp: datetime,
        strategy_id: str | None = None,
        exclude_run_ids: Collection[UUID] = (),
    ) -> bool: ...


class StubOrderActivityReader:
    """Answers "nothing happened before". Only for paths that send no real order and
    must not see the real account's orders: backtests and re-simulations (their bars
    replay dates other runs already traded), the on-deck shadow tier (shadow intents
    are never recorded as order intents), and dry-run CLI checks. The paper and live
    trading cycle uses ``PersistedOrderActivityReader``."""

    def idempotency_key_exists(self, idempotency_key: str) -> bool:
        return False

    def idempotency_key_exists_between(
        self,
        idempotency_key: str,
        start_time: datetime,
        end_time: datetime,
    ) -> bool:
        return False

    def count_orders_submitted_since(self, since: datetime) -> int:
        return 0

    def count_symbol_orders_submitted_since(self, symbol: str, since: datetime) -> int:
        return 0

    def count_orders_between(
        self,
        start_time: datetime,
        end_time: datetime,
        *,
        exclude_run_ids: Collection[UUID] = (),
    ) -> int:
        return 0

    def count_symbol_orders_between(
        self,
        symbol: str,
        start_time: datetime,
        end_time: datetime,
    ) -> int:
        return 0

    def count_orders_for_bar(
        self,
        bar_timestamp: datetime,
        *,
        exclude_run_ids: Collection[UUID] = (),
    ) -> int:
        return 0

    def count_symbol_orders_for_bar(self, symbol: str, bar_timestamp: datetime) -> int:
        return 0

    def has_matching_order_in_bar(
        self,
        *,
        symbol: str,
        side: Side,
        bar_timestamp: datetime,
        strategy_id: str | None = None,
        exclude_run_ids: Collection[UUID] = (),
    ) -> bool:
        return False


class PersistedOrderActivityReader:
    """Order activity read from the system of record (``order_intents``, ``broker_orders``).

    Two different questions, answered from two different sets of rows:

    * **Was this already attempted?** (``idempotency_key_exists*``,
      ``has_matching_order_in_bar``) looks at every recorded order intent, whether or
      not a broker order is on file for it. An intent without one may still have
      reached the broker: the process can die between the broker's answer and our
      write. Refusing a second attempt is the safe side; the cost is that an intent the
      throttle refused is not tried again in the same bar by another run, which is what
      happens on an ordinary day anyway (one run per bar).
    * **How many orders went out?** (``count_*``) counts only intents the broker
      accepted (a ``broker_orders`` row). Intents refused by the throttle, a risk limit
      or the broker are recorded too, and on soak day 2026-11-03 they were 829 of 985
      (Finding 19); counting them would lock the caps shut.

    Times are compared with the intent's own ``timestamp`` (the tick's clock), the same
    clock the callers pass as ``now``.
    """

    def __init__(self, order_intents: OrderIntentRepository) -> None:
        self._order_intents = order_intents

    @classmethod
    def from_session(cls, session: Session) -> PersistedOrderActivityReader:
        return cls(OrderIntentRepository(session))

    # -- attempts ------------------------------------------------------------------

    def idempotency_key_exists(self, idempotency_key: str) -> bool:
        return self._order_intents.idempotency_key_recorded_between(idempotency_key, None, None)

    def idempotency_key_exists_between(
        self,
        idempotency_key: str,
        start_time: datetime,
        end_time: datetime,
    ) -> bool:
        return self._order_intents.idempotency_key_recorded_between(
            idempotency_key, start_time, end_time
        )

    def has_matching_order_in_bar(
        self,
        *,
        symbol: str,
        side: Side,
        bar_timestamp: datetime,
        strategy_id: str | None = None,
        exclude_run_ids: Collection[UUID] = (),
    ) -> bool:
        return self._order_intents.attempt_recorded_for_bar(
            strategy_id=strategy_id,
            symbol=symbol,
            side=side,
            bar_timestamp=bar_timestamp,
            exclude_run_ids=exclude_run_ids,
        )

    # -- accepted orders -----------------------------------------------------------

    def count_orders_between(
        self,
        start_time: datetime,
        end_time: datetime,
        *,
        exclude_run_ids: Collection[UUID] = (),
    ) -> int:
        return self._order_intents.count_accepted_by_broker(
            start_time=start_time, end_time=end_time, exclude_run_ids=exclude_run_ids
        )

    def count_orders_submitted_since(self, since: datetime) -> int:
        return self._order_intents.count_accepted_by_broker(start_time=since)

    def count_symbol_orders_between(
        self,
        symbol: str,
        start_time: datetime,
        end_time: datetime,
    ) -> int:
        return self._order_intents.count_accepted_by_broker(
            start_time=start_time, end_time=end_time, symbol=symbol
        )

    def count_symbol_orders_submitted_since(self, symbol: str, since: datetime) -> int:
        return self._order_intents.count_accepted_by_broker(start_time=since, symbol=symbol)

    def count_orders_for_bar(
        self,
        bar_timestamp: datetime,
        *,
        exclude_run_ids: Collection[UUID] = (),
    ) -> int:
        return self._order_intents.count_accepted_by_broker(
            bar_timestamp=bar_timestamp, exclude_run_ids=exclude_run_ids
        )

    def count_symbol_orders_for_bar(self, symbol: str, bar_timestamp: datetime) -> int:
        return self._order_intents.count_accepted_by_broker(
            bar_timestamp=bar_timestamp, symbol=symbol
        )
