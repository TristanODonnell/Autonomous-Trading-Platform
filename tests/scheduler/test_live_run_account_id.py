"""Safety N1: a live run is checked against the account the broker keys belong to.

The trading run manifest carried ``broker_account_id="paper"`` for every run, live
ones too, and the live gate compared the allowlist with that string: live was blocked
unless the owner allowlisted "paper", and then the allowlist protected nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.config.enums import TradingEnvironment
from autonomous_trading_platform.config.settings import Settings
from autonomous_trading_platform.contracts.common.enums import RunType
from autonomous_trading_platform.safety.environment_policy import EnvironmentSafetyPolicy
from autonomous_trading_platform.safety.errors import LiveTradingBlockedError
from autonomous_trading_platform.safety.services.kill_switch_service import KillSwitchService
from autonomous_trading_platform.safety.services.live_trading_gate_service import (
    LiveTradingGateService,
)
from autonomous_trading_platform.safety.services.runtime_gate_service import RuntimeGateService
from autonomous_trading_platform.safety.services.runtime_trading_guard_service import (
    RuntimeTradingGuardService,
)
from autonomous_trading_platform.scheduler.common.trading_cycle_common import (
    build_trading_run_manifest,
    resolve_broker_account_id_for_run,
)
from autonomous_trading_platform.storage.sor.repositories.core.kill_switch_state_repository import (
    KillSwitchStateRepository,
)

_NOW = datetime(2026, 11, 3, 14, 35, tzinfo=UTC)


class _Broker:
    def __init__(self, account: dict | Exception) -> None:
        self._account = account
        self.calls = 0

    def get_account(self) -> dict:
        self.calls += 1
        if isinstance(self._account, Exception):
            raise self._account
        return self._account


def _manifest(environment: TradingEnvironment, **kwargs):
    return build_trading_run_manifest(
        run_id=uuid4(),
        now_utc=_NOW,
        cycle_start=_NOW,
        cycle_end=_NOW,
        trading_environment=environment,
        **kwargs,
    )


def _live_guard(monkeypatch, db_session: Session, allowlist: str) -> RuntimeTradingGuardService:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://ratp:ratp_password@localhost:5432/x")
    monkeypatch.setenv("TRADING_ENVIRONMENT", "live")
    monkeypatch.setenv("NO_LIVE_TRADING", "false")
    monkeypatch.setenv("ENABLE_LIVE_TRADING", "true")
    monkeypatch.setenv("INCLUDE_LIVE_MODULES", "true")
    monkeypatch.setenv("LIVE_BROKER_API_KEY", "live-key")
    monkeypatch.setenv("LIVE_BROKER_API_SECRET", "live-secret")
    monkeypatch.setenv("LIVE_ALLOWED_ACCOUNT_IDS", allowlist)
    settings = Settings()
    policy = EnvironmentSafetyPolicy(settings)
    gate = RuntimeGateService()
    gate.arm(reason="test", armed_by="test")
    return RuntimeTradingGuardService(
        settings=settings,
        environment_policy=policy,
        runtime_gate_service=gate,
        live_trading_gate_service=LiveTradingGateService(
            environment_policy=policy,
            runtime_gate_service=gate,
            kill_switch_service=KillSwitchService(
                repository=KillSwitchStateRepository(session=db_session)
            ),
        ),
    )


def test_a_live_manifest_without_the_brokers_account_id_cannot_be_built() -> None:
    with pytest.raises(LiveTradingBlockedError, match="account"):
        _manifest(TradingEnvironment.LIVE)


def test_a_live_manifest_never_carries_the_placeholder() -> None:
    with pytest.raises(LiveTradingBlockedError, match="account"):
        _manifest(TradingEnvironment.LIVE, broker_account_id="paper")

    manifest = _manifest(TradingEnvironment.LIVE, broker_account_id="ACC-REAL-1")
    assert manifest.run_type is RunType.LIVE
    assert manifest.broker_account_id == "ACC-REAL-1"


def test_a_paper_manifest_keeps_its_account_label() -> None:
    assert _manifest(TradingEnvironment.PAPER).broker_account_id == "paper"


def test_the_live_account_id_is_read_from_the_broker() -> None:
    broker = _Broker({"id": "ACC-REAL-1", "equity": "1000"})
    assert (
        resolve_broker_account_id_for_run(
            trading_environment=TradingEnvironment.LIVE, broker_client=broker
        )
        == "ACC-REAL-1"
    )


@pytest.mark.parametrize(
    "account",
    [RuntimeError("broker down"), {}, {"id": None}, {"id": "  "}, {"id": "paper"}],
)
def test_a_live_run_is_blocked_when_the_account_id_cannot_be_read(account) -> None:
    with pytest.raises(LiveTradingBlockedError):
        resolve_broker_account_id_for_run(
            trading_environment=TradingEnvironment.LIVE, broker_client=_Broker(account)
        )


def test_a_live_run_is_blocked_without_a_broker_client() -> None:
    with pytest.raises(LiveTradingBlockedError):
        resolve_broker_account_id_for_run(
            trading_environment=TradingEnvironment.LIVE, broker_client=object()
        )


def test_a_paper_run_does_not_ask_the_broker() -> None:
    broker = _Broker(RuntimeError("must not be called"))
    assert (
        resolve_broker_account_id_for_run(
            trading_environment=TradingEnvironment.PAPER, broker_client=broker
        )
        is None
    )
    assert broker.calls == 0


def test_the_live_allowlist_is_checked_against_the_brokers_account(
    monkeypatch, db_session: Session
) -> None:
    guard = _live_guard(monkeypatch, db_session, allowlist="ACC-REAL-1")

    def run_for(account_id: str) -> None:
        resolved = resolve_broker_account_id_for_run(
            trading_environment=TradingEnvironment.LIVE,
            broker_client=_Broker({"id": account_id}),
        )
        manifest = _manifest(TradingEnvironment.LIVE, broker_account_id=resolved)
        guard.assert_trading_mode_allowed(
            account_id=manifest.broker_account_id, run_type=manifest.run_type
        )

    run_for("ACC-REAL-1")
    with pytest.raises(LiveTradingBlockedError, match="ACC-OTHER-9"):
        run_for("ACC-OTHER-9")


def test_allowlisting_the_placeholder_no_longer_opens_live_for_any_account(
    monkeypatch, db_session: Session
) -> None:
    guard = _live_guard(monkeypatch, db_session, allowlist="paper")
    resolved = resolve_broker_account_id_for_run(
        trading_environment=TradingEnvironment.LIVE,
        broker_client=_Broker({"id": "ACC-REAL-1"}),
    )
    manifest = _manifest(TradingEnvironment.LIVE, broker_account_id=resolved)

    with pytest.raises(LiveTradingBlockedError, match="not allowlisted"):
        guard.assert_trading_mode_allowed(
            account_id=manifest.broker_account_id, run_type=manifest.run_type
        )
