from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from autonomous_trading_platform.storage.sor.models.allocation_overrides import (
    AllocationOverrides,
)
from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
from autonomous_trading_platform.storage.sor.models.operator_settings import OperatorSettingsRow
from tests.conftest import auth_headers


def test_get_settings_returns_default_operator_settings(client: TestClient) -> None:
    response = client.get("/api/v1/settings", headers=auth_headers(role="operator"))

    assert response.status_code == 200
    data = response.json()["data"]
    assert data == {
        "risk_tolerance": "medium",
        "max_drawdown_limit": "0.1",
        "max_strategy_drawdown": "0.12",
        "rebalance_frequency": "weekly",
        "auto_promote_enabled": False,
        "auto_rebalance_enabled": False,
        "min_sharpe_for_promotion": "1.5",
        "min_paper_trading_period_days": 30,
        "auto_demote_on_breach": True,
        "notify_drawdown_alerts": True,
        "notify_strategy_promotion_events": True,
        "notify_pipeline_failures": True,
        "per_strategy_cap": "0.25",
        "target_portfolio_volatility": "0.15",
        "slippage_model": "fixed",
        "transaction_cost_model": "per_share",
        "max_total_strategy_allocation_pct": "1.0",
        "portfolio_review_mode": "off",
        "min_rebalance_interval_hours": "24.0",
        "worker_results_enabled": False,
        "worker_result_max_age_days": 3,
        "worker_result_require_matching_git_sha": True,
        "portfolio_mode_enabled": False,
        "bench_management_enabled": False,
        "drawdown_ladder_mode": "observe",
        "metadata": {
            "source_of_truth": {
                "automation_controls_source": "settings",
                "promotion_thresholds_source": "promotion_rules",
                "allocation_targets_source": ("capital_allocation_policies + allocation_overrides"),
            },
            "automation_controls": {
                "auto_promote_enabled": {
                    "value": False,
                    "label": "Auto Promote",
                    "description": (
                        "Allows eligible strategies to be promoted automatically based "
                        "on active Promotion Rules."
                    ),
                    "source": "settings",
                },
                "auto_demote_on_breach": {
                    "value": True,
                    "label": "Auto Demote",
                    "description": (
                        "Allows strategies to be demoted automatically when active "
                        "rules are breached."
                    ),
                    "source": "settings",
                },
                "auto_rebalance_enabled": {
                    "value": False,
                    "label": "Auto Rebalance",
                    "description": (
                        "Allows allocation changes based on strategy quality and risk signals."
                    ),
                    "source": "settings",
                },
                "rebalance_frequency": {
                    "value": "weekly",
                    "label": "Rebalance Frequency",
                    "description": ("How often the automated allocation review should run."),
                    "source": "settings",
                },
            },
            "promotion_rules": {
                "label": "Promotion Rules",
                "source": "promotion_rules",
                "description": (
                    "Active PromotionRules rows are the source of truth for manual "
                    "and automated promotion eligibility thresholds."
                ),
                "controls": {
                    "min_sharpe": "promotion_rules.min_sharpe",
                    "max_drawdown": "promotion_rules.max_drawdown",
                    "min_days_tested": "promotion_rules.min_days_tested",
                    "min_trade_count": "promotion_rules.min_trade_count",
                    "min_cagr": "promotion_rules.min_cagr",
                    "min_win_rate": "promotion_rules.min_win_rate",
                },
            },
            "allocation_policies": {
                "label": "Allocation Policies",
                "source": "capital_allocation_policies + allocation_overrides",
                "description": (
                    "CapitalAllocationPolicies define allocation caps by approval "
                    "status and tier; active AllocationOverrides supply strategy-level "
                    "manual or automated overrides."
                ),
                "controls": {
                    "policy_cap": "capital_allocation_policies.max_pct_of_capital",
                    "position_cap": "capital_allocation_policies.max_position_size_usd",
                    "drawdown_cap": "capital_allocation_policies.max_drawdown_allowed",
                    "strategy_override": "allocation_overrides",
                },
            },
            "deprecated_or_ignored_settings": {
                "min_sharpe_for_promotion": {
                    "value": 1.5,
                    "status": "deprecated_persisted_only",
                    "ignored_for": "manual_promotion_eligibility",
                    "active_source": "promotion_rules.min_sharpe",
                },
                "min_paper_trading_period_days": {
                    "value": 30,
                    "status": "deprecated_persisted_only",
                    "ignored_for": "manual_promotion_eligibility",
                    "active_source": "promotion_rules.min_days_tested",
                },
                "per_strategy_cap": {
                    "value": 0.25,
                    "status": "deprecated_persisted_only",
                    "ignored_for": "allocation_targets",
                    "active_source": "capital_allocation_policies.max_pct_of_capital",
                },
            },
        },
    }


