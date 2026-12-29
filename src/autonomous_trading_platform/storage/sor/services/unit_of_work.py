from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session, SessionTransaction

from autonomous_trading_platform.storage.sor.repositories.core.audit_logs_repository import (
    AuditLogRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.broker_account_snapshot_repository import (
    BrokerAccountSnapshotRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.broker_order_repository import (
    BrokerOrderRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.cash_snapshot_repository import (
    CashSnapshotRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.checksums_repository import (
    ChecksumsRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.corporate_action_application_repository import (
    CorporateActionApplicationRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.corporate_action_repository import (
    CorporateActionRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.experiments_repository import (
    ExperimentsRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.feature_dataset_versions_repository import (
    FeatureDatasetVersionsRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.fill_repository import FillRepository
from autonomous_trading_platform.storage.sor.repositories.core.ingestion_checkpoints_repository import (
    IngestionCheckpointsRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.ingestion_runs_repository import (
    IngestionRunsRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.market_bar_repository import (
    MarketBarRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.metrics_summary_repository import (
    MetricsSummaryRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.missing_bar_incidents_repository import (
    MissingBarIncidentsRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.order_intent_repository import (
    OrderIntentRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.position_snapshot_repository import (
    PositionSnapshotRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.raw_market_pool_repository import (
    RawMarketPoolRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.reconciliation_snapshot_repository import (
    ReconciliationSnapshotRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.risk_snapshot_repository import (
    RiskSnapshotRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.run_manifests_repository import (
    RunManifestRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.runtime_soak_report_repository import (
    RuntimeSoakReportRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.signals_repository import (
    SignalRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.strategy_control_state_repository import (
    StrategyControlStateRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.strategy_runtime_state_repository import (
    StrategyRuntimeStateRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.strategy_sleeve_repository import (
    ShadowSleeveRepository,
    StrategySleeveRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.symbol_date_coverage_repository import (
    SymbolDateCoverageRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.ticker_lifecycle_repository import (
    TickerLifecycleRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.tracked_order_repository import (
    TrackedOrderRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.unapplied_fill_repository import (
    UnappliedFillRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.universe_snapshot_repository import (
    UniverseSnapshotRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.universe_version_repository import (
    UniverseVersionRepository,
)

# Where the outermost open scope on a session records the transaction it owns
# (``Session.info`` is SQLAlchemy's place for per-session application state).
_OWNED_TRANSACTION_KEY = "sor_unit_of_work.owned_transaction"


class SorUnitOfWork:
    """Coordinates atomic writes across SOR repositories.

    The outermost scope on a session owns the transaction: leaving it commits, or
    rolls back on an exception. That holds whether or not the session had already
    begun a transaction by reading (it nearly always has), because callers rely on the
    commit: an order intent must be durable before the order is sent.

    A scope opened inside another scope on the same session (the audit logger does
    this for every event) is a SAVEPOINT. Leaving it never commits and never rolls
    back the enclosing scope's work: on success it only releases the savepoint, on an
    exception it rolls back to it and lets the exception continue. The enclosing unit
    therefore stays atomic, and anything held for the length of its transaction (a
    transaction-scoped advisory lock, row locks) stays held.
    """

    def __init__(self, session: Session) -> None:
        self.session = session
        # One entry per scope of this object that is currently open.
        self._open_scopes: list[_OwningScope | _InnerScope] = []
        self.market_bars = MarketBarRepository(session)
        self.corporate_actions = CorporateActionRepository(session)
        self.corporate_action_applications = CorporateActionApplicationRepository(session)
        self.universe_snapshots = UniverseSnapshotRepository(session)
        self.universe_versions = UniverseVersionRepository(session)
        self.raw_market_pool = RawMarketPoolRepository(session)
        self.signals = SignalRepository(session)
        self.order_intents = OrderIntentRepository(session)
        self.broker_account_snapshots = BrokerAccountSnapshotRepository(session)
        self.broker_orders = BrokerOrderRepository(session)
        self.fills = FillRepository(session)
        self.position_snapshots = PositionSnapshotRepository(session)
        self.cash_snapshots = CashSnapshotRepository(session)
        self.risk_snapshots = RiskSnapshotRepository(session)
        self.audit_logs = AuditLogRepository(session)
        self.run_manifests = RunManifestRepository(session)
        self.tracked_orders = TrackedOrderRepository(session)
        self.unapplied_fills = UnappliedFillRepository(session)
        self.strategy_control_states = StrategyControlStateRepository(session)
        self.strategy_runtime_states = StrategyRuntimeStateRepository(session)
        self.strategy_sleeves = StrategySleeveRepository(session)
        self.shadow_sleeves = ShadowSleeveRepository(session)
        self.ticker_lifecycles = TickerLifecycleRepository(session)
        self.dataset_versions = DatasetVersionsRepository(session)
        self.missing_bar_incidents = MissingBarIncidentsRepository(session)
        self.symbol_date_coverage = SymbolDateCoverageRepository(session)
        self.ingestion_runs = IngestionRunsRepository(session)
        self.checksums = ChecksumsRepository(session)
        self.ingestion_checkpoints = IngestionCheckpointsRepository(session)
        self.feature_dataset_versions = FeatureDatasetVersionsRepository(session)
        self.experiments_repository = ExperimentsRepository(session)
        self.metrics_summary_repository = MetricsSummaryRepository(session)
        self.reconciliation_snapshots = ReconciliationSnapshotRepository(session)
        self.runtime_soak_reports = RuntimeSoakReportRepository(session)

    def __enter__(self) -> "SorUnitOfWork":
        session = self.session
        owned = session.info.get(_OWNED_TRANSACTION_KEY)

        # Inside another scope only while the transaction that scope owns is still the
        # session's live one. If code in between committed or rolled back the session
        # itself, that transaction is gone and this scope owns the next one.
        if owned is not None and owned is session.get_transaction() and owned.is_active:
            self._open_scopes.append(_InnerScope(savepoint=session.begin_nested()))
            return self

        if not session.in_transaction():
            session.begin()
        self._open_scopes.append(_OwningScope(enclosing=owned))
        session.info[_OWNED_TRANSACTION_KEY] = session.get_transaction()
        return self

    def __exit__(self, exc_type, exc, tb) -> Literal[False]:
        session = self.session
        scope = self._open_scopes.pop()

        if isinstance(scope, _InnerScope):
            # Nothing to do if the code inside ended the transaction itself.
            if session.get_nested_transaction() is scope.savepoint:
                if exc_type is None and scope.savepoint.is_active:
                    scope.savepoint.commit()  # RELEASE SAVEPOINT; the outer scope commits
                else:
                    scope.savepoint.rollback()
            return False

        try:
            if exc_type is None:
                session.commit()
            else:
                session.rollback()
        finally:
            if scope.enclosing is None:
                session.info.pop(_OWNED_TRANSACTION_KEY, None)
            else:
                session.info[_OWNED_TRANSACTION_KEY] = scope.enclosing

        return False


@dataclass(frozen=True)
class _OwningScope:
    """An outermost scope; ``enclosing`` is what an abandoned outer scope had recorded."""

    enclosing: SessionTransaction | None


@dataclass(frozen=True)
class _InnerScope:
    savepoint: SessionTransaction
