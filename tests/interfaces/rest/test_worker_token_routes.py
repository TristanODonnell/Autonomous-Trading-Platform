"""The worker token reaches the two routes the worker code calls, and nothing else.

The ``worker`` role is the token that lives on the research box (Box B). The docs and
``scripts/generate_dev_jwt.py`` say it "may only post results; it cannot read or change
anything else". The JWT middleware accepted any valid role, and many read routes
declare no role of their own, so the token could read positions, holdings, strategy
state, controls and the audit log.

What the worker code calls is ``application/services/worker_result_client.py`` and only
that: ``POST /api/v1/worker/results`` and ``GET /api/v1/worker/bench-inputs`` (datasets
come from S3 with ``atp datasets pull``, not from this API). The middleware now refuses
a worker token anywhere else. The walk below reads every route off the real app, so a
new route is refused to the worker until it is added to the pinned set here on purpose.
"""

from __future__ import annotations

import re

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

import autonomous_trading_platform.application.services.worker_result_client as worker_client
from autonomous_trading_platform.api.auth_middleware import (
    PUBLIC_PATHS,
    WORKER_ALLOWED_ROUTES,
    WORKER_REFUSED_DETAIL,
)
from autonomous_trading_platform.interfaces.rest.app import create_app
from tests.conftest import auth_headers

# The whole of what a worker token may call. Changing this set is a decision about what
# the research box can see of the trading box: change it here and in the middleware.
_PINNED: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/api/v1/worker/results"),
        ("GET", "/api/v1/worker/bench-inputs"),
    }
)

_PATH_PARAMETER = re.compile(r"\{[^}]+\}")


def _all_routes() -> list[tuple[str, str]]:
    routes: set[tuple[str, str]] = set()
    for route in create_app().routes:
        if not isinstance(route, APIRoute):
            continue
        if any(route.path.startswith(public) for public in PUBLIC_PATHS):
            continue  # no token needed by anyone
        for method in route.methods - {"HEAD", "OPTIONS"}:
            routes.add((method, route.path))
    return sorted(routes)


def _call(client: TestClient, method: str, path: str, role: str):
    url = _PATH_PARAMETER.sub("x", path)
    return client.request(method, url, headers=auth_headers(role=role))


def test_the_walk_sees_the_api() -> None:
    routes = _all_routes()
    assert len(routes) >= 90
    assert ("GET", "/api/v1/portfolio/holdings") in routes
    assert ("POST", "/api/v1/controls/kill-switch") in routes
    assert set(routes) >= _PINNED


def test_the_allowed_set_is_exactly_what_the_worker_code_calls() -> None:
    assert WORKER_ALLOWED_ROUTES == _PINNED
    assert {path for _method, path in _PINNED} == {
        worker_client.RESULTS_PATH,
        worker_client.BENCH_INPUTS_PATH,
    }


def test_a_worker_token_is_refused_on_every_other_route(client: TestClient) -> None:
    reachable: list[str] = []
    for method, path in _all_routes():
        if (method, path) in _PINNED:
            continue
        response = _call(client, method, path, role="worker")
        refused_by_the_middleware = (
            response.status_code == 403 and response.json().get("detail") == WORKER_REFUSED_DETAIL
        )
        if not refused_by_the_middleware:
            reachable.append(f"{method} {path} -> {response.status_code}")

    assert not reachable, (
        f"{len(reachable)} routes answer a worker token (it must be refused before the "
        "route runs):\n  " + "\n  ".join(reachable)
    )


@pytest.mark.parametrize(("method", "path"), sorted(_PINNED))
def test_a_worker_token_reaches_the_routes_the_worker_calls(
    client: TestClient, method: str, path: str
) -> None:
    response = _call(client, method, path, role="worker")

    # Reached the route: its own answer (a missing body is 422), not a refusal.
    assert response.status_code not in {401, 403}, response.text


def test_a_trailing_slash_or_a_longer_path_is_not_a_way_around(client: TestClient) -> None:
    for url in (
        "/api/v1/worker/results/some-run-id",
        "/api/v1/worker/bench-inputs/../../portfolio/holdings",
        "/api/v1/portfolio/holdings?next=/api/v1/worker/results",
        "/api/v1/worker",
    ):
        response = client.get(url, headers=auth_headers(role="worker"))
        assert response.status_code == 403, url
        assert response.json()["detail"] == WORKER_REFUSED_DETAIL, url


def test_other_roles_are_not_touched_by_the_worker_rule(client: TestClient) -> None:
    for role in ("operator", "admin", "researcher", "risk_manager"):
        response = client.get("/api/v1/controls/state", headers=auth_headers(role=role))
        assert response.status_code == 200, role
