"""
Silent-failure sweep of ``safety/`` and ``execution/services/``.

Each test pins a place that used to catch an exception and carry on with
nothing logged and nothing counted. The fallback itself is unchanged (a gate
that read "closed" still reads "closed"); what changed is that the fault is
now a log line and an increment of ``ratp_incident_events_total``, and that a
reconciliation which could not read the broker's positions says so instead of
leaving the positions check out of its report.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

import autonomous_trading_platform.observability.swallowed_faults as swallowed_faults
from autonomous_trading_platform.contracts.runtime.reconciliation_report import (
    ReconciliationCheckType,
    ReconciliationStatus,
)
from autonomous_trading_platform.execution.services.external_broker_reconciliation_service import (
    ExternalBrokerReconciliationService,
)
from autonomous_trading_platform.execution.services.realised_slippage_service import (
    _FALLBACK_ADVERSE_THRESHOLD_BPS,
    _POLICY_METADATA_THRESHOLD_KEY,
    RealisedSlippageService,
)
from autonomous_trading_platform.observability.swallowed_faults import record_swallowed_fault
from autonomous_trading_platform.safety.errors import (
    KillSwitchEnabledError,
    RuntimeGateNotArmedError,
)
from autonomous_trading_platform.safety.services.live_trading_gate_service import (
    LiveTradingGateService,
)
from autonomous_trading_platform.strategy.services.strategy_evaluation_service import (
    StrategyEvaluationService,
)


class _Counter:
    def __init__(self) -> None:
        self.adds: list[tuple[int, dict[str, str]]] = []

    def add(self, amount: int, attributes: dict[str, str]) -> None:
        self.adds.append((amount, dict(attributes)))

    def events(self) -> list[str]:
        return [attributes["incident_type"] for _, attributes in self.adds]


@pytest.fixture
def counter(monkeypatch: pytest.MonkeyPatch) -> _Counter:
    fake = _Counter()
    monkeypatch.setattr(swallowed_faults, "incident_events", fake)
    return fake


def _messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records]


# ── the helper ───────────────────────────────────────────────────────────────


def test_helper_logs_with_the_exception_and_counts_once(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    logger = logging.getLogger("test.swallowed")

    with caplog.at_level(logging.WARNING, logger="test.swallowed"):
        try:
            raise RuntimeError("broker down")
        except RuntimeError as exc:
            record_swallowed_fault(logger, "probe.fetch_failed", component="probe", exc=exc)

    (record,) = caplog.records
    assert record.getMessage() == "probe.fetch_failed"
    assert record.levelno == logging.WARNING
    assert record.exc_info is not None
    assert record.error == "broker down"
    assert record.error_type == "RuntimeError"
    ((amount, attributes),) = counter.adds
    assert amount == 1
    assert attributes["component"] == "probe"
    assert attributes["incident_type"] == "probe.fetch_failed"


def test_helper_never_raises_into_the_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Broken:
        def add(self, *args, **kwargs) -> None:
            raise RuntimeError("metrics backend down")

    monkeypatch.setattr(swallowed_faults, "incident_events", _Broken())

    record_swallowed_fault(logging.getLogger("test.swallowed"), "probe.event", component="probe")


# ── external broker reconciliation ───────────────────────────────────────────


class _Broker:
    def __init__(self, *, fail: set[str]) -> None:
        self._fail = fail

    def get_account(self):
        if "account" in self._fail:
            raise RuntimeError("account endpoint 503")
        return {"cash": "1000.00", "equity": "1000.00"}

    def list_open_orders(self):
        if "orders" in self._fail:
            raise RuntimeError("orders endpoint 503")
        return []

    def get_positions(self):
        if "positions" in self._fail:
            raise TimeoutError("positions endpoint timed out")
        return []


def _reconciliation(db_session, *, fail: set[str]) -> ExternalBrokerReconciliationService:
    service = ExternalBrokerReconciliationService(
        broker_client=_Broker(fail=fail), session=db_session, environment="paper"
    )
    cash = SimpleNamespace(cash=Decimal("1000.00"), equity=Decimal("1000.00"))
    service._tracked_orders = SimpleNamespace(list_open_orders=lambda: [])  # type: ignore[assignment]
    service._cash_snapshots = SimpleNamespace(get_latest=lambda: cash)  # type: ignore[assignment]
    service._position_snapshots = SimpleNamespace(  # type: ignore[assignment]
        get_latest=lambda: SimpleNamespace(positions=[])
    )
    return service


def test_reconciliation_that_could_not_read_positions_is_not_reported_as_passed(
    db_session, counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    """Orders, cash and equity agree, positions could not be fetched: that is not a pass."""
    service = _reconciliation(db_session, fail={"positions"})

    with caplog.at_level(logging.WARNING):
        report = service.reconcile(str(uuid4()), now=datetime.now(UTC))

    position_checks = [
        check for check in report.checks if check.check_type is ReconciliationCheckType.POSITIONS
    ]
    assert len(position_checks) == 1
    assert position_checks[0].status is ReconciliationStatus.FAILED
    assert "fetch failed" in (position_checks[0].detail or "")
    assert report.overall_status is ReconciliationStatus.FAILED
    assert "reconciliation.broker_positions_fetch_failed" in _messages(caplog)
    assert counter.events() == ["reconciliation.broker_positions_fetch_failed"]


def test_reconciliation_logs_and_counts_each_failed_broker_fetch(
    db_session, counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    service = _reconciliation(db_session, fail={"account", "orders", "positions"})

    with caplog.at_level(logging.WARNING):
        report = service.reconcile(str(uuid4()), now=datetime.now(UTC))

    assert report.overall_status is ReconciliationStatus.FAILED
    assert sorted(counter.events()) == [
        "reconciliation.broker_account_fetch_failed",
        "reconciliation.broker_open_orders_fetch_failed",
        "reconciliation.broker_positions_fetch_failed",
    ]
    failures = [
        record for record in caplog.records if record.getMessage().endswith("_fetch_failed")
    ]
    assert len(failures) == 3
    assert all(record.exc_info is not None for record in failures)


def test_a_clean_reconciliation_is_still_a_pass_and_counts_nothing(
    db_session, counter: _Counter
) -> None:
    report = _reconciliation(db_session, fail=set()).reconcile(str(uuid4()))

    assert report.overall_status is ReconciliationStatus.PASSED
    assert counter.adds == []


# ── realised slippage: the adverse-fill threshold ────────────────────────────


def test_an_unreadable_adverse_threshold_is_reported_as_unreadable(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    service = RealisedSlippageService(repository=SimpleNamespace())  # type: ignore[arg-type]
    existing = SimpleNamespace(
        intent_id="intent-1",
        policy_metadata={_POLICY_METADATA_THRESHOLD_KEY: "ten bps"},
    )

    with caplog.at_level(logging.WARNING):
        threshold = service._resolve_adverse_threshold(existing)  # type: ignore[arg-type]

    assert threshold == _FALLBACK_ADVERSE_THRESHOLD_BPS
    assert "fill_quality.adverse_threshold_unreadable" in _messages(caplog)
    unreadable = next(
        record
        for record in caplog.records
        if record.getMessage() == "fill_quality.adverse_threshold_unreadable"
    )
    assert unreadable.raw_value == "ten bps"
    assert unreadable.intent_id == "intent-1"
    assert counter.events() == ["fill_quality.adverse_threshold_unreadable"]


def test_a_readable_adverse_threshold_is_used_and_counts_nothing(counter: _Counter) -> None:
    service = RealisedSlippageService(repository=SimpleNamespace())  # type: ignore[arg-type]
    existing = SimpleNamespace(
        intent_id="intent-1", policy_metadata={_POLICY_METADATA_THRESHOLD_KEY: "25"}
    )

    assert service._resolve_adverse_threshold(existing) == Decimal("25")  # type: ignore[arg-type]
    assert counter.adds == []


# ── live trading gate: closed is closed, but an outage is not "disarmed" ─────


class _Policy:
    def __init__(self) -> None:
        self.settings = SimpleNamespace(trading_environment=None)

    def assert_environment_allowed(self) -> None:
        return None

    def assert_account_allowed(self, account_id: str) -> None:
        return None


def _gate(*, runtime_error: Exception | None, kill_switch_error: Exception | None):
    from autonomous_trading_platform.config.enums import TradingEnvironment

    def _raise_or_pass(error: Exception | None):
        def _check() -> None:
            if error is not None:
                raise error

        return _check

    policy = _Policy()
    policy.settings.trading_environment = TradingEnvironment.LIVE
    return LiveTradingGateService(
        environment_policy=policy,  # type: ignore[arg-type]
        runtime_gate_service=SimpleNamespace(  # type: ignore[arg-type]
            assert_runtime_gate_open=_raise_or_pass(runtime_error)
        ),
        kill_switch_service=SimpleNamespace(  # type: ignore[arg-type]
            assert_not_enabled=_raise_or_pass(kill_switch_error)
        ),
    )


def test_gate_closed_by_an_outage_stays_closed_and_is_reported(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    gate = _gate(runtime_error=None, kill_switch_error=ConnectionError("database is down"))

    with caplog.at_level(logging.WARNING):
        allowed = gate.can_trade_live("live-1")
        status = gate.get_gate_status("live-1")

    assert allowed is False
    assert status["kill_switch_ok"] is False
    assert status["overall_ok"] is False
    assert _messages(caplog).count("live_trading_gate.check_errored_gate_closed") == 2
    assert counter.events() == ["live_trading_gate.check_errored_gate_closed"] * 2
    assert all(record.exc_info is not None for record in caplog.records)


def test_gate_closed_by_a_gate_is_quiet(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    """Disarmed or kill switch on is the gate working, not a fault: no warning, no count."""
    disarmed = _gate(
        runtime_error=RuntimeGateNotArmedError("not armed"),
        kill_switch_error=KillSwitchEnabledError("kill switch on"),
    )

    with caplog.at_level(logging.WARNING):
        allowed = disarmed.can_trade_live("live-1")
        status = disarmed.get_gate_status("live-1")

    assert allowed is False
    assert status["runtime_ok"] is False
    assert status["kill_switch_ok"] is False
    assert caplog.records == []
    assert counter.adds == []


def test_open_gate_is_still_open(counter: _Counter) -> None:
    gate = _gate(runtime_error=None, kill_switch_error=None)

    assert gate.can_trade_live("live-1") is True
    assert gate.get_gate_status("live-1")["overall_ok"] is True
    assert counter.adds == []


# ── strategy evaluation: a name with no context ──────────────────────────────


def test_symbols_skipped_for_want_of_a_context_are_named_and_counted(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    contexts = {"AAPL": "aapl-context", "MSFT": None, "THIN": None}
    evaluated: list[object] = []
    service = StrategyEvaluationService(
        context_builder=SimpleNamespace(build=lambda **kwargs: contexts[kwargs["symbol"]]),
        universe_reader=SimpleNamespace(get_symbols_for_timestamp=lambda ts: list(contexts)),
        strategy=SimpleNamespace(  # type: ignore[arg-type]
            strategy_id="s1", evaluate_symbol=evaluated.append
        ),
    )

    with caplog.at_level(logging.INFO):
        result = service.evaluate(
            bar_timestamp=datetime(2026, 1, 5, 15, 0, tzinfo=UTC),
            run_id=uuid4(),
            evaluation_timestamp=datetime(2026, 1, 5, 15, 0, 5, tzinfo=UTC),
        )

    assert evaluated == ["aapl-context"]  # the name that had a context is evaluated as before
    assert result.signals == []
    skipped = next(
        record
        for record in caplog.records
        if record.getMessage() == "strategy_evaluation.symbols_skipped_no_context"
    )
    assert skipped.skipped_symbols == ["MSFT", "THIN"]
    assert skipped.skipped_count == 2
    assert skipped.universe_count == 3
    assert skipped.strategy_id == "s1"
    ((amount, attributes),) = counter.adds
    assert amount == 2
    assert attributes["component"] == "strategy.evaluation"
    assert attributes["incident_type"] == "strategy_evaluation.symbols_skipped_no_context"


def test_an_evaluation_with_every_context_logs_and_counts_nothing(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    service = StrategyEvaluationService(
        context_builder=SimpleNamespace(build=lambda **kwargs: object()),
        universe_reader=SimpleNamespace(get_symbols_for_timestamp=lambda ts: ["AAPL"]),
        strategy=SimpleNamespace(  # type: ignore[arg-type]
            strategy_id="s1", evaluate_symbol=lambda context: None
        ),
    )

    with caplog.at_level(logging.INFO):
        service.evaluate(
            bar_timestamp=datetime(2026, 1, 5, 15, 0, tzinfo=UTC),
            run_id=uuid4(),
            evaluation_timestamp=datetime(2026, 1, 5, 15, 0, 5, tzinfo=UTC),
        )

    assert "strategy_evaluation.symbols_skipped_no_context" not in _messages(caplog)
    assert counter.adds == []


# ── the counter is watched ───────────────────────────────────────────────────


def test_the_swallowed_fault_counter_has_an_alert_rule() -> None:
    """A counter no rule reads is a log line with extra steps."""
    from pathlib import Path

    import yaml

    config = yaml.safe_load(
        Path("infra/observability/prometheus/alerts/ratp-alerts.yaml").read_text(encoding="utf-8")
    )
    rules = [rule for group in config["groups"] for rule in group["rules"]]
    watching = [rule for rule in rules if "ratp_incident_events_total" in rule["expr"]]

    assert [rule["alert"] for rule in watching] == ["RATPSwallowedFaultsSustained"]
    (rule,) = watching
    assert rule["labels"]["severity"] == "warning"
    assert 'deployment_environment!="backtest"' in rule["expr"]
    # Names with no bars are routine; they are counted for the dashboard, not alerted on.
    assert 'incident_type!="strategy_evaluation.symbols_skipped_no_context"' in rule["expr"]
    assert "incident_type" in rule["expr"].split("sum by (")[1].split(")")[0]
