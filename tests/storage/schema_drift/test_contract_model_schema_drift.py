from __future__ import annotations

import logging
import os
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine

from autonomous_trading_platform.contracts.accounting.cash_snapshot import (
    CashSnapshot as CashSnapshotContract,
)
from autonomous_trading_platform.contracts.accounting.risk_snapshot import (
    RiskSnapshot as RiskSnapshotContract,
)
from autonomous_trading_platform.contracts.execution.fill_quality_record import (
    FillQualityRecord as FillQualityRecordContract,
)
from autonomous_trading_platform.contracts.governance.strategy_governance import (
    StrategyGovernanceRecord as StrategyGovernanceContract,
)
from autonomous_trading_platform.contracts.market.corporate_action import (
    CorporateAction as CorporateActionContract,
)
from autonomous_trading_platform.contracts.market.market_bar import (
    MarketBar as MarketBarContract,
)
from autonomous_trading_platform.contracts.runtime.audit_log import (
    AuditLogEvent as AuditLogContract,
)
from autonomous_trading_platform.contracts.runtime.dataset_version import (
    DatasetVersion as DatasetVersionContract,
)
from autonomous_trading_platform.contracts.runtime.experiment import (
    Experiment as ExperimentContract,
)
from autonomous_trading_platform.contracts.runtime.feature_dataset_version import (
    FeatureDatasetVersion as FeatureDatasetVersionContract,
)
from autonomous_trading_platform.contracts.runtime.ingestion_run import (
    IngestionRun as IngestionRunContract,
)
from autonomous_trading_platform.contracts.runtime.metrics_summary import (
    MetricsSummary as MetricsSummaryContract,
)
from autonomous_trading_platform.contracts.runtime.raw_market_symbol import (
    RawMarketPoolMembership as RawMarketPoolMembershipContract,
)
from autonomous_trading_platform.contracts.runtime.raw_market_symbol import (
    RawMarketPoolSnapshot as RawMarketPoolSnapshotContract,
)
from autonomous_trading_platform.contracts.runtime.raw_market_symbol import (
    RawMarketSymbol as RawMarketSymbolContract,
)
from autonomous_trading_platform.contracts.runtime.run_manifest import (
    RunManifest as RunManifestContract,
)
from autonomous_trading_platform.contracts.runtime.runtime_job_run import (
    RuntimeJobRun as RuntimeJobRunContract,
)
from autonomous_trading_platform.contracts.runtime.simulation_run import (
    SimulationRun as SimulationRunContract,
)
from autonomous_trading_platform.contracts.runtime.strategy_config import (
    StrategyConfig as StrategyConfigContract,
)
from autonomous_trading_platform.contracts.runtime.ticker_lifecycle_event import (
    TickerLifecycleEvent as TickerLifecycleEventContract,
)
from autonomous_trading_platform.contracts.runtime.trading_freeze import (
    TradingFreezeState as TradingFreezeStateContract,
)
from autonomous_trading_platform.contracts.runtime.universe_snapshot import (
    UniverseSnapshot as UniverseSnapshotContract,
)
from autonomous_trading_platform.contracts.runtime.universe_version import (
    UniverseMember as UniverseMemberContract,
)
from autonomous_trading_platform.contracts.runtime.universe_version import (
    UniverseVersion as UniverseVersionContract,
)
from autonomous_trading_platform.contracts.trading.broker_order import (
    BrokerOrder as BrokerOrderContract,
)
from autonomous_trading_platform.contracts.trading.fill import Fill as FillContract
from autonomous_trading_platform.contracts.trading.order_intent import (
    OrderIntent as OrderIntentContract,
)
from autonomous_trading_platform.contracts.trading.signal import Signal as SignalContract
from autonomous_trading_platform.contracts.trading.unapplied_fill import (
    UnappliedFill as UnappliedFillContract,
)
from autonomous_trading_platform.storage.sor.models import Base
from autonomous_trading_platform.storage.sor.models.audit_logs import (
    AuditLogRow,
)
from autonomous_trading_platform.storage.sor.models.broker_orders import (
    BrokerOrder as BrokerOrderOrm,
)
from autonomous_trading_platform.storage.sor.models.cash_snapshots import (
    CashSnapshot as CashSnapshotOrm,
)
from autonomous_trading_platform.storage.sor.models.corporate_actions import (
    CorporateAction as CorporateActionOrm,
)
from autonomous_trading_platform.storage.sor.models.dataset_versions import (
    DatasetVersions,
)
from autonomous_trading_platform.storage.sor.models.experiments import Experiments
from autonomous_trading_platform.storage.sor.models.feature_dataset_versions import (
    FeatureDatasetVersions,
)
from autonomous_trading_platform.storage.sor.models.fill_quality_metrics import (
    FillQualityMetrics,
)
from autonomous_trading_platform.storage.sor.models.fills import Fill as FillOrm
from autonomous_trading_platform.storage.sor.models.ingestion_runs import IngestionRuns
from autonomous_trading_platform.storage.sor.models.market_bars import (
    MarketBar as MarketBarOrm,
)
from autonomous_trading_platform.storage.sor.models.metrics_summary import (
    MetricsSummary as MetricsSummaryOrm,
)
from autonomous_trading_platform.storage.sor.models.order_intents import OrderIntents
from autonomous_trading_platform.storage.sor.models.raw_market_pool import (
    RawMarketPoolMembership as RawMarketPoolMembershipOrm,
)
from autonomous_trading_platform.storage.sor.models.raw_market_pool import (
    RawMarketPoolSnapshot as RawMarketPoolSnapshotOrm,
)
from autonomous_trading_platform.storage.sor.models.raw_market_pool import (
    RawMarketSymbol as RawMarketSymbolOrm,
)
from autonomous_trading_platform.storage.sor.models.risk_snapshots import (
    RiskSnapshot as RiskSnapshotOrm,
)
from autonomous_trading_platform.storage.sor.models.run_manifests import RunManifestRow
from autonomous_trading_platform.storage.sor.models.runtime_job_runs import RuntimeJobRuns
from autonomous_trading_platform.storage.sor.models.signals import Signal as SignalOrm
from autonomous_trading_platform.storage.sor.models.simulation_runs import SimulationRuns
from autonomous_trading_platform.storage.sor.models.strategy_configs import (
    StrategyConfigs,
)
from autonomous_trading_platform.storage.sor.models.strategy_governance import (
    StrategyGovernance,
)
from autonomous_trading_platform.storage.sor.models.ticker_lifecycle_event import (
    TickerLifecycleEvent as TickerLifecycleEventOrm,
)
from autonomous_trading_platform.storage.sor.models.trading_freeze_state import (
    TradingFreezeStateRow,
)
from autonomous_trading_platform.storage.sor.models.unapplied_fills import UnappliedFillRow
from autonomous_trading_platform.storage.sor.models.universe_snapshots import (
    UniverseSnapshot as UniverseSnapshotOrm,
)
from autonomous_trading_platform.storage.sor.models.universe_versions import (
    UniverseMember as UniverseMemberOrm,
)
from autonomous_trading_platform.storage.sor.models.universe_versions import (
    UniverseVersion as UniverseVersionOrm,
)
from tests.utilities.postgres import (
    TEST_POSTGRES_URL_ENV_VAR,
    postgres_unavailable,
    run_alembic,
)

