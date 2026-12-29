"""Duplicate orders across runs of the trading cycle ([3.8 #1], [3.8 #3]).

Every tick has a fresh ``run_id`` and the order IDs are seeded with it, so nothing
recognised an order a second run built for the same bar. These tests drive the real
cycle (evaluation stubbed to hand back chosen intents, a fake broker) and check both
directions: the duplicate is refused, and a legitimate order or exit still goes out.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest

import autonomous_trading_platform.execution.contexts.build_execution_context as execution_builder
import autonomous_trading_platform.scheduler.cycles.run_trading_cycle as cycle_module
from autonomous_trading_platform.contracts.common.enums import OrderStatus, Side
from autonomous_trading_platform.contracts.trading.order_intent import OrderIntent
from autonomous_trading_platform.execution.services.portfolio_construction_service import (
    PortfolioConstructionService,
)
from autonomous_trading_platform.safety.readers.order_activity_reader import (
    StubOrderActivityReader,
)
from autonomous_trading_platform.scheduler.common.trading_cycle_common import (
    build_trading_cycle_dependencies,
)
from autonomous_trading_platform.scheduler.cycles.run_trading_cycle import run_trading_cycle
from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
from autonomous_trading_platform.storage.sor.models.broker_orders import BrokerOrder
from autonomous_trading_platform.storage.sor.models.fills import Fill
from autonomous_trading_platform.storage.sor.models.run_manifests import RunManifestRow
from autonomous_trading_platform.storage.sor.models.tracked_orders import TrackedOrder
from tests.utilities.paper_trading_cycle_fixture import (
    PAPER_CYCLE_NOW_UTC,
    FakePaperBrokerClient,
)

_PRICES = {"SPY": 100.0, "QQQ": 100.0, "DIA": 100.0, "IWM": 100.0}

# (strategy_id, symbol, signed quantity): positive buys, negative sells.
IntentSpec = tuple[str, str, int]


class _RecordingBroker(FakePaperBrokerClient):
    """One list of submitted orders across the ticks of a test (the cycle builds a new
    client per tick), and positions the test can set."""

    submitted: list[dict[str, Any]] = []
    positions: list[dict[str, Any]] = []

    def get_positions(self) -> list[dict[str, Any]]:
        return list(type(self).positions)

    def submit_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        type(self).submitted.append(payload)
        response = super().submit_order(payload)
        response["id"] = f"paper-{len(type(self).submitted):06d}"
        return response


@pytest.fixture
def broker(seeded_paper_trading_cycle_fixture, monkeypatch) -> type[_RecordingBroker]:
    _RecordingBroker.submitted = []
    _RecordingBroker.positions = []
    monkeypatch.setattr(execution_builder, "AlpacaBrokerClient", _RecordingBroker)
    monkeypatch.setenv("MAX_SYMBOL_EXPOSURE", "10000000")
    return _RecordingBroker


def _run_tick(monkeypatch, *, now_utc: datetime, specs: list[IntentSpec]) -> None:
    """Run one tick whose evaluation hands back the intents ``specs`` describes, built
    the way the live path builds them (same ID seeding), for this tick's run."""

    def _evaluation(*, now_utc, trading_cycle_dependencies, manifest, universe_symbols=None):
        construction = PortfolioConstructionService(
            pre_trade_risk_service=object(),  # type: ignore[arg-type]
            position_sizer=object(),  # type: ignore[arg-type]
        )
        intents: list[OrderIntent] = [
            construction.build_order_intent(
                delta={"symbol": symbol, "delta_qty": delta},
                prices=_PRICES,
                run_id=manifest.run_id,
                strategy_id=strategy_id,
                bar_timestamp=manifest.bar_timestamp,
                now=now_utc,
            )
            for strategy_id, symbol, delta in specs
        ]
        return None, intents

    monkeypatch.setattr(cycle_module, "run_trading_evaluation_job", _evaluation)
    run_trading_cycle(now_utc=now_utc)


def _latest_manifest(db_session) -> RunManifestRow:
    db_session.expire_all()
    manifest: RunManifestRow | None = (
        db_session.query(RunManifestRow)
        .filter(RunManifestRow.notes == "5-minute trading cycle")
        .order_by(RunManifestRow.created_at.desc())
        .first()
    )
    assert manifest is not None
    return manifest


def _audit_events(db_session, event_type: str) -> list[AuditLogRow]:
    rows: list[AuditLogRow] = (
        db_session.query(AuditLogRow).filter(AuditLogRow.event_type == event_type).all()
    )
    return rows


def _sent(broker) -> list[tuple[str, str, str]]:
    return [(o["symbol"], o["side"], str(o["qty"])) for o in broker.submitted]


def test_the_trading_cycle_reads_order_activity_from_the_database(
    seeded_paper_trading_cycle_fixture,
) -> None:
    deps = build_trading_cycle_dependencies(now_utc=PAPER_CYCLE_NOW_UTC)

    idempotency_reader = deps.safety_context.order_idempotency_service.order_activity_reader
    throttle_reader = deps.safety_context.order_throttle_service.order_activity_reader
    assert not isinstance(idempotency_reader, StubOrderActivityReader)
    assert not isinstance(throttle_reader, StubOrderActivityReader)


