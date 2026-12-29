"""Safety N7: a sector cap that is configured and cannot be checked refuses the order.

The trading path builds its safety context with no symbol-to-sector map (the platform
has no sector data source), and the sector check returned at once without one. A cap
set in the environment therefore checked nothing. Now an order that adds exposure is
refused while the cap is set and there is no sector data; an order that only reduces
a held position passes; `UNKNOWN_SECTOR_POLICY=warn_allow` (the operator's explicit
"let unknown sectors through") keeps the order and the error log.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from autonomous_trading_platform.contracts.common.enums import OrderType, Side, TimeInForce
from autonomous_trading_platform.contracts.trading.order_intent import OrderIntent
from autonomous_trading_platform.safety.errors import (
    SafetyError,
    SectorCapNotEnforceableError,
)
from autonomous_trading_platform.safety.readers.portfolio_risk_state_reader import (
    PortfolioRiskStateReader,
)
from autonomous_trading_platform.safety.readers.risk_state_reader import (
    PositionAwareRiskStateReader,
)
from autonomous_trading_platform.safety.readers.sector_exposure_reader import SectorExposureReader
from autonomous_trading_platform.safety.services.pre_trade_risk_service import PreTradeRiskService

_NOW = datetime(2026, 11, 3, 15, 0, tzinfo=UTC)


def _intent(symbol: str, side: Side, qty: str) -> OrderIntent:
    return OrderIntent(
        intent_id=UUID("00000000-0000-0000-0000-000000000901"),
        idempotency_key="k-901",
        run_id=UUID("00000000-0000-0000-0000-000000000902"),
        strategy_id="strat-1",
        timestamp=_NOW,
        bar_timestamp=_NOW,
        symbol=symbol,
        side=side,
        qty=Decimal(qty),
        order_type=OrderType.LIMIT,
        limit_price=Decimal("100"),
        time_in_force=TimeInForce.DAY,
        extended_hours=False,
        client_order_id="c-901",
    )


def _service(**kwargs: Any) -> PreTradeRiskService:
    settings = MagicMock()
    settings.max_gross_exposure = 1_000_000.0
    settings.max_symbol_exposure = 500_000.0
    settings.max_daily_notional_traded = 500_000.0
    settings.max_reserved_cash = 1_000_000.0
    settings.max_portfolio_symbol_exposure_usd = None
    settings.max_portfolio_symbol_pct = None
    settings.max_sector_exposure_pct = None
    settings.default_max_sector_exposure_pct = None
    portfolio = PortfolioRiskStateReader(
        symbol_exposures_usd={"AAPL": Decimal("5000")},
        total_equity=Decimal("1000000"),
        symbol_quantities={"AAPL": Decimal("50")},
    )
    return PreTradeRiskService(
        settings=settings,
        risk_state_reader=PositionAwareRiskStateReader(portfolio),
        portfolio_risk_state_reader=portfolio,
        **kwargs,
    )


@pytest.mark.parametrize(
    "caps",
    [
        {"max_sector_exposure_pct": {"Technology": 0.30}},
        {"default_max_sector_exposure_pct": 0.25},
    ],
)
@pytest.mark.parametrize("policy", ["reject", "use_unknown_bucket"])
def test_a_buy_is_refused_while_a_sector_cap_has_no_sector_data(
    caps: dict[str, Any], policy: str
) -> None:
    service = _service(unknown_sector_policy=policy, **caps)

    with pytest.raises(SectorCapNotEnforceableError, match="sector") as refused:
        service.assert_order_allowed(_intent("AAPL", Side.BUY, "10"), now=_NOW)
    assert isinstance(refused.value, SafetyError)

    with pytest.raises(SectorCapNotEnforceableError):
        service.assert_order_allowed(_intent("MSFT", Side.BUY, "10"), now=_NOW)


def test_a_reducing_sell_passes_while_a_sector_cap_has_no_sector_data() -> None:
    service = _service(default_max_sector_exposure_pct=0.25)

    service.assert_order_allowed(_intent("AAPL", Side.SELL, "50"), now=_NOW)


def test_a_sell_beyond_the_holding_is_refused_while_a_sector_cap_has_no_sector_data() -> None:
    service = _service(default_max_sector_exposure_pct=0.25)

    with pytest.raises(SectorCapNotEnforceableError):
        service.assert_order_allowed(_intent("AAPL", Side.SELL, "51"), now=_NOW)


def test_the_operators_warn_allow_policy_keeps_the_order_and_logs_an_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        service = _service(default_max_sector_exposure_pct=0.25, unknown_sector_policy="warn_allow")

    service.assert_order_allowed(_intent("AAPL", Side.BUY, "10"), now=_NOW)
    reported = [
        record
        for record in caplog.records
        if record.getMessage() == "pre_trade_risk.sector_cap_configured_not_enforced"
    ]
    assert [record.levelno for record in reported] == [logging.ERROR]


def test_no_sector_cap_and_no_sector_data_refuses_nothing() -> None:
    service = _service()

    service.assert_order_allowed(_intent("AAPL", Side.BUY, "10"), now=_NOW)


def test_a_sector_cap_with_sector_data_is_enforced_as_before() -> None:
    service = _service(
        default_max_sector_exposure_pct=0.25,
        sector_exposure_reader=SectorExposureReader(
            symbol_exposures_usd={"AAPL": Decimal("5000")},
            symbol_sector_map={"AAPL": "Technology"},
            total_equity=Decimal("1000000"),
        ),
    )

    service.assert_order_allowed(_intent("AAPL", Side.BUY, "10"), now=_NOW)
