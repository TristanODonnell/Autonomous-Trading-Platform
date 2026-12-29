from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import exists, func, select

from autonomous_trading_platform.contracts.common.enums import Side
from autonomous_trading_platform.storage.sor.models.broker_orders import BrokerOrder
from autonomous_trading_platform.storage.sor.models.order_intents import OrderIntents
from autonomous_trading_platform.storage.sor.repositories.base import BaseRepository


class OrderIntentRepository(BaseRepository):
    """
    Repository for interacting with the <table_name> table.

    Handles reads, writes, and idempotent upserts for <ModelName>.
    """

    # -----------------------------
    # Basic lookup
    # -----------------------------

    def get_by_intent_id(self, id_value: str | UUID) -> OrderIntents | None:
        """Fetch a single row by deterministic ID."""
        if isinstance(id_value, str):
            id_value = UUID(id_value)
        stmt = select(OrderIntents).where(OrderIntents.intent_id == id_value)
        result: OrderIntents | None = self.session.execute(stmt).scalar_one_or_none()
        return result

    # -----------------------------
    # Order activity (idempotency window and throttle)
    # -----------------------------

    def idempotency_key_recorded_between(
        self,
        idempotency_key: str,
        start_time: datetime | None,
        end_time: datetime | None,
    ) -> bool:
        """Whether an intent with this key was recorded with start <= timestamp <= end.

        Every recorded intent counts, sent or not: an intent with no broker order may
        still have reached the broker (the process died before the answer was stored).
        """
        stmt = select(OrderIntents.intent_id).where(OrderIntents.idempotency_key == idempotency_key)
        if start_time is not None:
            stmt = stmt.where(OrderIntents.timestamp >= start_time)
        if end_time is not None:
            stmt = stmt.where(OrderIntents.timestamp <= end_time)
        return self.session.execute(stmt.limit(1)).first() is not None

    def attempt_recorded_for_bar(
        self,
        *,
        strategy_id: str | None,
        symbol: str,
        side: Side,
        bar_timestamp: datetime,
        exclude_run_ids: Collection[UUID] = (),
    ) -> bool:
        """Whether an intent for this symbol, side and bar was already recorded.

        ``strategy_id=None`` matches any strategy. ``exclude_run_ids`` leaves out the
        intents of the runs named (the caller's own).
        """
        stmt = select(OrderIntents.intent_id).where(
            func.upper(OrderIntents.symbol) == symbol.strip().upper(),
            OrderIntents.side == side,
            OrderIntents.bar_timestamp == bar_timestamp,
        )
        if strategy_id is not None:
            stmt = stmt.where(OrderIntents.strategy_id == strategy_id)
        if exclude_run_ids:
            stmt = stmt.where(OrderIntents.run_id.notin_(list(exclude_run_ids)))
        return self.session.execute(stmt.limit(1)).first() is not None

    def count_accepted_by_broker(
        self,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        bar_timestamp: datetime | None = None,
        symbol: str | None = None,
        exclude_run_ids: Collection[UUID] = (),
    ) -> int:
        """Number of intents that have a broker order, i.e. orders the broker accepted.

        Intents refused before the broker (throttle, risk limit) or by it are not
        counted. Filters: start <= intent timestamp <= end, the bar, the symbol.
        """
        accepted = exists().where(BrokerOrder.intent_id == OrderIntents.intent_id)
        stmt = select(func.count()).select_from(OrderIntents).where(accepted)
        if start_time is not None:
            stmt = stmt.where(OrderIntents.timestamp >= start_time)
        if end_time is not None:
            stmt = stmt.where(OrderIntents.timestamp <= end_time)
        if bar_timestamp is not None:
            stmt = stmt.where(OrderIntents.bar_timestamp == bar_timestamp)
        if symbol is not None:
            stmt = stmt.where(func.upper(OrderIntents.symbol) == symbol.strip().upper())
        if exclude_run_ids:
            stmt = stmt.where(OrderIntents.run_id.notin_(list(exclude_run_ids)))
        return int(self.session.execute(stmt).scalar_one())

    # -----------------------------
    # Inserts
    # -----------------------------

    def insert(self, row: OrderIntents) -> None:
        """Insert a single row."""
        self.session.add(row)

    def insert_many(self, rows: list[OrderIntents]) -> None:
        """Insert multiple rows."""
        self.session.add_all(rows)

    # -----------------------------
    # Upserts
    # -----------------------------

    def upsert(self, row: OrderIntents) -> OrderIntents:
        """
        Insert or update based on deterministic ID.
        """
        existing = self.get_by_intent_id(row.intent_id)

        if existing is None:
            self.session.add(row)
            return row

        # Update fields (explicit updates recommended)
        for column in OrderIntents.__table__.columns:
            setattr(existing, column.name, getattr(row, column.name))

        return existing

    # -----------------------------
    # Deletes (optional)
    # -----------------------------

    def delete_by_intent_id(self, id_value: str) -> None:
        """Delete a row by ID."""
        obj = self.get_by_intent_id(id_value)
        if obj is not None:
            self.session.delete(obj)