def test_a_second_run_of_the_same_bar_does_not_send_the_order_again(
    broker, db_session, monkeypatch, capsys
) -> None:
    """The crash-and-rerun shape: the first run's order reached the broker, a second
    run of the same bar builds the same order under a new run_id."""
    specs = [("baseline_strategy", "SPY", 5)]

    _run_tick(monkeypatch, now_utc=PAPER_CYCLE_NOW_UTC, specs=specs)
    assert _sent(broker) == [("SPY", "buy", "5")]

    _run_tick(monkeypatch, now_utc=PAPER_CYCLE_NOW_UTC + timedelta(seconds=30), specs=specs)

    assert _sent(broker) == [("SPY", "buy", "5")], "the same order went to the broker twice"
    assert db_session.query(BrokerOrder).count() == 1
    # Refusing the duplicate is one skipped intent, not a failed tick or a freeze.
    assert _latest_manifest(db_session).status == "completed"
    assert "TRADING_FROZEN" not in capsys.readouterr().out


def test_the_next_bar_may_send_the_same_symbol_and_side_again(
    broker, db_session, monkeypatch
) -> None:
    specs = [("baseline_strategy", "SPY", 5)]

    _run_tick(monkeypatch, now_utc=PAPER_CYCLE_NOW_UTC, specs=specs)
    _run_tick(monkeypatch, now_utc=PAPER_CYCLE_NOW_UTC + timedelta(minutes=5), specs=specs)

    assert _sent(broker) == [("SPY", "buy", "5"), ("SPY", "buy", "5")]
    assert db_session.query(BrokerOrder).count() == 2


def test_the_idempotency_window_alone_stops_a_second_run_of_the_same_bar(
    broker, db_session, monkeypatch
) -> None:
    """[3.8 #3] With the same-bar repeat rule switched off, the 15-minute idempotency
    window is the only check left. Its key used to include the run id, so it could
    never match an order from an earlier run."""
    monkeypatch.setenv("BLOCK_REPEAT_ORDERS_SAME_BAR", "false")
    specs = [("baseline_strategy", "SPY", 5)]

    _run_tick(monkeypatch, now_utc=PAPER_CYCLE_NOW_UTC, specs=specs)
    _run_tick(monkeypatch, now_utc=PAPER_CYCLE_NOW_UTC + timedelta(seconds=30), specs=specs)

    assert _sent(broker) == [("SPY", "buy", "5")], "the same order went to the broker twice"
    assert db_session.query(BrokerOrder).count() == 1
    assert len(_audit_events(db_session, "ORDER_IDEMPOTENCY_DUPLICATE_DETECTED")) == 1
    assert _latest_manifest(db_session).status == "completed"


def test_the_idempotency_window_lets_the_next_bar_and_other_orders_through(
    broker, db_session, monkeypatch
) -> None:
    monkeypatch.setenv("BLOCK_REPEAT_ORDERS_SAME_BAR", "false")

    _run_tick(monkeypatch, now_utc=PAPER_CYCLE_NOW_UTC, specs=[("baseline_strategy", "SPY", 5)])
    # Same bar, second run: another symbol and the other side are different orders.
    _run_tick(
        monkeypatch,
        now_utc=PAPER_CYCLE_NOW_UTC + timedelta(seconds=30),
        specs=[("baseline_strategy", "QQQ", 5), ("baseline_strategy", "SPY", -2)],
    )
    # Next bar: the same order again is a new decision.
    _run_tick(
        monkeypatch,
        now_utc=PAPER_CYCLE_NOW_UTC + timedelta(minutes=5),
        specs=[("baseline_strategy", "SPY", 5)],
    )

    assert sorted(_sent(broker)) == sorted(
        [("SPY", "buy", "5"), ("QQQ", "buy", "5"), ("SPY", "sell", "2"), ("SPY", "buy", "5")]
    )
    assert _audit_events(db_session, "ORDER_IDEMPOTENCY_DUPLICATE_DETECTED") == []


def test_a_second_run_of_the_bar_still_sends_what_the_first_never_attempted(
    broker, db_session, monkeypatch
) -> None:
    _run_tick(monkeypatch, now_utc=PAPER_CYCLE_NOW_UTC, specs=[("baseline_strategy", "SPY", 5)])
    _run_tick(
        monkeypatch,
        now_utc=PAPER_CYCLE_NOW_UTC + timedelta(seconds=30),
        specs=[("baseline_strategy", "SPY", 5), ("baseline_strategy", "QQQ", 3)],
    )

    assert _sent(broker) == [("SPY", "buy", "5"), ("QQQ", "buy", "3")]
    assert _latest_manifest(db_session).status == "completed"


