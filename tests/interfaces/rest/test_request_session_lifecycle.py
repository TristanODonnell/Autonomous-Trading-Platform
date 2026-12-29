"""A REST request gets one database session and the session is closed when it ends.

Backlog [5.8 #3]. ``get_session()`` built a new ``sessionmaker`` on every call and, used
as ``Depends(get_session)``, returned the session instead of yielding it, so FastAPI had
nothing to run after the response: the session (and its pooled connection, left "idle in
transaction" after the first query) was only released when the garbage collector got to it.

``get_session()`` stays a plain factory, because the scheduler, the CLI and the command
services call it directly and close what they open. Routes depend on
``get_request_session``, which yields the session and closes it.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

import autonomous_trading_platform.db as db_module
from autonomous_trading_platform.interfaces.rest.app import create_app
from tests.conftest import auth_headers


class _TrackedSession(Session):
    """A real session that records how often it is closed."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.close_calls = 0

    def close(self) -> None:
        self.close_calls += 1
        super().close()


def _dependency_calls(dependant: Dependant) -> Iterator[object]:
    for sub_dependant in dependant.dependencies:
        yield sub_dependant.call
        yield from _dependency_calls(sub_dependant)


def _api_routes(app: FastAPI) -> list[APIRoute]:
    return [route for route in app.routes if isinstance(route, APIRoute)]


def test_request_session_dependency_closes_the_session(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    tracked = _TrackedSession(bind=db_session.get_bind())
    monkeypatch.setattr(db_module, "get_session", lambda: tracked)

    dependency = db_module.get_request_session()
    session = next(dependency)
    assert session is tracked
    session.execute(text("SELECT 1"))
    assert session.in_transaction()
    assert tracked.close_calls == 0

    dependency.close()  # what FastAPI does once the response is built

    assert tracked.close_calls == 1
    assert not session.in_transaction()


def test_request_session_is_closed_when_the_handler_raises(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    tracked = _TrackedSession(bind=db_session.get_bind())
    monkeypatch.setattr(db_module, "get_session", lambda: tracked)

    dependency = db_module.get_request_session()
    next(dependency)
    with pytest.raises(RuntimeError, match="handler failed"):
        dependency.throw(RuntimeError("handler failed"))

    assert tracked.close_calls == 1


def test_a_request_through_the_app_closes_its_session(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[_TrackedSession] = []

    def open_tracked_session() -> _TrackedSession:
        session = _TrackedSession(bind=db_session.get_bind())
        opened.append(session)
        return session

    monkeypatch.setattr(db_module, "get_session", open_tracked_session)
    client = TestClient(create_app())  # no dependency override: the production wiring

    response = client.get("/api/v1/activity/recent", headers=auth_headers())

    assert response.status_code == 200, response.text
    assert len(opened) == 1
    assert opened[0].close_calls == 1


def test_no_route_depends_on_the_plain_session_factory() -> None:
    """``Depends(get_session)`` hands the route a session nobody closes."""
    leaking = sorted(
        f"{sorted(route.methods)} {route.path}"
        for route in _api_routes(create_app())
        if db_module.get_session in set(_dependency_calls(route.dependant))
    )
    assert not leaking, (
        "These routes take Depends(get_session); use Depends(get_request_session) so the "
        "session is closed after the response: " + ", ".join(leaking)
    )


def test_routes_do_take_the_closing_dependency() -> None:
    """Guards the test above against passing because the walk finds nothing."""
    with_session = [
        route
        for route in _api_routes(create_app())
        if db_module.get_request_session in set(_dependency_calls(route.dependant))
    ]
    assert len(with_session) >= 30


def test_the_sessionmaker_is_built_once(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[object] = []
    real_sessionmaker = db_module.sessionmaker

    def counting_sessionmaker(*args: object, **kwargs: object) -> object:
        built.append(kwargs.get("bind"))
        return real_sessionmaker(*args, **kwargs)

    monkeypatch.setattr(db_module, "sessionmaker", counting_sessionmaker)
    monkeypatch.setattr(db_module, "_session_factory", None, raising=False)

    sessions = [db_module.get_session() for _ in range(3)]
    try:
        assert len(built) == 1
        assert len({id(session) for session in sessions}) == 3  # still one session per call
        assert all(session.get_bind() is db_module.get_engine() for session in sessions)
    finally:
        for session in sessions:
            session.close()


def test_the_sessionmaker_follows_a_replaced_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests (and nothing else) swap ``db._engine``; a cached factory must not keep
    handing out sessions on the old engine."""
    monkeypatch.setattr(db_module, "_session_factory", None, raising=False)
    first = db_module.get_session()
    first.close()

    from sqlalchemy import create_engine

    replacement = create_engine("sqlite://")
    monkeypatch.setattr(db_module, "_engine", replacement)
    second = db_module.get_session()
    try:
        assert second.get_bind() is replacement
    finally:
        second.close()
        replacement.dispose()
