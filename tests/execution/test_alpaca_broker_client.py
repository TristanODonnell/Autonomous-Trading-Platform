from types import SimpleNamespace

import httpx
import pytest

from autonomous_trading_platform.execution.clients import alpaca_broker_client
from autonomous_trading_platform.execution.clients.alpaca_broker_client import AlpacaBrokerClient
from autonomous_trading_platform.execution.errors import BrokerOrderRejectedError


class CapturingHttpClient:
    calls: list[dict] = []

    def __init__(self, **kwargs) -> None:
        self.calls.append(kwargs)


class FakeResponse:
    status_code = 200
    is_error = False

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return {"id": "order-1"}


class RequestCapturingHttpClient:
    init_calls: list[dict] = []
    requests: list[dict] = []

    def __init__(self, **kwargs) -> None:
        self.init_calls.append(kwargs)

    def request(self, method, path, **kwargs):
        self.requests.append({"method": method, "path": path, **kwargs})
        return FakeResponse()


class CapturingMetric:
    def __init__(self) -> None:
        self.calls: list[tuple[float, dict]] = []

    def add(self, value, labels) -> None:
        self.calls.append((value, labels))

    def record(self, value, labels) -> None:
        self.calls.append((value, labels))


def _settings(**overrides):
    data = {
        "broker_api_key": "paper-key",
        "broker_api_secret": "paper-secret",
        "alpaca_base_url": "https://paper-api.alpaca.markets",
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def test_alpaca_broker_client_uses_selected_broker_credentials(monkeypatch) -> None:
    CapturingHttpClient.calls.clear()
    monkeypatch.setattr(alpaca_broker_client.httpx, "Client", CapturingHttpClient)

    AlpacaBrokerClient(_settings())

    call = CapturingHttpClient.calls[0]
    assert call["base_url"] == "https://paper-api.alpaca.markets"
    assert call["headers"]["APCA-API-KEY-ID"] == "paper-key"
    assert call["headers"]["APCA-API-SECRET-KEY"] == "paper-secret"


def test_alpaca_broker_client_uses_live_base_url_when_selected(monkeypatch) -> None:
    CapturingHttpClient.calls.clear()
    monkeypatch.setattr(alpaca_broker_client.httpx, "Client", CapturingHttpClient)

    AlpacaBrokerClient(
        _settings(
            broker_api_key="live-key",
            broker_api_secret="live-secret",
            alpaca_base_url="https://api.alpaca.markets",
        )
    )

    call = CapturingHttpClient.calls[0]
    assert call["base_url"] == "https://api.alpaca.markets"
    assert call["headers"]["APCA-API-KEY-ID"] == "live-key"
    assert call["headers"]["APCA-API-SECRET-KEY"] == "live-secret"


@pytest.mark.parametrize(
    ("api_key", "api_secret"),
    [
        (None, "secret"),
        ("key", None),
        ("", "secret"),
        ("key", ""),
    ],
)
def test_alpaca_broker_client_rejects_missing_credentials(api_key, api_secret) -> None:
    with pytest.raises(ValueError, match="Missing Alpaca credentials"):
        AlpacaBrokerClient(
            _settings(
                broker_api_key=api_key,
                broker_api_secret=api_secret,
            )
        )


def test_alpaca_broker_client_rejects_invalid_base_url() -> None:
    with pytest.raises(ValueError, match="Invalid Alpaca base URL"):
        AlpacaBrokerClient(_settings(alpaca_base_url="https://example.test"))


def test_alpaca_broker_client_adds_request_id_and_endpoint_instrumentation(
    monkeypatch,
) -> None:
    RequestCapturingHttpClient.init_calls.clear()
    RequestCapturingHttpClient.requests.clear()
    monkeypatch.setattr(alpaca_broker_client.httpx, "Client", RequestCapturingHttpClient)

    client = AlpacaBrokerClient(_settings())
    response = client.submit_order({"symbol": "AAPL"})

    request = RequestCapturingHttpClient.requests[0]
    assert response == {"id": "order-1"}
    assert request["method"] == "POST"
    assert request["path"] == "/v2/orders"
    assert request["headers"]["X-RATP-Request-ID"].startswith("ratp-")


def test_alpaca_broker_client_broker_metrics_use_dashboard_safe_labels(monkeypatch) -> None:
    RequestCapturingHttpClient.init_calls.clear()
    RequestCapturingHttpClient.requests.clear()
    requests_metric = CapturingMetric()
    latency_metric = CapturingMetric()
    monkeypatch.setattr(alpaca_broker_client.httpx, "Client", RequestCapturingHttpClient)
    monkeypatch.setattr(alpaca_broker_client, "ratp_broker_api_requests_total", requests_metric)
    monkeypatch.setattr(alpaca_broker_client, "ratp_broker_api_latency_seconds", latency_metric)

    client = AlpacaBrokerClient(_settings())
    client.submit_order({"symbol": "AAPL"})

    request_labels = requests_metric.calls[0][1]
    latency_labels = latency_metric.calls[0][1]
    assert request_labels == {
        "environment": "test",
        "component": "execution.broker_client",
        "broker": "alpaca",
        "endpoint": "orders.submit",
        "status": "started",
    }
    assert latency_labels["status"] == "200"
    assert "correlation_id" not in latency_labels
    assert "job_run_id" not in latency_labels
    assert "run_id" not in latency_labels


def _market_data_client(monkeypatch, **overrides) -> AlpacaBrokerClient:
    RequestCapturingHttpClient.init_calls.clear()
    RequestCapturingHttpClient.requests.clear()
    monkeypatch.setattr(alpaca_broker_client.httpx, "Client", RequestCapturingHttpClient)
    return AlpacaBrokerClient(_settings(**overrides))


def test_latest_trades_go_to_the_market_data_host(monkeypatch) -> None:
    """Regression: trades/latest was sent to paper-api.alpaca.markets, which 404s."""
    client = _market_data_client(monkeypatch)

    client.get_latest_trades(["GOOGL", "META"])

    request = RequestCapturingHttpClient.requests[0]
    assert request["method"] == "GET"
    assert request["path"] == "https://data.alpaca.markets/v2/stocks/trades/latest"
    assert request["params"] == {"symbols": "GOOGL,META", "feed": "iex"}


def test_latest_quotes_go_to_the_market_data_host(monkeypatch) -> None:
    client = _market_data_client(monkeypatch)

    client.get_latest_quotes(["SPY"])

    request = RequestCapturingHttpClient.requests[0]
    assert request["path"] == "https://data.alpaca.markets/v2/stocks/quotes/latest"


def test_market_data_host_and_feed_follow_settings(monkeypatch) -> None:
    client = _market_data_client(
        monkeypatch,
        alpaca_data_base_url="http://mock-data:9000/",
        alpaca_data_feed="sip",
    )

    client.get_latest_trades(["SPY"])

    request = RequestCapturingHttpClient.requests[0]
    assert request["path"] == "http://mock-data:9000/v2/stocks/trades/latest"
    assert request["params"]["feed"] == "sip"


def test_trading_endpoints_still_use_the_trading_host(monkeypatch) -> None:
    client = _market_data_client(monkeypatch)

    client.submit_order({"symbol": "SPY"})

    request = RequestCapturingHttpClient.requests[0]
    assert request["path"] == "/v2/orders"
    assert (
        RequestCapturingHttpClient.init_calls[0]["base_url"] == "https://paper-api.alpaca.markets"
    )


# --- Submit refusals (soak finding 11) ----------------------------------------------


class _StatusResponse:
    def __init__(self, status_code: int, text: str = "") -> None:
        self.status_code = status_code
        self.text = text
        self.is_error = status_code >= 400

    def raise_for_status(self) -> None:
        if self.is_error:
            request = httpx.Request("POST", "https://paper-api.alpaca.markets/v2/orders")
            response = httpx.Response(self.status_code, request=request)
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}", request=request, response=response
            )

    def json(self):
        return {"id": "order-1"}