def test_the_same_intent_twice_in_one_run_is_sent_once_and_stays_tracked(
    broker, db_session, monkeypatch
) -> None:
    """A repeated intent has the same intent_id as the first. Booking the repeat as a
    rejection used to overwrite the first order's tracked row with REJECTED, so the
    order that did go out was never reconciled and its fill never booked."""
    specs = [("baseline_strategy", "SPY", 5), ("baseline_strategy", "SPY", 5)]

    _run_tick(monkeypatch, now_utc=PAPER_CYCLE_NOW_UTC, specs=specs)

    assert _sent(broker) == [("SPY", "buy", "5")]
    manifest = _latest_manifest(db_session)
    assert manifest.status == "completed"
    tracked = db_session.query(TrackedOrder).filter(TrackedOrder.run_id == manifest.run_id).all()
    assert len(tracked) == 1
    assert tracked[0].current_status != OrderStatus.REJECTED
    assert tracked[0].broker_order_id is not None
    assert db_session.query(Fill).count() == 1
    assert len(_audit_events(db_session, "ORDER_IDEMPOTENCY_DUPLICATE_DETECTED")) == 1


def test_refused_intents_do_not_use_up_the_hourly_cap(broker, db_session, monkeypatch) -> None:
    """Finding 19 shape: most intents of a bar are refused by the per-bar cap. Only the
    orders that went out count toward the hour."""
    monkeypatch.setenv("MAX_ORDERS_PER_BAR", "1")
    monkeypatch.setenv("MAX_ORDERS_PER_HOUR", "2")

    _run_tick(
        monkeypatch,
        now_utc=PAPER_CYCLE_NOW_UTC,
        specs=[
            ("baseline_strategy", "SPY", 5),
            ("baseline_strategy", "QQQ", 5),
            ("baseline_strategy", "DIA", 5),
        ],
    )
    assert _sent(broker) == [("SPY", "buy", "5")]

    _run_tick(
        monkeypatch,
        now_utc=PAPER_CYCLE_NOW_UTC + timedelta(minutes=5),
        specs=[("baseline_strategy", "QQQ", 5)],
    )

    assert _sent(broker) == [("SPY", "buy", "5"), ("QQQ", "buy", "5")]


def test_the_hourly_cap_counts_earlier_ticks_but_never_holds_back_an_exit(
    broker, db_session, monkeypatch
) -> None:
    monkeypatch.setenv("MAX_ORDERS_PER_HOUR", "2")
    broker.positions = [
        {
            "symbol": "IWM",
            "qty": "10",
            "avg_entry_price": "100",
            "current_price": "100",
            "market_value": "1000",
        }
    ]

    _run_tick(monkeypatch, now_utc=PAPER_CYCLE_NOW_UTC, specs=[("baseline_strategy", "SPY", 5)])
    _run_tick(
        monkeypatch,
        now_utc=PAPER_CYCLE_NOW_UTC + timedelta(minutes=5),
        specs=[("baseline_strategy", "QQQ", 5)],
    )
    assert len(broker.submitted) == 2

    # Third tick inside the hour: the cap of 2 is used up. The entry is refused; the
    # sell that only reduces the held IWM position goes out.
    _run_tick(
        monkeypatch,
        now_utc=PAPER_CYCLE_NOW_UTC + timedelta(minutes=10),
        specs=[("baseline_strategy", "IWM", -4), ("baseline_strategy", "DIA", 5)],
    )

    assert _sent(broker)[2:] == [("IWM", "sell", "4")]
    manifest = _latest_manifest(db_session)
    assert manifest.status == "completed"
    refused = [
        row
        for row in _audit_events(db_session, "ORDER_REJECTED_BY_THROTTLE")
        if row.run_id == str(manifest.run_id)
    ]
    assert [row.event_metadata["symbol"] for row in refused] == ["DIA"]
    assert "trailing hour" in refused[0].event_metadata["error"]

    # Once the hour has rolled the entry goes out again.
    _run_tick(
        monkeypatch,
        now_utc=PAPER_CYCLE_NOW_UTC + timedelta(minutes=70),
        specs=[("baseline_strategy", "DIA", 5)],
    )
    assert _sent(broker)[3:] == [("DIA", "buy", "5")]


def test_a_sell_that_would_open_a_short_is_not_treated_as_an_exit(
    broker, db_session, monkeypatch
) -> None:
    monkeypatch.setenv("MAX_ORDERS_PER_HOUR", "1")
    broker.positions = [
        {
            "symbol": "IWM",
            "qty": "2",
            "avg_entry_price": "100",
            "current_price": "100",
            "market_value": "200",
        }
    ]
    _run_tick(monkeypatch, now_utc=PAPER_CYCLE_NOW_UTC, specs=[("baseline_strategy", "SPY", 5)])

    _run_tick(
        monkeypatch,
        now_utc=PAPER_CYCLE_NOW_UTC + timedelta(minutes=5),
        specs=[("baseline_strategy", "IWM", -4), ("baseline_strategy", "QQQ", -1)],
    )

    # Selling 4 against 2 held, and selling a symbol that is not held, both add risk.
    assert _sent(broker) == [("SPY", "buy", "5")]
    assert Side.SELL.value not in {order["side"] for order in broker.submitted}
