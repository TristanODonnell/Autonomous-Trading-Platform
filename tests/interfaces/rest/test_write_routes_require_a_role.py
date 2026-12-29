"""Every route that is not a GET names the role that may call it.

Backlog [5.8 #4]. The JWT middleware only proves the caller holds *a* valid role;
``worker`` (the token that lives on the research box) and ``researcher`` are valid roles.
A write route with no ``require_*`` dependency is therefore open to all of them. The five
``/metadata`` writes had none.

The walk below reads the routes off the real app, so a new write route without a role
fails here before it ships. The two exceptions are listed with the reason and each has
its own test.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import autonomous_trading_platform.api.dependencies as api_dependencies
import autonomous_trading_platform.interfaces.rest.routes.metadata_routes as metadata_routes
from autonomous_trading_platform.interfaces.rest.app import create_app
from tests.conftest import auth_headers, seed_strategy_governance

_READ_ONLY_METHODS = {"GET", "HEAD", "OPTIONS"}

_ROLE_DEPENDENCIES = {
    function
    for name, function in vars(api_dependencies).items()
    if name.startswith("require_") and callable(function)
}

# (method, path) -> why the route carries no require_* dependency.
_NO_ROLE_DEPENDENCY: dict[tuple[str, str], str] = {
    ("POST", "/api/v1/strategies/compare"): (
        "a read that takes its arguments in a body: it writes nothing "
        "(test_compare_is_a_read below)"
    ),
    ("POST", "/api/v1/strategies/{strategy_id}/governance/transition"): (
        "the allowed role depends on the target state, so StrategyGovernanceService checks "
        "it per transition and the route turns PermissionError into 403 "
        "(test_governance_transition_refuses_a_role_with_no_transition_rights below)"
    ),
}


def _dependency_calls(dependant: Dependant) -> Iterator[Any]:
    for sub_dependant in dependant.dependencies:
        yield sub_dependant.call
        yield from _dependency_calls(sub_dependant)


def _write_routes() -> dict[tuple[str, str], APIRoute]:
    routes: dict[tuple[str, str], APIRoute] = {}
    for route in create_app().routes:
        if not isinstance(route, APIRoute):
            continue
        for method in sorted(route.methods - _READ_ONLY_METHODS):
            routes[(method, route.path)] = route
    return routes


def _has_role_dependency(route: APIRoute) -> bool:
    return bool(_ROLE_DEPENDENCIES & set(_dependency_calls(route.dependant)))


def test_the_walk_sees_the_role_dependencies_and_the_write_routes() -> None:
    assert api_dependencies.require_operator_or_admin in _ROLE_DEPENDENCIES
    assert api_dependencies.require_admin in _ROLE_DEPENDENCIES
    routes = _write_routes()
    assert len(routes) >= 30
    assert _has_role_dependency(routes[("POST", "/api/v1/controls/kill-switch")])


def test_every_write_route_declares_a_role() -> None:
    unguarded = sorted(
        f"{method} {path}"
        for (method, path), route in _write_routes().items()
        if (method, path) not in _NO_ROLE_DEPENDENCY and not _has_role_dependency(route)
    )
    assert not unguarded, (
        "These routes change state for any authenticated caller, including the worker "
        "token. Add a require_* dependency from api/dependencies.py: " + ", ".join(unguarded)
    )


def test_the_exception_list_is_not_stale() -> None:
    routes = _write_routes()
    for key, reason in _NO_ROLE_DEPENDENCY.items():
        assert key in routes, f"{key} is listed as an exception but no such route exists"
        assert not _has_role_dependency(routes[key]), (
            f"{key} now declares a role; remove it from _NO_ROLE_DEPENDENCY ({reason})"
        )


# ---------------------------------------------------------------------------
# The metadata writes
# ---------------------------------------------------------------------------

_DATASET_VERSION = {
    "dataset_version_id": "dv-role-test",
    "dataset_name": "market_bars",
    "source": "alpaca",
    "price_basis": None,
    "interval": None,
    "schema_version": "1",
    "validation_status": "VALID",
}
_INGESTION_RUN = {
    "ingestion_run_id": "ir-role-test",
    "run_timestamp": "2026-01-05T15:30:00Z",
    "run_type": "paper",
    "source": "alpaca",
    "dataset_version": "dv-role-test",
    "status": "RUNNING",
}
_FEATURE_DATASET_VERSION = {
    "dataset_version_id": "fdv-role-test",
    "feature_name": "momentum",
    "dataset_name": "features",
    "underlying_price_basis": "adjusted",
    "underlying_dataset_version": "dv-role-test",
    "schema_version": "1",
    "validation_status": "VALID",
    "computation_parameters": {},
    "computation_code_version": "abc123",
    "storage_path": "features/momentum",
}

_METADATA_WRITES: list[tuple[str, str, dict[str, Any] | None]] = [
    ("POST", "/api/v1/metadata/dataset-versions", _DATASET_VERSION),
    ("POST", "/api/v1/metadata/ingestion-runs", _INGESTION_RUN),
    ("PATCH", "/api/v1/metadata/ingestion-runs/ir-role-test/complete", None),
    ("PATCH", "/api/v1/metadata/ingestion-runs/ir-role-test/fail", {"error_message": "boom"}),
    ("POST", "/api/v1/metadata/feature-dataset-versions", _FEATURE_DATASET_VERSION),
]


class _RecordingCommandService:
    """Stands in for the three metadata command services: records calls, writes nothing."""

    calls: list[str] = []

    def __init__(self, session_factory: object) -> None:
        del session_factory

    def __getattr__(self, name: str) -> Any:
        def record(**kwargs: Any) -> str:
            type(self).calls.append(name)
            return str(
                kwargs.get("dataset_version_id") or kwargs.get("ingestion_run_id") or "recorded"
            )

        return record


@pytest.fixture()
def recorded_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr(_RecordingCommandService, "calls", calls)
    for name in (
        "DatasetVersionCommandService",
        "IngestionRunCommandService",
        "FeatureDatasetCommandService",
    ):
        monkeypatch.setattr(metadata_routes, name, _RecordingCommandService)
    return calls


@pytest.mark.parametrize(("method", "path", "body"), _METADATA_WRITES)
@pytest.mark.parametrize("role", ["worker", "researcher", "risk_manager"])
def test_metadata_writes_refuse_roles_that_do_not_run_the_pipeline(
    client: TestClient,
    recorded_calls: list[str],
    role: str,
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> None:
    response = client.request(method, path, json=body, headers=auth_headers(role=role))

    assert response.status_code == 403, response.text
    assert recorded_calls == []


@pytest.mark.parametrize(("method", "path", "body"), _METADATA_WRITES)
@pytest.mark.parametrize("role", ["operator", "admin"])
def test_metadata_writes_still_work_for_operator_and_admin(
    client: TestClient,
    recorded_calls: list[str],
    role: str,
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> None:
    response = client.request(method, path, json=body, headers=auth_headers(role=role))

    assert response.status_code == 200, response.text
    assert len(recorded_calls) == 1


# ---------------------------------------------------------------------------
# The two routes without a require_* dependency
# ---------------------------------------------------------------------------


def test_compare_is_a_read(client: TestClient, db_session: Session) -> None:
    """Nothing is pending in the session after the call, whatever the outcome."""
    response = client.post(
        "/api/v1/strategies/compare",
        json={"strategy_ids": ["no-such-strategy-a", "no-such-strategy-b"]},
        headers=auth_headers(role="researcher"),
    )

    assert response.status_code in {200, 404}, response.text
    assert not db_session.new
    assert not db_session.dirty
    assert not db_session.deleted


def test_governance_transition_refuses_a_role_with_no_transition_rights(
    client: TestClient, db_session: Session
) -> None:
    row = seed_strategy_governance(db_session, state="candidate")

    response = client.post(
        f"/api/v1/strategies/{row.strategy_id}/governance/transition",
        json={"to_state": "retired", "reason": "role test"},
        headers=auth_headers(role="worker"),
    )

    assert response.status_code == 403, response.text
    db_session.refresh(row)
    assert row.current_state == "candidate"
