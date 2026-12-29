"""Safety N6: an exposure cap that cannot be computed blocks; it does not pass.

(a) A held position with no market value and no price was counted as $0 by the gross
and per-symbol caps. It is now valued at cost when there is a cost, and when there is
nothing to value it with, orders that add exposure are refused until it has a price.
(b) With total equity zero or missing, a percent-of-equity cap computed 0% and passed
every order. It now refuses orders that add exposure.
Orders that only reduce a held position always pass these two checks.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from autonomous_trading_platform.contracts.common.enums import OrderType, Side, TimeInForce
from autonomous_trading_platform.contracts.trading.order_intent import OrderIntent
from autonomous_trading_platform.safety.errors import (
    ExposureNotComputableError,
    GrossExposureLimitExceededError,
    SafetyError,
)
from autonomous_trading_platform.safety.readers.portfolio_risk_state_reader import (
    PortfolioRiskStateReader,
)
from autonomous_trading_platform.safety.readers.risk_state_reader import (
    PositionAwareRiskStateReader,
    StubRiskStateReader,
)
from autonomous_trading_platform.safety.readers.sector_exposure_reader import SectorExposureReader
from autonomous_trading_platform.safety.services.pre_trade_risk_service import PreTradeRiskService

_NOW = datetime(2026, 11, 3, 15, 0, tzinfo=UTC)


def _position(
    symbol: str,
    quantity: str,
    *,
    value: str | None = None,
    price: str | None = None,
    cost: str | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        symbol=symbol,
        quantity=Decimal(quantity),
        market_value=Decimal(value) if value is not None else None,
        market_price=Decimal(price) if price is not None else None,
        avg_cost=Decimal(cost) if cost is not None else None,
    )


def _settings(**overrides: Any) -> MagicMock:
    settings = MagicMock()
    settings.max_gross_exposure = 100_000.0
    settings.max_symbol_exposure = 50_000.0
    settings.max_daily_notional_traded = 500_000.0
    settings.max_reserved_cash = 1_000_000.0
    settings.max_portfolio_symbol_exposure_usd = None
    settings.max_portfolio_symbol_pct = None
    settings.max_sector_exposure_pct = None
    settings.default_max_sector_exposure_pct = None
    for key, value in overrides.items():
        setattr(settings, key, value)
    return settings


def _intent(symbol: str, side: Side, qty: str, price: str = "100") -> OrderIntent:
    return OrderIntent(
        intent_id=UUID("00000000-0000-0000-0000-000000000801"),
        idempotency_key="k-801",
        run_id=UUID("00000000-0000-0000-0000-000000000802"),
        strategy_id="strat-1",
        timestamp=_NOW,
        bar_timestamp=_NOW,
        symbol=symbol,
        side=side,
        qty=Decimal(qty),
        order_type=OrderType.LIMIT,
        limit_price=Decimal(price),
        time_in_force=TimeInForce.DAY,
        extended_hours=False,
        client_order_id="c-801",
    )


def _service(positions: list[SimpleNamespace], **settings: Any) -> PreTradeRiskService:
    portfolio = PortfolioRiskStateReader.from_position_items(
        positions, total_equity=Decimal("100000")
    )
    return PreTradeRiskService(
        settings=_settings(**settings),
        risk_state_reader=PositionAwareRiskStateReader(portfolio),
        portfolio_risk_state_reader=portfolio,
    )


# ── (a) a held position with nothing to value it by ──────────────────────────


def test_a_position_with_no_price_is_valued_at_cost() -> None:
    reader = PortfolioRiskStateReader.from_position_items(
        [_position("AAPL", "10", value="2000"), _position("HALT", "500", cost="80")],
        total_equity=Decimal("100000"),
    )

    assert reader.get_symbol_exposure_usd("HALT") == Decimal("40000")
    assert reader.get_gross_exposure_usd() == Decimal("42000")
    assert reader.get_unvalued_symbols() == frozenset()


def test_a_position_with_no_price_and_no_cost_is_marked_unvalued() -> None:
    reader = PortfolioRiskStateReader.from_position_items(
        [_position("AAPL", "10", value="2000"), _position("HALT", "500")],
        total_equity=Decimal("100000"),
    )

    assert reader.get_unvalued_symbols() == frozenset({"HALT"})
    assert reader.get_symbol_quantity("HALT") == Decimal("500")
    assert PositionAwareRiskStateReader(reader).get_unvalued_symbols() == frozenset({"HALT"})
    assert StubRiskStateReader().get_unvalued_symbols() == frozenset()


def test_the_gross_cap_counts_a_position_valued_at_cost() -> None:
    """$2,000 AAPL + 500 HALT at a cost of $190 = $97,000 held. A $5,000 buy breaks the
    $100,000 gross cap; with HALT counted as $0 it sailed through."""
    service = _service(
        [_position("AAPL", "10", value="2000"), _position("HALT", "500", cost="190")]
    )

    with pytest.raises(GrossExposureLimitExceededError):
        service.assert_order_allowed(_intent("MSFT", Side.BUY, "50"), now=_NOW)


def test_a_buy_is_refused_while_a_held_position_cannot_be_valued() -> None:
    service = _service([_position("AAPL", "10", value="2000"), _position("HALT", "500")])

    with pytest.raises(ExposureNotComputableError, match="HALT") as refused:
        service.assert_order_allowed(_intent("MSFT", Side.BUY, "1"), now=_NOW)
    assert isinstance(refused.value, SafetyError)

    with pytest.raises(ExposureNotComputableError):
        service.assert_order_allowed(_intent("HALT", Side.BUY, "1"), now=_NOW)


def test_sells_that_reduce_a_position_pass_while_one_cannot_be_valued() -> None:
    service = _service([_position("AAPL", "10", value="2000"), _position("HALT", "500")])

    service.assert_order_allowed(_intent("AAPL", Side.SELL, "10", price="200"), now=_NOW)
    service.assert_order_allowed(_intent("HALT", Side.SELL, "500", price="1"), now=_NOW)


def test_a_sell_larger_than_the_holding_is_refused_while_one_cannot_be_valued() -> None:
    service = _service([_position("AAPL", "10", value="2000"), _position("HALT", "500")])

    with pytest.raises(ExposureNotComputableError):
        service.assert_order_allowed(_intent("AAPL", Side.SELL, "11", price="200"), now=_NOW)
    with pytest.raises(ExposureNotComputableError):
        service.assert_order_allowed(_intent("MSFT", Side.SELL, "1"), now=_NOW)


def test_fully_valued_positions_change_nothing() -> None:
    service = _service([_position("AAPL", "10", value="2000")])

    service.assert_order_allowed(_intent("MSFT", Side.BUY, "50"), now=_NOW)


# ── (b) a percent cap with no equity to take a percentage of ─────────────────


def _pct_service(total_equity: str, **kwargs: Any) -> PreTradeRiskService:
    return PreTradeRiskService(
        settings=_settings(max_gross_exposure=1_000_000.0, max_symbol_exposure=500_000.0),
        risk_state_reader=StubRiskStateReader(),
        portfolio_risk_state_reader=PortfolioRiskStateReader(
            symbol_exposures_usd={"AAPL": Decimal("5000")},
            total_equity=Decimal(total_equity),
            symbol_quantities={"AAPL": Decimal("50")},
        ),
        **kwargs,
    )


@pytest.mark.parametrize("equity", ["0", "-5", "NaN"])
def test_a_symbol_percent_cap_refuses_a_buy_when_equity_is_unusable(equity: str) -> None:
    service = _pct_service(equity, max_portfolio_symbol_pct=0.20)

    with pytest.raises(ExposureNotComputableError, match="max_portfolio_symbol_pct"):
        service.assert_order_allowed(_intent("AAPL", Side.BUY, "100"), now=_NOW)


def test_a_symbol_percent_cap_still_lets_a_reducing_sell_through_without_equity() -> None:
    service = _pct_service("0", max_portfolio_symbol_pct=0.20)

    service.assert_order_allowed(_intent("AAPL", Side.SELL, "50"), now=_NOW)


def test_a_sector_percent_cap_refuses_a_buy_when_equity_is_unusable() -> None:
    service = _pct_service(
        "0",
        sector_exposure_reader=SectorExposureReader(
            symbol_exposures_usd={"AAPL": Decimal("5000")},
            symbol_sector_map={"AAPL": "Technology"},
            total_equity=Decimal("0"),
        ),
        default_max_sector_exposure_pct=0.30,
    )

    with pytest.raises(ExposureNotComputableError, match="max_sector_exposure_pct"):
        service.assert_order_allowed(_intent("AAPL", Side.BUY, "100"), now=_NOW)


def test_without_a_percent_cap_missing_equity_blocks_nothing() -> None:
    service = _pct_service("0")

    service.assert_order_allowed(_intent("AAPL", Side.BUY, "100"), now=_NOW)


def test_percent_caps_with_equity_are_unchanged() -> None:
    service = _pct_service("1000000", max_portfolio_symbol_pct=0.20)

    service.assert_order_allowed(_intent("AAPL", Side.BUY, "100"), now=_NOW)
