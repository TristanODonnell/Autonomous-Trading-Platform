"""
Silent-failure sweep, part two: fallbacks that were logged but never counted,
and two that were not logged at all.

A warning in a log nobody tails is not a signal. Each place below keeps its
fallback exactly as it was and now also adds to ``ratp_incident_events_total``
so a fallback that happens every tick shows on a dashboard and can carry an
alert. Two cases were fully silent before: a held position counted as $0 by
the exposure caps because it has no price, and a broker equity of zero or
less sending the drawdown breaker to the ledger's equity.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import pytest

import autonomous_trading_platform.observability.swallowed_faults as swallowed_faults
from autonomous_trading_platform.contracts.common.enums import SignalDirection
from autonomous_trading_platform.contracts.trading.signal import Signal
from autonomous_trading_platform.execution.services.broker_event_stream_service import (
    BrokerEventStreamService,
)
from autonomous_trading_platform.execution.services.portfolio_construction_service import (
    PortfolioConstructionService,
)
from autonomous_trading_platform.execution.services.portfolio_drawdown_governance_service import (
    fetch_broker_equity,
)
from autonomous_trading_platform.execution.services.position_sizer import PositionSizer
from autonomous_trading_platform.safety.readers.portfolio_risk_state_reader import (
    PortfolioRiskStateReader,
)
from autonomous_trading_platform.safety.readers.risk_state_reader import (
    PositionAwareRiskStateReader,
)
from autonomous_trading_platform.safety.services.pre_trade_risk_service import (
    PreTradeRiskService,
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


def _record(caplog: pytest.LogCaptureFixture, event: str) -> Any:
    """The one log record of ``event``. Typed Any: the tests read the ``extra`` fields,
    which a LogRecord carries as attributes it does not declare."""
    matches = [record for record in caplog.records if record.getMessage() == event]
    assert len(matches) == 1, [record.getMessage() for record in caplog.records]
    return matches[0]


def _position(symbol: str, quantity: str, *, value: str | None, price: str | None = None):
    return SimpleNamespace(
        symbol=symbol,
        quantity=Decimal(quantity),
        market_value=Decimal(value) if value is not None else None,
        market_price=Decimal(price) if price is not None else None,
    )


# ── exposure caps: a held position with no price ─────────────────────────────


def test_a_held_position_with_no_price_is_reported_not_just_counted_as_zero(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        reader = PortfolioRiskStateReader.from_position_items(
            [
                _position("AAPL", "10", value="2000"),
                _position("HALT", "500", value=None),
                _position("GONE", "0", value=None),  # flat: nothing to value
            ],
            total_equity=Decimal("100000"),
        )

    # Safety N6: it has no value, price or cost, so its exposure is unknown. It is
    # named as such (the pre-trade check then refuses orders that add exposure;
    # tests/safety/test_exposure_caps_fail_closed.py) instead of passing as $0.
    assert reader.get_unvalued_symbols() == frozenset({"HALT"})
    assert reader.get_gross_exposure_usd() == Decimal("2000")
    assert reader.get_symbol_quantity("HALT") == Decimal("500")

    record = _record(caplog, "risk_state_reader.position_exposure_unknown")
    assert record.symbols == ["HALT"]
    assert record.levelno == logging.ERROR
    assert counter.adds[0][0] == 1
    assert counter.events() == ["risk_state_reader.position_exposure_unknown"]


def test_fully_priced_positions_report_nothing(counter: _Counter) -> None:
    PortfolioRiskStateReader.from_position_items(
        [_position("AAPL", "10", value="2000"), _position("MSFT", "5", value=None, price="400")],
        total_equity=Decimal("100000"),
    )

    assert counter.adds == []


def test_a_broker_position_refresh_that_fails_is_counted(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    class _BrokerThatFails:
        def get_positions(self):
            raise RuntimeError("alpaca 503")

    reader = PositionAwareRiskStateReader(
        PortfolioRiskStateReader.from_position_items(
            [_position("MSFT", "46", value="24550.20")], total_equity=Decimal("100000")
        )
    )

    with caplog.at_level(logging.WARNING):
        refreshed = reader.refresh_from_broker(_BrokerThatFails())

    assert refreshed is False
    assert reader.get_gross_exposure() == pytest.approx(24_550.20)  # ledger view kept
    record = _record(caplog, "risk_state_reader.broker_positions_unavailable")
    assert record.exc_info is not None
    assert record.fallback == "ledger_snapshot"
    assert counter.events() == ["risk_state_reader.broker_positions_unavailable"]


# ── drawdown breaker: the equity it measures ─────────────────────────────────


def test_broker_equity_fetch_failure_is_counted(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    def _raise() -> dict[str, Any]:
        raise ConnectionError("broker unreachable")

    with caplog.at_level(logging.WARNING):
        equity = fetch_broker_equity(SimpleNamespace(get_account=_raise))

    assert equity is None
    _record(caplog, "portfolio_drawdown_governance.broker_equity_unavailable")
    assert counter.events() == ["portfolio_drawdown_governance.broker_equity_unavailable"]


@pytest.mark.parametrize(
    "payload", [{"equity": "0"}, {"equity": "-12.5"}, {"equity": "nan"}, {"cash": "100"}]
)
def test_broker_equity_that_cannot_be_used_is_reported(
    payload: dict[str, str], counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    """Zero, negative, not-a-number or missing equity fell back to the ledger without a word
    (not-a-number was passed on as the equity). It is reported, and the caller skips the
    cycle instead of measuring the ledger."""
    with caplog.at_level(logging.WARNING):
        equity = fetch_broker_equity(SimpleNamespace(get_account=lambda: payload))

    assert equity is None
    record = _record(caplog, "portfolio_drawdown_governance.broker_equity_unusable")
    assert record.fallback == "cycle_skipped"
    assert counter.events() == ["portfolio_drawdown_governance.broker_equity_unusable"]


def test_usable_broker_equity_is_returned_and_counts_nothing(counter: _Counter) -> None:
    assert fetch_broker_equity(SimpleNamespace(get_account=lambda: {"equity": "98765.4"})) == (
        pytest.approx(98_765.4)
    )
    assert fetch_broker_equity(object()) is None  # no account endpoint at all: not a fault
    assert counter.adds == []


# ── order intents: an order dropped for want of a price ──────────────────────


class _Sizer:
    def compute_quantity(self, **kwargs: Any):
        raise AssertionError("no BUY signal in this test")


class _Risk(PreTradeRiskService):
    def __init__(self) -> None:
        self.checked: list[str] = []

    def assert_order_allowed(self, order_intent, now) -> None:  # type: ignore[override]
        self.checked.append(order_intent.symbol)


def test_an_exit_dropped_for_want_of_a_price_is_counted(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    risk = _Risk()
    service = PortfolioConstructionService(
        pre_trade_risk_service=risk, position_sizer=cast(PositionSizer, _Sizer())
    )
    bar = datetime(2025, 1, 2, 15, 30, tzinfo=UTC)
    sell = Signal(
        signal_id=UUID("00000000-0000-0000-0000-000000000601"),
        run_id=UUID("00000000-0000-0000-0000-000000000602"),
        timestamp=bar,
        bar_timestamp=bar,
        strategy_id="s1",
        symbol="HALT",
        direction=SignalDirection.SELL,
        confidence=1.0,
    )

    with caplog.at_level(logging.WARNING):
        intents = list(
            service.generate_order_intents(
                signals=[sell],
                positions={"HALT": 50, "AAPL": 10},
                prices={"AAPL": 200.0},  # no price for HALT
                run_id=UUID("00000000-0000-0000-0000-000000000501"),
                strategy_id="s1",
                bar_timestamp=bar,
                now=bar,
            )
        )

    # Unchanged: the priced exit goes out, the unpriced one is dropped.
    assert [intent.symbol for intent in intents] == ["AAPL"]
    record = _record(caplog, "order_intent.skipped_missing_price")
    assert record.symbol == "HALT"
    assert record.delta_qty == -50
    assert record.strategy_id == "s1"
    assert counter.events() == ["order_intent.skipped_missing_price"]


# ── broker event stream ──────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_stream_event_the_handler_could_not_apply_is_counted(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    async def _on_event(payload: dict[str, Any]) -> None:
        raise RuntimeError("fill could not be booked")

    service = BrokerEventStreamService(stream_client=SimpleNamespace(), on_event=_on_event)

    with caplog.at_level(logging.WARNING):
        await service._handle_event({"event": "fill", "order": {"id": "bo-001"}})

    record = _record(caplog, "stream_service.on_event_error")
    assert record.levelno == logging.ERROR
    assert record.exc_info is not None
    assert record.broker_order_id == "bo-001"
    assert counter.events() == ["stream_service.on_event_error"]


# ── corporate actions: the price a split's cash-in-lieu is valued at ─────────


def test_a_failed_corporate_action_price_fetch_is_counted(
    db_session, counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    from datetime import date

    from autonomous_trading_platform.contracts.common.enums import CorporateActionType, Side
    from autonomous_trading_platform.contracts.market.corporate_action import CorporateAction
    from autonomous_trading_platform.contracts.trading.fill import Fill
    from autonomous_trading_platform.execution.services.corporate_action_accounting_service import (
        CorporateActionAccountingService,
    )
    from autonomous_trading_platform.execution.services.strategy_sleeve_ledger_service import (
        StrategySleeveLedgerService,
    )
    from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

    run_id = UUID("00000000-0000-0000-0000-00000000aaaa")
    tick = datetime(2024, 6, 10, 13, 35, tzinfo=UTC)
    uow = SorUnitOfWork(db_session)
    StrategySleeveLedgerService().apply_fill(
        uow,
        fill=Fill(
            fill_id="f1",
            broker_order_id="o-f1",
            intent_id=UUID("00000000-0000-0000-0000-00000000bbbb"),
            run_id=run_id,
            timestamp=datetime(2024, 6, 7, 19, 50, tzinfo=UTC),
            symbol="NVDA",
            side=Side.BUY,
            quantity=Decimal("3"),
            price=Decimal("1207.185"),
        ),
        strategy_id="macd",
    )
    uow.corporate_actions.upsert(
        CorporateAction(
            action_id="s1",
            symbol="NVDA",
            action_type=CorporateActionType.SPLIT_FORWARD,
            effective_date=date(2024, 6, 10),
            split_ratio=Decimal("10"),
            cash_amount=None,
            currency="USD",
            new_symbol="",
            source="alpaca",
            ingested_at=datetime(2026, 10, 2, tzinfo=UTC),
        )
    )
    db_session.flush()

    def _no_prices(symbols: list[str]) -> dict[str, float]:
        raise TimeoutError("latest-trade endpoint timed out")

    with caplog.at_level(logging.WARNING):
        report = CorporateActionAccountingService().apply_due_actions(
            uow,
            as_of=tick.date(),
            timestamp=tick,
            price_provider=_no_prices,
            adjust_account_book=False,
            run_id=run_id,
        )

    assert report.applied_count == 1  # unchanged: the split is still applied
    record = _record(caplog, "corporate_actions.price_fetch_failed")
    assert record.symbols == ["NVDA"]
    assert record.exc_info is not None
    assert counter.events() == ["corporate_actions.price_fetch_failed"]


# ── percent caps with no equity to divide by ─────────────────────────────────


def _pct_cap_service(*, total_equity: str, **kwargs: Any) -> PreTradeRiskService:
    from unittest.mock import MagicMock

    from autonomous_trading_platform.safety.readers.risk_state_reader import StubRiskStateReader

    settings = MagicMock()
    settings.max_gross_exposure = 1_000_000.0
    settings.max_symbol_exposure = 500_000.0
    settings.max_daily_notional_traded = 500_000.0
    settings.max_reserved_cash = 1_000_000.0
    settings.max_portfolio_symbol_exposure_usd = None
    settings.max_portfolio_symbol_pct = None
    settings.max_sector_exposure_pct = None
    settings.default_max_sector_exposure_pct = None
    return PreTradeRiskService(
        settings=settings,
        risk_state_reader=StubRiskStateReader(),
        portfolio_risk_state_reader=PortfolioRiskStateReader(
            symbol_exposures_usd={"AAPL": Decimal("5000")}, total_equity=Decimal(total_equity)
        ),
        **kwargs,
    )


def _buy(symbol: str = "AAPL"):
    from autonomous_trading_platform.contracts.common.enums import OrderType, Side, TimeInForce
    from autonomous_trading_platform.contracts.trading.order_intent import OrderIntent

    now = datetime.now(UTC)
    return OrderIntent(
        intent_id=UUID("00000000-0000-0000-0000-000000000701"),
        idempotency_key="k-701",
        run_id=UUID("00000000-0000-0000-0000-000000000702"),
        strategy_id="strat-1",
        timestamp=now,
        bar_timestamp=now,
        symbol=symbol,
        side=Side.BUY,
        qty=Decimal("100"),
        order_type=OrderType.LIMIT,
        limit_price=Decimal("100"),
        time_in_force=TimeInForce.DAY,
        extended_hours=False,
        client_order_id="c-701",
    )


def test_a_symbol_percent_cap_with_no_equity_refuses_the_buy_and_counts_it(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    """With equity at zero the percentage was taken as 0%, so a 20% cap passed anything.
    Safety N6: the buy is refused and the refusal is counted."""
    from autonomous_trading_platform.safety.errors import ExposureNotComputableError

    service = _pct_cap_service(total_equity="0", max_portfolio_symbol_pct=0.20)

    with caplog.at_level(logging.WARNING), pytest.raises(ExposureNotComputableError):
        service.assert_order_allowed(_buy(), now=datetime.now(UTC))

    record = _record(caplog, "pre_trade_risk.percent_cap_no_equity_order_blocked")
    assert record.cap == "max_portfolio_symbol_pct"
    assert record.symbol == "AAPL"
    assert counter.events() == ["pre_trade_risk.percent_cap_no_equity_order_blocked"]


def test_a_sector_percent_cap_with_no_equity_refuses_the_buy_and_counts_it(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    from autonomous_trading_platform.safety.readers.sector_exposure_reader import (
        SectorExposureReader,
    )

    service = _pct_cap_service(
        total_equity="0",
        sector_exposure_reader=SectorExposureReader(
            symbol_exposures_usd={"AAPL": Decimal("5000")},
            symbol_sector_map={"AAPL": "Technology"},
            total_equity=Decimal("0"),
        ),
        default_max_sector_exposure_pct=0.30,
    )

    from autonomous_trading_platform.safety.errors import ExposureNotComputableError

    with caplog.at_level(logging.WARNING), pytest.raises(ExposureNotComputableError):
        service.assert_order_allowed(_buy(), now=datetime.now(UTC))

    record = _record(caplog, "pre_trade_risk.percent_cap_no_equity_order_blocked")
    assert record.cap == "max_sector_exposure_pct"
    assert record.sector == "Technology"
    assert counter.events() == ["pre_trade_risk.percent_cap_no_equity_order_blocked"]


def test_percent_caps_with_equity_report_nothing(counter: _Counter) -> None:
    service = _pct_cap_service(total_equity="1000000", max_portfolio_symbol_pct=0.20)

    service.assert_order_allowed(_buy(), now=datetime.now(UTC))

    assert counter.adds == []


# ── a sector cap that is set but has nothing to check against ────────────────


def test_a_configured_sector_cap_with_no_sector_data_is_reported(
    counter: _Counter, caplog: pytest.LogCaptureFixture
) -> None:
    """MAX_SECTOR_EXPOSURE_PCT set, no sector map handed in: reported when the service
    is built, and (safety N7) the buy is refused."""
    from autonomous_trading_platform.safety.errors import SectorCapNotEnforceableError

    with caplog.at_level(logging.WARNING):
        service = _pct_cap_service(
            total_equity="1000000",
            max_sector_exposure_pct={"Technology": 0.30},
            default_max_sector_exposure_pct=0.25,
        )

    record = _record(caplog, "pre_trade_risk.sector_cap_configured_not_enforced")
    assert record.sectors == ["Technology"]
    assert record.default_limit_pct == 0.25
    assert record.levelno == logging.ERROR
    assert counter.events() == ["pre_trade_risk.sector_cap_configured_not_enforced"]

    with pytest.raises(SectorCapNotEnforceableError):
        service.assert_order_allowed(_buy(), now=datetime.now(UTC))


def test_no_sector_cap_configured_reports_nothing(counter: _Counter) -> None:
    _pct_cap_service(total_equity="1000000")

    assert counter.adds == []


def test_a_sector_cap_with_sector_data_reports_nothing(counter: _Counter) -> None:
    from autonomous_trading_platform.safety.readers.sector_exposure_reader import (
        SectorExposureReader,
    )

    _pct_cap_service(
        total_equity="1000000",
        sector_exposure_reader=SectorExposureReader(
            symbol_exposures_usd={},
            symbol_sector_map={"AAPL": "Technology"},
            total_equity=Decimal("1000000"),
        ),
        default_max_sector_exposure_pct=0.30,
    )

    assert counter.adds == []