def _client_answering(monkeypatch, status_code: int, text: str = "") -> AlpacaBrokerClient:
    class _HttpClient:
        def __init__(self, **kwargs) -> None:
            pass

        def request(self, method, path, **kwargs):
            return _StatusResponse(status_code, text)

    monkeypatch.setattr(alpaca_broker_client.httpx, "Client", _HttpClient)
    return AlpacaBrokerClient(_settings())


def test_submit_order_403_raises_a_rejection_carrying_the_broker_body(monkeypatch) -> None:
    """Regression: Alpaca's 403 (insufficient buying power) surfaced as a bare
    HTTPStatusError, the body with the reason was dropped and the whole tick failed."""
    body = '{"code":40310000,"message":"insufficient buying power"}'
    client = _client_answering(monkeypatch, 403, body)

    with pytest.raises(BrokerOrderRejectedError) as excinfo:
        client.submit_order({"symbol": "IWM", "side": "buy", "qty": "92"})

    assert excinfo.value.status_code == 403
    assert excinfo.value.body == body
    assert excinfo.value.symbol == "IWM"
    assert "insufficient buying power" in str(excinfo.value)


@pytest.mark.parametrize("status_code", [429, 500, 503])
def test_submit_order_retryable_statuses_still_raise_http_errors(monkeypatch, status_code) -> None:
    client = _client_answering(monkeypatch, status_code, "busy")

    with pytest.raises(httpx.HTTPStatusError):
        client.submit_order({"symbol": "IWM"})


def test_submit_order_success_still_returns_the_payload(monkeypatch) -> None:
    client = _client_answering(monkeypatch, 200)

    assert client.submit_order({"symbol": "IWM"}) == {"id": "order-1"}