from .schema_drift_helpers import (
    ContractOrmSchemaPair,
    assert_contract_matches_orm,
    assert_orm_matches_database,
    assert_table_matches_database,
)

SCHEMA_PAIRS: tuple[ContractOrmSchemaPair, ...] = (
    ContractOrmSchemaPair(
        contract=UnappliedFillContract,
        orm_model=UnappliedFillRow,
        expected_fields=tuple(UnappliedFillContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=TradingFreezeStateContract,
        orm_model=TradingFreezeStateRow,
        expected_fields=tuple(TradingFreezeStateContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=CashSnapshotContract,
        orm_model=CashSnapshotOrm,
        expected_fields=tuple(CashSnapshotContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=RiskSnapshotContract,
        orm_model=RiskSnapshotOrm,
        expected_fields=tuple(RiskSnapshotContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=FillQualityRecordContract,
        orm_model=FillQualityMetrics,
        expected_fields=tuple(FillQualityRecordContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=StrategyGovernanceContract,
        orm_model=StrategyGovernance,
        expected_fields=tuple(StrategyGovernanceContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=CorporateActionContract,
        orm_model=CorporateActionOrm,
        expected_fields=tuple(CorporateActionContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=MarketBarContract,
        orm_model=MarketBarOrm,
        expected_fields=tuple(MarketBarContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=AuditLogContract,
        orm_model=AuditLogRow,
        expected_fields=tuple(AuditLogContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=DatasetVersionContract,
        orm_model=DatasetVersions,
        expected_fields=tuple(DatasetVersionContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=ExperimentContract,
        orm_model=Experiments,
        expected_fields=tuple(ExperimentContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=FeatureDatasetVersionContract,
        orm_model=FeatureDatasetVersions,
        expected_fields=tuple(FeatureDatasetVersionContract.__annotations__),
    ),
    ContractOrmSchemaPair(
        contract=IngestionRunContract,
        orm_model=IngestionRuns,
        expected_fields=tuple(IngestionRunContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=MetricsSummaryContract,
        orm_model=MetricsSummaryOrm,
        expected_fields=tuple(MetricsSummaryContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=RunManifestContract,
        orm_model=RunManifestRow,
        expected_fields=tuple(RunManifestContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=RuntimeJobRunContract,
        orm_model=RuntimeJobRuns,
        expected_fields=tuple(RuntimeJobRunContract.__annotations__),
    ),
    ContractOrmSchemaPair(
        contract=SimulationRunContract,
        orm_model=SimulationRuns,
        expected_fields=tuple(SimulationRunContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=StrategyConfigContract,
        orm_model=StrategyConfigs,
        expected_fields=tuple(StrategyConfigContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=TickerLifecycleEventContract,
        orm_model=TickerLifecycleEventOrm,
        expected_fields=tuple(TickerLifecycleEventContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=UniverseSnapshotContract,
        orm_model=UniverseSnapshotOrm,
        expected_fields=tuple(UniverseSnapshotContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=UniverseVersionContract,
        orm_model=UniverseVersionOrm,
        expected_fields=tuple(UniverseVersionContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=UniverseMemberContract,
        orm_model=UniverseMemberOrm,
        expected_fields=tuple(UniverseMemberContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=BrokerOrderContract,
        orm_model=BrokerOrderOrm,
        expected_fields=tuple(BrokerOrderContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=FillContract,
        orm_model=FillOrm,
        expected_fields=tuple(FillContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=OrderIntentContract,
        orm_model=OrderIntents,
        expected_fields=tuple(OrderIntentContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=SignalContract,
        orm_model=SignalOrm,
        expected_fields=tuple(SignalContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=RawMarketSymbolContract,
        orm_model=RawMarketSymbolOrm,
        expected_fields=tuple(RawMarketSymbolContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=RawMarketPoolSnapshotContract,
        orm_model=RawMarketPoolSnapshotOrm,
        expected_fields=tuple(RawMarketPoolSnapshotContract.model_fields),
    ),
    ContractOrmSchemaPair(
        contract=RawMarketPoolMembershipContract,
        orm_model=RawMarketPoolMembershipOrm,
        expected_fields=tuple(RawMarketPoolMembershipContract.model_fields),
    ),
)

UNMAPPED_NOT_TESTED: tuple[tuple[str, str], ...] = (
    (
        "contracts.accounting.position_snapshot.PositionSnapshot / Position",
        "Composite persistence shape uses position_snapshots plus position_snapshot_items.",
    ),
    (
        "contracts.common.enums.*",
        "Shared enum definitions, not standalone runtime persistence contracts.",
    ),
    (
        "contracts.common.types.*",
        "Shared scalar aliases/validators, not standalone runtime persistence contracts.",
    ),
    (
        "contracts.execution.execution_policy_config.*",
        "Runtime configuration contracts; no direct SOR ORM model.",
    ),
    (
        "contracts.execution.execution_policy_result.*",
        "Runtime policy result contracts; no direct SOR ORM model.",
    ),
    (
        "contracts.runtime.feature_dataset_audit_record.FeatureDatasetAuditRecord",
        "Audit/view aggregate contract; no direct one-table ORM model.",
    ),
    (
        "contracts.trading.cost_breakdown.CostBreakdown",
        "Value-object contract embedded in execution calculations; no direct ORM model.",
    ),
    (
        "contracts.trading.slippage_measurement.SlippageMeasurement",
        "Value-object contract embedded in execution calculations; no direct ORM model.",
    ),
    (
        "contracts.validators.*",
        "Validation framework/results, not SOR persistence contracts.",
    ),
    (
        "storage.sor.models.allocation_overrides.AllocationOverrides",
        "Operational/governance table; no matching runtime contract found.",
    ),
    (
        "storage.sor.models.capital_allocation_policies.CapitalAllocationPolicies",
        "Operational/governance table; no matching runtime contract found.",
    ),
    (
        "storage.sor.models.checksums.Checksums",
        "Storage metadata table; no matching runtime contract found.",
    ),
    (
        "storage.sor.models.ingestion_checkpoint.IngestionCheckpoint",
        "Checkpoint table; no matching runtime contract found.",
    ),
    (
        "storage.sor.models.missing_bar_incidents.MissingBarIncidents",
        "Operational incident table; no matching runtime contract found.",
    ),
    (
        "storage.sor.models.operator_settings.OperatorSettingsRow",
        "Application settings table; no matching runtime contract found.",
    ),
    (
        "storage.sor.models.promotion_rules.PromotionRules",
        "Governance rule table; no matching runtime contract found.",
    ),
    (
        "storage.sor.models.runtime_control_state.RuntimeControlState",
        "Control-plane state table; no matching runtime contract found.",
    ),
    (
        "storage.sor.models.strategy_control_states.StrategyControlState",
        "Control-plane state table; no matching runtime contract found.",
    ),
    (
        "storage.sor.models.strategy_runtime_states.StrategyRuntimeState",
        "Runtime state table; no matching contract found.",
    ),
    (
        "storage.sor.models.symbol_date_coverage.SymbolDateCoverage",
        "Coverage metadata table; no matching runtime contract found.",
    ),
    (
        "storage.sor.models.universe_snapshots.UniverseSnapshot (DEPRECATED)",
        "Superseded by UniverseVersion + UniverseMember. Retained for historical data only.",
    ),
    (
        "storage.sor.models.tracked_orders.TrackedOrder",
        "Operational order tracking table; no matching runtime contract found.",
    ),
    (
        "storage.sor.models.position_snapshots.PositionSnapshot",
        "Header half of the composite PositionSnapshot contract (see the contracts entry above).",
    ),
    (
        "storage.sor.models.position_snapshot_items.PositionSnapshotItem",
        "Item half of the composite PositionSnapshot contract (see the contracts entry above).",
    ),
    (
        "storage.sor.models.runtime_gate_state.RuntimeGateState",
        "Single-row safety state (the live-trading runtime arm, backlog [9.8 #3]); read only "
        "through RuntimeGateService's RuntimeGateStateRecord protocol, no contract exists.",
    ),
)


# Tables that existed when the documentation check became real (backlog [2.3]) and that
# nobody has yet paired with a contract or reviewed. Their columns ARE checked against the
# migrated database (test_every_orm_table_matches_migrated_database); what is missing is the
# contract side. This list only shrinks: review an entry, then move it to SCHEMA_PAIRS or
# to UNMAPPED_NOT_TESTED with its reason, and lower the ceiling.
UNREVIEWED_MODELS: tuple[str, ...] = (
    "storage.sor.models.allocation_rebalance_history.AllocationRebalanceHistory",
    "storage.sor.models.bench_evaluations.BenchEvaluationRow",
    "storage.sor.models.black_litterman_research_runs.BlackLittermanResearchRunRow",
    "storage.sor.models.blended_metrics_snapshots.BlendedMetricsSnapshot",
    "storage.sor.models.broker_account_snapshots.BrokerAccountSnapshot",
    "storage.sor.models.corporate_action_applications.CorporateActionApplicationRow",
    "storage.sor.models.correlation_snapshots.CorrelationSnapshotRow",
    "storage.sor.models.correlation_snapshots.CovarianceSnapshotRow",
    "storage.sor.models.drawdown_governance_ladder_state.DrawdownGovernanceLadderStateRow",
    "storage.sor.models.drawdown_governance_ladder_transition.DrawdownGovernanceLadderTransitionRow",
    "storage.sor.models.factor_exposure_snapshots.FactorExposureSnapshotRow",
    "storage.sor.models.factor_exposure_snapshots.PortfolioFactorExposureRow",
    "storage.sor.models.factor_exposure_snapshots.StrategyFactorExposureRow",
    "storage.sor.models.factor_neutralization_runs.FactorNeutralizationRunRow",
    "storage.sor.models.governance_audit_events.GovernanceAuditEventRow",
    "storage.sor.models.kill_switch_state.KillSwitchState",
    "storage.sor.models.operational_alerts.OperationalAlert",
    "storage.sor.models.optimizer_runs.OptimizerRunRow",
    "storage.sor.models.portfolio_construction.PortfolioConstructionRunRow",
    "storage.sor.models.portfolio_construction.PortfolioNettedSignalRow",
    "storage.sor.models.portfolio_construction.PortfolioSignalBatchItemRow",
    "storage.sor.models.portfolio_construction.PortfolioSignalIntentRow",
    "storage.sor.models.portfolio_drawdown_governance_state.PortfolioDrawdownGovernanceState",
    "storage.sor.models.portfolio_memberships.PortfolioMembershipRow",
    "storage.sor.models.portfolio_memberships.PortfolioMembershipTransitionRow",
    "storage.sor.models.portfolio_reviews.PortfolioReviewDecisionRow",
    "storage.sor.models.portfolio_reviews.PortfolioReviewRow",
    "storage.sor.models.portfolio_reviews.PortfolioScorecardRow",
    "storage.sor.models.rebalance_runs.UniverseRebalanceRun",
    "storage.sor.models.reconciliation_snapshots.ReconciliationSnapshot",
    "storage.sor.models.risk_budget_snapshots.RiskBudgetSnapshotRow",
    "storage.sor.models.runtime_job_run_steps.RuntimeJobRunSteps",
    "storage.sor.models.runtime_soak_reports.RuntimeSoakReportRow",
    "storage.sor.models.shadow_comparison_snapshots.ShadowComparisonSnapshotRow",
    "storage.sor.models.shadow_divergences.ShadowDivergenceRow",
    "storage.sor.models.shadow_runs.ShadowRunRow",
    "storage.sor.models.strategy_health_state.StrategyHealthStateRow",
    "storage.sor.models.strategy_health_transitions.StrategyHealthTransitionRow",
    "storage.sor.models.strategy_live_performance_snapshots.StrategyLivePerformanceSnapshot",
    "storage.sor.models.strategy_live_performance_snapshots.StrategyShadowPerformanceSnapshot",
    "storage.sor.models.strategy_quality_score_history.StrategyQualityScoreHistory",
    "storage.sor.models.strategy_sleeves.ShadowSleeveLedgerRow",
    "storage.sor.models.strategy_sleeves.ShadowSleevePositionRow",
    "storage.sor.models.strategy_sleeves.ShadowSleeveSnapshotRow",
    "storage.sor.models.strategy_sleeves.StrategySleeveLedgerRow",
    "storage.sor.models.strategy_sleeves.StrategySleevePositionRow",
    "storage.sor.models.strategy_sleeves.StrategySleeveSnapshotRow",
    "storage.sor.models.universe_rotation_records.UniverseRotationRecord",
    "storage.sor.models.worker_result_submissions.WorkerResultSubmissionRow",
)
UNREVIEWED_MODELS_CEILING = 49


def _schema_pair_id(schema_pair: ContractOrmSchemaPair) -> str:
    return f"{schema_pair.contract.__name__}->{schema_pair.orm_model.__tablename__}"


@pytest.mark.parametrize("schema_pair", SCHEMA_PAIRS, ids=_schema_pair_id)
def test_contract_matches_orm_mapping(schema_pair: ContractOrmSchemaPair) -> None:
    assert_contract_matches_orm(schema_pair)


@pytest.fixture(scope="session")
def migrated_postgres_engine() -> Iterator[Engine]:
    database_url = _schema_drift_database_url()

    if database_url is None:
        postgres_unavailable(
            "Set STORAGE_SCHEMA_DRIFT_DATABASE_URL, TEST_POSTGRES_URL or a PostgreSQL "
            "DATABASE_URL to run migrated database schema drift checks."
        )
        raise AssertionError("unreachable")

    # In a subprocess, with DATABASE_URL set for the child only. This fixture is
    # session-scoped, and running the migration in this process left two things behind for
    # every later test: os.environ["DATABASE_URL"] pointing at this Postgres, and the
    # application's loggers disabled by alembic's logging setup.
    run_alembic("upgrade", "head", database_url=database_url)

    engine = create_engine(database_url)

    try:
        yield engine
    finally:
        engine.dispose()


# Read at import, before any fixture runs: what DATABASE_URL was when the session started.
_DATABASE_URL_AT_IMPORT = os.environ.get("DATABASE_URL")


@pytest.mark.integration
def test_migrated_engine_fixture_leaves_database_url_alone(
    migrated_postgres_engine: Engine,
) -> None:
    # The fixture is session-scoped. When it wrote os.environ["DATABASE_URL"] directly, every
    # test that ran after it and read DATABASE_URL (get_engine(), Settings()) was pointed at
    # this Postgres for the rest of the session instead of the SQLite default.
    assert os.environ.get("DATABASE_URL") == _DATABASE_URL_AT_IMPORT


@pytest.mark.integration
def test_migrated_engine_fixture_leaves_application_loggers_enabled(
    migrated_postgres_engine: Engine,
) -> None:
    # alembic's env.py calls logging.config.fileConfig, which disables every logger that
    # already exists. Run in this process, the migration silenced the application's loggers
    # for every later test that reads log records (caplog) in the same session.
    disabled = sorted(
        name
        for name, logger in logging.root.manager.loggerDict.items()
        if name.startswith("autonomous_trading_platform") and getattr(logger, "disabled", False)
    )

    assert disabled == []


@pytest.mark.integration
@pytest.mark.parametrize("schema_pair", SCHEMA_PAIRS, ids=_schema_pair_id)
def test_orm_matches_migrated_database_columns(
    schema_pair: ContractOrmSchemaPair,
    migrated_postgres_engine: Engine,
) -> None:
    assert_orm_matches_database(schema_pair, migrated_postgres_engine)


@pytest.mark.integration
@pytest.mark.parametrize("table_name", sorted(Base.metadata.tables))
def test_every_orm_table_matches_migrated_database(
    table_name: str,
    migrated_postgres_engine: Engine,
) -> None:
    """Column names and nullability of every table, not only the tables with a contract pair.

    The pair-based check above covers 27 of the tables. This covers all of them, so the
    tables still waiting for a contract review (UNREVIEWED_MODELS) are at least held to the
    migrations.
    """
    assert_table_matches_database(Base.metadata.tables[table_name], migrated_postgres_engine)


@pytest.mark.integration
def test_migrated_database_has_no_table_the_models_do_not_declare(
    migrated_postgres_engine: Engine,
) -> None:
    database_tables = set(inspect(migrated_postgres_engine).get_table_names())

    assert database_tables - {"alembic_version"} == set(Base.metadata.tables)


_MODELS_PREFIX = "storage.sor.models."


def _model_path(model: type) -> str:
    """A model's dotted path as UNMAPPED_NOT_TESTED writes it."""
    return f"{model.__module__.removeprefix('autonomous_trading_platform.')}.{model.__name__}"


def _models_by_table() -> dict[str, set[str]]:
    by_table: dict[str, set[str]] = {name: set() for name in Base.metadata.tables}
    for mapper in Base.registry.mappers:
        by_table[mapper.local_table.name].add(_model_path(mapper.class_))
    return by_table


def _listed_models(entries: tuple[tuple[str, str], ...]) -> set[str]:
    # An entry may carry a trailing note: "storage.sor.models.x.Y (DEPRECATED)".
    return {entry.split(" ", 1)[0] for entry, _ in entries if entry.startswith(_MODELS_PREFIX)}


def test_unmapped_contracts_or_models_are_documented() -> None:
    """Every table is paired with a contract, listed with a reason, or counted as unreviewed.

    This used to assert only that UNMAPPED_NOT_TESTED was not empty, so a new table could be
    added with no drift check and nothing said so.
    """
    paired_tables = {pair.orm_model.__table__.name for pair in SCHEMA_PAIRS}
    documented = _listed_models(UNMAPPED_NOT_TESTED) | set(UNREVIEWED_MODELS)

    undocumented = sorted(
        f"{table} ({', '.join(sorted(models)) or 'no mapped class'})"
        for table, models in _models_by_table().items()
        if table not in paired_tables and not (models & documented)
    )

    assert not undocumented, (
        "tables with no contract pair in SCHEMA_PAIRS and no entry in UNMAPPED_NOT_TESTED. "
        "Pair each with its contract, or list it with the reason there is none:\n"
        + "\n".join(undocumented)
    )


def test_every_documented_reason_is_written() -> None:
    for entry, reason in UNMAPPED_NOT_TESTED:
        assert entry.strip() and reason.strip(), f"empty entry or reason: {(entry, reason)!r}"


def test_documented_models_still_exist() -> None:
    mapped = {path for models in _models_by_table().values() for path in models}
    stale = sorted((_listed_models(UNMAPPED_NOT_TESTED) | set(UNREVIEWED_MODELS)) - mapped)

    assert not stale, f"listed models that are no longer mapped; remove them: {stale}"


def test_unreviewed_models_list_only_shrinks() -> None:
    paired_models = {_model_path(pair.orm_model) for pair in SCHEMA_PAIRS}
    reviewed = _listed_models(UNMAPPED_NOT_TESTED)

    assert len(set(UNREVIEWED_MODELS)) == len(UNREVIEWED_MODELS), "duplicate entries"
    assert not set(UNREVIEWED_MODELS) & paired_models, "paired now: remove from UNREVIEWED_MODELS"
    assert not set(UNREVIEWED_MODELS) & reviewed, "listed with a reason now: remove it here"
    assert len(UNREVIEWED_MODELS) <= UNREVIEWED_MODELS_CEILING, (
        "UNREVIEWED_MODELS grew. A new table is paired with its contract in SCHEMA_PAIRS or "
        "listed with a reason in UNMAPPED_NOT_TESTED; it is not added to the unreviewed list."
    )


def _schema_drift_database_url() -> str | None:
    database_url = (
        os.environ.get("STORAGE_SCHEMA_DRIFT_DATABASE_URL")
        or os.environ.get(TEST_POSTGRES_URL_ENV_VAR)
        or os.environ.get("DATABASE_URL")
    )
    if database_url is None:
        return None
    if not database_url.startswith(("postgresql://", "postgresql+")):
        return None
    return database_url
