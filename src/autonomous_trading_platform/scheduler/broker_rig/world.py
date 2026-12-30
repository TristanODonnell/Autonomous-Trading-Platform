"""One rig world: a private database, a scripted broker, and the real trading cycle.

Nothing of the platform is replaced between the strategy's decision and the broker's
wire. The world owns three seams and no more:

- **the database**: a private in-memory SQLite engine installed as the platform's engine
  for the life of the world, so every ``get_session()`` in the cycle (and in the operator
  commands the rig runs) lands in it. Each tick gets a fresh session, as in production.
- **the broker**: a ``ScriptedBrokerClient`` handed to ``run_trading_cycle`` through its
  ``broker_client`` argument, the same seam the soak loop uses for the Alpaca client.
- **the decision**: ``StrategyEvaluationService.evaluate`` returns scripted signals.
  Sizing, budgets, caps, crossing, hold-backs, throttle, risk, submission, reconciliation,
  ledgers and sleeves are all the real code.

The environment is set for the life of the world and restored after it: paper mode,
``NO_LIVE_TRADING=true``, shadow mode off (the rig is about orders reaching a broker).
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import logging
import os
import random
from collections.abc import Callable, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest import mock
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import httpx
from sqlalchemy import JSON, String, Text, create_engine
from sqlalchemy.dialects import sqlite as _sqlite
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import autonomous_trading_platform.db as platform_db
from autonomous_trading_platform.contracts.common.enums import (
    BarInterval,
    OrderSource,
    PriceBasis,
    SignalDirection,
)
from autonomous_trading_platform.contracts.trading.signal import Signal
from autonomous_trading_platform.execution.clients.scripted_broker_client import (
    BrokerFaultMix,
    ScriptedBroker,
    ScriptedBrokerClient,
    SimulatedProcessDeath,
)
from autonomous_trading_platform.execution.services.strategy_state_machine_service import (
    StrategyState,
)
from autonomous_trading_platform.strategy.contracts.strategy_evaluation_result import (
    StrategyEvaluationResult,
)

logger = logging.getLogger(__name__)

RIG_ACCOUNT_ID = "paper"
_PLATFORM_LOGGER = "autonomous_trading_platform"
RIG_DATASET_VERSION = "rig_v1"
UNATTRIBUTED = "__unattributed__"

# Limits close to Box A's (2026-11: $100k gross, $25k a symbol) with room for several
# orders a bar, so the caps bind sometimes without throttling every tick.
DEFAULT_ENVIRONMENT: dict[str, str] = {
    "APP_ENV": "test",
    "DATABASE_URL": "sqlite:///:memory:",
    "TRADING_ENVIRONMENT": "paper",
    "NO_LIVE_TRADING": "true",
    "ENABLE_LIVE_TRADING": "false",
    "INCLUDE_LIVE_MODULES": "false",
    "SHADOW_MODE_ENABLED": "false",
    "PAPER_ALLOWED_ACCOUNT_IDS": RIG_ACCOUNT_ID,
    "PAPER_BROKER_API_KEY": "rig-paper-key",
    "PAPER_BROKER_API_SECRET": "rig-paper-secret",
    "INITIAL_CAPITAL": "100000",
    "SKIP_EVALUATION_ON_INGESTION_FAILURE": "true",
    "HOLD_POSITIONS_ON_EVALUATION_FAILURE": "true",
    "FREEZE_TRADING_ON_RECONCILIATION_FAILURE": "true",
    "MAX_ORDERS_PER_BAR": "6",
    "MAX_ORDERS_PER_HOUR": "200",
    "MAX_GROSS_EXPOSURE": "100000",
    "MAX_SYMBOL_EXPOSURE": "25000",
    "MAX_DAILY_NOTIONAL_TRADED": "2000000",
    "MAX_RESERVED_CASH": "100000",
    "OTEL_SDK_DISABLED": "true",
}

SignalPlan = Callable[[str, datetime], Sequence[tuple[str, str]]]


class RigLedgerFault(RuntimeError):
    """A scripted failure of the platform's own ledger update for one fill (the stand-in
    for a database error or a ledger rule that refuses the fill)."""


class RigNetworkError(RuntimeError):
    """Something inside a rig run tried to open a real HTTP connection."""


@dataclass(frozen=True)
class WorldConfig:
    seed: int = 0
    symbols: tuple[str, ...] = ("SPY", "QQQ", "TLT", "AAPL", "MSFT", "AMD")
    strategies: tuple[str, ...] = ("rig_momentum", "rig_reversion")
    starting_cash: Decimal = Decimal("100000")
    faults: BrokerFaultMix = field(default_factory=BrokerFaultMix)
    environment: Mapping[str, str] = field(default_factory=dict)
    portfolio_mode: bool = True
    # Holdings the account already has that no strategy owns (the inherited book).
    inherited_positions: Mapping[str, tuple[int, str]] = field(default_factory=dict)
    # What the platform's ledger believes at the start, when it differs from the broker
    # (the first paper day ran on the dev dump's $3.6M of ledger cash). None: it matches.
    ledger_cash: Decimal | None = None
    ledger_positions: Mapping[str, tuple[int, str]] | None = None
    start_prices: Mapping[str, str] = field(default_factory=dict)
    # Chance per strategy, symbol and bar of an entry (when flat) or an exit (when held).
    entry_rate: float = 0.10
    exit_rate: float = 0.12
    per_strategy_policy_pct: float = 0.40
    allow_short: bool = True
    # Keep the platform's own console logging off (a tick writes about a hundred lines).
    quiet: bool = True
    start: datetime = datetime(2026, 11, 3, 14, 30, tzinfo=UTC)


@dataclass
class TickOutcome:
    index: int
    at: datetime
    error: BaseException | None = None
    died: bool = False

    @property
    def error_name(self) -> str | None:
        return type(self.error).__name__ if self.error is not None else None


class SeededSignals:
    """Seeded stand-in for the strategies' decisions (the one thing the rig scripts).

    Each strategy keeps a wish per symbol (in or out). A keyed hash of the seed decides,
    bar by bar, whether it flips. Signals are edge-triggered like the platform's
    entry / exit strategies: BUY on the bar it wants in, SELL on the bar it wants out.
    """

    def __init__(self, config: WorldConfig) -> None:
        self._config = config
        self._wanted: dict[tuple[str, str], bool] = {}

    def __call__(self, strategy_id: str, bar_timestamp: datetime) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for symbol in self._config.symbols:
            key = (strategy_id, symbol)
            draw = _draw(
                self._config.seed, "signal", strategy_id, symbol, bar_timestamp.isoformat()
            )
            if self._wanted.get(key):
                if draw < self._config.exit_rate:
                    self._wanted[key] = False
                    out.append((symbol, "sell"))
            elif draw < self._config.entry_rate:
                self._wanted[key] = True
                out.append((symbol, "buy"))
        return out


class RigWorld:
    """Context manager holding one world. Use ``tick`` to run the real trading cycle."""

    def __init__(self, config: WorldConfig | None = None) -> None:
        self.config = config or WorldConfig()
        self.engine: Engine | None = None
        self.broker: ScriptedBroker
        self.client: ScriptedBrokerClient
        self.signal_plan: SignalPlan = SeededSignals(self.config)
        self.outcomes: list[TickOutcome] = []
        # (tick, request index at the call, source, reason); cleared by ``clear_freeze``.
        self.freeze_calls: list[tuple[int, int, str, str]] = []
        # Request-index intervals during which the kill switch was on: [start, end).
        self.kill_switch_intervals: list[list[int | None]] = []
        self.warnings: list[tuple[int, str, str]] = []  # (tick, event, detail)
        # Scripted ledger failures that were thrown: (tick, fill id, "before" | "after").
        self.ledger_faults: list[tuple[int, str, str]] = []
        self._ledger_faults_left: int | None = 0  # None: every update fails
        self._ledger_fault_where = "before"
        self.operator_log: list[tuple[int, str]] = []
        self._stack = ExitStack()
        self._saved_env: dict[str, str | None] = {}
        self._saved_engine: Engine | None = None
        self._tick_index = -1
        self._id_stream = random.Random(f"broker-rig-ids:{self.config.seed}")

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def __enter__(self) -> RigWorld:
        environment = {**DEFAULT_ENVIRONMENT, **dict(self.config.environment)}
        environment["INITIAL_CAPITAL"] = environment.get("INITIAL_CAPITAL") or str(
            self.config.starting_cash
        )
        for key, value in environment.items():
            self._saved_env[key] = os.environ.get(key)
            os.environ[key] = value

        self.engine = _new_engine()
        self._saved_engine = platform_db._engine
        platform_db._engine = self.engine

        self.broker = ScriptedBroker(
            seed=self.config.seed,
            starting_cash=self.config.starting_cash,
            symbols=self.config.symbols,
            faults=self.config.faults,
            start_prices=dict(self.config.start_prices),
            now=self.config.start,
            allow_short=self.config.allow_short,
        )
        for symbol, (quantity, avg_cost) in self.config.inherited_positions.items():
            self.broker.seed_position(symbol, quantity, avg_cost)
        self.client = _RigClient(self.broker)

        self._install_seams()
        with self.session() as session:
            self._seed(session)
            session.commit()
        return self

    def __exit__(self, *exc_info: object) -> None:
        try:
            self._stack.close()
            ScriptedBrokerClient.close(self.client)
        finally:
            platform_db._engine = self._saved_engine
            if self.engine is not None:
                self.engine.dispose()
            for key, value in self._saved_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def session(self) -> Session:
        return platform_db.get_session()

    def clear_freeze(self) -> None:
        """The operator's manual reset after a trading freeze."""
        from autonomous_trading_platform.application.services.runtime_control_service import (  # noqa: PLC0415
            RuntimeControlService,
        )

        session = self.session()
        try:
            RuntimeControlService(session=session).clear_trading_freeze(
                updated_by="rig-operator", rationale="rig: freeze reset"
            )
        finally:
            session.close()
        self.freeze_calls.clear()
        self.operator_log.append((self._tick_index, "clear_freeze"))

    def fail_ledger_updates(self, times: int | None = 1, *, where: str = "before") -> None:
        """Make the platform's next ``times`` ledger updates for a fill raise (None:
        every one, until ``stop_failing_ledger_updates``). ``where`` "before": nothing
        of the update was written; "after": positions and cash were written inside the
        open transaction and then the update raised."""
        if where not in {"before", "after"}:
            raise ValueError(f"where must be 'before' or 'after', not {where!r}")
        self._ledger_faults_left = times
        self._ledger_fault_where = where

    def stop_failing_ledger_updates(self) -> None:
        self._ledger_faults_left = 0

    def set_environment(self, **values: str) -> None:
        """Change a setting mid-world (the operator editing ``.env`` and restarting)."""
        for key, value in values.items():
            self._saved_env.setdefault(key, os.environ.get(key))
            os.environ[key] = value

    # ------------------------------------------------------------------
    # The tick
    # ------------------------------------------------------------------

    def tick(self, at: datetime) -> TickOutcome:
        """Run the platform's real trading cycle once, at ``at``."""
        from autonomous_trading_platform.scheduler.cycles.run_trading_cycle import (  # noqa: PLC0415
            run_trading_cycle,
        )

        self._tick_index += 1
        outcome = TickOutcome(index=self._tick_index, at=at)
        self.broker.begin_tick(at, self._tick_index)
        try:
            with self._seeded_ids():
                run_trading_cycle(now_utc=at, broker_client=self.client)
        except SimulatedProcessDeath as death:
            outcome.error = death
            outcome.died = True
        except Exception as exc:  # the cycle's own failure: recorded, never hidden
            outcome.error = exc
        self.outcomes.append(outcome)
        return outcome

    @property
    def tick_index(self) -> int:
        return self._tick_index

    def _seeded_ids(self) -> Any:
        """Make the platform's random ids (run ids, order ids) follow the seed.

        The platform's behaviour can depend on them (a tie between two snapshots is
        broken by snapshot id), so a replay is only exact if they repeat. ``uuid4`` reads
        ``os.urandom``; inside a tick that is a seeded stream.
        """
        return mock.patch.object(os, "urandom", self._id_stream.randbytes)

    # ------------------------------------------------------------------
    # Operator actions (the same services the CLI commands call)
    # ------------------------------------------------------------------

    def kill_switch_on(self, reason: str = "rig", *, broker_access: bool = True) -> None:
        """The operator's halt, as ``atp safety emergency-halt`` and the controls route
        make it: with broker access the halt also asks the broker to cancel working
        orders. ``broker_access=False`` is a halt from a process that cannot reach the
        broker (or one the platform trips itself): only the switch goes on."""
        from autonomous_trading_platform.application.services.runtime_control_service import (  # noqa: PLC0415
            RuntimeControlService,
        )
        from autonomous_trading_platform.execution.services.kill_switch_cancel_service import (  # noqa: PLC0415
            KillSwitchCancelService,
        )

        session = self.session()
        try:
            RuntimeControlService(
                session=session,
                open_order_canceller=(
                    KillSwitchCancelService(session=session, broker_client=self.client)
                    if broker_access
                    else None
                ),
            ).activate_kill_switch(triggered_by="rig-operator", reason=reason)
        finally:
            session.close()
        if not self.kill_switch_intervals or self.kill_switch_intervals[-1][1] is not None:
            self.kill_switch_intervals.append([len(self.broker.requests), None])
        self.operator_log.append((self._tick_index, "kill_switch_on"))

    def kill_switch_off(self, reason: str = "rig") -> None:
        """The operator's release, as ``atp safety release-kill-switch`` makes it: the
        kill switch goes off; a trading freeze is not touched (``clear_freeze`` is its
        own action)."""
        from autonomous_trading_platform.application.services.runtime_control_service import (  # noqa: PLC0415
            RuntimeControlService,
        )

        session = self.session()
        try:
            RuntimeControlService(session=session).resume_trading(
                updated_by="rig-operator", rationale=reason, clear_freeze=False
            )
        finally:
            session.close()
        if self.kill_switch_intervals and self.kill_switch_intervals[-1][1] is None:
            self.kill_switch_intervals[-1][1] = len(self.broker.requests)
        self.operator_log.append((self._tick_index, "kill_switch_off"))

    def resync_ledgers(
        self, at: datetime, *, sleeves: bool = True, reset_peak: bool = True
    ) -> None:
        """The ledger-resync runbook: cash, positions, sleeves and the drawdown peak."""
        from autonomous_trading_platform.config.settings import Settings  # noqa: PLC0415
        from autonomous_trading_platform.execution.services.broker_runtime_sync_service import (  # noqa: PLC0415
            BrokerRuntimeSyncService,
        )
        from autonomous_trading_platform.execution.services.strategy_sleeve_ledger_service import (  # noqa: PLC0415
            StrategySleeveLedgerService,
            fetch_account_positions,
        )
        from autonomous_trading_platform.storage.sor.repositories.core.portfolio_drawdown_governance_repository import (  # noqa: PLC0415
            PortfolioDrawdownGovernanceRepository,
        )
        from autonomous_trading_platform.storage.sor.services.unit_of_work import (  # noqa: PLC0415
            SorUnitOfWork,
        )

        self.broker.advance_to(at)
        run_id = UUID(int=self._id_stream.getrandbits(128), version=4)
        session = self.session()
        calm = self.broker.calm()
        calm.__enter__()
        try:
            service = BrokerRuntimeSyncService(
                session=session, broker_client=self.client, settings=Settings()
            )
            pending = service.pending_fills()
            service.sync_broker_runtime_state(run_id=run_id, observed_at=at, pending=pending)
            service.sync_positions_from_broker(run_id=run_id, observed_at=at, pending=pending)
            if sleeves:
                account_positions = fetch_account_positions(self.client)
                with SorUnitOfWork(session) as uow:
                    open_symbols = sorted(
                        {
                            str(row.symbol).upper()
                            for row in uow.tracked_orders.list_reconcilable_orders()
                        }
                    )
                    StrategySleeveLedgerService().resync(
                        uow,
                        account_positions=account_positions,
                        timestamp=at,
                        skip_symbols=open_symbols,
                    )
            if reset_peak:
                PortfolioDrawdownGovernanceRepository(session).update(
                    peak_equity_usd=float(self.broker.equity())
                )
            session.commit()
        finally:
            calm.__exit__(None, None, None)
            session.close()
        self.operator_log.append((self._tick_index, "resync_ledgers"))

    # ------------------------------------------------------------------
    # Seams
    # ------------------------------------------------------------------

    def _install_seams(self) -> None:
        import autonomous_trading_platform.execution.contexts.build_execution_context as execution_builder  # noqa: PLC0415
        import autonomous_trading_platform.strategy.contexts.build_strategy_runtime_context as strategy_builder  # noqa: PLC0415
        import autonomous_trading_platform.strategy.services.strategy_evaluation_service as evaluation_module  # noqa: PLC0415
        from autonomous_trading_platform.execution.services.post_fill_accounting_service import (  # noqa: PLC0415
            PostFillAccountingService,
        )
        from autonomous_trading_platform.execution.services.trading_freeze_service import (  # noqa: PLC0415
            TradingFreezeService,
        )

        world = self
        real_apply_fill = PostFillAccountingService.apply_fill

        def apply_fill_with_scripted_faults(service: Any, *args: Any, **kwargs: Any) -> Any:
            left = world._ledger_faults_left
            if left == 0:
                return real_apply_fill(service, *args, **kwargs)
            if left is not None:
                world._ledger_faults_left = left - 1
            where = world._ledger_fault_where
            if where == "after":
                real_apply_fill(service, *args, **kwargs)
            fill = kwargs.get("fill")
            fill_id = str(getattr(fill, "fill_id", "?"))
            world.ledger_faults.append((world._tick_index, fill_id, where))
            raise RigLedgerFault(f"scripted: the ledger update for fill {fill_id} failed")

        def scripted_evaluate(
            service: Any, bar_timestamp: datetime, run_id: UUID, evaluation_timestamp: datetime
        ) -> StrategyEvaluationResult:
            strategy_id = service.strategy.strategy_id
            signals = [
                Signal(
                    signal_id=uuid4(),
                    run_id=run_id,
                    timestamp=evaluation_timestamp,
                    bar_timestamp=bar_timestamp,
                    strategy_id=strategy_id,
                    symbol=symbol,
                    direction=SignalDirection.BUY if side == "buy" else SignalDirection.SELL,
                    confidence=1.0,
                    target_position=Decimal("0.25"),
                    params=None,
                )
                for symbol, side in world.signal_plan(strategy_id, bar_timestamp)
            ]
            return StrategyEvaluationResult(
                strategy_id=strategy_id, bar_timestamp=bar_timestamp, signals=signals
            )

        real_freeze = TradingFreezeService.freeze_trading

        def recording_freeze(service: Any, *, reason: str, source: str) -> None:
            world.freeze_calls.append(
                (world._tick_index, len(world.broker.requests), source, reason)
            )
            with contextlib.redirect_stdout(io.StringIO()):  # it prints; the rig records
                real_freeze(service, reason=reason, source=source)

        def no_network(_transport: Any, request: Any) -> Any:
            raise RigNetworkError(
                f"a rig run tried to reach {request.url.host}: the broker rig never talks "
                "to a network (some code built its own HTTP client instead of using the "
                "scripted broker)"
            )

        symbols = list(self.config.symbols)
        patches: list[Any] = [
            # A fence, not a seam: every real httpx transport is shut while a world is
            # open, so a client the rig did not hand out fails loudly instead of calling
            # the broker. The scripted broker's MockTransport is a different class.
            mock.patch.object(httpx.HTTPTransport, "handle_request", no_network),
            mock.patch.object(
                evaluation_module.StrategyEvaluationService, "evaluate", scripted_evaluate
            ),
            # Anything in the cycle that would build its own Alpaca client gets this one.
            mock.patch.object(
                execution_builder, "AlpacaBrokerClient", lambda _settings: world.client
            ),
            mock.patch.object(
                strategy_builder.SqlAlchemyUniverseMembershipReader,
                "get_symbols_for_timestamp",
                lambda _self, _as_of: symbols,
            ),
            mock.patch.object(TradingFreezeService, "freeze_trading", recording_freeze),
            mock.patch.object(
                PostFillAccountingService, "apply_fill", apply_fill_with_scripted_faults
            ),
            # The submit retry backs off with real sleeps (0.5 s, 1 s); a rig tick has no
            # use for wall-clock waiting.
            mock.patch(
                "autonomous_trading_platform.execution.services.order_execution_service.time.sleep",
                lambda _seconds: None,
            ),
        ]
        for patch in patches:
            self._stack.enter_context(patch)

        platform_logger = logging.getLogger(_PLATFORM_LOGGER)
        handler = _WarningRecorder(self)
        platform_logger.addHandler(handler)
        self._stack.callback(platform_logger.removeHandler, handler)
        if self.config.quiet:
            # Every platform module logs to its own stream handler (about a hundred lines
            # a tick). The rig keeps what matters in ``warnings``; the console stays clear.
            real_emit = logging.StreamHandler.emit

            def quiet_emit(
                stream_handler: logging.StreamHandler, record: logging.LogRecord
            ) -> None:
                if not record.name.startswith(_PLATFORM_LOGGER):
                    real_emit(stream_handler, record)

            self._stack.enter_context(mock.patch.object(logging.StreamHandler, "emit", quiet_emit))

    # ------------------------------------------------------------------
    # Seeding
    # ------------------------------------------------------------------

    def _seed(self, session: Session) -> None:
        from autonomous_trading_platform.storage.parquet.datasets import (  # noqa: PLC0415
            ADJUSTED_BARS_DATASET,
        )
        from autonomous_trading_platform.storage.sor.models.capital_allocation_policies import (  # noqa: PLC0415
            CapitalAllocationPolicies,
        )
        from autonomous_trading_platform.storage.sor.models.cash_snapshots import (  # noqa: PLC0415
            CashSnapshot,
        )
        from autonomous_trading_platform.storage.sor.models.dataset_versions import (  # noqa: PLC0415
            DatasetVersions,
        )
        from autonomous_trading_platform.storage.sor.models.position_snapshot_items import (  # noqa: PLC0415
            PositionSnapshotItem,
        )
        from autonomous_trading_platform.storage.sor.models.position_snapshots import (  # noqa: PLC0415
            PositionSnapshot,
        )
        from autonomous_trading_platform.storage.sor.models.runtime_control_state import (  # noqa: PLC0415
            RuntimeControlState,
        )
        from autonomous_trading_platform.storage.sor.models.strategy_configs import (  # noqa: PLC0415
            StrategyConfigs,
        )
        from autonomous_trading_platform.storage.sor.models.strategy_governance import (  # noqa: PLC0415
            StrategyGovernance,
        )
        from autonomous_trading_platform.storage.sor.models.strategy_runtime_states import (  # noqa: PLC0415
            StrategyRuntimeState,
        )
        from autonomous_trading_platform.storage.sor.models.universe_versions import (  # noqa: PLC0415
            UniverseMember,
            UniverseVersion,
        )
        from autonomous_trading_platform.storage.sor.repositories.core.operator_settings_repository import (  # noqa: PLC0415
            OperatorSettingsRepository,
        )

        config = self.config
        seeded_at = config.start - timedelta(days=1)

        session.merge(
            DatasetVersions(
                dataset_version_id=RIG_DATASET_VERSION,
                dataset_name=ADJUSTED_BARS_DATASET.dataset_key,
                created_at=seeded_at,
                source="broker_rig",
                price_basis=PriceBasis.ADJUSTED,
                interval=BarInterval.FIVE_MIN,
                schema_version=ADJUSTED_BARS_DATASET.schema_version,
                symbol_coverage=len(config.symbols),
                date_coverage_start=(seeded_at - timedelta(days=30)).date(),
                date_coverage_end=seeded_at.date(),
                validation_status="validated",
                checksum=_checksum(RIG_DATASET_VERSION),
                source_manifest={"symbols": list(config.symbols)},
                metadata_json={"fixture": "broker_rig"},
            )
        )

        for strategy_id in config.strategies:
            config_json = {
                "strategy_type": "stub_signal_driven",
                "symbol": config.symbols[0],
                "price_change_threshold": 0.0,
                "expected_order_count": 1,
            }
            config_hash = hashlib.sha256(
                f"{strategy_id}:{json.dumps(config_json, sort_keys=True)}".encode()
            ).hexdigest()
            session.merge(
                StrategyConfigs(
                    strategy_id=strategy_id,
                    config_hash=config_hash,
                    config_json=config_json,
                    created_at=seeded_at,
                    strategy_type="stub_signal_driven",
                    metadata_json={"fixture": "broker_rig", "mode": "paper"},
                )
            )
            session.merge(
                StrategyGovernance(
                    strategy_id=strategy_id,
                    config_hash=config_hash,
                    current_state="approved_for_paper_trading",
                    experiment_id="broker_rig",
                    source_run_id=None,
                    submitted_at=seeded_at,
                    updated_at=seeded_at,
                    submitted_by="broker_rig",
                )
            )
            session.merge(
                StrategyRuntimeState(
                    strategy_id=strategy_id,
                    current_state=StrategyState.IDLE,
                    last_signal_at=None,
                    last_transition_at=seeded_at,
                    cooldown_until=None,
                    updated_at=seeded_at,
                    last_evaluated_bar_timestamp=None,
                )
            )

        session.merge(
            CapitalAllocationPolicies(
                policy_id="broker-rig-policy",
                approval_status="approved_paper",
                performance_tier=None,
                max_pct_of_capital=config.per_strategy_policy_pct,
                max_position_size_usd=None,
                max_drawdown_allowed=0.20,
                is_active=True,
                created_at=seeded_at,
                notes="broker rig",
            )
        )

        ledger_cash = config.ledger_cash if config.ledger_cash is not None else config.starting_cash
        ledger_positions = (
            config.ledger_positions
            if config.ledger_positions is not None
            else config.inherited_positions
        )
        position_value = sum(
            (Decimal(q) * Decimal(c) for q, c in ledger_positions.values()), Decimal("0")
        )
        run_id = _rig_uuid("account-state")
        session.merge(
            CashSnapshot(
                snapshot_id=_rig_uuid("cash-snapshot"),
                run_id=run_id,
                timestamp=seeded_at,
                currency="USD",
                cash=ledger_cash,
                buying_power=ledger_cash,
                reserved_cash=Decimal("0.00"),
                equity=ledger_cash + position_value,
                source=OrderSource.BROKER_RECONCILED,
                capital_bucket=ledger_cash + position_value,
            )
        )
        snapshot_id = _rig_uuid("position-snapshot")
        snapshot = PositionSnapshot(
            snapshot_id=snapshot_id,
            run_id=run_id,
            timestamp=seeded_at,
            source=OrderSource.BROKER_RECONCILED,
        )
        snapshot.positions = [
            PositionSnapshotItem(
                snapshot_id=snapshot_id,
                symbol=symbol,
                quantity=Decimal(quantity),
                avg_cost=Decimal(avg_cost),
                market_price=Decimal(avg_cost),
                market_value=Decimal(quantity) * Decimal(avg_cost),
                unrealized_pnl=Decimal("0.00"),
            )
            for symbol, (quantity, avg_cost) in ledger_positions.items()
        ]
        session.merge(snapshot)

        session.merge(
            RuntimeControlState(
                control_id="global",
                trading_enabled=True,
                trading_paused=False,
                kill_switch_enabled=False,
                trading_mode="paper",
                reason=None,
                updated_by=None,
                created_at=seeded_at,
                updated_at=seeded_at,
            )
        )

        version_id = str(_rig_uuid("universe-version"))
        effective_from = seeded_at.replace(hour=0, minute=0, second=0, microsecond=0)
        session.add(
            UniverseVersion(
                universe_version_id=version_id,
                name="broker_rig_universe",
                source="custom",
                created_at=effective_from,
                effective_from=effective_from,
                effective_to=None,
                status="active",
                rebalance_reason="broker_rig",
                config_hash=_checksum("universe"),
                generation_metadata_json={"fixture": "broker_rig"},
            )
        )
        for rank, symbol in enumerate(config.symbols, start=1):
            session.add(
                UniverseMember(
                    universe_version_id=version_id,
                    symbol=symbol,
                    rank=rank,
                    score=None,
                    included_reason="broker_rig",
                    excluded_reason=None,
                    liquidity_metrics_json=None,
                    quality_metrics_json=None,
                )
            )
        session.flush()

        if config.portfolio_mode:
            OperatorSettingsRepository(session).update_current(
                {
                    "portfolio_mode_enabled": True,
                    "min_active_strategies": 1,
                    "max_active_strategies": 6,
                    "per_strategy_cap": 1.0,
                    "max_total_strategy_allocation_pct": 0.9,
                },
                updated_by="broker_rig",
            )
        session.flush()


