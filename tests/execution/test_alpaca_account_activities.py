"""The read-only account-activities call: request shape and paging. No network."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from autonomous_trading_platform.execution.clients import alpaca_broker_client
from autonomous_trading_platform.execution.clients.alpaca_broker_client import (
    ACCOUNT_ACTIVITIES_PATH,
    AlpacaBrokerClient,
)


class _Response:
    status_code = 200
    is_error = False

    def __init__(self, payload) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self._payload


class _PagedHttpClient:
    """Serves activities oldest first, ``page_size`` at a time, after ``page_token``."""

    activities: list[dict] = []
    requests: list[dict] = []

    def __init__(self, **kwargs) -> None:
        pass

    def request(self, method, path, **kwargs):
        type(self).requests.append({"method": method, "path": path, **kwargs})
        params = kwargs["params"]
        ids = [a["id"] for a in self.activities]
        start = ids.index(params["page_token"]) + 1 if "page_token" in params else 0
        return _Response(self.activities[start : start + params["page_size"]])


def _client(monkeypatch) -> AlpacaBrokerClient:
    _PagedHttpClient.requests = []
    monkeypatch.setattr(alpaca_broker_client.httpx, "Client", _PagedHttpClient)
    return AlpacaBrokerClient(
        SimpleNamespace(  # type: ignore[arg-type]
            broker_api_key="paper-key",
            broker_api_secret="paper-secret",
            alpaca_base_url="https://paper-api.alpaca.markets",
        )
    )


def test_one_page_is_a_get_on_the_account_activities_path(monkeypatch) -> None:
    _PagedHttpClient.activities = [{"id": "a-1", "activity_type": "FILL"}]
    client = _client(monkeypatch)

    page = client.get_account_activities(
        after=datetime(2026, 11, 2, 5, tzinfo=UTC),
        until=datetime(2026, 12, 5, 5, tzinfo=UTC),
        activity_types=["FILL", "DIV"],
    )

    assert page == [{"id": "a-1", "activity_type": "FILL"}]
    (request,) = _PagedHttpClient.requests
    assert request["method"] == "GET"
    assert request["path"] == ACCOUNT_ACTIVITIES_PATH == "/v2/account/activities"
    assert request["params"] == {
        "direction": "asc",
        "page_size": 100,
        "after": "2026-11-02T05:00:00+00:00",
        "until": "2026-12-05T05:00:00+00:00",
        "activity_types": "FILL,DIV",
    }
    assert "json" not in request and "data" not in request


def test_paging_follows_the_last_id_until_an_empty_page(monkeypatch) -> None:
    _PagedHttpClient.activities = [{"id": f"a-{n}", "activity_type": "FILL"} for n in range(7)]
    client = _client(monkeypatch)

    fetched = list(client.iter_account_activities(page_size=3))

    assert [a["id"] for a in fetched] == [f"a-{n}" for n in range(7)]
    tokens = [r["params"].get("page_token") for r in _PagedHttpClient.requests]
    assert tokens == [None, "a-2", "a-5", "a-6"]
