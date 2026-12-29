import logging
from datetime import datetime
from decimal import Decimal

from autonomous_trading_platform.config.settings import Settings
from autonomous_trading_platform.contracts.common.enums import Side
from autonomous_trading_platform.contracts.trading.order_intent import OrderIntent
from autonomous_trading_platform.observability import metrics
from autonomous_trading_platform.observability.swallowed_faults import record_swallowed_fault
from autonomous_trading_platform.safety.errors import (
    DailyNotionalLimitExceededError,
    ExposureNotComputableError,
    GrossExposureLimitExceededError,
    PortfolioSymbolExposureLimitExceededError,
    SectorCapNotEnforceableError,
    SectorConcentrationLimitExceededError,
    SymbolExposureLimitExceededError,
)
from autonomous_trading_platform.safety.readers.portfolio_risk_state_reader import (
    PortfolioRiskStateReader,
)
from autonomous_trading_platform.safety.readers.sector_exposure_reader import (
    SectorExposureReader,
)

logger = logging.getLogger(__name__)

_UNKNOWN_SECTOR_POLICIES = frozenset({"reject", "use_unknown_bucket", "warn_allow"})


class PreTradeRiskService:
    def __init__(
        self,
        settings: Settings,
        risk_state_reader,
        *,
        portfolio_risk_state_reader: PortfolioRiskStateReader | None = None,
        max_portfolio_symbol_exposure_usd: float | None = None,
        max_portfolio_symbol_pct: float | None = None,
        sector_exposure_reader: SectorExposureReader | None = None,
        max_sector_exposure_pct: dict[str, float] | None = None,
        default_max_sector_exposure_pct: float | None = None,
        unknown_sector_policy: str = "reject",
        audit_log_repo=None,
    ) -> None:
        self.settings = settings
        self.risk_state_reader = risk_state_reader
        self._portfolio_reader = portfolio_risk_state_reader
        self._max_portfolio_symbol_exposure_usd = self._resolve_optional_limit(
            explicit=max_portfolio_symbol_exposure_usd,
            configured=getattr(settings, "max_portfolio_symbol_exposure_usd", None),
        )
        self._max_portfolio_symbol_pct = self._resolve_optional_limit(
            explicit=max_portfolio_symbol_pct,
            configured=getattr(settings, "max_portfolio_symbol_pct", None),
        )
        self._sector_reader = sector_exposure_reader
        self._max_sector_exposure_pct: dict[str, float] = (
            max_sector_exposure_pct
            if max_sector_exposure_pct is not None
            else (getattr(settings, "max_sector_exposure_pct", None) or {})
        )
        self._default_max_sector_exposure_pct: float | None = (
            default_max_sector_exposure_pct
            if default_max_sector_exposure_pct is not None
            else getattr(settings, "default_max_sector_exposure_pct", None)
        )
        if unknown_sector_policy not in _UNKNOWN_SECTOR_POLICIES:
            raise ValueError(
                f"unknown_sector_policy must be one of {sorted(_UNKNOWN_SECTOR_POLICIES)}, "
                f"got {unknown_sector_policy!r}."
            )
        self._unknown_sector_policy = unknown_sector_policy
        self._audit_log_repo = audit_log_repo
        self._report_sector_cap_without_sector_data()

    def _configured_sector_caps(self) -> tuple[list[str], float | None]:
        """The sectors with their own cap, and the default cap (None when not set)."""
        per_sector = self._max_sector_exposure_pct
        sectors = sorted(per_sector) if isinstance(per_sector, dict) else []
        default = self._default_max_sector_exposure_pct
        has_default = isinstance(default, int | float) and not isinstance(default, bool)
        return sectors, (float(default) if has_default and default is not None else None)

    def _sector_cap_without_sector_data(self) -> bool:
        if self._sector_reader is not None:
            return False
        sectors, default = self._configured_sector_caps()
        return bool(sectors) or default is not None

    def _report_sector_cap_without_sector_data(self) -> None:
        """A sector cap is configured and this service was given no sector data.

        The cap cannot be checked. It is reported, at error level, each time the
        service is built, and `_assert_sector_concentration` refuses orders that add
        exposure (unless the operator's unknown-sector policy is `warn_allow`).
        """
        if not self._sector_cap_without_sector_data():
            return
        sectors, default = self._configured_sector_caps()
        record_swallowed_fault(
            logger,
            "pre_trade_risk.sector_cap_configured_not_enforced",
            component="safety.pre_trade_risk",
            level=logging.ERROR,
            sectors=sectors,
            default_limit_pct=default,
            reason="no sector map was given to the safety context",
            effect=(
                "orders are let through (UNKNOWN_SECTOR_POLICY=warn_allow)"
                if self._unknown_sector_policy == "warn_allow"
                else "orders that add exposure are refused"
            ),
        )

    def _refuse_sector_cap_without_sector_data(self, order_intent: OrderIntent) -> None:
        """Refuse an order that adds exposure while the sector cap cannot be checked.

        An order that only reduces a held position passes. So does everything under
        `warn_allow`: that policy is the operator saying an unknown sector may trade.
        """
        if self._unknown_sector_policy == "warn_allow":
            return
        held_qty = float(self.risk_state_reader.get_position_qty(order_intent.symbol))
        signed_qty = self._signed_order_qty(order_intent)
        if held_qty != 0 and held_qty * signed_qty < 0 and abs(signed_qty) <= abs(held_qty):
            return
        sectors, default = self._configured_sector_caps()
        raise SectorCapNotEnforceableError(
            f"Order for {order_intent.symbol} refused: a sector cap is configured "
            f"(sectors {sectors}, default {default}) and the safety context has no "
            "symbol-to-sector map, so the cap cannot be checked. Remove the cap from "
            "the configuration or supply the sector map."
        )

    def assert_order_allowed(self, order_intent: OrderIntent, now: datetime) -> None:
        order_notional = self._estimate_order_notional(order_intent)

        current_gross_exposure = float(self.risk_state_reader.get_gross_exposure())
        current_symbol_exposure = float(
            self.risk_state_reader.get_symbol_exposure(order_intent.symbol)
        )
        current_daily_notional = float(self.risk_state_reader.get_daily_notional_traded(now.date()))
        current_reserved_cash = float(self.risk_state_reader.get_reserved_cash())
        current_position_qty = float(self.risk_state_reader.get_position_qty(order_intent.symbol))

        if self._assert_exposure_computable(order_intent, current_position_qty):
            # A sell that only reduces a position whose value is unknown: it cannot
            # add exposure, and the dollar arithmetic below has no value to work
            # from. The daily notional cap still applies.
            if current_daily_notional + order_notional > float(
                self.settings.max_daily_notional_traded
            ):
                raise DailyNotionalLimitExceededError(
                    f"Projected daily notional {current_daily_notional + order_notional} "
                    f"exceeds limit {self.settings.max_daily_notional_traded}."
                )
            return

        exposure_delta = self._calculate_exposure_delta(
            order_intent=order_intent,
            order_notional=order_notional,
            current_position_qty=current_position_qty,
            current_symbol_exposure=current_symbol_exposure,
        )

        projected_gross_exposure = current_gross_exposure + exposure_delta
        projected_symbol_exposure = current_symbol_exposure + exposure_delta
        projected_daily_notional = current_daily_notional + order_notional

        if projected_gross_exposure > float(self.settings.max_gross_exposure):
            raise GrossExposureLimitExceededError(
                f"Projected gross exposure {projected_gross_exposure} exceeds "
                f"limit {self.settings.max_gross_exposure}."
            )

        # The symbol cap blocks orders that add exposure. An order that reduces an
        # over-cap position (a partial sell) must pass, or the position can never be
        # brought back under the cap (same rule as the portfolio-level symbol check).
        if (
            projected_symbol_exposure > float(self.settings.max_symbol_exposure)
            and projected_symbol_exposure > current_symbol_exposure
        ):
            raise SymbolExposureLimitExceededError(
                f"Projected symbol exposure for {order_intent.symbol} "
                f"{projected_symbol_exposure} exceeds limit "
                f"{self.settings.max_symbol_exposure}."
            )

        if projected_daily_notional > float(self.settings.max_daily_notional_traded):
            raise DailyNotionalLimitExceededError(
                f"Projected daily notional {projected_daily_notional} exceeds "
                f"limit {self.settings.max_daily_notional_traded}."
            )

        self._assert_reserved_cash_capacity(
            order_intent=order_intent,
            order_notional=order_notional,
            current_reserved_cash=current_reserved_cash,
        )

        self._assert_portfolio_symbol_exposure(
            order_intent=order_intent,
            order_notional=order_notional,
            now=now,
        )

        self._assert_sector_concentration(
            order_intent=order_intent,
            order_notional=order_notional,
            now=now,
        )

    def _unvalued_symbols(self) -> frozenset[str]:
        """Held symbols whose exposure cannot be computed, in either view of the book
        (the account view the dollar caps read, the snapshot the percent caps read)."""
        unvalued: set[str] = set()
        for reader in (self.risk_state_reader, self._portfolio_reader):
            get_unvalued = getattr(reader, "get_unvalued_symbols", None)
            if get_unvalued is None:
                continue
            found = get_unvalued()
            if isinstance(found, frozenset | set | list | tuple):
                unvalued.update(str(symbol).strip().upper() for symbol in found)
        return frozenset(unvalued)

    def _assert_exposure_computable(
        self, order_intent: OrderIntent, current_position_qty: float
    ) -> bool:
        """Refuse an order that adds exposure while a held position cannot be valued.

        With such a position the gross exposure is unknown (and so is that symbol's),
        so no cap can be checked for an order that adds exposure: it is refused
        (safety doctrine 5). An order that only reduces a held position is let
        through. Returns True when that order is in an unvalued symbol itself, so the
        caller skips the dollar arithmetic it has no value for.
        """
        unvalued = self._unvalued_symbols()
        if not unvalued:
            return False
        signed_qty = self._signed_order_qty(order_intent)
        reduces = (
            current_position_qty != 0
            and current_position_qty * signed_qty < 0
            and abs(signed_qty) <= abs(current_position_qty)
        )
        if reduces:
            return order_intent.symbol.strip().upper() in unvalued
        record_swallowed_fault(
            logger,
            "pre_trade_risk.order_blocked_exposure_unknown",
            component="safety.pre_trade_risk",
            level=logging.ERROR,
            symbol=order_intent.symbol,
            side=order_intent.side.value,
            strategy_id=order_intent.strategy_id,
            run_id=str(order_intent.run_id),
            unvalued_symbols=sorted(unvalued),
        )
        raise ExposureNotComputableError(
            f"Order for {order_intent.symbol} refused: held position(s) "
            f"{', '.join(sorted(unvalued))} have no market value, price or cost, so "
            "exposure cannot be computed. Only orders that reduce a held position pass."
        )

    @staticmethod
    def _refuse_percent_cap_without_equity(
        order_intent: OrderIntent, *, cap: str, total_equity: float, sector: str | None = None
    ) -> None:
        """A percent-of-equity cap is set and equity is zero, missing or not a number.

        The percentage was then taken as 0%, which is under any cap, so the cap let
        every order through. An order that adds exposure is refused instead: a cap
        that cannot be computed is not passed (safety doctrine 5).
        """
        record_swallowed_fault(
            logger,
            "pre_trade_risk.percent_cap_no_equity_order_blocked",
            component="safety.pre_trade_risk",
            level=logging.ERROR,
            cap=cap,
            total_equity=total_equity,
            symbol=order_intent.symbol,
            strategy_id=order_intent.strategy_id,
            run_id=str(order_intent.run_id),
            sector=sector,
        )
        raise ExposureNotComputableError(
            f"Order for {order_intent.symbol} refused: {cap} is set and total equity is "
            f"{total_equity}, so the percentage cannot be computed."
        )

    def _estimate_order_notional(self, order_intent: OrderIntent) -> float:
        if order_intent.qty is None:
            raise ValueError("Order intent qty must be set for pre-trade risk checks.")

        price = self._resolve_reference_price(order_intent)
        return abs(float(order_intent.qty)) * price

    def _resolve_reference_price(self, order_intent: OrderIntent) -> float:
        if order_intent.limit_price is not None:
            return float(order_intent.limit_price)
        raise ValueError("Order intent must provide limit_price.")

    def symbol_exposure_cap_usd(self, total_equity: float | None = None) -> float | None:
        """Tightest per-symbol exposure cap in dollars, or None when none is set.

        min(max_symbol_exposure, max_portfolio_symbol_exposure_usd,
        max_portfolio_symbol_pct x total_equity). Read-only: lets callers that place
        several orders in one cycle keep their combined exposure under the cap that
        assert_order_allowed checks order by order.
        """
        caps: list[float] = []
        if getattr(self.settings, "max_symbol_exposure", None) is not None:
            caps.append(float(self.settings.max_symbol_exposure))
        if self._max_portfolio_symbol_exposure_usd is not None:
            caps.append(float(self._max_portfolio_symbol_exposure_usd))
        if self._max_portfolio_symbol_pct is not None and total_equity:
            caps.append(float(self._max_portfolio_symbol_pct) * float(total_equity))
        return min(caps) if caps else None

    def _calculate_exposure_delta(
        self,
        *,
        order_intent: OrderIntent,
        order_notional: float,
        current_position_qty: float,
        current_symbol_exposure: float,
    ) -> float:
        signed_order_qty = self._signed_order_qty(order_intent)

        if current_position_qty == 0:
            return order_notional

        if current_position_qty * signed_order_qty > 0:
            return order_notional

        reduction_notional = min(order_notional, current_symbol_exposure)
        remainder_notional = max(order_notional - reduction_notional, 0.0)

        return remainder_notional - reduction_notional

    def _signed_order_qty(self, order_intent: OrderIntent) -> float:
        if order_intent.qty is None:
            raise ValueError("Order intent qty must be set for pre-trade risk checks.")

        abs_qty = abs(float(order_intent.qty))

        if order_intent.side == Side.BUY:
            return abs_qty
        if order_intent.side == Side.SELL:
            return -abs_qty

        raise ValueError(f"Unsupported order side: {order_intent.side}")

    def _assert_reserved_cash_capacity(
        self,
        *,
        order_intent: OrderIntent,
        order_notional: float,
        current_reserved_cash: float,
    ) -> None:
        if order_intent.side != Side.BUY:
            return

        projected_reserved_cash = current_reserved_cash + order_notional
        max_reserved_cash = float(self.settings.max_reserved_cash)

        if projected_reserved_cash > max_reserved_cash:
            raise GrossExposureLimitExceededError(
                f"Projected reserved cash {projected_reserved_cash} exceeds "
                f"limit {max_reserved_cash}."
            )

    def _assert_portfolio_symbol_exposure(
        self,
        *,
        order_intent: OrderIntent,
        order_notional: float,
        now: datetime,
    ) -> None:
        if self._portfolio_reader is None:
            return
        if (
            self._max_portfolio_symbol_exposure_usd is None
            and self._max_portfolio_symbol_pct is None
        ):
            return

        symbol = order_intent.symbol
        current_usd = float(self._portfolio_reader.get_symbol_exposure_usd(symbol))
        portfolio_exposure_delta = self._calculate_portfolio_symbol_exposure_delta(
            order_intent=order_intent,
            order_notional=order_notional,
            current_symbol_exposure=current_usd,
        )
        projected_usd = current_usd + portfolio_exposure_delta

        total_equity = float(self._portfolio_reader.total_equity)
        current_pct = (current_usd / total_equity) if total_equity > 0 else 0.0
        projected_pct = (projected_usd / total_equity) if total_equity > 0 else 0.0
        if (
            self._max_portfolio_symbol_pct is not None
            and not total_equity > 0
            and projected_usd > current_usd
        ):
            self._refuse_percent_cap_without_equity(
                order_intent, cap="max_portfolio_symbol_pct", total_equity=total_equity
            )

        if projected_usd <= current_usd:
            logger.debug(
                "pre_trade_risk.portfolio_symbol_exposure_reduced",
                extra={
                    "symbol": symbol,
                    "strategy_id": order_intent.strategy_id,
                    "current_usd": current_usd,
                    "projected_usd": projected_usd,
                    "current_pct": current_pct,
                    "projected_pct": projected_pct,
                    "order_notional": order_notional,
                    "run_id": str(order_intent.run_id),
                },
            )
            return

        usd_breached = (
            self._max_portfolio_symbol_exposure_usd is not None
            and projected_usd > self._max_portfolio_symbol_exposure_usd
        )
        pct_breached = (
            self._max_portfolio_symbol_pct is not None
            and projected_pct > self._max_portfolio_symbol_pct
        )

        if not usd_breached and not pct_breached:
            logger.debug(
                "pre_trade_risk.portfolio_symbol_exposure_ok",
                extra={
                    "symbol": symbol,
                    "strategy_id": order_intent.strategy_id,
                    "current_usd": current_usd,
                    "projected_usd": projected_usd,
                    "current_pct": current_pct,
                    "projected_pct": projected_pct,
                    "order_notional": order_notional,
                    "run_id": str(order_intent.run_id),
                },
            )
            return

        logger.warning(
            "pre_trade_risk.portfolio_symbol_exposure_blocked",
            extra={
                "symbol": symbol,
                "strategy_id": order_intent.strategy_id,
                "current_usd": current_usd,
                "projected_usd": projected_usd,
                "current_pct": current_pct,
                "projected_pct": projected_pct,
                "limit_usd": self._max_portfolio_symbol_exposure_usd,
                "limit_pct": self._max_portfolio_symbol_pct,
                "order_notional": order_notional,
                "run_id": str(order_intent.run_id),
            },
        )

        if self._audit_log_repo is not None:
            self._audit_log_repo.record_operator_action(
                action="PORTFOLIO_SYMBOL_EXPOSURE_BLOCKED",
                actor=order_intent.strategy_id,
                reason="portfolio symbol concentration limit exceeded",
                occurred_at=now,
                component="pre_trade_risk",
                metadata={
                    "strategy_id": order_intent.strategy_id,
                    "symbol": symbol,
                    "current_symbol_exposure_pct": f"{current_pct:.4f}",
                    "projected_symbol_exposure_pct": f"{projected_pct:.4f}",
                    "configured_limit_pct": (
                        f"{self._max_portfolio_symbol_pct:.4f}"
                        if self._max_portfolio_symbol_pct is not None
                        else None
                    ),
                    "current_symbol_exposure_usd": f"{current_usd:.2f}",
                    "projected_symbol_exposure_usd": f"{projected_usd:.2f}",
                    "configured_limit_usd": (
                        f"{self._max_portfolio_symbol_exposure_usd:.2f}"
                        if self._max_portfolio_symbol_exposure_usd is not None
                        else None
                    ),
                    "order_notional": f"{order_notional:.2f}",
                    "run_id": str(order_intent.run_id),
                },
            )

        raise PortfolioSymbolExposureLimitExceededError(
            symbol=symbol,
            strategy_id=order_intent.strategy_id,
            current_exposure_usd=current_usd,
            projected_exposure_usd=projected_usd,
            limit_usd=self._max_portfolio_symbol_exposure_usd,
            current_exposure_pct=current_pct,
            projected_exposure_pct=projected_pct,
            limit_pct=self._max_portfolio_symbol_pct,
        )

    def _calculate_portfolio_symbol_exposure_delta(
        self,
        *,
        order_intent: OrderIntent,
        order_notional: float,
        current_symbol_exposure: float,
    ) -> float:
        if order_intent.side == Side.BUY:
            return order_notional

        if order_intent.side == Side.SELL:
            reader = self._portfolio_reader
            has_quantity = reader is not None and reader.has_symbol_quantity(order_intent.symbol)
            current_qty = (
                float(reader.get_symbol_quantity(order_intent.symbol))
                if has_quantity and reader is not None
                else 0.0
            )
            if current_qty > 0 or (not has_quantity and current_symbol_exposure > 0):
                reduction_notional = min(order_notional, current_symbol_exposure)
                remainder_notional = max(order_notional - reduction_notional, 0.0)
                return remainder_notional - reduction_notional
            return order_notional

        raise ValueError(f"Unsupported order side: {order_intent.side}")

    def _assert_sector_concentration(
        self,
        *,
        order_intent: OrderIntent,
        order_notional: float,
        now: datetime,
    ) -> None:
        if self._sector_reader is None:
            if self._sector_cap_without_sector_data():
                self._refuse_sector_cap_without_sector_data(order_intent)
            return
        if not self._max_sector_exposure_pct and self._default_max_sector_exposure_pct is None:
            return

        symbol = order_intent.symbol
        sector = self._sector_reader.get_symbol_sector(symbol)

        if sector is None:
            metrics.missing_sector_metadata.add(1, {"symbol": symbol})
            logger.warning(
                "pre_trade_risk.sector_metadata_missing",
                extra={
                    "symbol": symbol,
                    "strategy_id": order_intent.strategy_id,
                    "run_id": str(order_intent.run_id),
                    "unknown_sector_policy": self._unknown_sector_policy,
                },
            )
            if self._unknown_sector_policy == "reject":
                raise SectorConcentrationLimitExceededError(
                    symbol=symbol,
                    sector=SectorExposureReader.UNKNOWN_SECTOR,
                    strategy_id=order_intent.strategy_id,
                    current_sector_exposure_pct=0.0,
                    projected_sector_exposure_pct=0.0,
                    configured_limit_pct=0.0,
                    proposed_order_notional=order_notional,
                    run_id=str(order_intent.run_id),
                )
            if self._unknown_sector_policy == "warn_allow":
                return
            # "use_unknown_bucket": route to UNKNOWN sector and apply limit if configured
            sector = SectorExposureReader.UNKNOWN_SECTOR

        sector_limit = self._max_sector_exposure_pct.get(sector)
        if sector_limit is None:
            sector_limit = self._default_max_sector_exposure_pct
        if sector_limit is None:
            logger.debug(
                "pre_trade_risk.sector_no_limit_configured",
                extra={"symbol": symbol, "sector": sector},
            )
            return

        current_symbol_usd = float(self._sector_reader.get_symbol_exposure_usd(symbol))
        current_sector_usd = float(self._sector_reader.get_sector_exposure_usd(sector))
        total_equity = float(self._sector_reader.total_equity)

        portfolio_delta = self._calculate_portfolio_symbol_exposure_delta(
            order_intent=order_intent,
            order_notional=order_notional,
            current_symbol_exposure=current_symbol_usd,
        )
        projected_sector_usd = current_sector_usd + portfolio_delta

        current_sector_pct = (current_sector_usd / total_equity) if total_equity > 0 else 0.0
        projected_sector_pct = (projected_sector_usd / total_equity) if total_equity > 0 else 0.0
        if not total_equity > 0 and projected_sector_usd > current_sector_usd:
            self._refuse_percent_cap_without_equity(
                order_intent,
                cap="max_sector_exposure_pct",
                total_equity=total_equity,
                sector=sector,
            )

        metrics.sector_exposure_pct.record(current_sector_pct, {"sector": sector})
        if sector_limit > 0:
            metrics.sector_limit_utilization.record(
                current_sector_pct / sector_limit, {"sector": sector}
            )

        if projected_sector_usd <= current_sector_usd:
            logger.debug(
                "pre_trade_risk.sector_exposure_reduced",
                extra={
                    "symbol": symbol,
                    "sector": sector,
                    "strategy_id": order_intent.strategy_id,
                    "current_sector_pct": current_sector_pct,
                    "projected_sector_pct": projected_sector_pct,
                },
            )
            return

        if projected_sector_pct <= sector_limit:
            logger.debug(
                "pre_trade_risk.sector_concentration_ok",
                extra={
                    "symbol": symbol,
                    "sector": sector,
                    "strategy_id": order_intent.strategy_id,
                    "current_sector_pct": current_sector_pct,
                    "projected_sector_pct": projected_sector_pct,
                    "limit_pct": sector_limit,
                },
            )
            return

        logger.warning(
            "pre_trade_risk.sector_concentration_blocked",
            extra={
                "symbol": symbol,
                "sector": sector,
                "strategy_id": order_intent.strategy_id,
                "current_sector_pct": current_sector_pct,
                "projected_sector_pct": projected_sector_pct,
                "limit_pct": sector_limit,
                "order_notional": order_notional,
                "run_id": str(order_intent.run_id),
            },
        )

        metrics.sector_concentration_blocks.add(1, {"sector": sector})

        if self._audit_log_repo is not None:
            self._audit_log_repo.record_operator_action(
                action="SECTOR_CONCENTRATION_LIMIT_BLOCKED",
                actor=order_intent.strategy_id,
                reason="sector concentration limit exceeded",
                occurred_at=now,
                component="pre_trade_risk",
                metadata={
                    "strategy_id": order_intent.strategy_id,
                    "symbol": symbol,
                    "sector": sector,
                    "current_sector_exposure_pct": f"{current_sector_pct:.4f}",
                    "projected_sector_exposure_pct": f"{projected_sector_pct:.4f}",
                    "configured_limit_pct": f"{sector_limit:.4f}",
                    "order_notional": f"{order_notional:.2f}",
                    "run_id": str(order_intent.run_id),
                },
            )

        raise SectorConcentrationLimitExceededError(
            symbol=symbol,
            sector=sector,
            strategy_id=order_intent.strategy_id,
            current_sector_exposure_pct=current_sector_pct,
            projected_sector_exposure_pct=projected_sector_pct,
            configured_limit_pct=sector_limit,
            proposed_order_notional=order_notional,
            run_id=str(order_intent.run_id),
        )

    def _resolve_optional_limit(
        self,
        *,
        explicit: float | None,
        configured,
    ) -> float | None:
        value = explicit if explicit is not None else configured
        if value is None:
            return None
        if isinstance(value, Decimal | int | float):
            return float(value)
        return None
