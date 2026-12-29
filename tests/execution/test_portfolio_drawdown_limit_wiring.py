"""
[9.8 #5] The operator's ``max_drawdown_limit`` is read on the trading path.
[8.8 #1] A portfolio drawdown breach trips the real kill switch.

The platform replay (the "two-year backtest"), paper and live all run the same
``run_trading_cycle``; its portfolio drawdown guard is
``_evaluate_portfolio_governance_for_trading``. These tests call that guard with a
real database, real repositories and a broker stub that only reports equity.

Before: the guard read ``portfolio_max_drawdown_pct`` (0.15) only, so the
``max_drawdown_limit`` an operator or a replay fixture set (0.12 in
``two_year_full.yaml``) was read by nothing, and no caller handed the guard a kill
switch, so ``activate_kill_switch`` paused trading without enabling the switch.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session

import autonomous_trading_platform.scheduler.cycles.run_allocation_rebalance_cycle as rebalance
import autonomous_trading_platform.scheduler.cycles.run_trading_cycle as trading
from autonomous_trading_platform.application.services.platform_replay import initial_state_hooks
from autonomous_trading_platform.execution.services.portfolio_drawdown_governance_service import (
    PortfolioDrawdownConfig,
)
from autonomous_trading_platform.runtime.services.runtime_control_service import (
    RuntimeControlService,
)
from autonomous_trading_platform.safety.errors import KillSwitchEnabledError
from autonomous_trading_platform.safety.services.kill_switch_service import KillSwitchService
from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
from autonomous_trading_platform.storage.sor.models.runtime_control_state import (
    RuntimeControlState,
)
from autonomous_trading_platform.storage.sor.repositories.core.kill_switch_state_repository import (
    KillSwitchStateRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.operator_settings_repository import (
    OperatorSettingsRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.portfolio_drawdown_governance_repository import (
    PortfolioDrawdownGovernanceRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.runtime_control_state_repository import (
    RuntimeControlStateRepository,
)

_LOGGER = logging.getLogger("test.portfolio_drawdown_limit_wiring")


def _broker(equity: float) -> SimpleNamespace:
    return SimpleNamespace(get_account=lambda: {"equity": str(equity)})


def _settings(db_session: Session, **values) -> None:
    initial_state_hooks._apply_operator_settings(
        session=db_session, patch=values, now=datetime.now(UTC)
    )
    db_session.flush()


def _trading_guard(db_session: Session, equity: float) -> str | None:
    return trading._evaluate_portfolio_governance_for_trading(
        session=db_session,
        logger=_LOGGER,
        component="test",
        broker_client=_broker(equity),
    )


def _breach_events(db_session: Session) -> list[AuditLogRow]:
    rows: list[AuditLogRow] = (
        db_session.query(AuditLogRow)
        .filter(AuditLogRow.event_type == "PORTFOLIO_DRAWDOWN_BREACH")
        .all()
    )
    return rows


# ── [9.8 #5] the threshold ───────────────────────────────────────────────────


class _Row:
    def __init__(self, **values) -> None:
        self.portfolio_max_drawdown_pct = None
        self.portfolio_drawdown_action = None
        self.portfolio_drawdown_recovery_mode = None
        for key, value in values.items():
            setattr(self, key, value)


def test_the_tighter_of_the_two_limits_is_the_threshold() -> None:
    tighter_operator_limit = PortfolioDrawdownConfig.from_settings(
        _Row(portfolio_max_drawdown_pct=0.15, max_drawdown_limit="0.12")
    )
    tighter_portfolio_limit = PortfolioDrawdownConfig.from_settings(
        _Row(portfolio_max_drawdown_pct=0.08, max_drawdown_limit=0.12)
    )

    assert tighter_operator_limit.max_drawdown_pct == pytest.approx(0.12)
    assert tighter_operator_limit.threshold_source == "max_drawdown_limit"
    assert tighter_portfolio_limit.max_drawdown_pct == pytest.approx(0.08)
    assert tighter_portfolio_limit.threshold_source == "portfolio_max_drawdown_pct"


@pytest.mark.parametrize("unusable", [None, 0, "0", -0.1, "not-a-number", 1.5, float("nan")])
def test_an_unusable_operator_limit_never_loosens_or_zeroes_the_threshold(unusable) -> None:
    config = PortfolioDrawdownConfig.from_settings(
        _Row(portfolio_max_drawdown_pct=0.15, max_drawdown_limit=unusable)
    )

    assert config.max_drawdown_pct == pytest.approx(0.15)
    assert config.threshold_source == "portfolio_max_drawdown_pct"


def test_settings_without_the_field_keep_the_old_threshold() -> None:
    config = PortfolioDrawdownConfig.from_settings(_Row(portfolio_max_drawdown_pct=0.15))

    assert config.max_drawdown_pct == pytest.approx(0.15)


def test_trading_path_blocks_at_the_operators_max_drawdown_limit(db_session: Session) -> None:
    """13% down with a 12% limit: the 15% default no longer lets the cycle trade on."""
    _settings(
        db_session,
        max_drawdown_limit="0.12",
        portfolio_max_drawdown_pct="0.15",
        portfolio_drawdown_action="pause_new_trading",
    )

    assert _trading_guard(db_session, 100_000.0) is None
    assert _trading_guard(db_session, 89_000.0) is None  # 11% down: inside the limit
    assert _trading_guard(db_session, 87_000.0) == "portfolio_drawdown_governance_paused"

    (event,) = _breach_events(db_session)
    assert event.metadata_["threshold_pct"] == pytest.approx(0.12)
    assert event.metadata_["threshold_source"] == "max_drawdown_limit"
    assert event.metadata_["drawdown_pct"] == pytest.approx(0.13)


def test_warn_only_records_where_the_limit_fired_and_does_not_block(db_session: Session) -> None:
    """The replay fixtures' observe setting: the breach is recorded, trading goes on."""
    _settings(
        db_session,
        max_drawdown_limit="0.12",
        portfolio_max_drawdown_pct="0.15",
        portfolio_drawdown_action="warn_only",
        portfolio_drawdown_recovery_mode="auto_resume",
    )

    assert _trading_guard(db_session, 100_000.0) is None
    assert _trading_guard(db_session, 87_000.0) is None
    assert _trading_guard(db_session, 86_000.0) is None

    (event,) = _breach_events(db_session)
    assert event.metadata_["threshold_pct"] == pytest.approx(0.12)
    assert event.metadata_["triggered_action"] == "warn_only"
    assert KillSwitchService(KillSwitchStateRepository(session=db_session)).is_enabled() is False