def test_put_settings_requires_admin(client: TestClient) -> None:
    response = client.put(
        "/api/v1/settings",
        json={"risk_tolerance": "high", "reason": "operator tried"},
        headers=auth_headers(role="operator"),
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Admin role required."


def test_put_settings_validates_out_of_range_values(client: TestClient) -> None:
    response = client.put(
        "/api/v1/settings",
        json={
            "max_drawdown_limit": "1.5",
            "target_portfolio_volatility": "0.2",
            "reason": "bad drawdown",
        },
        headers=auth_headers(role="admin"),
    )

    assert response.status_code == 422
    assert "max_drawdown_limit" in response.text


def test_put_settings_persists_changes_and_records_audit_log(
    client: TestClient,
    db_session: Session,
) -> None:
    response = client.put(
        "/api/v1/settings",
        json={
            "risk_tolerance": "high",
            "max_drawdown_limit": "0.15",
            "max_strategy_drawdown": "0.18",
            "rebalance_frequency": "daily",
            "auto_promote_enabled": True,
            "auto_rebalance_enabled": True,
            "min_sharpe_for_promotion": "1.8",
            "min_paper_trading_period_days": 60,
            "auto_demote_on_breach": False,
            "notify_drawdown_alerts": False,
            "notify_strategy_promotion_events": False,
            "notify_pipeline_failures": False,
            "per_strategy_cap": "0.30",
            "target_portfolio_volatility": "0.22",
            "reason": "increase operator risk appetite",
        },
        headers=auth_headers(role="admin"),
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["risk_tolerance"] == "high"
    assert Decimal(str(data["max_drawdown_limit"])) == Decimal("0.15")
    assert Decimal(str(data["max_strategy_drawdown"])) == Decimal("0.18")
    assert data["rebalance_frequency"] == "daily"
    assert data["auto_promote_enabled"] is True
    assert data["auto_rebalance_enabled"] is True
    assert Decimal(str(data["min_sharpe_for_promotion"])) == Decimal("1.8")
    assert data["metadata"]["source_of_truth"]["promotion_thresholds_source"] == "promotion_rules"
    assert data["metadata"]["promotion_rules"]["controls"]["min_sharpe"] == (
        "promotion_rules.min_sharpe"
    )
    assert data["metadata"]["allocation_policies"]["controls"]["policy_cap"] == (
        "capital_allocation_policies.max_pct_of_capital"
    )
    assert (
        data["metadata"]["deprecated_or_ignored_settings"]["min_sharpe_for_promotion"][
            "active_source"
        ]
        == "promotion_rules.min_sharpe"
    )
    assert (
        data["metadata"]["deprecated_or_ignored_settings"]["per_strategy_cap"]["active_source"]
        == "capital_allocation_policies.max_pct_of_capital"
    )
    assert data["min_paper_trading_period_days"] == 60
    assert data["auto_demote_on_breach"] is False
    assert data["notify_drawdown_alerts"] is False
    assert data["notify_strategy_promotion_events"] is False
    assert data["notify_pipeline_failures"] is False
    assert Decimal(str(data["per_strategy_cap"])) == Decimal("0.3")
    assert Decimal(str(data["target_portfolio_volatility"])) == Decimal("0.22")

    row = db_session.get(OperatorSettingsRow, "default")
    assert row is not None
    assert row.updated_by == "test-user"
    assert row.risk_tolerance == "high"
    assert Decimal(str(row.min_sharpe_for_promotion)) == Decimal("1.8")
    assert row.min_paper_trading_period_days == 60
    assert row.auto_rebalance_enabled is True
    assert row.auto_demote_on_breach is False
    assert row.notify_drawdown_alerts is False
    assert row.notify_strategy_promotion_events is False
    assert row.notify_pipeline_failures is False
    assert Decimal(str(row.max_strategy_drawdown)) == Decimal("0.18")
    assert Decimal(str(row.target_portfolio_volatility)) == Decimal("0.22")

    audit_log = db_session.query(AuditLogRow).one()
    assert audit_log.event_type == "OPERATOR_SETTINGS_UPDATED"
    assert audit_log.component == "settings"
    assert audit_log.event_metadata is not None
    assert audit_log.event_metadata["actor"] == "test-user"
    assert audit_log.event_metadata["reason"] == "increase operator risk appetite"
    assert audit_log.event_metadata["changes"]["risk_tolerance"] == {
        "previous": "medium",
        "new": "high",
    }


def test_get_settings_returns_consistent_state_after_put(client: TestClient) -> None:
    put_response = client.put(
        "/api/v1/settings",
        json={
            "risk_tolerance": "low",
            "rebalance_frequency": "monthly",
            "reason": "reduce risk",
        },
        headers=auth_headers(role="admin"),
    )
    get_response = client.get("/api/v1/settings", headers=auth_headers(role="operator"))

    assert put_response.status_code == 200
    assert get_response.status_code == 200
    assert get_response.json()["data"] == put_response.json()["data"]


def test_risk_profile_returns_plain_language_summary(client: TestClient) -> None:
    response = client.put(
        "/api/v1/settings",
        json={
            "max_drawdown_limit": "0.10",
            "auto_promote_enabled": False,
            "reason": "profile fixture",
        },
        headers=auth_headers(role="admin"),
    )
    assert response.status_code == 200

    profile_response = client.get(
        "/api/v1/settings/risk-profile",
        headers=auth_headers(role="operator"),
    )

    assert profile_response.status_code == 200
    data = profile_response.json()["data"]
    assert "drawdown exceeds 10.0%" in data["summary"]
    assert "Auto-promotion is off" in data["summary"]
    assert data["bullets"] != []


def test_advanced_settings_returns_overrides_and_read_only_state(
    client: TestClient,
    db_session: Session,
) -> None:
    now = datetime.now(UTC)
    db_session.add(
        AllocationOverrides(
            override_id="override-1",
            strategy_id="momentum_v1",
            overridden_by="risk-manager-1",
            override_reason="tighten max drawdown",
            max_pct_of_capital=None,
            max_position_size_usd=None,
            max_drawdown_allowed=0.08,
            is_active=True,
            created_at=now,
            expires_at=None,
        )
    )
    db_session.flush()

    operator_response = client.get(
        "/api/v1/settings/advanced",
        headers=auth_headers(role="operator"),
    )
    admin_response = client.get(
        "/api/v1/settings/advanced",
        headers=auth_headers(role="admin"),
    )

    assert operator_response.status_code == 200
    operator_data = operator_response.json()["data"]
    assert operator_data["read_only"] is True
    assert operator_data["per_strategy_max_drawdown_overrides"] == [
        {
            "strategy_id": "momentum_v1",
            "max_drawdown_allowed": "0.08",
            "updated_by": "risk-manager-1",
            "reason": "tighten max drawdown",
        }
    ]
    assert operator_data["position_size_caps_per_asset"][0]["asset"] == "*"
    assert operator_data["cost_model_configuration"]["slippage_rate"] == "0.0001"

    assert admin_response.status_code == 200
    assert admin_response.json()["data"]["read_only"] is False


def test_put_settings_flips_portfolio_mode_with_an_audit_row(
    client: TestClient, db_session: Session
) -> None:
    """Finding 17: the rotation tier switches are settable through the request and audited."""
    response = client.put(
        "/api/v1/settings",
        json={
            "portfolio_mode_enabled": True,
            "bench_management_enabled": True,
            "reason": "3.3(0): trade the seeded active set",
        },
        headers=auth_headers(role="admin"),
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["portfolio_mode_enabled"] is True
    assert data["bench_management_enabled"] is True

    row = db_session.get(OperatorSettingsRow, "default")
    assert row is not None
    assert row.portfolio_mode_enabled is True
    assert row.bench_management_enabled is True

    audit_log = db_session.query(AuditLogRow).one()
    assert audit_log.event_type == "OPERATOR_SETTINGS_UPDATED"
    assert audit_log.event_metadata is not None
    assert audit_log.event_metadata["changes"]["portfolio_mode_enabled"] == {
        "previous": False,
        "new": True,
    }
    assert audit_log.event_metadata["changes"]["bench_management_enabled"] == {
        "previous": False,
        "new": True,
    }


def test_put_settings_sets_the_drawdown_ladder_mode_and_audits_it(
    client: TestClient,
    db_session: Session,
) -> None:
    """[9.8 #2] The ladder mode is an explicit, audited operator setting."""
    response = client.put(
        "/api/v1/settings",
        json={"drawdown_ladder_mode": "enforce", "reason": "enforce the ladder"},
        headers=auth_headers(role="admin"),
    )

    assert response.status_code == 200
    assert response.json()["data"]["drawdown_ladder_mode"] == "enforce"

    row = db_session.query(OperatorSettingsRow).one()
    assert row.drawdown_ladder_mode == "enforce"
    audit = (
        db_session.query(AuditLogRow)
        .filter(AuditLogRow.event_type == "OPERATOR_SETTINGS_UPDATED")
        .order_by(AuditLogRow.event_timestamp.desc())
        .first()
    )
    assert audit is not None
    assert "drawdown_ladder_mode" in str(audit.metadata_)


def test_put_settings_refuses_an_unknown_drawdown_ladder_mode(client: TestClient) -> None:
    response = client.put(
        "/api/v1/settings",
        json={"drawdown_ladder_mode": "enforced", "reason": "typo"},
        headers=auth_headers(role="admin"),
    )

    assert response.status_code == 422
    assert "drawdown_ladder_mode" in response.text
