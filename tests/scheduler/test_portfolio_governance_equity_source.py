"""The drawdown guards measure the broker account, not the fill-by-fill ledger.

Findings 21 / 25: the ledger said $121k while the account held $97k, and a resync left it
3 AAPL over the broker for two sessions. Both cycles read live broker equity. The ledger
is used only where there is no broker account to ask (simulated runs). When a broker
account exists and its read fails, the guard does not take the ledger's number (its peak
only ratchets up and would keep it): the cycle is skipped. Any other failure inside the
guard skips the cycle as well (safety N2: it used to trade on).
"""

from __future__ import annotations

import logging
from decimal import Decimal
from types import SimpleNamespace

import pytest

import autonomous_trading_platform.scheduler.cycles.run_allocation_rebalance_cycle as rebalance
import autonomous_trading_platform.scheduler.cycles.run_trading_cycle as trading
from autonomous_trading_platform.execution.services.portfolio_drawdown_governance_service import (
    fetch_broker_equity,
)


class _FakeGovernanceService:
    """Records the equity the guard evaluates; never blocks."""

    seen_equity: list[float] = []

    def __init__(self, **kwargs) -> None:
        pass

    def evaluate(self, *, current_equity: float, config):
        type(self).seen_equity.append(current_equity)
        return SimpleNamespace(
            rebalancing_blocked=False,
            trading_blocked=False,
            drawdown_pct=0.0,
            threshold_pct=0.15,
            triggered_action=None,
        )

    def is_rebalancing_blocked(self) -> bool:
        return False

    def is_trading_blocked(self) -> bool:
        return False


def _patch(monkeypatch, module, *, ledger_equity: str) -> None:
    class FakeCashSnapshotRepository:
        def __init__(self, session) -> None:
            pass

        def get_latest(self):
            return SimpleNamespace(equity=Decimal(ledger_equity))

    class FakeOperatorSettingsRepository:
        def __init__(self, session) -> None:
            pass

        def get_or_create_default(self):
            return object()

    _FakeGovernanceService.seen_equity = []
    monkeypatch.setattr(module, "CashSnapshotRepository", FakeCashSnapshotRepository)
    monkeypatch.setattr(module, "PortfolioDrawdownGovernanceService", _FakeGovernanceService)
    monkeypatch.setattr(module, "PortfolioDrawdownGovernanceRepository", lambda session: None)
    monkeypatch.setattr(module, "AuditLogRepository", lambda session: None)
    if hasattr(module, "OperatorSettingsRepository"):
        monkeypatch.setattr(module, "OperatorSettingsRepository", FakeOperatorSettingsRepository)


def _broker(equity):
    return SimpleNamespace(get_account=lambda: {"equity": equity})


def _failing_broker():
    def _boom():
        raise RuntimeError("broker down")

    return SimpleNamespace(get_account=_boom)


def test_fetch_broker_equity_reads_the_account() -> None:
    assert fetch_broker_equity(_broker("97238.12")) == 97238.12


@pytest.mark.parametrize("client", [None, object(), _failing_broker(), _broker(None), _broker("0")])
def test_fetch_broker_equity_is_none_when_unusable(client) -> None:
    assert fetch_broker_equity(client) is None


def test_rebalance_guard_measures_broker_equity(monkeypatch) -> None:
    _patch(monkeypatch, rebalance, ledger_equity="121007")

    result = rebalance._evaluate_portfolio_governance_for_rebalance(
        session=object(),
        settings=object(),
        logger=logging.getLogger("test"),
        broker_client=_broker("97238.12"),
    )

    assert result is None
    assert _FakeGovernanceService.seen_equity == [97238.12]


@pytest.mark.parametrize("broker", [_failing_broker(), _broker(None), _broker("0")])
def test_rebalance_guard_skips_when_the_broker_account_cannot_be_read(monkeypatch, broker) -> None:
    _patch(monkeypatch, rebalance, ledger_equity="121007")

    result = rebalance._evaluate_portfolio_governance_for_rebalance(
        session=object(),
        settings=object(),
        logger=logging.getLogger("test"),
        broker_client=broker,
    )

    assert result == "portfolio_drawdown_equity_unavailable"
    assert _FakeGovernanceService.seen_equity == [], "the ledger's number must not reach the peak"