class _WarningRecorder(logging.Handler):
    """Keeps the platform's warnings and errors so the checker can read what was dropped."""

    def __init__(self, world: RigWorld) -> None:
        super().__init__(level=logging.WARNING)
        self._world = world

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        detail = ""
        for key in ("error", "reason", "symbol", "strategy_id", "broker_order_id"):
            value = record.__dict__.get(key)
            if value is not None:
                detail += f"{key}={value} "
        if record.exc_info and record.exc_info[1] is not None:
            detail += f"exc={record.exc_info[1]!r}"
        self._world.warnings.append((self._world.tick_index, message, detail.strip()))


class _RigClient(ScriptedBrokerClient):
    """The cycle closes its broker client at the end of some paths; the rig's must live on."""

    def close(self) -> None:  # noqa: D102
        return None


def _new_engine() -> Engine:
    from autonomous_trading_platform.storage.sor.models import Base  # noqa: PLC0415

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    compiler = _sqlite.base.SQLiteTypeCompiler
    compiler.visit_JSONB = lambda self, type_, **kw: self.visit_JSON(JSON(), **kw)  # type: ignore[attr-defined]
    compiler.visit_ARRAY = lambda self, type_, **kw: self.visit_TEXT(Text(), **kw)  # type: ignore[attr-defined]
    compiler.visit_UUID = lambda self, type_, **kw: self.visit_VARCHAR(String(36), **kw)  # type: ignore[method-assign]
    Base.metadata.create_all(bind=engine)
    return engine


def _draw(seed: int, kind: str, *key: Any) -> float:
    text = f"{seed}|{kind}|" + "|".join(str(part) for part in key)
    return int.from_bytes(hashlib.blake2b(text.encode(), digest_size=8).digest(), "big") / 2**64


def _rig_uuid(name: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"broker-rig:{name}")


def _checksum(value: str) -> str:
    return hashlib.sha256(f"broker-rig:{value}".encode()).hexdigest()


__all__ = [
    "DEFAULT_ENVIRONMENT",
    "RIG_ACCOUNT_ID",
    "UNATTRIBUTED",
    "RigWorld",
    "SeededSignals",
    "TickOutcome",
    "WorldConfig",
]
