"""Read-only access to everything the ledger replay needs from the system of record.

Every query takes ``before`` (exclusive) and filters on the row's own event time, so
nothing recorded at or after the cut-off is ever fetched: the owner's hold-back rule
is enforced here, in SQL, not by discarding rows afterwards. Current-state columns
that later sessions overwrite (an order's status, filled quantity, the sleeve
position table) are not read at all.

Times used for the bound are the ones the platform stamps with the tick or the
broker's clock (``started_at``, fill ``timestamp``, snapshot ``timestamp``,
``observed_at``), never wall-clock bookkeeping columns such as ``recorded_at``.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from autonomous_trading_platform.contracts.accounting.cash_snapshot import CashSnapshot
from autonomous_trading_platform.contracts.accounting.corporate_action_application import (
    CorporateActionBook,
)
from autonomous_trading_platform.contracts.accounting.ledger_replay import (
    RecordedAccountAdjustment,
    RecordedBrokerObservation,
    RecordedFill,
    RecordedLedger,
    RecordedOrder,
    RecordedPositionSnapshot,
    RecordedResyncAudit,
    RecordedTick,
)
from autonomous_trading_platform.contracts.accounting.position_snapshot import Position
from autonomous_trading_platform.contracts.accounting.strategy_sleeve import (
    SleeveEntrySource,
    SleeveLedgerEntry,
)
from autonomous_trading_platform.contracts.common.enums import Side
from autonomous_trading_platform.contracts.runtime.reconciliation_report import (
    ReconciliationCheckType,
)
from autonomous_trading_platform.contracts.trading.fill import Fill
from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
from autonomous_trading_platform.storage.sor.models.broker_account_snapshots import (
    BrokerAccountSnapshot,
)
from autonomous_trading_platform.storage.sor.models.broker_orders import (
    BrokerOrder as BrokerOrderRow,
)
from autonomous_trading_platform.storage.sor.models.cash_snapshots import (
    CashSnapshot as CashSnapshotRow,
)
from autonomous_trading_platform.storage.sor.models.corporate_action_applications import (
    CorporateActionApplicationRow,
)
from autonomous_trading_platform.storage.sor.models.fills import Fill as FillRow
from autonomous_trading_platform.storage.sor.models.position_snapshot_items import (
    PositionSnapshotItem,
)
from autonomous_trading_platform.storage.sor.models.position_snapshots import (
    PositionSnapshot as PositionSnapshotRow,
)
from autonomous_trading_platform.storage.sor.models.reconciliation_snapshots import (
    ReconciliationSnapshot,
)
from autonomous_trading_platform.storage.sor.models.run_manifests import RunManifestRow
from autonomous_trading_platform.storage.sor.models.runtime_job_runs import RuntimeJobRuns
from autonomous_trading_platform.storage.sor.models.strategy_sleeves import (
    StrategySleeveLedgerRow,
)
from autonomous_trading_platform.storage.sor.models.tracked_orders import TrackedOrder
from autonomous_trading_platform.storage.sor.repositories.base import BaseRepository

TRADING_CYCLE_JOB_NAME = "trading_cycle"
RECONCILIATION_COMPLETED_EVENT = "RECONCILIATION_COMPLETED"
# Audit rows the hand resync commands write (cli/commands/execution.py).
RESYNC_AUDIT_EVENT_TYPES = (
    "execution_sync_broker_state",
    "execution_sync_position_snapshot",
    "execution_sync_sleeves",
)
_IN_CHUNK = 500


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _parse_time(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return _utc(value)
    if isinstance(value, str) and value:
        try:
            return _utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
        except ValueError:
            return None
    return None


class LedgerReplayRepository(BaseRepository):
    """Loads the recorded ledger history up to (not including) ``before``."""

    def load(self, *, before: datetime) -> RecordedLedger:
        ticks = self.list_ticks(before=before)
        return RecordedLedger(
            ticks=tuple(ticks),
            fills=tuple(self.list_fills(before=before)),
            cash_snapshots=tuple(self.list_cash_snapshots(before=before)),
            position_snapshots=tuple(self.list_position_snapshots(before=before)),
            sleeve_entries=tuple(self.list_sleeve_entries(before=before)),
            orders=tuple(self.list_orders(before=before)),
            observations=tuple(self.list_broker_observations(before=before)),
            resync_audits=tuple(self.list_resync_audits(before=before)),
            account_adjustments=tuple(self.list_account_adjustments(before=before)),
        )

    # ------------------------------------------------------------------
    # Ticks
    # ------------------------------------------------------------------

    def list_ticks(self, *, before: datetime) -> list[RecordedTick]:
        rows = self.session.execute(
            select(
                RuntimeJobRuns.job_run_id,
                RuntimeJobRuns.started_at,
                RuntimeJobRuns.status,
                RuntimeJobRuns.output_summary_json,
            )
            .where(RuntimeJobRuns.job_name == TRADING_CYCLE_JOB_NAME)
            .where(RuntimeJobRuns.started_at < before)
            .order_by(RuntimeJobRuns.started_at, RuntimeJobRuns.job_run_id)
        ).all()
        run_ids = [str(row.job_run_id) for row in rows]
        reconciled = self._reconciled_run_ids(run_ids)
        versions = self._code_versions(run_ids)
        ticks: list[RecordedTick] = []
        for row in rows:
            summary = row.output_summary_json or {}
            ticks.append(
                RecordedTick(
                    run_id=str(row.job_run_id),
                    started_at=_utc(row.started_at),
                    status=str(row.status),
                    skip_reason=(
                        str(summary["skip_reason"]) if summary.get("skip_reason") else None
                    ),
                    reconciled=str(row.job_run_id) in reconciled,
                    code_version=versions.get(str(row.job_run_id)),
                )
            )
        return ticks

    def _reconciled_run_ids(self, run_ids: list[str]) -> set[str]:
        # Looked up by the tick's run id, not by the audit row's wall-clock timestamp.
        found: set[str] = set()
        for start in range(0, len(run_ids), _IN_CHUNK):
            chunk = run_ids[start : start + _IN_CHUNK]
            found.update(
                str(value)
                for value in self.session.scalars(
                    select(AuditLogRow.run_id)
                    .where(AuditLogRow.event_type == RECONCILIATION_COMPLETED_EVENT)
                    .where(AuditLogRow.run_id.in_(chunk))
                    .distinct()
                ).all()
            )
        return found

    def _code_versions(self, run_ids: list[str]) -> dict[str, str]:
        from uuid import UUID  # noqa: PLC0415

        versions: dict[str, str] = {}
        uuids: list[UUID] = []
        for run_id in run_ids:
            try:
                uuids.append(UUID(run_id))
            except ValueError:
                continue
        for start in range(0, len(uuids), _IN_CHUNK):
            chunk = uuids[start : start + _IN_CHUNK]
            for run_id, git_commit in self.session.execute(
                select(RunManifestRow.run_id, RunManifestRow.git_commit).where(
                    RunManifestRow.run_id.in_(chunk)
                )
            ).all():
                versions[str(run_id)] = str(git_commit)
        return versions

    # ------------------------------------------------------------------
    # Fills and orders
    # ------------------------------------------------------------------

    def list_fills(self, *, before: datetime) -> list[RecordedFill]:
        """Fills the broker made before the cut-off that the platform also applied before it."""
        rows = self.session.scalars(
            select(FillRow).where(FillRow.timestamp < before).order_by(FillRow.timestamp)
        ).all()
        fills: list[RecordedFill] = []
        for row in rows:
            meta = row.meta or {}
            received_at = _parse_time(meta.get("received_at"))
            applied_at = received_at or _utc(row.timestamp)
            if applied_at >= before:
                continue
            fills.append(
                RecordedFill(
                    fill=Fill(
                        fill_id=row.fill_id,
                        broker_order_id=row.broker_order_id,
                        intent_id=row.intent_id,
                        run_id=row.run_id,
                        timestamp=_utc(row.timestamp),
                        symbol=row.symbol,
                        side=row.side,
                        quantity=Decimal(row.quantity),
                        price=Decimal(row.price),
                        fees=Decimal(row.fees) if row.fees is not None else None,
                        liquidity=row.liquidity,
                        venue=row.venue,
                        metadata=dict(meta) if meta else None,
                    ),
                    applied_at=applied_at,
                    applied_at_recorded=received_at is not None,
                )
            )
        fills.sort(key=lambda f: (f.applied_at, f.fill.timestamp, f.fill.fill_id))
        return fills

    def list_orders(self, *, before: datetime) -> list[RecordedOrder]:
        """Orders the platform recorded: identity columns only, never their current state."""
        orders: dict[str, dict[str, Any]] = {}
        for row in self.session.execute(
            select(
                BrokerOrderRow.broker_order_id,
                BrokerOrderRow.symbol,
                BrokerOrderRow.side,
                BrokerOrderRow.submitted_at,
            ).where(
                (BrokerOrderRow.submitted_at < before) | (BrokerOrderRow.submitted_at.is_(None))
            )
        ).all():
            orders[str(row.broker_order_id)] = {
                "symbol": str(row.symbol),
                "side": Side(row.side),
                "submitted_at": _utc(row.submitted_at) if row.submitted_at else None,
                "strategy_id": None,
            }
        for tracked in self.session.execute(
            select(
                TrackedOrder.broker_order_id,
                TrackedOrder.symbol,
                TrackedOrder.strategy_id,
                TrackedOrder.created_at,
            )
            .where(TrackedOrder.broker_order_id.is_not(None))
            .where(TrackedOrder.created_at < before)
        ).all():
            entry = orders.setdefault(
                str(tracked.broker_order_id),
                {"symbol": str(tracked.symbol), "side": None, "submitted_at": None},
            )
            entry["strategy_id"] = str(tracked.strategy_id)
            if entry.get("submitted_at") is None:
                entry["submitted_at"] = _utc(tracked.created_at)
        return [
            RecordedOrder(broker_order_id=broker_order_id, **fields)
            for broker_order_id, fields in sorted(orders.items())
        ]

    # ------------------------------------------------------------------
    # Account books
    # ------------------------------------------------------------------

    def list_cash_snapshots(self, *, before: datetime) -> list[CashSnapshot]:
        rows = self.session.scalars(
            select(CashSnapshotRow)
            .where(CashSnapshotRow.timestamp < before)
            .order_by(CashSnapshotRow.timestamp)
        ).all()
        return [
            CashSnapshot(
                snapshot_id=row.snapshot_id,
                run_id=row.run_id,
                timestamp=_utc(row.timestamp),
                currency=row.currency,
                cash=Decimal(row.cash),
                buying_power=Decimal(row.buying_power),
                reserved_cash=Decimal(row.reserved_cash),
                equity=Decimal(row.equity) if row.equity is not None else None,
                source=row.source,
                capital_bucket=(
                    Decimal(row.capital_bucket) if row.capital_bucket is not None else None
                ),
                settled_cash=Decimal(row.settled_cash) if row.settled_cash is not None else None,
                unsettled_cash=(
                    Decimal(row.unsettled_cash) if row.unsettled_cash is not None else None
                ),
                recorded_at=_utc(row.recorded_at) if row.recorded_at is not None else None,
            )
            for row in rows
        ]

    def list_position_snapshots(self, *, before: datetime) -> list[RecordedPositionSnapshot]:
        headers = self.session.execute(
            select(
                PositionSnapshotRow.snapshot_id,
                PositionSnapshotRow.run_id,
                PositionSnapshotRow.timestamp,
                PositionSnapshotRow.source,
                PositionSnapshotRow.recorded_at,
            )
            .where(PositionSnapshotRow.timestamp < before)
            .order_by(PositionSnapshotRow.timestamp)
        ).all()
        items_by_snapshot: dict[Any, list[Position]] = defaultdict(list)
        for item in self.session.execute(
            select(
                PositionSnapshotItem.snapshot_id,
                PositionSnapshotItem.symbol,
                PositionSnapshotItem.quantity,
                PositionSnapshotItem.avg_cost,
                PositionSnapshotItem.market_price,
                PositionSnapshotItem.market_value,
                PositionSnapshotItem.unrealized_pnl,
            )
            .join(
                PositionSnapshotRow,
                PositionSnapshotRow.snapshot_id == PositionSnapshotItem.snapshot_id,
            )
            .where(PositionSnapshotRow.timestamp < before)
            .order_by(PositionSnapshotItem.symbol)
        ).all():
            items_by_snapshot[item.snapshot_id].append(
                Position(
                    symbol=item.symbol,
                    quantity=Decimal(item.quantity),
                    avg_cost=Decimal(item.avg_cost) if item.avg_cost is not None else None,
                    market_price=(
                        Decimal(item.market_price) if item.market_price is not None else None
                    ),
                    market_value=(
                        Decimal(item.market_value) if item.market_value is not None else None
                    ),
                    unrealized_pnl=(
                        Decimal(item.unrealized_pnl) if item.unrealized_pnl is not None else None
                    ),
                )
            )
        return [
            RecordedPositionSnapshot(
                snapshot_id=header.snapshot_id,
                run_id=header.run_id,
                timestamp=_utc(header.timestamp),
                source=header.source,
                recorded_at=_utc(header.recorded_at) if header.recorded_at is not None else None,
                positions=tuple(items_by_snapshot.get(header.snapshot_id, ())),
            )
            for header in headers
        ]

    def list_account_adjustments(self, *, before: datetime) -> list[RecordedAccountAdjustment]:
        rows = self.session.scalars(
            select(CorporateActionApplicationRow)
            .where(CorporateActionApplicationRow.book == CorporateActionBook.ACCOUNT.value)
            .where(CorporateActionApplicationRow.applied_at < before)
            .order_by(CorporateActionApplicationRow.applied_at)
        ).all()
        return [
            RecordedAccountAdjustment(
                at=_utc(row.applied_at),
                symbol=str(row.symbol).upper(),
                quantity_delta=Decimal(row.quantity_after) - Decimal(row.quantity_before),
                cash_delta=Decimal(row.cash_delta),
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Sleeves
    # ------------------------------------------------------------------

    def list_sleeve_entries(self, *, before: datetime) -> list[SleeveLedgerEntry]:
        rows = self.session.scalars(
            select(StrategySleeveLedgerRow)
            .where(StrategySleeveLedgerRow.timestamp < before)
            .order_by(StrategySleeveLedgerRow.timestamp, StrategySleeveLedgerRow.entry_id)
        ).all()
        return [
            SleeveLedgerEntry(
                entry_id=row.entry_id,
                strategy_id=row.strategy_id,
                symbol=row.symbol,
                side=Side(row.side),
                quantity=Decimal(row.quantity),
                price=Decimal(row.price),
                fees=Decimal(row.fees),
                realized_pnl=Decimal(row.realized_pnl),
                source=SleeveEntrySource(row.source),
                fill_id=row.fill_id,
                cross_id=row.cross_id,
                intent_id=row.intent_id,
                run_id=row.run_id,
                timestamp=_utc(row.timestamp),
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # What the broker itself reported, as the platform stored it
    # ------------------------------------------------------------------

    def list_broker_observations(self, *, before: datetime) -> list[RecordedBrokerObservation]:
        observations: list[RecordedBrokerObservation] = []
        for row in self.session.execute(
            select(BrokerAccountSnapshot.observed_at, BrokerAccountSnapshot.cash)
            .where(BrokerAccountSnapshot.observed_at < before)
            .where(BrokerAccountSnapshot.cash.is_not(None))
            .order_by(BrokerAccountSnapshot.observed_at)
        ).all():
            observations.append(
                RecordedBrokerObservation(
                    at=_utc(row.observed_at),
                    source="broker_account_snapshots",
                    cash=Decimal(row.cash),
                )
            )

        # End-of-day broker_reconciliation: one report per (run_id, reconciled_at).
        reports: dict[tuple[str, datetime], dict[str, Any]] = {}
        for check in self.session.execute(
            select(
                ReconciliationSnapshot.run_id,
                ReconciliationSnapshot.reconciled_at,
                ReconciliationSnapshot.check_type,
                ReconciliationSnapshot.symbol,
                ReconciliationSnapshot.actual_value,
            )
            .where(ReconciliationSnapshot.reconciled_at < before)
            .where(
                ReconciliationSnapshot.check_type.in_(
                    [
                        ReconciliationCheckType.POSITIONS.value,
                        ReconciliationCheckType.CASH.value,
                    ]
                )
            )
            .order_by(ReconciliationSnapshot.reconciled_at)
        ).all():
            report = reports.setdefault(
                (str(check.run_id), _utc(check.reconciled_at)),
                {"cash": None, "positions": {}, "positions_ok": True, "any_position": False},
            )
            if check.check_type == ReconciliationCheckType.CASH.value:
                if check.actual_value is not None:
                    report["cash"] = Decimal(check.actual_value)
                continue
            report["any_position"] = True
            if check.symbol is None or check.actual_value is None:
                # The step could not read the ledger or the broker: no position evidence.
                report["positions_ok"] = False
                continue
            report["positions"][str(check.symbol).upper()] = Decimal(check.actual_value)
        for (_, reconciled_at), report in sorted(reports.items(), key=lambda kv: kv[0][1]):
            positions = (
                {s: q for s, q in report["positions"].items() if q != 0}
                if report["positions_ok"] and report["any_position"]
                else None
            )
            if report["cash"] is None and positions is None:
                continue
            observations.append(
                RecordedBrokerObservation(
                    at=reconciled_at,
                    source="reconciliation_snapshots",
                    cash=report["cash"],
                    positions=positions,
                )
            )
        observations.sort(key=lambda o: o.at)
        return observations

    def list_resync_audits(self, *, before: datetime) -> list[RecordedResyncAudit]:
        rows = self.session.execute(
            select(AuditLogRow.event_timestamp, AuditLogRow.event_type, AuditLogRow.run_id)
            .where(AuditLogRow.event_type.in_(RESYNC_AUDIT_EVENT_TYPES))
            .where(AuditLogRow.event_timestamp < before)
            .order_by(AuditLogRow.event_timestamp)
        ).all()
        return [
            RecordedResyncAudit(
                at=_utc(row.event_timestamp),
                event_type=str(row.event_type),
                run_id=str(row.run_id) if row.run_id else None,
            )
            for row in rows
        ]