def test_rebalance_guard_uses_the_ledger_without_a_broker_client(monkeypatch) -> None:
    _patch(monkeypatch, rebalance, ledger_equity="96513")

    result = rebalance._evaluate_portfolio_governance_for_rebalance(
        session=object(), settings=object(), logger=logging.getLogger("test")
    )

    assert result is None
    assert _FakeGovernanceService.seen_equity == [96513.0]


def test_trading_guard_measures_broker_equity(monkeypatch) -> None:
    _patch(monkeypatch, trading, ledger_equity="121007")

    result = trading._evaluate_portfolio_governance_for_trading(
        session=object(),
        logger=logging.getLogger("test"),
        component="test",
        broker_client=_broker("97238.12"),
    )

    assert result is None
    assert _FakeGovernanceService.seen_equity == [97238.12]


@pytest.mark.parametrize("broker", [_failing_broker(), _broker(None), _broker("0")])
def test_trading_guard_skips_when_the_broker_account_cannot_be_read(monkeypatch, broker) -> None:
    _patch(monkeypatch, trading, ledger_equity="121007")

    result = trading._evaluate_portfolio_governance_for_trading(
        session=object(),
        logger=logging.getLogger("test"),
        component="test",
        broker_client=broker,
    )

    assert result == "portfolio_drawdown_equity_unavailable"
    assert _FakeGovernanceService.seen_equity == [], "the ledger's number must not reach the peak"


def test_trading_guard_uses_the_ledger_without_a_broker_account(monkeypatch) -> None:
    _patch(monkeypatch, trading, ledger_equity="96513")

    result = trading._evaluate_portfolio_governance_for_trading(
        session=object(),
        logger=logging.getLogger("test"),
        component="test",
        broker_client=object(),
    )

    assert result is None
    assert _FakeGovernanceService.seen_equity == [96513.0]


# ----------------------------------------------------------------------
# Safety N2: a guard that cannot be evaluated blocks; it does not wave the cycle on
# ----------------------------------------------------------------------


class _Session:
    def __init__(self) -> None:
        self.rollbacks = 0

    def rollback(self) -> None:
        self.rollbacks += 1


def _break_governance(monkeypatch, module) -> None:
    class _BrokenGovernanceService(_FakeGovernanceService):
        def evaluate(self, *, current_equity: float, config):
            raise RuntimeError("governance state write failed")

    monkeypatch.setattr(module, "PortfolioDrawdownGovernanceService", _BrokenGovernanceService)


def test_trading_guard_blocks_when_the_evaluation_fails(monkeypatch) -> None:
    _patch(monkeypatch, trading, ledger_equity="96513")
    _break_governance(monkeypatch, trading)
    session = _Session()

    result = trading._evaluate_portfolio_governance_for_trading(
        session=session,
        logger=logging.getLogger("test"),
        component="test",
        broker_client=_broker("97238.12"),
    )

    assert result == "portfolio_drawdown_governance_error"
    assert session.rollbacks == 1, "the session must stay usable for recording the skip"


def test_trading_guard_blocks_when_the_settings_cannot_be_read(monkeypatch) -> None:
    _patch(monkeypatch, trading, ledger_equity="96513")

    class _BrokenSettings:
        def __init__(self, session) -> None:
            pass

        def get_or_create_default(self):
            raise RuntimeError("operator settings unreadable")

    monkeypatch.setattr(trading, "OperatorSettingsRepository", _BrokenSettings)

    result = trading._evaluate_portfolio_governance_for_trading(
        session=_Session(),
        logger=logging.getLogger("test"),
        component="test",
        broker_client=_broker("97238.12"),
    )

    assert result == "portfolio_drawdown_governance_error"


def test_rebalance_guard_blocks_when_the_evaluation_fails(monkeypatch) -> None:
    _patch(monkeypatch, rebalance, ledger_equity="96513")
    _break_governance(monkeypatch, rebalance)
    session = _Session()

    result = rebalance._evaluate_portfolio_governance_for_rebalance(
        session=session,
        settings=object(),
        logger=logging.getLogger("test"),
        broker_client=_broker("97238.12"),
    )

    assert result == "portfolio_drawdown_governance_error"
    assert session.rollbacks == 1
