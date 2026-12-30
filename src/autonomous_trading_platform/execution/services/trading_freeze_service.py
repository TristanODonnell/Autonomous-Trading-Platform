"""The trading freeze: no order is sent until a person resets it.

The platform freezes itself when it cannot vouch for its books or its safety (a
failed reconciliation, a safety or execution error the cycle cannot recover from, an
auto-demotion that asks for it). This used to be a stub: ``freeze_trading`` printed a
line and ``is_trading_frozen`` always answered False, so every caller that "froze"
trading stopped nothing. The freeze now lives in the ``trading_freeze_state`` table,
is read by the gates the trading cycle already had, and is cleared only by the
operator's resume (``RuntimeControlService.resume_trading``).
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.runtime.trading_freeze import TradingFreezeState
from autonomous_trading_platform.observability.swallowed_faults import record_swallowed_fault
from autonomous_trading_platform.storage.sor.repositories.core.audit_logs_repository import (
    AuditLogRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.trading_freeze_state_repository import (
    TradingFreezeStateRepository,
)

logger = logging.getLogger(__name__)

_COMPONENT = "execution.trading_freeze"
_MAX_REASON_CHARS = 1000

# A freeze that could not be written to the database is held here, so that this
# process at least stays frozen (the soak loop is one long-lived process).
_unpersisted_freeze: dict[str, str] = {}


class TradingFreezeService:
    def __init__(self, session: Session | None = None) -> None:
        """``session``: the caller's session (the trading cycle's). Without one, each
        call opens and closes its own from the platform's session factory."""
        self._session = session

    # ------------------------------------------------------------------
    # Freeze (the platform) and clear (a person)
    # ------------------------------------------------------------------

    def freeze_trading(self, *, reason: str, source: str) -> None:
        """Freeze trading. Never raises: it is called while another failure is being
        handled, and must not hide that failure behind one of its own."""
        frozen_at = datetime.now(UTC)
        reason_text = str(reason)[:_MAX_REASON_CHARS]
        logger.critical(
            "trading_frozen",
            extra={"source": source, "reason": reason_text, "frozen_at": frozen_at.isoformat()},
        )
        last_error: Exception | None = None
        for _attempt in range(2):
            try:
                self._write_freeze(reason=reason_text, source=source, frozen_at=frozen_at)
                return
            except Exception as exc:
                last_error = exc
        _unpersisted_freeze.update({"reason": reason_text, "source": source})
        record_swallowed_fault(
            logger,
            "trading_freeze.not_persisted",
            component=_COMPONENT,
            level=logging.CRITICAL,
            exc=last_error,
            source=source,
            fallback="this process stays frozen until it restarts; other processes do not see it",
        )

    def _write_freeze(self, *, reason: str, source: str, frozen_at: datetime) -> None:
        # In a transaction of its own: the caller is usually in the middle of a failed
        # unit of work, which the freeze must neither commit nor be rolled back with.
        session = self._independent_session()
        try:
            newly_frozen = TradingFreezeStateRepository(session).freeze(
                reason=reason, source=source, frozen_at=frozen_at
            )
            if newly_frozen:
                AuditLogRepository(session).record_operator_action(
                    action="TRADING_FROZEN",
                    actor=source,
                    reason=reason,
                    occurred_at=frozen_at,
                    metadata={
                        "severity": "critical",
                        "action": "manual_intervention_required",
                        "reset": "resume trading (controls page, or `atp controls resume`) "
                        "once the cause is understood",
                    },
                    component=_COMPONENT,
                )
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def clear_freeze(self, *, cleared_by: str, reason: str | None) -> bool:
        """A person's reset. Returns whether a freeze was in place. The caller commits
        when it passed its own session."""
        was_frozen = bool(_unpersisted_freeze)
        _unpersisted_freeze.clear()
        with self._session_scope() as session:
            repository = TradingFreezeStateRepository(session)
            row = repository.read_current_state()
            if row is not None and row.is_frozen is True:
                was_frozen = True
                repository.clear(cleared_by=cleared_by, reason=reason, cleared_at=datetime.now(UTC))
            if self._session is None:
                session.commit()
        return was_frozen

    # ------------------------------------------------------------------
    # The gate
    # ------------------------------------------------------------------

    def is_trading_frozen(self) -> bool:
        """Whether trading is frozen, read from the database each time. A state that
        cannot be read counts as frozen."""
        if _unpersisted_freeze:
            return True
        try:
            with self._session_scope() as session:
                row = TradingFreezeStateRepository(session).read_current_state()
                return row is not None and row.is_frozen is True
        except Exception as exc:
            record_swallowed_fault(
                logger,
                "trading_freeze.state_unreadable",
                component=_COMPONENT,
                level=logging.ERROR,
                exc=exc,
                fallback="treated_as_frozen",
            )
            return True

    def status_payload(self) -> dict[str, object]:
        """The freeze for an operator's status output (CLI, health): plain values."""
        frozen = self.is_trading_frozen()
        try:
            state = self.get_state()
        except Exception:
            state = None
        show = state is not None and state.is_frozen
        return {
            "trading_frozen": frozen,
            "freeze_reason": state.reason if state is not None and show else None,
            "frozen_by": state.source if state is not None and show else None,
            "frozen_at": (
                state.frozen_at.isoformat()
                if state is not None and show and state.frozen_at is not None
                else None
            ),
            "reset": "resume trading (controls page or `atp controls resume`)" if frozen else None,
        }

    def get_state(self) -> TradingFreezeState | None:
        """The freeze as stored (None when trading was never frozen)."""
        with self._session_scope() as session:
            row = TradingFreezeStateRepository(session).read_current_state()
            return TradingFreezeState.model_validate(row) if row is not None else None

    # ------------------------------------------------------------------

    def _independent_session(self) -> Session:
        """A session with its own transaction, on the same database as the caller's."""
        if self._session is not None:
            return Session(bind=self._session.get_bind())
        from autonomous_trading_platform.db import get_session  # noqa: PLC0415

        return get_session()

    @contextmanager
    def _session_scope(self) -> Iterator[Session]:
        if self._session is not None:
            yield self._session
            return
        session = self._independent_session()
        try:
            yield session
        finally:
            session.close()


def reset_unpersisted_freeze_for_tests() -> None:
    _unpersisted_freeze.clear()
