from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from autonomous_trading_platform.contracts.trading.signal import Signal
from autonomous_trading_platform.observability.swallowed_faults import record_swallowed_fault

from ..contracts.strategy_context import StrategyContext
from ..contracts.strategy_evaluation_result import StrategyEvaluationResult
from ..implementations.base_strategy import BaseStrategy

logger = logging.getLogger(__name__)

# Names listed in one log line; the count is always exact.
_MAX_SKIPPED_SYMBOLS_LOGGED = 50


class MarketBarReaderProtocol(Protocol):
    def get_bars_up_to_timestamp(
        self,
        symbol: str,
        end_timestamp: datetime,
        lookback_bars: int,
    ) -> list[Any]: ...


class StrategyContextBuilderProtocol(Protocol):
    def build(
        self,
        *,
        run_id: UUID,
        strategy_id: str,
        symbol: str,
        bar_timestamp: datetime,
        evaluation_timestamp: datetime,
    ) -> StrategyContext | None: ...


class UniverseMembershipReaderProtocol(Protocol):
    def get_symbols_for_timestamp(self, as_of: datetime) -> list[str]: ...


class StrategyProtocol(Protocol):
    strategy_id: str

    def evaluate_symbol(self, context: StrategyContext) -> Signal | None: ...


class StrategyEvaluationService:
    def __init__(
        self,
        *,
        context_builder: StrategyContextBuilderProtocol,
        universe_reader: UniverseMembershipReaderProtocol,
        strategy: BaseStrategy,
    ) -> None:
        self.context_builder = context_builder
        self.universe_reader = universe_reader
        self.strategy = strategy

    def evaluate(
        self,
        bar_timestamp: datetime,
        run_id: UUID,
        evaluation_timestamp: datetime,
    ) -> StrategyEvaluationResult:
        symbols = self.universe_reader.get_symbols_for_timestamp(bar_timestamp)
        signals: list[Signal] = []
        skipped_no_context: list[str] = []

        for symbol in symbols:
            context = self.context_builder.build(
                run_id=run_id,
                strategy_id=self.strategy.strategy_id,
                symbol=symbol,
                bar_timestamp=bar_timestamp,
                evaluation_timestamp=evaluation_timestamp,
            )

            if context is None:
                # No signal for this name on this bar, which for a held name also
                # means no exit signal. Reported once per evaluation, below.
                skipped_no_context.append(symbol)
                continue

            signal = self.strategy.evaluate_symbol(context)

            if signal is not None:
                signals.append(signal)

        if skipped_no_context:
            record_swallowed_fault(
                logger,
                "strategy_evaluation.symbols_skipped_no_context",
                component="strategy.evaluation",
                level=logging.INFO,
                count=len(skipped_no_context),
                strategy_id=self.strategy.strategy_id,
                bar_timestamp=bar_timestamp.isoformat(),
                skipped_count=len(skipped_no_context),
                universe_count=len(symbols),
                skipped_symbols=skipped_no_context[:_MAX_SKIPPED_SYMBOLS_LOGGED],
            )

        return StrategyEvaluationResult(
            strategy_id=self.strategy.strategy_id,
            bar_timestamp=bar_timestamp,
            signals=signals,
        )
