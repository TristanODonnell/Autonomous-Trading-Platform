"""The database-backed order activity reader on real Postgres ([3.8 #1]).

The unit tests run it on SQLite; production is Postgres, where the side column is a
native enum, timestamps are timestamptz and run ids are uuid.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.common.enums import (
    OrderStatus,
    OrderType,
    Side,
    TimeInForce,
)
from autonomous_trading_platform.safety.readers.order_activity_reader import (
    PersistedOrderActivityReader,
)
from autonomous_trading_platform.storage.sor.models.broker_orders import BrokerOrder
from autonomous_trading_platform.storage.sor.models.order_intents import OrderIntents
from tests.utilities.postgres_schema import throwaway_postgres_schema

pytestmark = pytest.mark.integration

_BAR = datetime(2026, 11, 4, 14, 35, tzinfo=UTC)
_NOW = _BAR + timedelta(seconds=10)
_RUN_A = UUID("00000000-0000-0000-0000-0000000000a1")
_RUN_B = UUID("00000000-0000-0000-0000-0000000000b2")


@pytest.fixture
def pg_session() -> Iterator[Session]:
    with throwaway_postgres_schema() as (_engine, session_factory):
        session = session_factory()
        try:
            yield session
        finally:
            session.close()


def _record(
    session: Session, *, key: str, run_id: UUID, symbol: str, side: Side, accepted: bool
) -> None:
    intent_id = uuid4()
    session.add(
        OrderIntents(
            intent_id=intent_id,
            idempotency_key=key,
            run_id=run_id,
            strategy_id="momentum_v1",
            timestamp=_NOW,
            bar_timestamp=_BAR,
            symbol=symbol,
            side=side,
            qty=Decimal("5"),
            notional=None,
            order_type=OrderType.MARKET,
            limit_price=Decimal("100"),
            stop_price=None,
            time_in_force=TimeInForce.DAY,
            extended_hours=False,
            client_order_id=f"coid-{intent_id.hex[:16]}",
            meta=None,
        )
    )
    if accepted:
        session.add(
            BrokerOrder(
                broker_order_id=f"brk-{intent_id.hex[:16]}",
                client_order_id=f"coid-{intent_id.hex[:16]}",
                intent_id=intent_id,
                run_id=run_id,
                broker="alpaca",
                account_id="paper",
                symbol=symbol,
                side=side,
                order_type=OrderType.MARKET,
                time_in_force=TimeInForce.DAY,
                extended_hours=False,
                qty=Decimal("5"),
                status=OrderStatus.SUBMITTED,
                updated_at=_NOW,
                filled_qty=Decimal("0"),
            )
        )
    session.commit()


def test_reader_answers_from_postgres(pg_session: Session) -> None:
    _record(pg_session, key="k-aapl", run_id=_RUN_A, symbol="AAPL", side=Side.BUY, accepted=True)
    _record(pg_session, key="k-msft", run_id=_RUN_B, symbol="MSFT", side=Side.SELL, accepted=True)
    _record(pg_session, key="k-tlt", run_id=_RUN_B, symbol="TLT", side=Side.BUY, accepted=False)

    reader = PersistedOrderActivityReader.from_session(pg_session)
    hour_ago = _NOW - timedelta(hours=1)

    assert reader.idempotency_key_exists_between("k-tlt", _NOW - timedelta(minutes=15), _NOW)
    assert not reader.idempotency_key_exists_between(
        "k-tlt", _NOW + timedelta(seconds=1), _NOW + timedelta(minutes=15)
    )

    assert reader.count_orders_between(hour_ago, _NOW) == 2
    assert reader.count_orders_between(hour_ago, _NOW, exclude_run_ids={_RUN_A}) == 1
    assert reader.count_orders_for_bar(_BAR) == 2
    assert reader.count_orders_for_bar(_BAR, exclude_run_ids={_RUN_A, _RUN_B}) == 0
    assert reader.count_orders_for_bar(_BAR + timedelta(minutes=5)) == 0

    def repeated(**overrides: object) -> bool:
        query: dict[str, object] = {
            "symbol": "TLT",
            "side": Side.BUY,
            "bar_timestamp": _BAR,
            "strategy_id": "momentum_v1",
        }
        query.update(overrides)
        return reader.has_matching_order_in_bar(**query)  # type: ignore[arg-type]

    assert repeated()
    assert not repeated(side=Side.SELL)
    assert not repeated(strategy_id="mean_reversion_v1")
    assert not repeated(exclude_run_ids={_RUN_B})
    assert repeated(exclude_run_ids={_RUN_A})
