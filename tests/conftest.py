from __future__ import annotations

import os
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Imports nothing from the app, so it is safe ahead of the env block below.
from tests.utilities.network_guard import (
    DUMMY_PAPER_BROKER_API_KEY,
    DUMMY_PAPER_BROKER_API_SECRET,
    NetworkGuard,
)

# ── Env vars required before any app import ──────────────────────────────────
# Must run before anything imports autonomous_trading_platform: config.settings
# calls load_dotenv() at import, and .env's DATABASE_URL points at the dev
# Postgres. load_dotenv never overrides a variable that is already set, so these
# defaults win over .env (an explicit shell DATABASE_URL still wins, for
# integration runs). Previously this block ran after the app imports, and tests
# that use get_engine() truncated tables in the dev database.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TRADING_ENVIRONMENT", "paper")
os.environ.setdefault("NO_LIVE_TRADING", "true")
os.environ.setdefault("SHADOW_MODE_ENABLED", "false")
os.environ.setdefault("JWT_SECRET", "test-secret-do-not-use-in-prod-1234")
os.environ.setdefault("JWT_ALGORITHM", "HS256")
# Dummy broker credentials: config/broker_config_validator.py refuses to build Settings in
# paper mode without them, so the suite needs some. Set here, before load_dotenv runs, they
# also win over a developer's .env, so an unmarked test can never carry real paper keys.
# An explicit shell value still wins (the external Alpaca smoke tests are run that way).
os.environ.setdefault("PAPER_BROKER_API_KEY", DUMMY_PAPER_BROKER_API_KEY)
os.environ.setdefault("PAPER_BROKER_API_SECRET", DUMMY_PAPER_BROKER_API_SECRET)

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import JSON, String, Text, create_engine, event
from sqlalchemy.dialects import sqlite as _sqlite
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

from autonomous_trading_platform.api.dependencies import (  # noqa: E402
    get_alpaca_broker_client,
)
from autonomous_trading_platform.db import get_request_session  # noqa: E402
from tests.utilities.corporate_action_ingestion_cycle_fixture import (  # noqa: E402
    SeededCorporateActionIngestionCycleFixture,
    seed_corporate_action_ingestion_cycle_fixture,
)
from tests.utilities.experiment_pipeline_cycle_fixture import (  # noqa: E402
    SeededExperimentPipelineCycleFixture,
    seed_experiment_pipeline_cycle_fixture,
)
from tests.utilities.feature_pipeline_cycle_fixture import (  # noqa: E402
    SeededFeaturePipelineCycleFixture,
    seed_feature_pipeline_cycle_fixture,
)
from tests.utilities.historical_research_golden_path_fixture import (  # noqa: E402
    SeededHistoricalResearchGoldenPathFixture,
    seed_historical_research_golden_path_fixture,
)
from tests.utilities.market_backfill_cycle_fixture import (  # noqa: E402
    SeededMarketBackfillCycleFixture,
    seed_market_backfill_cycle_fixture,
)
from tests.utilities.market_ingestion_cycle_fixture import (  # noqa: E402
    SeededMarketIngestionCycleFixture,
    seed_market_ingestion_cycle_fixture,
)
from tests.utilities.paper_trading_cycle_fixture import (  # noqa: E402
    SeededPaperTradingCycleFixture,
    seed_paper_trading_cycle_fixture,
)
from tests.utilities.paper_trading_golden_path_fixture import (  # noqa: E402
    SeededPaperTradingGoldenPathFixture,
    seed_paper_trading_golden_path_fixture,
)

# ---------------------------------------------------------------------------
# SQLite compatibility shims for PostgreSQL-specific column types.
# Must be patched BEFORE any app models are imported so the type compiler
# sees the overrides when create_all() runs.
# ---------------------------------------------------------------------------

# JSONB → JSON
_sqlite.base.SQLiteTypeCompiler.visit_JSONB = (  # type: ignore[attr-defined]
    lambda self, type_, **kw: self.visit_JSON(JSON(), **kw)
)

# ARRAY → TEXT (stores as JSON string; sufficient for DDL-only test purposes)
_sqlite.base.SQLiteTypeCompiler.visit_ARRAY = (  # type: ignore[attr-defined]
    lambda self, type_, **kw: self.visit_TEXT(Text(), **kw)
)

# UUID → VARCHAR(36)
_sqlite.base.SQLiteTypeCompiler.visit_UUID = (  # type: ignore[attr-defined]
    lambda self, type_, **kw: self.visit_VARCHAR(String(36), **kw)
)

from autonomous_trading_platform.interfaces.rest.app import create_app  # noqa: E402
from autonomous_trading_platform.storage.sor.models import Base  # noqa: E402
from autonomous_trading_platform.storage.sor.models.runtime_job_runs import (  # noqa: E402,F401
    RuntimeJobRuns,
)
from autonomous_trading_platform.storage.sor.models.strategy_governance import (  # noqa: E402
    StrategyGovernance,
)

# ── Engine / session factory ─────────────────────────────────────────────────


_TestingSessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False)

JWT_SECRET = os.environ["JWT_SECRET"]
JWT_ALGORITHM = os.environ["JWT_ALGORITHM"]


@pytest.fixture(autouse=True)
def network_guard(request: pytest.FixtureRequest) -> Generator[NetworkGuard | None, None, None]:
    """Fail any test not marked ``external`` that opens a socket to a non-local host.

    See tests/utilities/network_guard.py for what the guard sees and what it does not.
    """
    if request.node.get_closest_marker("external") is not None:
        yield None
        return
    guard = NetworkGuard()
    with guard.active():
        yield guard
    message = guard.failure_message()
    if message is not None:
        pytest.fail(message, pytrace=False)


