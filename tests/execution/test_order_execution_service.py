from __future__ import annotations

import random
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

import autonomous_trading_platform.execution.services.order_execution_service as order_execution_module
from autonomous_trading_platform.execution.errors import (
    BrokerOrderRejectedError,
    OrderStateUnknownError,
)
from autonomous_trading_platform.execution.services.order_execution_service import (
    OrderExecutionService,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _intent(**overrides: Any) -> SimpleNamespace:
    data: dict[str, Any] = dict(
        intent_id="intent-1",
        client_order_id="strat-AAPL-abc123",
        symbol="AAPL",
        side=SimpleNamespace(value="buy"),
    )
    data.update(overrides)
    return SimpleNamespace(**data)


class _FixedAdapter:
    def to_payload(self, intent: Any) -> dict[str, Any]:
        return {"symbol": intent.symbol, "client_order_id": intent.client_order_id}


class _PermissiveGuard:
    def assert_payload_allowed(self, _payload: Any) -> None:
        pass


def _make_service(client: Any, *, max_attempts: int = 3) -> OrderExecutionService:
    return OrderExecutionService(
        broker_client=client,
        adapter=_FixedAdapter(),
        paper_runtime_order_guard=_PermissiveGuard(),  # type: ignore[arg-type]
        max_attempts=max_attempts,
        initial_backoff_seconds=0,
    )


def _timeout() -> httpx.TransportError:
    return httpx.ReadTimeout("timed out")


def _http_error(status_code: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://paper-api.alpaca.markets/v2/orders")
    response = httpx.Response(status_code, request=request)
    return httpx.HTTPStatusError(f"HTTP {status_code}", request=request, response=response)


_BROKER_ORDER = {"id": "broker-order-xyz", "status": "new", "client_order_id": "strat-AAPL-abc123"}


# ---------------------------------------------------------------------------
# Ambiguous failure → existing broker order found
# ---------------------------------------------------------------------------


class _TimeoutThenExistingOrderClient:
    def __init__(self) -> None:
        self.submit_calls = 0
        self.lookup_calls = 0

    def submit_order(self, _payload: Any) -> dict[str, Any]:
        self.submit_calls += 1
        raise _timeout()

    def get_order_by_client_order_id(self, _client_order_id: str) -> dict[str, Any] | None:
        self.lookup_calls += 1
        return dict(_BROKER_ORDER)


def test_ambiguous_failure_existing_order_found_does_not_resubmit() -> None:
    client = _TimeoutThenExistingOrderClient()
    svc = _make_service(client)
    intent = _intent()

    result = svc.submit(intent)  # type: ignore[arg-type]

    assert result == _BROKER_ORDER
    assert client.submit_calls == 1, "must not resubmit after idempotency lookup succeeds"
    assert client.lookup_calls == 1


def test_ambiguous_failure_existing_order_returned_as_success() -> None:
    client = _TimeoutThenExistingOrderClient()
    svc = _make_service(client)
    result = svc.submit(_intent())  # type: ignore[arg-type]

    assert result["id"] == "broker-order-xyz"
    assert result["status"] == "new"


# ---------------------------------------------------------------------------
# Ambiguous failure → not found → retry succeeds
# ---------------------------------------------------------------------------


class _TimeoutThenNotFoundThenSuccessClient:
    def __init__(self) -> None:
        self.submit_calls = 0
        self.lookup_calls = 0

    def submit_order(self, _payload: Any) -> dict[str, Any]:
        self.submit_calls += 1
        if self.submit_calls == 1:
            raise _timeout()
        return dict(_BROKER_ORDER)

    def get_order_by_client_order_id(self, _client_order_id: str) -> None:
        self.lookup_calls += 1
        return None


def test_ambiguous_failure_not_found_retries_and_succeeds() -> None:
    client = _TimeoutThenNotFoundThenSuccessClient()
    svc = _make_service(client)

    result = svc.submit(_intent())  # type: ignore[arg-type]

    assert result == _BROKER_ORDER
    assert client.submit_calls == 2, "must retry after lookup confirms order absent"
    assert client.lookup_calls == 1, "lookup must be called exactly once before retry"


# ---------------------------------------------------------------------------
# Idempotency lookup failure
# ---------------------------------------------------------------------------


class _TimeoutThenLookupFailsClient:
    def __init__(self) -> None:
        self.submit_calls = 0
        self.lookup_calls = 0

    def submit_order(self, _payload: Any) -> dict[str, Any]:
        self.submit_calls += 1
        raise _timeout()

    def get_order_by_client_order_id(self, _client_order_id: str) -> dict[str, Any] | None:
        self.lookup_calls += 1
        raise httpx.ConnectError("lookup connection failed")


def test_lookup_failure_raises_and_does_not_resubmit() -> None:
    client = _TimeoutThenLookupFailsClient()
    svc = _make_service(client)

    with pytest.raises(OrderStateUnknownError) as unknown:
        svc.submit(_intent())  # type: ignore[arg-type]

    assert client.submit_calls == 1, "must not resubmit when lookup fails"
    assert client.lookup_calls == 1
    # The caller must be able to tell "the broker may have it" from "the broker said no".
    assert unknown.value.client_order_id == "strat-AAPL-abc123"
    assert isinstance(unknown.value.__cause__, httpx.ReadTimeout)  # the submit error
    assert isinstance(unknown.value.__context__, httpx.ConnectError)  # the lookup error


# ---------------------------------------------------------------------------
# Non-retryable HTTP failure (broker responded with error status)
# ---------------------------------------------------------------------------


class _HttpErrorClient:
    def __init__(self, status_code: int) -> None:
        self._status_code = status_code
        self.submit_calls = 0
        self.lookup_calls = 0

    def submit_order(self, _payload: Any) -> dict[str, Any]:
        self.submit_calls += 1
        raise _http_error(self._status_code)

    def get_order_by_client_order_id(self, _client_order_id: str) -> dict[str, Any] | None:
        self.lookup_calls += 1
        return None


def test_http_error_does_not_trigger_idempotency_lookup() -> None:
    # 422 = broker validation failure — broker definitively received and rejected the request
    client = _HttpErrorClient(422)
    svc = _make_service(client, max_attempts=1)

    with pytest.raises(httpx.HTTPStatusError):
        svc.submit(_intent())  # type: ignore[arg-type]

    assert client.lookup_calls == 0, "idempotency lookup must not be triggered for HTTP errors"


def test_http_error_not_retried_after_max_attempts_exceeded() -> None:
    client = _HttpErrorClient(500)
    svc = _make_service(client, max_attempts=1)

    with pytest.raises(httpx.HTTPStatusError):
        svc.submit(_intent())  # type: ignore[arg-type]

    assert client.submit_calls == 1


# ---------------------------------------------------------------------------
# Retry exhaustion
# ---------------------------------------------------------------------------


class _AlwaysTimeoutNeverFoundClient:
    def __init__(self) -> None:
        self.submit_calls = 0
        self.lookup_calls = 0

    def submit_order(self, _payload: Any) -> dict[str, Any]:
        self.submit_calls += 1
        raise _timeout()

    def get_order_by_client_order_id(self, _client_order_id: str) -> None:
        self.lookup_calls += 1
        return None


def test_retry_exhaustion_raises_after_max_attempts() -> None:
    client = _AlwaysTimeoutNeverFoundClient()
    svc = _make_service(client, max_attempts=2)

    with pytest.raises(httpx.TransportError):
        svc.submit(_intent())  # type: ignore[arg-type]

    # attempt 1: submit fails (ambiguous) → lookup (not found) → retry
    # attempt 2: submit fails → max_attempts reached → last lookup (not found) → raise
    assert client.submit_calls == 2
    assert client.lookup_calls == 2


def test_retry_exhaustion_records_no_successful_order() -> None:
    client = _AlwaysTimeoutNeverFoundClient()
    svc = _make_service(client, max_attempts=3)

    with pytest.raises(httpx.TransportError):
        svc.submit(_intent())  # type: ignore[arg-type]

    # attempt 1: fail → lookup (not found) → retry
    # attempt 2: fail → lookup (not found) → retry
    # attempt 3: fail → max_attempts → last lookup (not found) → raise
    assert client.submit_calls == 3
    assert client.lookup_calls == 3


# ---------------------------------------------------------------------------
# client_order_id stability across retries
# ---------------------------------------------------------------------------


class _CapturingClient:
    def __init__(self) -> None:
        self.submitted_payloads: list[dict[str, Any]] = []
        self.submit_calls = 0

    def submit_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.submit_calls += 1
        self.submitted_payloads.append(dict(payload))
        if self.submit_calls == 1:
            raise _timeout()
        return dict(_BROKER_ORDER)

    def get_order_by_client_order_id(self, _client_order_id: str) -> None:
        return None


def test_client_order_id_is_stable_across_retries() -> None:
    client = _CapturingClient()
    svc = _make_service(client)

    svc.submit(_intent())  # type: ignore[arg-type]

    assert len(client.submitted_payloads) == 2
    ids = {p["client_order_id"] for p in client.submitted_payloads}
    assert ids == {"strat-AAPL-abc123"}, "client_order_id must not change between retry attempts"


def test_payload_is_not_regenerated_on_retry() -> None:
    client = _CapturingClient()
    svc = _make_service(client)

    svc.submit(_intent())  # type: ignore[arg-type]

    first, second = client.submitted_payloads
    assert first == second, "identical payload must be sent on every attempt"


# ---------------------------------------------------------------------------
# Broker refusal (4xx) → no retry, no idempotency lookup
# ---------------------------------------------------------------------------


class _RefusingClient:
    def __init__(self) -> None:
        self.submit_calls = 0
        self.lookup_calls = 0

    def submit_order(self, _payload: Any) -> dict[str, Any]:
        self.submit_calls += 1
        raise BrokerOrderRejectedError(
            "Broker rejected order for AAPL: HTTP 403 insufficient buying power",
            status_code=403,
            body="insufficient buying power",
            symbol="AAPL",
        )

    def get_order_by_client_order_id(self, _client_order_id: str) -> None:
        self.lookup_calls += 1
        return None


def test_broker_refusal_is_raised_on_the_first_attempt_without_retry() -> None:
    client = _RefusingClient()
    svc = _make_service(client)

    with pytest.raises(BrokerOrderRejectedError) as excinfo:
        svc.submit(_intent())  # type: ignore[arg-type]

    assert excinfo.value.status_code == 403
    assert client.submit_calls == 1, "a refusal is final; retrying cannot change it"
    assert client.lookup_calls == 0


# ---------------------------------------------------------------------------
# 5xx from the broker ([3.8 #8]): as ambiguous as a timeout. A 500/502/503/504 says
# nothing about whether the order was booked before the answer went wrong, so the
# order is looked up before it is sent again.
# ---------------------------------------------------------------------------


class _ServerErrorClient:
    """Fails the first ``failures`` submits with ``status_code``; the lookup answers
    from ``existing``."""

    def __init__(
        self,
        status_code: int,
        *,
        existing: dict[str, Any] | None,
        failures: int = 1,
    ) -> None:
        self._status_code = status_code
        self._existing = existing
        self._failures = failures
        self.submit_calls = 0
        self.lookup_calls = 0

    def submit_order(self, _payload: Any) -> dict[str, Any]:
        self.submit_calls += 1
        if self.submit_calls <= self._failures:
            raise _http_error(self._status_code)
        return dict(_BROKER_ORDER)

    def get_order_by_client_order_id(self, _client_order_id: str) -> dict[str, Any] | None:
        self.lookup_calls += 1
        return dict(self._existing) if self._existing is not None else None


@pytest.mark.parametrize("status_code", [500, 502, 503, 504])
def test_server_error_with_the_order_at_the_broker_is_not_sent_again(status_code: int) -> None:
    client = _ServerErrorClient(status_code, existing=_BROKER_ORDER)
    svc = _make_service(client)

    result = svc.submit(_intent())  # type: ignore[arg-type]

    assert result == _BROKER_ORDER
    assert client.lookup_calls == 1
    assert client.submit_calls == 1, "the broker already has the order; a retry is a duplicate"


def test_server_error_with_no_order_at_the_broker_is_retried() -> None:
    client = _ServerErrorClient(503, existing=None)
    svc = _make_service(client)

    result = svc.submit(_intent())  # type: ignore[arg-type]

    assert result == _BROKER_ORDER
    assert client.lookup_calls == 1, "looked up before the retry"
    assert client.submit_calls == 2, "a legitimate order must still go out after a 5xx"


def test_server_error_whose_lookup_fails_is_not_sent_again() -> None:
    class _LookupDown(_ServerErrorClient):
        def get_order_by_client_order_id(self, _client_order_id: str) -> dict[str, Any] | None:
            self.lookup_calls += 1
            raise httpx.ConnectError("lookup connection failed")

    client = _LookupDown(500, existing=None)
    svc = _make_service(client)

    with pytest.raises(OrderStateUnknownError):
        svc.submit(_intent())  # type: ignore[arg-type]

    assert client.submit_calls == 1, "broker state unknown: do not send a second order"


def test_rate_limit_is_retried_without_a_lookup() -> None:
    # 429: the broker turned the request away before looking at it. Nothing was booked,
    # and a lookup would only spend more of the rate limit.
    client = _ServerErrorClient(429, existing=None)
    svc = _make_service(client)

    result = svc.submit(_intent())  # type: ignore[arg-type]

    assert result == _BROKER_ORDER
    assert client.lookup_calls == 0
    assert client.submit_calls == 2


# ---------------------------------------------------------------------------
# The last attempt, and a retry the broker refuses as a repeat. Both used to end
# with the order recorded as failed or rejected while it could be live at the broker.
# ---------------------------------------------------------------------------


class _LandsLateClient:
    """Every submit times out; the order shows up at the broker from the
    ``visible_from_lookup``-th lookup on."""

    def __init__(self, *, visible_from_lookup: int) -> None:
        self._visible_from_lookup = visible_from_lookup
        self.submit_calls = 0
        self.lookup_calls = 0

    def submit_order(self, _payload: Any) -> dict[str, Any]:
        self.submit_calls += 1
        raise _timeout()

    def get_order_by_client_order_id(self, _client_order_id: str) -> dict[str, Any] | None:
        self.lookup_calls += 1
        if self.lookup_calls >= self._visible_from_lookup:
            return dict(_BROKER_ORDER)
        return None


def test_last_attempt_that_reached_the_broker_is_returned_not_raised() -> None:
    client = _LandsLateClient(visible_from_lookup=2)
    svc = _make_service(client, max_attempts=2)

    result = svc.submit(_intent())  # type: ignore[arg-type]

    assert result == _BROKER_ORDER, "the order is live: it must come back as submitted"
    assert client.submit_calls == 2
    assert client.lookup_calls == 2


def test_last_attempt_whose_lookup_fails_says_the_order_state_is_unknown() -> None:
    class _LookupDownAtTheEnd(_LandsLateClient):
        def get_order_by_client_order_id(self, _client_order_id: str) -> dict[str, Any] | None:
            self.lookup_calls += 1
            raise httpx.ConnectError("lookup connection failed")

    client = _LookupDownAtTheEnd(visible_from_lookup=99)
    svc = _make_service(client, max_attempts=1)

    # Not the bare timeout: the caller books a plain submit failure as REJECTED, and
    # this order may be live at the broker.
    with pytest.raises(OrderStateUnknownError) as unknown:
        svc.submit(_intent())  # type: ignore[arg-type]
    assert isinstance(unknown.value.__cause__, httpx.ReadTimeout)

    assert client.submit_calls == 1
    assert client.lookup_calls == 1


def test_a_plain_error_status_on_the_last_attempt_is_not_looked_up() -> None:
    client = _HttpErrorClient(429)
    svc = _make_service(client, max_attempts=2)

    with pytest.raises(httpx.HTTPStatusError):
        svc.submit(_intent())  # type: ignore[arg-type]

    assert client.submit_calls == 2
    assert client.lookup_calls == 0


class _RetryRefusedAsRepeatClient:
    """First submit times out after the broker booked the order, the lookup that
    follows does not see it yet, and the retry is refused because the broker already
    has an order with this client_order_id."""

    def __init__(self, *, order_exists: bool) -> None:
        self._order_exists = order_exists
        self.submit_calls = 0
        self.lookup_calls = 0

    def submit_order(self, _payload: Any) -> dict[str, Any]:
        self.submit_calls += 1
        if self.submit_calls == 1:
            raise _timeout()
        raise BrokerOrderRejectedError(
            "Broker rejected order for AAPL: HTTP 422 client_order_id must be unique",
            status_code=422,
            body="client_order_id must be unique",
            symbol="AAPL",
        )

    def get_order_by_client_order_id(self, _client_order_id: str) -> dict[str, Any] | None:
        self.lookup_calls += 1
        if self._order_exists and self.lookup_calls >= 2:
            return dict(_BROKER_ORDER)
        return None


def test_a_retry_refused_because_the_first_attempt_landed_returns_that_order() -> None:
    client = _RetryRefusedAsRepeatClient(order_exists=True)
    svc = _make_service(client)

    result = svc.submit(_intent())  # type: ignore[arg-type]

    assert result == _BROKER_ORDER
    assert client.submit_calls == 2
    assert client.lookup_calls == 2


def test_a_retry_refused_with_no_order_at_the_broker_stays_a_refusal() -> None:
    client = _RetryRefusedAsRepeatClient(order_exists=False)
    svc = _make_service(client)

    with pytest.raises(BrokerOrderRejectedError):
        svc.submit(_intent())  # type: ignore[arg-type]

    assert client.submit_calls == 2
    assert client.lookup_calls == 2


def test_a_retry_refused_whose_lookup_fails_is_unknown_not_a_refusal() -> None:
    """The refusal of a retry can mean "duplicate client_order_id": the first attempt
    landed. With the lookup down nobody knows, so it must not come back as a refusal."""

    class _LookupDownAfterTheRefusal(_RetryRefusedAsRepeatClient):
        def get_order_by_client_order_id(self, _client_order_id: str) -> dict[str, Any] | None:
            self.lookup_calls += 1
            if self.lookup_calls >= 2:
                raise httpx.ConnectError("lookup connection failed")
            return None

    client = _LookupDownAfterTheRefusal(order_exists=True)
    svc = _make_service(client)

    with pytest.raises(OrderStateUnknownError) as unknown:
        svc.submit(_intent())  # type: ignore[arg-type]

    assert isinstance(unknown.value.__cause__, BrokerOrderRejectedError)
    assert client.submit_calls == 2


# ---------------------------------------------------------------------------
# [3.8 #10] Retry waits are jittered
# ---------------------------------------------------------------------------


class _RateLimitedTwiceClient:
    """429 on the first two attempts (plain retries, no lookup), then accepted."""

    def __init__(self) -> None:
        self.submit_calls = 0

    def submit_order(self, _payload: Any) -> dict[str, Any]:
        self.submit_calls += 1
        if self.submit_calls <= 2:
            raise _http_error(429)
        return _BROKER_ORDER

    def get_order_by_client_order_id(self, _id: str) -> dict[str, Any] | None:
        raise AssertionError("a rate limit is not an ambiguous failure")


def _retry_waits(monkeypatch: pytest.MonkeyPatch, **service_kwargs: Any) -> list[float]:
    """Submit once against a broker that rate-limits twice; return the two waits."""
    waits: list[float] = []
    monkeypatch.setattr(order_execution_module.time, "sleep", waits.append)
    service = OrderExecutionService(
        broker_client=_RateLimitedTwiceClient(),
        adapter=_FixedAdapter(),
        paper_runtime_order_guard=_PermissiveGuard(),  # type: ignore[arg-type]
        max_attempts=3,
        **service_kwargs,
    )
    assert service.submit(_intent()) == _BROKER_ORDER  # type: ignore[arg-type]
    return waits


def test_retry_waits_are_not_the_same_every_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without jitter every order that hits a rate limit waits exactly 0.5 s and then
    exactly 1 s, so a batch of them comes back at the same instant."""
    first_waits = {_retry_waits(monkeypatch, initial_backoff_seconds=0.5)[0] for _ in range(20)}

    assert len(first_waits) > 1


def test_retry_waits_stay_within_half_and_one_and_a_half_times_the_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for _ in range(50):
        first, second = _retry_waits(monkeypatch, initial_backoff_seconds=0.5)
        assert 0.25 <= first <= 0.75
        # The backoff itself still doubles; only the wait is jittered.
        assert 0.5 <= second <= 1.5


def test_retry_wait_uses_the_given_random_source(monkeypatch: pytest.MonkeyPatch) -> None:
    waits_a = _retry_waits(monkeypatch, initial_backoff_seconds=0.5, random_source=random.Random(7))
    waits_b = _retry_waits(monkeypatch, initial_backoff_seconds=0.5, random_source=random.Random(7))
    expected = random.Random(7)

    assert waits_a == waits_b
    assert waits_a == [0.5 * expected.uniform(0.5, 1.5), 1.0 * expected.uniform(0.5, 1.5)]


def test_zero_backoff_still_means_no_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _retry_waits(monkeypatch, initial_backoff_seconds=0) == [0, 0]


# ---------------------------------------------------------------------------
# A halt that lands while a submit is being retried
# ---------------------------------------------------------------------------


def test_a_retry_is_not_sent_once_trading_is_halted() -> None:
    """Found by the broker rig soak (seed 40): the first try failed, the kill switch
    went on during the lookup and the wait, and the second try was POSTed anyway."""
    from autonomous_trading_platform.execution.errors import SubmitRetryStoppedByHaltError

    client = _TimeoutThenNotFoundThenSuccessClient()
    svc = _make_service(client)
    asked: list[int] = []

    def halt_check() -> str | None:
        asked.append(client.submit_calls)
        return "kill_switch_enabled"

    with pytest.raises(SubmitRetryStoppedByHaltError) as raised:
        svc.submit(_intent(), halt_check=halt_check)  # type: ignore[arg-type]

    assert client.submit_calls == 1, "the second try must not go out"
    assert client.lookup_calls == 1, "the broker was still asked whether it has the order"
    assert asked == [1], "asked once, after the failed try and before the next one"
    assert raised.value.halt_reason == "kill_switch_enabled"
    assert raised.value.client_order_id == "strat-AAPL-abc123"
    assert raised.value.attempts_sent == 1


def test_a_retry_goes_out_when_trading_is_not_halted() -> None:
    client = _TimeoutThenNotFoundThenSuccessClient()
    svc = _make_service(client)

    result = svc.submit(_intent(), halt_check=lambda: None)  # type: ignore[arg-type]

    assert result == _BROKER_ORDER
    assert client.submit_calls == 2


def test_the_halt_is_not_asked_before_the_first_try() -> None:
    """The caller checks right before it calls submit; the service asks only between
    tries, so a first try costs no second read of the controls."""

    class _AcceptsAtOnce:
        def submit_order(self, _payload: Any) -> dict[str, Any]:
            return dict(_BROKER_ORDER)

    asked: list[str] = []

    def halt_check() -> str | None:
        asked.append("asked")
        return "kill_switch_enabled"

    result = _make_service(_AcceptsAtOnce()).submit(_intent(), halt_check=halt_check)  # type: ignore[arg-type]

    assert result == _BROKER_ORDER
    assert asked == []


def test_a_halt_check_that_fails_stops_the_retry() -> None:
    """Controls that cannot be read are a halt: the retry does not go out blind."""
    from autonomous_trading_platform.execution.errors import SubmitRetryStoppedByHaltError

    client = _TimeoutThenNotFoundThenSuccessClient()
    svc = _make_service(client)

    def halt_check() -> str | None:
        raise RuntimeError("database gone")

    with pytest.raises(SubmitRetryStoppedByHaltError) as raised:
        svc.submit(_intent(), halt_check=halt_check)  # type: ignore[arg-type]

    assert client.submit_calls == 1
    assert raised.value.halt_reason == "halt_check_failed"


def test_an_order_found_at_the_broker_is_returned_even_when_halted() -> None:
    """The first try landed: that is the broker's truth and is booked, halt or not."""
    client = _TimeoutThenExistingOrderClient()
    svc = _make_service(client)

    result = svc.submit(_intent(), halt_check=lambda: "kill_switch_enabled")  # type: ignore[arg-type]

    assert result["id"] == _BROKER_ORDER["id"]
