from typing import cast
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError

from autonomous_trading_platform.storage.sor.models.position_snapshots import PositionSnapshot
from autonomous_trading_platform.storage.sor.repositories.base import (
    BaseRepository,
    next_write_stamp,
)


class PositionSnapshotRepository(BaseRepository):
    """
    Repository for interacting with the <table_name> table.

    Handles reads, writes, and idempotent upserts for <ModelName>.
    """

    # -----------------------------
    # Basic lookup
    # -----------------------------

    def get_by_snapshot_id(self, id_value: str | UUID) -> PositionSnapshot | None:
        stmt = select(PositionSnapshot).where(PositionSnapshot.snapshot_id == id_value)
        return cast(PositionSnapshot | None, self.session.scalars(stmt).one_or_none())

    def get_latest(self) -> PositionSnapshot | None:
        # Newest timestamp, then the row written last (ties within one trading cycle).
        stmt = (
            select(PositionSnapshot)
            .order_by(
                desc(PositionSnapshot.timestamp),
                desc(func.coalesce(PositionSnapshot.recorded_at, PositionSnapshot.timestamp)),
                desc(PositionSnapshot.snapshot_id),
            )
            .limit(1)
        )
        return cast(PositionSnapshot | None, self.session.scalars(stmt).one_or_none())

    def get_latest_for_symbol(self, symbol: str) -> PositionSnapshot | None:
        stmt = (
            select(PositionSnapshot)
            .where(PositionSnapshot.symbol == symbol)
            .order_by(desc(PositionSnapshot.timestamp))
            .limit(1)
        )
        return cast(PositionSnapshot | None, self.session.scalars(stmt).one_or_none())

    def list_recent_for_symbol(self, symbol: str, limit: int = 20) -> list[PositionSnapshot]:
        stmt = (
            select(PositionSnapshot)
            .where(PositionSnapshot.symbol == symbol)
            .order_by(desc(PositionSnapshot.timestamp))
            .limit(limit)
        )
        return list(self.session.execute(stmt).scalars().all())

    # -----------------------------
    # Inserts
    # -----------------------------

    def insert(self, row: PositionSnapshot) -> None:
        """Insert a single row."""
        self.session.add(row)

    def insert_many(self, rows: list[PositionSnapshot]) -> None:
        """Insert multiple rows."""
        self.session.add_all(rows)

    # -----------------------------
    # Upserts
    # -----------------------------

    def get_or_create_header(
        self,
        snapshot_id: UUID,
        run_id: object,
        timestamp: object,
        source: object,
    ) -> PositionSnapshot:
        """Return the existing snapshot for (run_id, timestamp, source), or INSERT a new one.

        Does NOT touch .positions — caller is responsible for setting positions on the
        returned object.  Using a savepoint so a concurrent INSERT (same 5-min bar,
        multiple fills) degrades gracefully to a SELECT fallback without poisoning the
        outer transaction.

        The caller is about to rewrite the snapshot's positions, so a snapshot that
        already exists is stamped as written now: ``get_latest`` returns the row
        written last, and without the new stamp another snapshot of the same tick
        (another run's fills) stayed "latest" and this write was lost to the next fill.
        """
        existing = self.get_by_snapshot_id(snapshot_id)
        if existing is not None:
            existing.recorded_at = next_write_stamp()
            return existing

        sp = self.session.begin_nested()
        try:
            new_row = PositionSnapshot(
                snapshot_id=snapshot_id,
                run_id=run_id,
                timestamp=timestamp,
                source=source,
                recorded_at=next_write_stamp(),
            )
            self.session.add(new_row)
            sp.commit()
            return new_row
        except IntegrityError:
            sp.rollback()
            existing = self._get_by_run_ts_source(run_id, timestamp, source)
            if existing is not None:
                existing.recorded_at = next_write_stamp()
                return existing
            raise

    def upsert(self, row: PositionSnapshot) -> PositionSnapshot:
        """Insert-or-update by snapshot_id. The row is stamped as written now unless
        the caller gave it a ``recorded_at`` (see ``get_or_create_header``)."""
        if row.recorded_at is None:
            row.recorded_at = next_write_stamp()
        existing = self.get_by_snapshot_id(row.snapshot_id)
        if existing is None:
            self.session.add(row)
            return row
        existing.positions = row.positions
        existing.recorded_at = row.recorded_at
        return existing

    def _get_by_run_ts_source(
        self,
        run_id: object,
        timestamp: object,
        source: object,
    ) -> PositionSnapshot | None:
        stmt = select(PositionSnapshot).where(
            PositionSnapshot.run_id == run_id,
            PositionSnapshot.timestamp == timestamp,
            PositionSnapshot.source == source,
        )
        return cast(PositionSnapshot | None, self.session.scalars(stmt).one_or_none())

    # -----------------------------
    # Deletes (optional)
    # -----------------------------

    def delete_by_snapshot_id(self, id_value: str) -> None:
        """Delete a row by ID."""
        obj = self.get_by_snapshot_id(id_value)
        if obj is not None:
            self.session.delete(obj)
