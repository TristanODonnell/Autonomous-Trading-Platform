from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from autonomous_trading_platform.execution.services.trading_freeze_service import (
    TradingFreezeService,
)
from autonomous_trading_platform.observability.swallowed_faults import record_swallowed_fault
from autonomous_trading_platform.storage.sor.models.strategy_control_states import (
    StrategyControlState,
)
from autonomous_trading_platform.storage.sor.models.strategy_governance import (
    StrategyGovernance,
)
from autonomous_trading_platform.storage.sor.repositories.core import (
    runtime_control_state_repository,
)
from autonomous_trading_platform.storage.sor.repositories.core.audit_logs_repository import (
    AuditLogRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.broker_order_repository import (
    BrokerOrderRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.kill_switch_state_repository import (
    KillSwitchStateRepository,
)

RuntimeControlStateRepository = runtime_control_state_repository.RuntimeControlStateRepository

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class KillSwitchResult:
    status: str
    kill_switch_active: bool
    # Orders the broker has confirmed cancelled. The halt cannot know that: it is 0
    # here, and the order tables say CANCELED only once reconciliation has the
    # broker's answer. Kept so existing readers of the field do not break.
    canceled_order_count: int
    reason: str
    triggered_by: str
    triggered_at: datetime
    # Open orders on the platform's books when the switch went on.
    orders_to_cancel_count: int = 0
    # Cancel requests the broker accepted at once (0 when this process has no broker
    # access: the scheduler then sends them at its next tick).
    cancel_requested_count: int = 0
    cancel_failed_count: int = 0


@dataclass(frozen=True)
class ControlActionResult:
    status: str
    trading_paused: bool
    reason: str
    updated_by: str
    updated_at: datetime


@dataclass(frozen=True)
class TradingModeChangeResult:
    mode: str
    previous_mode: str
    reason: str
    updated_by: str
    updated_at: datetime


@dataclass(frozen=True)
class StrategyControlSnapshot:
    strategy_id: str
    enabled: bool
    status: str
    reason: str | None
    updated_by: str | None
    updated_at: datetime | None


@dataclass(frozen=True)
class ControlsStateSnapshot:
    kill_switch_active: bool
    trading_enabled: bool
    # True when the operator paused trading or the platform froze it: either way no
    # order goes out until someone resumes.
    trading_paused: bool
    trading_mode: str
    reason: str | None
    updated_by: str | None
    updated_at: datetime
    strategies: list[StrategyControlSnapshot]
    # The platform's own freeze (a failed reconciliation, a safety or execution error).
    trading_frozen: bool = False
    freeze_reason: str | None = None
    frozen_by: str | None = None
    frozen_at: datetime | None = None


class RuntimeControlStateWriter(Protocol):
    def get_or_create_global_state(self): ...

    def activate_kill_switch(
        self,
        *,
        triggered_by: str,
        reason: str,
        triggered_at: datetime,
    ) -> None: ...

    def release_kill_switch(
        self,
        *,
        reason: str | None,
        updated_by: str,
    ): ...

    def set_trading_paused(
        self,
        *,
        paused: bool,
        reason: str | None,
        updated_by: str,
    ): ...

    def set_trading_mode(
        self,
        *,
        trading_mode: str,
        reason: str | None,
        updated_by: str,
    ): ...

    def set_trading_enabled(
        self,
        *,
        enabled: bool,
        reason: str,
        updated_by: str,
    ): ...


class BrokerOrderWriter(Protocol):
    def count_open_orders(self) -> int: ...


class OpenOrderCancelOutcomeLike(Protocol):
    @property
    def cancel_requested_count(self) -> int: ...

    @property
    def cancel_failed_count(self) -> int: ...


class OpenOrderCanceller(Protocol):
    """Sends a cancel to the broker for each order still working there (the execution
    layer's ``KillSwitchCancelService``). Given by callers that have a broker client."""

    def cancel_open_orders(
        self, *, reason: str, actor: str, now_utc: datetime
    ) -> OpenOrderCancelOutcomeLike: ...


class AuditLogWriter(Protocol):
    def record_operator_action(
        self,
        *,
        action: str,
        actor: str,
        reason: str,
        occurred_at: datetime,
        metadata: dict,
    ) -> None: ...


class RuntimeControlService:
    _VALID_TRADING_MODES = {"simulation", "paper", "live"}
    _ACTIVE_PAPER_STATES = {"approved_for_paper_trading"}
    _ACTIVE_LIVE_STATES = {"approved_for_live_trading"}
    _ACTIVE_STRATEGY_STATES = _ACTIVE_PAPER_STATES | _ACTIVE_LIVE_STATES
    _ALLOWED_TRADING_MODE_TRANSITIONS = {
        ("simulation", "simulation"),
        ("simulation", "paper"),
        ("paper", "simulation"),
        ("paper", "paper"),
        ("paper", "live"),
        ("live", "paper"),
        ("live", "live"),
    }

    def __init__(
        self,
        session: Session,
        runtime_control_repo: RuntimeControlStateWriter | None = None,
        broker_order_repo: BrokerOrderWriter | None = None,
        audit_log_repo: AuditLogWriter | None = None,
        kill_switch_repo: KillSwitchStateRepository | None = None,
        open_order_canceller: OpenOrderCanceller | None = None,
    ) -> None:
        self.session = session
        self.runtime_control_repo = runtime_control_repo or RuntimeControlStateRepository(
            session=session
        )
        self.broker_order_repo = broker_order_repo or BrokerOrderRepository(session=session)
        self.audit_log_repo = audit_log_repo or AuditLogRepository(session=session)
        self.kill_switch_repo = kill_switch_repo or KillSwitchStateRepository(session=session)
        self.open_order_canceller = open_order_canceller
        self.freeze_service = TradingFreezeService(session=session)

    def activate_kill_switch(
        self,
        *,
        triggered_by: str,
        reason: str,
    ) -> KillSwitchResult:
        triggered_at = datetime.now(UTC)

        # First stop new orders, and make that durable, before anything that can fail.
        orders_to_cancel_count = self.broker_order_repo.count_open_orders()

        self.runtime_control_repo.activate_kill_switch(
            triggered_by=triggered_by,
            reason=reason,
            triggered_at=triggered_at,
        )

        self.kill_switch_repo.enable(
            reason=reason,
            updated_by=triggered_by,
            updated_at=triggered_at,
        )
        self.session.commit()

        # Then ask the broker to cancel what is still working. The platform's order
        # rows are not touched: they used to be marked CANCELED here with nothing sent
        # to the broker, and the orders filled. Reconciliation records each order's
        # state from the broker's answer. With no broker access in this process, or a
        # request that fails, the scheduler's next (halted) tick sends the cancels.
        cancel_requested_count = 0
        cancel_failed_count = 0
        cancel_error: str | None = None
        if self.open_order_canceller is not None:
            try:
                outcome = self.open_order_canceller.cancel_open_orders(
                    reason=reason, actor=triggered_by, now_utc=triggered_at
                )
                cancel_requested_count = outcome.cancel_requested_count
                cancel_failed_count = outcome.cancel_failed_count
            except Exception as exc:
                self.session.rollback()
                cancel_error = f"{type(exc).__name__}: {exc}"
                record_swallowed_fault(
                    logger,
                    "kill_switch.cancel_open_orders_failed",
                    component="application.runtime_control",
                    level=logging.ERROR,
                    exc=exc,
                    fallback="the scheduler's next halted tick sends the cancels",
                )

        self.audit_log_repo.record_operator_action(
            action="KILL_SWITCH_ACTIVATED",
            actor=triggered_by,
            reason=reason,
            occurred_at=triggered_at,
            metadata={
                "canceled_order_count": 0,
                "orders_to_cancel_count": orders_to_cancel_count,
                "cancel_requested_count": cancel_requested_count,
                "cancel_failed_count": cancel_failed_count,
                "cancel_sent_by": (
                    "this process" if self.open_order_canceller is not None else "scheduler"
                ),
                "cancel_error": cancel_error,
                "source": "api",
            },
        )

        self.session.commit()

        return KillSwitchResult(
            status="halted",
            kill_switch_active=True,
            canceled_order_count=0,
            reason=reason,
            triggered_by=triggered_by,
            triggered_at=triggered_at,
            orders_to_cancel_count=orders_to_cancel_count,
            cancel_requested_count=cancel_requested_count,
            cancel_failed_count=cancel_failed_count,
        )

    def pause_trading(
        self,
        *,
        updated_by: str,
        rationale: str,
    ) -> ControlActionResult:
        updated_at = datetime.now(UTC)
        state = self.runtime_control_repo.set_trading_paused(
            paused=True,
            reason=rationale,
            updated_by=updated_by,
        )

        self.audit_log_repo.record_operator_action(
            action="TRADING_PAUSED",
            actor=updated_by,
            reason=rationale,
            occurred_at=updated_at,
            metadata={
                "source": "api",
                "trading_paused": True,
            },
        )

        self.session.commit()

        return ControlActionResult(
            status="paused",
            trading_paused=state.trading_paused,
            reason=rationale,
            updated_by=updated_by,
            updated_at=state.updated_at,
        )

    def resume_trading(
        self,
        *,
        updated_by: str,
        rationale: str,
        clear_freeze: bool = True,
    ) -> ControlActionResult:
        """The operator's reset. With the kill switch on it releases the kill switch and
        nothing else: a trading freeze stays until the operator resumes a second time,
        so a fault the platform froze on is never cleared as a side effect. Otherwise
        it ends a pause and clears a freeze (``clear_freeze=False`` leaves the freeze)."""
        updated_at = datetime.now(UTC)
        current = self.runtime_control_repo.get_or_create_global_state()
        freeze = self.freeze_service.get_state()
        was_frozen = self.freeze_service.is_trading_frozen()

        freeze_cleared = False
        if current.kill_switch_enabled:
            state = self.runtime_control_repo.release_kill_switch(
                reason=rationale,
                updated_by=updated_by,
            )
            self.kill_switch_repo.disable(
                reason=rationale,
                cleared_by=updated_by,
                cleared_at=updated_at,
            )
        else:
            state = self.runtime_control_repo.set_trading_paused(
                paused=False,
                reason=rationale,
                updated_by=updated_by,
            )
            if clear_freeze:
                freeze_cleared = self.freeze_service.clear_freeze(
                    cleared_by=updated_by, reason=rationale
                )
        still_frozen = was_frozen and not freeze_cleared

        self.audit_log_repo.record_operator_action(
            action="TRADING_RESUMED",
            actor=updated_by,
            reason=rationale,
            occurred_at=updated_at,
            metadata={
                "source": "api",
                "trading_paused": still_frozen,
                "freeze_cleared": freeze_cleared,
                "still_frozen": still_frozen,
                "freeze_reason": freeze.reason if freeze is not None and was_frozen else None,
                "frozen_by": freeze.source if freeze is not None and was_frozen else None,
            },
        )

        self.session.commit()

        reason = rationale
        if still_frozen:
            reason = (
                f"{rationale} (trading is still frozen"
                + (f" by {freeze.source}: {freeze.reason}" if freeze is not None else "")
                + "; clear it with `atp controls clear-freeze` or Resume on the controls page)"
            )
        return ControlActionResult(
            status="resumed",
            trading_paused=bool(state.trading_paused) or still_frozen,
            reason=reason,
            updated_by=updated_by,
            updated_at=state.updated_at,
        )

    def clear_trading_freeze(self, *, updated_by: str, rationale: str) -> bool:
        """Clear the platform's trading freeze and nothing else (a pause and the kill
        switch stay as they are). Returns whether a freeze was in place."""
        cleared = self.freeze_service.clear_freeze(cleared_by=updated_by, reason=rationale)
        self.audit_log_repo.record_operator_action(
            action="TRADING_FREEZE_CLEARED",
            actor=updated_by,
            reason=rationale,
            occurred_at=datetime.now(UTC),
            metadata={"source": "api", "freeze_was_in_place": cleared},
        )
        self.session.commit()
        return cleared

    def update_trading_mode(
        self,
        *,
        updated_by: str,
        mode: str,
        rationale: str | None = None,
    ) -> TradingModeChangeResult:
        if mode not in self._VALID_TRADING_MODES:
            raise ValueError(f"Unsupported trading mode: {mode}")

        current_state = self.runtime_control_repo.get_or_create_global_state()
        previous_mode = current_state.trading_mode
        if (previous_mode, mode) not in self._ALLOWED_TRADING_MODE_TRANSITIONS:
            raise ValueError(f"Invalid trading mode transition: {previous_mode} -> {mode}")

        reason = rationale or f"Trading mode changed from {previous_mode} to {mode}"
        updated_at = datetime.now(UTC)
        state = self.runtime_control_repo.set_trading_mode(
            trading_mode=mode,
            reason=reason,
            updated_by=updated_by,
        )

        self.audit_log_repo.record_operator_action(
            action="TRADING_MODE_CHANGED",
            actor=updated_by,
            reason=reason,
            occurred_at=updated_at,
            metadata={
                "source": "api",
                "previous_mode": previous_mode,
                "mode": mode,
            },
        )

        self.session.commit()

        return TradingModeChangeResult(
            mode=state.trading_mode,
            previous_mode=previous_mode,
            reason=reason,
            updated_by=updated_by,
            updated_at=state.updated_at,
        )

    def set_trading_enabled(
        self,
        *,
        enabled: bool,
        updated_by: str,
        rationale: str,
    ) -> ControlActionResult:
        updated_at = datetime.now(UTC)
        state = self.runtime_control_repo.set_trading_enabled(
            enabled=enabled,
            reason=rationale,
            updated_by=updated_by,
        )

        self.audit_log_repo.record_operator_action(
            action="TRADING_ENABLED" if enabled else "TRADING_DISABLED",
            actor=updated_by,
            reason=rationale,
            occurred_at=updated_at,
            metadata={
                "source": "cli_or_api",
                "trading_enabled": enabled,
            },
        )

        self.session.commit()

        return ControlActionResult(
            status="enabled" if enabled else "disabled",
            trading_paused=state.trading_paused,
            reason=rationale,
            updated_by=updated_by,
            updated_at=state.updated_at,
        )

    def get_controls_state(self) -> ControlsStateSnapshot:
        state = self.runtime_control_repo.get_or_create_global_state()
        frozen = self.freeze_service.is_trading_frozen()
        freeze = self.freeze_service.get_state() if frozen else None
        freeze_reason = freeze.reason if freeze is not None else None
        frozen_by = freeze.source if freeze is not None else None
        # A frozen platform reads as paused, with the freeze as the reason: the
        # controls page then shows why nothing trades and offers the reset (resume).
        reason = state.reason
        if frozen and not state.kill_switch_enabled:
            reason = f"TRADING FROZEN by {frozen_by or 'the platform'}: {freeze_reason}"
        return ControlsStateSnapshot(
            kill_switch_active=state.kill_switch_enabled,
            trading_enabled=state.trading_enabled,
            trading_paused=bool(state.trading_paused) or frozen,
            trading_mode=state.trading_mode,
            reason=reason,
            updated_by=state.updated_by,
            updated_at=state.updated_at,
            strategies=self._list_strategy_control_snapshots(),
            trading_frozen=frozen,
            freeze_reason=freeze_reason,
            frozen_by=frozen_by,
            frozen_at=freeze.frozen_at if freeze is not None else None,
        )

    def _list_strategy_control_snapshots(self) -> list[StrategyControlSnapshot]:
        governance_rows = self._list_active_strategy_governance_rows()
        strategy_ids = [row.strategy_id for row in governance_rows]
        control_states_by_strategy_id = self._get_strategy_control_states(strategy_ids)

        return [
            StrategyControlSnapshot(
                strategy_id=governance.strategy_id,
                enabled=self._resolve_strategy_enabled(
                    control_states_by_strategy_id.get(governance.strategy_id)
                ),
                status=self._resolve_strategy_status(governance.current_state),
                reason=(
                    control_states_by_strategy_id[governance.strategy_id].reason
                    if governance.strategy_id in control_states_by_strategy_id
                    else None
                ),
                updated_by=(
                    control_states_by_strategy_id[governance.strategy_id].updated_by
                    if governance.strategy_id in control_states_by_strategy_id
                    else None
                ),
                updated_at=(
                    control_states_by_strategy_id[governance.strategy_id].updated_at
                    if governance.strategy_id in control_states_by_strategy_id
                    else None
                ),
            )
            for governance in governance_rows
        ]

    def _list_active_strategy_governance_rows(self) -> list[StrategyGovernance]:
        stmt = (
            select(StrategyGovernance)
            .where(StrategyGovernance.current_state.in_(self._ACTIVE_STRATEGY_STATES))
            .order_by(StrategyGovernance.strategy_id.asc(), StrategyGovernance.updated_at.desc())
        )
        rows_by_strategy_id: dict[str, StrategyGovernance] = {}
        for row in self.session.scalars(stmt).all():
            rows_by_strategy_id.setdefault(row.strategy_id, row)

        return list(rows_by_strategy_id.values())

    def _get_strategy_control_states(
        self,
        strategy_ids: list[str],
    ) -> dict[str, StrategyControlState]:
        if not strategy_ids:
            return {}

        stmt = select(StrategyControlState).where(
            StrategyControlState.strategy_id.in_(strategy_ids)
        )
        return {row.strategy_id: row for row in self.session.scalars(stmt).all()}

    def _resolve_strategy_status(self, governance_state: str) -> str:
        if governance_state in self._ACTIVE_LIVE_STATES:
            return "live"
        if governance_state in self._ACTIVE_PAPER_STATES:
            return "paper"
        return "off"

    def _resolve_strategy_enabled(self, control_state: StrategyControlState | None) -> bool:
        if control_state is None:
            return True

        return bool(control_state.enabled)
