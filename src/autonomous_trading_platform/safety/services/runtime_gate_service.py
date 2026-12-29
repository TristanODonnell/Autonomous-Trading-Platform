from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol

from autonomous_trading_platform.safety.errors import RuntimeGateNotArmedError


class RuntimeGateStateRecord(Protocol):
    is_armed: bool
    armed_by: str | None
    reason: str | None
    armed_at: datetime | None
    expires_at: datetime | None


class RuntimeGateStateStore(Protocol):
    def find_current_state(self) -> RuntimeGateStateRecord | None: ...

    def arm(
        self,
        *,
        reason: str,
        armed_by: str,
        armed_at: datetime,
        expires_at: datetime,
    ) -> RuntimeGateStateRecord: ...

    def disarm(self, *, disarmed_at: datetime) -> RuntimeGateStateRecord: ...


def _as_utc(value: datetime) -> datetime:
    # SQLite hands back naive datetimes; they were written as UTC.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class RuntimeGateService:
    """
    Manage temporary runtime arming for live trading.

    With a ``repository`` the arm is stored in the system of record and read
    from it on every check, so an arm made by the operator's process
    (``atp safety arm-live``) is seen by the process that trades, and a disarm
    or an expiry is seen there too. A stored arm outlives the process that
    made it, so it must carry an expiry (safety doctrine 3: short-lived token),
    and with ``max_arm_window`` set, no stored arm is honoured for longer than
    that window after ``armed_at``, whatever ``expires_at`` says.

    With no repository the arm lives in this object only. That is for tests
    and for callers that never trade live; the trading cycle always passes a
    repository.

    Every failure reads as "not armed" or raises: a missing row, a disarmed
    row, an expired row, an armed row with no expiry, a failed read.
    """

    def __init__(
        self,
        repository: RuntimeGateStateStore | None = None,
        *,
        max_arm_window: timedelta | None = None,
    ) -> None:
        if max_arm_window is not None and max_arm_window <= timedelta(0):
            raise ValueError("max_arm_window must be positive.")
        self._repository = repository
        self._max_arm_window = max_arm_window
        self._armed: bool = False
        self._armed_by: str | None = None
        self._reason: str | None = None
        self._armed_at: datetime | None = None
        self._expires_at: datetime | None = None

    @property
    def is_durable(self) -> bool:
        return self._repository is not None

    def arm(
        self,
        reason: str,
        armed_by: str,
        expires_at: datetime | None = None,
    ) -> None:
        """
        Arm the runtime gate for live trading.

        Args:
            reason: Human-readable reason for arming live trading.
            armed_by: Identifier for the operator arming the gate.
            expires_at: UTC expiration time. Required when the arm is stored.
        """
        now = datetime.now(UTC)

        if expires_at is not None:
            expires_at = _as_utc(expires_at)
            if expires_at <= now:
                raise ValueError("expires_at must be in the future.")

        if self._repository is not None:
            if expires_at is None:
                raise ValueError("expires_at is required to arm the stored runtime gate.")
            if self._max_arm_window is not None and expires_at - now > self._max_arm_window:
                raise ValueError(
                    "expires_at is later than the longest allowed arm "
                    f"({self._max_arm_window}); arm for a shorter window."
                )
            self._repository.arm(
                reason=reason,
                armed_by=armed_by,
                armed_at=now,
                expires_at=expires_at,
            )
            return

        self._armed = True
        self._armed_by = armed_by
        self._reason = reason
        self._armed_at = now
        self._expires_at = expires_at

    def disarm(self) -> None:
        """Disarm the runtime gate."""
        if self._repository is not None:
            self._repository.disarm(disarmed_at=datetime.now(UTC))
            return

        self._armed = False
        self._armed_by = None
        self._reason = None
        self._armed_at = None
        self._expires_at = None

    def is_armed(self) -> bool:
        """
        Return whether the runtime gate is currently open.

        In memory, an expired arm is cleared here. A stored arm that has
        expired reads as not armed and is left as it is: a check never writes.
        """
        if self._repository is not None:
            return self._stored_arm_is_open(self._repository.find_current_state())

        if not self._armed:
            return False

        if self._expires_at is not None and datetime.now(UTC) >= self._expires_at:
            self.disarm()
            return False

        return True

    def assert_runtime_gate_open(self) -> None:
        """Raise if live trading is not currently armed."""
        if not self.is_armed():
            raise RuntimeGateNotArmedError("Live trading runtime gate is not armed.")

    def get_status(self) -> dict[str, str | bool | None]:
        """Return the current runtime gate state for inspection/CLI use."""
        if self._repository is not None:
            state = self._repository.find_current_state()
            armed = self._stored_arm_is_open(state)
            return {
                "armed": armed,
                "armed_by": state.armed_by if state is not None else None,
                "reason": state.reason if state is not None else None,
                "armed_at": (
                    _as_utc(state.armed_at).isoformat()
                    if state is not None and state.armed_at
                    else None
                ),
                "expires_at": (
                    _as_utc(state.expires_at).isoformat()
                    if state is not None and state.expires_at
                    else None
                ),
            }

        return {
            "armed": self.is_armed(),
            "armed_by": self._armed_by,
            "reason": self._reason,
            "armed_at": self._armed_at.isoformat() if self._armed_at else None,
            "expires_at": self._expires_at.isoformat() if self._expires_at else None,
        }

    def _stored_arm_is_open(self, state: RuntimeGateStateRecord | None) -> bool:
        if state is None or not state.is_armed:
            return False
        if state.expires_at is None:
            return False
        ends_at = _as_utc(state.expires_at)
        if self._max_arm_window is not None:
            if state.armed_at is None:
                return False
            ends_at = min(ends_at, _as_utc(state.armed_at) + self._max_arm_window)
        return datetime.now(UTC) < ends_at


DEFAULT_MAX_ARM_HOURS = 24.0


def max_arm_window_from_settings(settings: object) -> timedelta:
    """
    The longest a stored arm is honoured (``RUNTIME_GATE_MAX_ARM_HOURS``).

    A missing, unreadable or non-positive value falls back to the default
    rather than to "no limit".
    """
    raw = getattr(settings, "runtime_gate_max_arm_hours", DEFAULT_MAX_ARM_HOURS)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not raw > 0:
        return timedelta(hours=DEFAULT_MAX_ARM_HOURS)
    return timedelta(hours=float(raw))