def test_rebalance_path_reads_the_same_limit(db_session: Session) -> None:
    _settings(
        db_session,
        max_drawdown_limit="0.12",
        portfolio_max_drawdown_pct="0.15",
        portfolio_drawdown_action="pause_rebalancing",
    )
    settings_row = OperatorSettingsRepository(db_session).get_or_create_default()

    def _guard(equity: float) -> str | None:
        return rebalance._evaluate_portfolio_governance_for_rebalance(
            session=db_session,
            settings=settings_row,
            logger=_LOGGER,
            broker_client=_broker(equity),
        )

    assert _guard(100_000.0) is None
    assert _guard(87_000.0) == "portfolio_drawdown_governance_paused"


# ── [8.8 #1] the kill switch auto-trip ───────────────────────────────────────


def test_breach_with_activate_kill_switch_trips_the_real_kill_switch(db_session: Session) -> None:
    _settings(
        db_session,
        max_drawdown_limit="0.12",
        portfolio_max_drawdown_pct="0.15",
        portfolio_drawdown_action="activate_kill_switch",
    )
    kill_switch = KillSwitchService(KillSwitchStateRepository(session=db_session))

    assert _trading_guard(db_session, 100_000.0) is None
    assert kill_switch.is_enabled() is False

    assert _trading_guard(db_session, 87_000.0) == "portfolio_drawdown_governance_paused"

    # The dedicated kill switch table: what the live gate reads.
    assert kill_switch.is_enabled() is True
    with pytest.raises(KillSwitchEnabledError, match="portfolio_drawdown_breach"):
        kill_switch.assert_not_enabled()
    # The runtime control row: what the trading cycle's first block check reads.
    control = db_session.query(RuntimeControlState).one()
    assert control.kill_switch_enabled is True
    assert (
        RuntimeControlService(
            RuntimeControlStateRepository(session=db_session)
        ).get_cycle_block_reason(expected_trading_mode="paper")
        == "kill_switch_enabled"
    )
    # The governance row and the audit trail say the switch was tripped.
    state = PortfolioDrawdownGovernanceRepository(db_session).get_current_state()
    assert state.kill_switch_auto_activated is True
    assert state.governance_paused is True
    assert state.rebalancing_paused is True
    (event,) = _breach_events(db_session)
    assert event.metadata_["kill_switch_activated"] is True


def test_the_tripped_switch_stays_on_when_equity_recovers(db_session: Session) -> None:
    """Freeze until human reset (safety doctrine 7): a recovery does not clear it."""
    _settings(
        db_session,
        max_drawdown_limit="0.12",
        portfolio_drawdown_action="activate_kill_switch",
        portfolio_drawdown_recovery_mode="auto_resume",
    )
    _trading_guard(db_session, 100_000.0)
    _trading_guard(db_session, 87_000.0)

    _trading_guard(db_session, 100_000.0)

    assert KillSwitchService(KillSwitchStateRepository(session=db_session)).is_enabled() is True


def test_a_drawdown_inside_the_limit_does_not_trip_the_switch(db_session: Session) -> None:
    _settings(
        db_session,
        max_drawdown_limit="0.12",
        portfolio_drawdown_action="activate_kill_switch",
    )

    assert _trading_guard(db_session, 100_000.0) is None
    assert _trading_guard(db_session, 89_000.0) is None

    assert KillSwitchService(KillSwitchStateRepository(session=db_session)).is_enabled() is False
    assert _breach_events(db_session) == []
