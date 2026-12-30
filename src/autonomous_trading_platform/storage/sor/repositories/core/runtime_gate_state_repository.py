from __future__ import annotations

from datetime import UTC, datetime
from typing import cast

from autonomous_trading_platform.storage.sor.models.runtime_gate_state import (
    RUNTIME_GATE_SINGLETON_ID,
    RuntimeGateState,
)
from autonomous_trading_platform.storage.sor.repositories.base import BaseRepository


class RuntimeGateStateRepository(BaseRepository):
    def find_current_state(self) -> RuntimeGateState | None:
        """Read the row without creating it (a check must not write)."""
        return cast(
            RuntimeGateState | None,
            self.session.get(RuntimeGateState, RUNTIME_GATE_SINGLETON_ID),
        )

    def get_current_state(self) -> RuntimeGateState:
        row = self.find_current_state()
        if row is None:
            row = RuntimeGateState(
                id=RUNTIME_GATE_SINGLETON_ID,
                is_armed=False,
                armed_by=None,
                reason=None,
                armed_at=None,
                expires_at=None,
                disarmed_at=None,
                created_at=datetime.now(UTC),
            )
            self.session.add(row)
            self.session.flush()
        return row

    def arm(
        self,
        *,
        reason: str,
        armed_by: str,
        armed_at: datetime,
        expires_at: datetime,
    ) -> RuntimeGateState:
        state = self.get_current_state()
        state.is_armed = True
        state.reason = reason
        state.armed_by = armed_by
        state.armed_at = armed_at
        state.expires_at = expires_at
        state.disarmed_at = None
        self.session.flush()
        return state

    def disarm(self, *, disarmed_at: datetime) -> RuntimeGateState:
        state = self.get_current_state()
        state.is_armed = False
        state.reason = None
        state.armed_by = None
        state.armed_at = None
        state.expires_at = None
        state.disarmed_at = disarmed_at
        self.session.flush()
        return state