# --- Lookup by client order id ([3.8 #2]) -------------------------------------------
#
# Alpaca's documented route is GET /v2/orders:by_client_order_id?client_order_id=...
# (the official alpaca-py SDK, pinned in requirements.txt, sends exactly that from
# TradingClient.get_order_by_client_id). GET /v2/orders/{id} takes the broker's own
# order id; a client order id put there is simply an unknown order: 404.
# The fake broker below answers the two routes that way. It is a model of the API,
# not the API: the lookup still has to be proven once against the paper account.

_CLIENT_ORDER_ID = "0b0f6f0e-6f1c-5c5e-9d57-3f1f0a4f6a11"
_BROKER_ORDER_ID = "61e69015-8549-4bfd-b9c3-01e75843f47d"


def _client_against_fake_broker(
    monkeypatch, *, known_client_order_ids: set[str], lookup_status: int | None = None
) -> tuple[AlpacaBrokerClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def broker(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path == "/v2/orders:by_client_order_id":
            if lookup_status is not None:
                return httpx.Response(lookup_status, json={"message": "broker trouble"})
            client_order_id = request.url.params.get("client_order_id")
            if client_order_id in known_client_order_ids:
                return httpx.Response(
                    200,
                    json={
                        "id": _BROKER_ORDER_ID,
                        "client_order_id": client_order_id,
                        "status": "accepted",
                    },
                )
            return httpx.Response(404, json={"code": 40410000, "message": "order not found"})
        if path.startswith("/v2/orders/"):
            if path.removeprefix("/v2/orders/") == _BROKER_ORDER_ID:
                return httpx.Response(200, json={"id": _BROKER_ORDER_ID})
            return httpx.Response(404, json={"code": 40410000, "message": "order not found"})
        return httpx.Response(400, json={"message": f"unexpected route {path}"})

    real_http_client = httpx.Client

    def _http_client(**kwargs):
        return real_http_client(transport=httpx.MockTransport(broker), **kwargs)

    monkeypatch.setattr(alpaca_broker_client.httpx, "Client", _http_client)
    return AlpacaBrokerClient(_settings()), seen


def test_lookup_by_client_order_id_finds_an_order_the_broker_holds(monkeypatch) -> None:
    """The retry path asks "did my order land?" with this call. Sent to the order-id
    route it always got 404, read as "no", and the order was submitted again."""
    client, _seen = _client_against_fake_broker(
        monkeypatch, known_client_order_ids={_CLIENT_ORDER_ID}
    )

    order = client.get_order_by_client_order_id(_CLIENT_ORDER_ID)

    assert order is not None
    assert order["id"] == _BROKER_ORDER_ID
    assert order["client_order_id"] == _CLIENT_ORDER_ID


def test_lookup_by_client_order_id_uses_the_documented_route(monkeypatch) -> None:
    client, seen = _client_against_fake_broker(
        monkeypatch, known_client_order_ids={_CLIENT_ORDER_ID}
    )

    client.get_order_by_client_order_id(_CLIENT_ORDER_ID)

    assert len(seen) == 1
    assert seen[0].method == "GET"
    assert str(seen[0].url) == (
        "https://paper-api.alpaca.markets/v2/orders:by_client_order_id"
        f"?client_order_id={_CLIENT_ORDER_ID}"
    )


def test_lookup_by_client_order_id_returns_none_when_the_broker_has_no_such_order(
    monkeypatch,
) -> None:
    client, _seen = _client_against_fake_broker(monkeypatch, known_client_order_ids=set())

    assert client.get_order_by_client_order_id(_CLIENT_ORDER_ID) is None


@pytest.mark.parametrize("status", [400, 401, 403, 422, 429, 500, 503])
def test_lookup_by_client_order_id_that_fails_is_an_error_not_a_missing_order(
    monkeypatch, status: int
) -> None:
    """Only 404 means "no such order". Anything else leaves the question open, and the
    caller must not take it as permission to send the order again."""
    client, _seen = _client_against_fake_broker(
        monkeypatch, known_client_order_ids={_CLIENT_ORDER_ID}, lookup_status=status
    )

    with pytest.raises(httpx.HTTPStatusError):
        client.get_order_by_client_order_id(_CLIENT_ORDER_ID)


def test_lookup_by_client_order_id_sends_the_id_as_a_query_value(monkeypatch) -> None:
    odd_id = "strat/AAPL?x=1&y"
    client, seen = _client_against_fake_broker(monkeypatch, known_client_order_ids={odd_id})

    order = client.get_order_by_client_order_id(odd_id)

    assert order is not None and order["client_order_id"] == odd_id
    assert seen[0].url.path == "/v2/orders:by_client_order_id"
    assert seen[0].url.params["client_order_id"] == odd_id