@pytest.fixture(autouse=True)
def _no_trading_freeze_left_in_the_process() -> Generator[None, None, None]:
    """A freeze that could not be written to a database (a mocked session, say) is held
    in the process so that it still stops trading. One test must not hand it to the next."""
    from autonomous_trading_platform.execution.services import (  # noqa: PLC0415
        trading_freeze_service,
    )

    trading_freeze_service.reset_unpersisted_freeze_for_tests()
    yield
    trading_freeze_service.reset_unpersisted_freeze_for_tests()


@pytest.fixture(scope="session", autouse=True)
def create_tables() -> None:
    """Create all ORM tables once for the test session."""
    Base.metadata.create_all(bind=_engine)


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    connection = _engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)

    nested = connection.begin_nested()

    @event.listens_for(session, "after_transaction_end")
    def restart_savepoint(session, transaction):
        nonlocal nested
        if transaction.nested and not transaction._parent.nested:
            session.expire_all()
            nested = connection.begin_nested()

    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture()
def client(db_session: Session) -> TestClient:
    app = create_app()

    def override_get_session():
        yield db_session

    app.dependency_overrides[get_request_session] = override_get_session
    # No broker in the unit suite. The real dependency builds an AlpacaBrokerClient, and
    # /portfolio/summary, /holdings and /allocation then ask paper-api.alpaca.markets first
    # and only fall back to the database when that call fails. So these routes' tests passed
    # by a swallowed network error, and with real paper keys in the environment they would
    # have answered from the real account instead of the seeded rows. A test that wants a
    # broker sets its own override on `client.app`.
    app.dependency_overrides[get_alpaca_broker_client] = lambda: None

    return TestClient(app, raise_server_exceptions=True)


# ── JWT helpers ───────────────────────────────────────────────────────────────


def make_token(role: str = "operator", sub: str = "test-user") -> str:
    payload = {
        "sub": sub,
        "role": role,
        "exp": datetime.now(UTC) + timedelta(hours=1),
    }
    return str(jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM))


def auth_headers(role: str = "operator") -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(role=role)}"}


# ── Seed helpers ──────────────────────────────────────────────────────────────


def seed_strategy_governance(
    session: Session,
    *,
    strategy_id: str | None = None,
    state: str = "approved_for_paper_trading",
) -> StrategyGovernance:
    row = StrategyGovernance(
        strategy_id=strategy_id or str(uuid.uuid4()),
        config_hash=str(uuid.uuid4()).replace("-", "")[:64],
        current_state=state,
        experiment_id=str(uuid.uuid4()),
        source_run_id=None,
        submitted_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        submitted_by="test",
    )
    session.add(row)
    session.flush()
    return row


@pytest.fixture()
def seeded_paper_trading_cycle_fixture(
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> SeededPaperTradingCycleFixture:
    return seed_paper_trading_cycle_fixture(
        session=db_session,
        data_root=tmp_path,
        monkeypatch=monkeypatch,
    )


@pytest.fixture()
def seeded_paper_trading_golden_path_fixture(
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> SeededPaperTradingGoldenPathFixture:
    return seed_paper_trading_golden_path_fixture(
        session=db_session,
        data_root=tmp_path,
        monkeypatch=monkeypatch,
    )


@pytest.fixture()
def seeded_market_ingestion_cycle_fixture(
    db_session,
    tmp_path,
    monkeypatch,
) -> SeededMarketIngestionCycleFixture:
    return seed_market_ingestion_cycle_fixture(
        session=db_session,
        data_root=tmp_path,
        monkeypatch=monkeypatch,
    )


@pytest.fixture()
def seeded_feature_pipeline_cycle_fixture(
    db_session,
    tmp_path,
    monkeypatch,
) -> SeededFeaturePipelineCycleFixture:
    return seed_feature_pipeline_cycle_fixture(
        session=db_session,
        data_root=tmp_path,
        monkeypatch=monkeypatch,
    )


@pytest.fixture()
def seeded_corporate_action_ingestion_cycle_fixture(
    db_session,
    tmp_path,
    monkeypatch,
) -> SeededCorporateActionIngestionCycleFixture:
    return seed_corporate_action_ingestion_cycle_fixture(
        session=db_session,
        data_root=tmp_path,
        monkeypatch=monkeypatch,
    )


@pytest.fixture()
def seeded_market_backfill_cycle_fixture(
    db_session,
    tmp_path,
    monkeypatch,
) -> SeededMarketBackfillCycleFixture:
    return seed_market_backfill_cycle_fixture(
        session=db_session,
        data_root=tmp_path,
        monkeypatch=monkeypatch,
    )


@pytest.fixture()
def seeded_historical_research_golden_path_fixture(
    db_session,
    tmp_path,
    monkeypatch,
) -> SeededHistoricalResearchGoldenPathFixture:
    return seed_historical_research_golden_path_fixture(
        session=db_session,
        data_root=tmp_path,
        monkeypatch=monkeypatch,
    )


@pytest.fixture()
def seeded_experiment_pipeline_cycle_fixture(
    db_session,
    tmp_path,
    monkeypatch,
) -> SeededExperimentPipelineCycleFixture:
    return seed_experiment_pipeline_cycle_fixture(
        session=db_session,
        data_root=tmp_path,
        monkeypatch=monkeypatch,
    )
