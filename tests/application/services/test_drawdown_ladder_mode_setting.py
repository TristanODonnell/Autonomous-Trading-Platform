"""
[9.8 #2] The drawdown ladder's mode is an explicit operator setting.

Before this, DrawdownGovernanceService read ``drawdown_ladder_mode`` from the
operator settings row with ``getattr(..., "observe")``; the row had no such
field, so the mode was "observe" whatever anyone intended and nothing said so.
"""

from __future__ import annotations

import logging

import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.drawdown_governance_service import (
    DrawdownGovernanceService,
)
from autonomous_trading_platform.application.services.operator_settings_service import (
    OperatorSettingsService,
)
from autonomous_trading_platform.storage.sor.models.operator_settings import OperatorSettingsRow
from autonomous_trading_platform.storage.sor.repositories.core.audit_logs_repository import (
    AuditLogRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.operator_settings_repository import (
    OperatorSettingsRepository,
)


def _settings_service(db_session: Session) -> OperatorSettingsService:
    return OperatorSettingsService(
        settings_repo=OperatorSettingsRepository(db_session),
        audit_log_repo=AuditLogRepository(session=db_session),
    )


def test_the_mode_is_a_stored_operator_setting_that_defaults_to_observe(
    db_session: Session,
) -> None:
    row = OperatorSettingsRepository(db_session).get_or_create_default()

    assert "drawdown_ladder_mode" in OperatorSettingsRow.__table__.columns
    assert row.drawdown_ladder_mode == "observe"
    assert _settings_service(db_session).get_settings().drawdown_ladder_mode == "observe"
    assert DrawdownGovernanceService(session=db_session)._load_config().mode == "observe"


def test_setting_enforce_reaches_the_ladder_after_a_reload(db_session: Session) -> None:
    _settings_service(db_session).update_settings(
        {"drawdown_ladder_mode": "enforce"},
        actor_user_id="operator",
        reason="enforce the ladder",
    )
    db_session.expire_all()

    row = OperatorSettingsRepository(db_session).get_current()
    assert row is not None
    assert row.drawdown_ladder_mode == "enforce"
    assert DrawdownGovernanceService(session=db_session)._load_config().mode == "enforce"


def test_an_unknown_mode_is_refused_on_write(db_session: Session) -> None:
    with pytest.raises(ValueError, match="drawdown_ladder_mode"):
        _settings_service(db_session).update_settings(
            {"drawdown_ladder_mode": "enforced"},
            actor_user_id="operator",
        )

    db_session.expire_all()
    assert DrawdownGovernanceService(session=db_session)._load_config().mode == "observe"


def test_an_unknown_stored_mode_reads_as_observe_and_says_so(
    db_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    """A row edited by hand keeps today's behaviour (observe) but no longer silently."""
    row = OperatorSettingsRepository(db_session).get_or_create_default()
    row.drawdown_ladder_mode = "bogus"
    db_session.flush()

    with caplog.at_level(logging.WARNING):
        config = DrawdownGovernanceService(session=db_session)._load_config()

    assert config.mode == "observe"
    assert any("drawdown_governance_ladder.invalid_mode" in r.getMessage() for r in caplog.records)


def test_a_failed_settings_read_is_logged_not_swallowed(
    db_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    class _BrokenRepo:
        def get_current(self):
            raise RuntimeError("settings table unreadable")

    service = DrawdownGovernanceService(
        session=db_session,
        operator_settings_repo=_BrokenRepo(),  # type: ignore[arg-type]
    )

    with caplog.at_level(logging.ERROR):
        config = service._load_config()

    assert config.mode == "observe"
    assert any(
        "drawdown_governance_ladder.config_load_failed" in r.getMessage() for r in caplog.records
    )


def test_the_run_reports_the_mode_it_used(db_session: Session) -> None:
    _settings_service(db_session).update_settings(
        {"drawdown_ladder_mode": "enforce"}, actor_user_id="operator"
    )

    result = DrawdownGovernanceService(session=db_session).run()

    assert result.mode == "enforce"


def test_a_replay_fixture_can_set_the_mode_and_a_bad_one_is_reported(db_session: Session) -> None:
    from datetime import UTC, datetime

    from autonomous_trading_platform.application.services.platform_replay import (
        initial_state_hooks,
    )

    initial_state_hooks._apply_operator_settings(
        session=db_session,
        patch={"drawdown_ladder_mode": "Enforce"},
        now=datetime.now(UTC),
    )
    db_session.flush()
    assert DrawdownGovernanceService(session=db_session)._load_config().mode == "enforce"

    with pytest.raises(ValueError):
        initial_state_hooks._apply_operator_settings(
            session=db_session,
            patch={"drawdown_ladder_mode": "enforced"},
            now=datetime.now(UTC),
        )
