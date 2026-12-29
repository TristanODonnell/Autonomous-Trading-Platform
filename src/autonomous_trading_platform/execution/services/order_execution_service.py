from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from time import perf_counter
from typing import Any, cast

import httpx
from opentelemetry.trace import StatusCode

from autonomous_trading_platform.contracts.trading.order_intent import OrderIntent
from autonomous_trading_platform.execution.errors import (
    BrokerOrderRejectedError,
    OrderStateUnknownError,
    SubmitRetryStoppedByHaltError,
)
from autonomous_trading_platform.execution.services.paper_runtime_order_safeguard_service import (
    PaperRuntimeOrderSafeguardService,
)
from autonomous_trading_platform.observability.enums import SpanTimespan
from autonomous_trading_platform.observability.metric_labels import broker_labels
from autonomous_trading_platform.observability.metrics import ratp_broker_api_retries_total
from autonomous_trading_platform.observability.tracing import start_span

COMPONENT = "execution.order_execution"

logger = logging.getLogger(__name__)

# Statuses below 500 after which the broker may still have booked the order.
# 408: the answer timed out somewhere between us and the broker.
_AMBIGUOUS_CLIENT_STATUSES = frozenset({408})
# The wait before a retry is the backoff times a random factor in this range.
_BACKOFF_JITTER_RANGE = (0.5, 1.5)


def _status_code(exc: BaseException) -> int | None:
    if isinstance(exc, httpx.HTTPStatusError):
        status_code: int = exc.response.status_code
        return status_code
    return None


def _may_have_reached_broker(exc: httpx.HTTPError) -> bool:
    """Whether the broker may have booked the order although the call failed.

    A transport error (timeout, dropped connection) says nothing about what happened on
    the other side, and neither does a 5xx: a 500, 502, 503 or 504 can come from a proxy
    or from the broker after the order was already accepted. A 429 is a definite "not
    processed". (A 4xx refusal never gets here: the client raises it as
    BrokerOrderRejectedError.)
    """
    if isinstance(exc, httpx.TransportError):
        return True
    status = _status_code(exc)
    if status is None:
        return False
    return status >= 500 or status in _AMBIGUOUS_CLIENT_STATUSES


def _halt_reason(halt_check: Callable[[], str | None] | None) -> str | None:
    """Why trading is halted, or None. A check that itself fails is a halt: the next
    try must not go out on controls nobody could read."""
    if halt_check is None:
        return None
    try:
        return halt_check()
    except Exception:
        logger.exception("order_submission_halt_check_failed")
        return "halt_check_failed"


class OrderExecutionService:
    def __init__(
        self,
        broker_client: Any,
        adapter: Any,
        settings: Any | None = None,
        paper_runtime_order_guard: PaperRuntimeOrderSafeguardService | None = None,
        max_attempts: int = 3,
        initial_backoff_seconds: float = 0.5,
        random_source: random.Random | None = None,
    ) -> None:
        self.client = broker_client
        self.adapter = adapter
        self.paper_runtime_order_guard = (
            paper_runtime_order_guard or PaperRuntimeOrderSafeguardService.from_settings(settings)
        )
        self.max_attempts = max_attempts
        self.initial_backoff_seconds = initial_backoff_seconds
        self._random = random_source or random.Random()

    def submit(
        self,
        intent: OrderIntent,
        *,
        halt_check: Callable[[], str | None] | None = None,
    ) -> dict[str, Any]:
        """Send the order, trying again after a failure that allows it.

        ``halt_check`` answers why trading is halted (None when it is not). The caller
        asks it right before calling; this asks it again before every further try, so
        an order whose first try failed is not sent after the kill switch went on
        (``SubmitRetryStoppedByHaltError``).
        """
        payload = self.adapter.to_payload(intent)
        self.paper_runtime_order_guard.assert_payload_allowed(payload)

        attempt = 0
        backoff = self.initial_backoff_seconds
        # Set once an attempt failed in a way that may have reached the broker.
        earlier_attempt_may_have_landed = False

        while True:
            attempt += 1
            with start_span(
                "order_execution.submit_order",
                timespan=SpanTimespan.REQUEST,
                broker="alpaca",
                broker_endpoint="orders.submit",
                broker_status="attempt",
                retry_attempt=attempt,
                max_attempts=self.max_attempts,
                symbol=intent.symbol,
                order_intent_id=str(intent.intent_id),
                client_order_id=intent.client_order_id,
            ) as span:
                attempt_start = perf_counter()
                try:
                    response = cast(dict[str, Any], self.client.submit_order(payload))
                    span.set_attribute(
                        "ratp.broker_submit_attempt_latency_seconds",
                        perf_counter() - attempt_start,
                    )
                    span.set_attribute("ratp.broker.status", "submitted")
                    span.set_attribute("ratp.retry_succeeded", attempt > 1)
                    return response
                except BrokerOrderRejectedError as refusal:
                    # A refusal on the first attempt is final. On a retry after an
                    # ambiguous failure it can also mean the earlier attempt was booked
                    # (the broker refuses a repeated client_order_id): look before
                    # recording a live order as rejected. If the look fails, the state
                    # is unknown (OrderStateUnknownError), not a refusal.
                    if not earlier_attempt_may_have_landed:
                        raise
                    existing = self._lookup_after_final_failure(
                        intent, attempt, span, submit_error=refusal
                    )
                    if existing is not None:
                        return existing
                    raise
                except httpx.HTTPError as exc:
                    span.record_exception(exc)
                    span.set_status(StatusCode.ERROR, str(exc))
                    ambiguous = _may_have_reached_broker(exc)
                    if attempt >= self.max_attempts:
                        # No retry left. If this or an earlier attempt may have reached
                        # the broker, look once more: an order that is live must come
                        # back as submitted, not as a failure the caller books as
                        # rejected.
                        if ambiguous or earlier_attempt_may_have_landed:
                            existing = self._lookup_after_final_failure(
                                intent, attempt, span, submit_error=exc
                            )
                            if existing is not None:
                                return existing
                        span.set_attribute("ratp.retry_exhausted", True)
                        span.set_attribute("ratp.broker.status", "error")
                        logger.warning(
                            "order_submission_retry_exhausted",
                            extra={
                                "client_order_id": intent.client_order_id,
                                "symbol": intent.symbol,
                                "side": intent.side.value,
                                "attempt": attempt,
                                "broker": "alpaca",
                                "exception_type": type(exc).__name__,
                            },
                        )
                        raise

                    # Ambiguous failures (transport errors, 5xx answers) may have reached
                    # the broker. Check whether the broker already accepted the order
                    # before retrying to prevent duplicate submission.
                    if ambiguous:
                        earlier_attempt_may_have_landed = True
                        logger.warning(
                            "ambiguous_submit_failure",
                            extra={
                                "client_order_id": intent.client_order_id,
                                "symbol": intent.symbol,
                                "side": intent.side.value,
                                "attempt": attempt,
                                "broker": "alpaca",
                                "exception_type": type(exc).__name__,
                                "status_code": _status_code(exc),
                            },
                        )
                        span.set_attribute("ratp.submit_ambiguous_failure", True)
                        # A lookup that fails here ends the attempts (no second order is
                        # sent blind) and says so: the order's state is unknown.
                        existing = self._lookup_after_final_failure(
                            intent, attempt, span, submit_error=exc
                        )
                        if existing is not None:
                            return existing

                    ratp_broker_api_retries_total.add(
                        1,
                        broker_labels(
                            component=COMPONENT,
                            broker="alpaca",
                            endpoint="orders.submit",
                            status="retry",
                        ),
                    )
                    span.set_attribute("ratp.broker.status", "retry")
                    span.set_attribute("ratp.retry_scheduled", True)
                    # Jitter: wait between half and one and a half times the backoff, so
                    # orders that failed together (a rate limit, a broker blip) do not
                    # all come back at the same instant. The backoff still doubles.
                    wait_seconds = backoff * self._random.uniform(*_BACKOFF_JITTER_RANGE)
                    span.set_attribute("ratp.retry_backoff_seconds", wait_seconds)
                    time.sleep(wait_seconds)
                    backoff *= 2

                    halt_reason = _halt_reason(halt_check)
                    if halt_reason is not None:
                        span.set_attribute("ratp.retry_stopped_by_halt", halt_reason)
                        logger.warning(
                            "order_submission_retry_stopped_by_halt",
                            extra={
                                "client_order_id": intent.client_order_id,
                                "symbol": intent.symbol,
                                "side": intent.side.value,
                                "attempt": attempt,
                                "broker": "alpaca",
                                "halt_reason": halt_reason,
                            },
                        )
                        raise SubmitRetryStoppedByHaltError(
                            f"submit of {intent.symbol} not tried again after attempt "
                            f"{attempt}: trading halted ({halt_reason})",
                            halt_reason=halt_reason,
                            client_order_id=intent.client_order_id,
                            attempts_sent=attempt,
                            symbol=intent.symbol,
                        ) from exc

    def _lookup_existing_broker_order(
        self,
        intent: OrderIntent,
        attempt: int,
        span: Any,
    ) -> dict[str, Any] | None:
        """
        Check whether the broker already accepted this order using client_order_id.
        Returns the existing broker order dict if found, or None to proceed with retry.
        Raises if the lookup itself fails (cannot safely determine broker state).
        """
        logger.info(
            "idempotency_lookup_started",
            extra={
                "client_order_id": intent.client_order_id,
                "symbol": intent.symbol,
                "side": intent.side.value,
                "attempt": attempt,
                "broker": "alpaca",
            },
        )
        span.set_attribute("ratp.idempotency_lookup_started", True)

        try:
            existing = cast(
                dict[str, Any] | None,
                self.client.get_order_by_client_order_id(intent.client_order_id),
            )
        except Exception as lookup_exc:
            span.record_exception(lookup_exc)
            span.set_attribute("ratp.idempotency_lookup_failed", True)
            logger.error(
                "idempotency_lookup_failed",
                extra={
                    "client_order_id": intent.client_order_id,
                    "symbol": intent.symbol,
                    "side": intent.side.value,
                    "attempt": attempt,
                    "broker": "alpaca",
                    "exception_type": type(lookup_exc).__name__,
                },
            )
            raise

        if existing is not None:
            broker_order_id = existing.get("id", "unknown")
            span.set_attribute("ratp.idempotency_order_reused", True)
            span.set_attribute("ratp.broker.status", "submitted")
            span.set_attribute("ratp.broker_order_id", broker_order_id)
            logger.info(
                "retry_skipped_existing_broker_order",
                extra={
                    "client_order_id": intent.client_order_id,
                    "broker_order_id": broker_order_id,
                    "symbol": intent.symbol,
                    "side": intent.side.value,
                    "attempt": attempt,
                    "broker": "alpaca",
                },
            )
            return existing

        span.set_attribute("ratp.idempotency_order_not_found", True)
        logger.info(
            "broker_order_not_found_retrying",
            extra={
                "client_order_id": intent.client_order_id,
                "symbol": intent.symbol,
                "side": intent.side.value,
                "attempt": attempt,
                "broker": "alpaca",
            },
        )
        return None

    def _lookup_after_final_failure(
        self,
        intent: OrderIntent,
        attempt: int,
        span: Any,
        *,
        submit_error: BaseException,
    ) -> dict[str, Any] | None:
        """Look for the order after a submit that may have reached the broker.

        Returns the broker's order if it has one, None if the broker answers that it
        has none (the caller then retries or raises the submit error it holds). A
        lookup that itself fails raises OrderStateUnknownError: nobody knows whether
        the order is live, so it must not be booked as rejected and must not be sent
        again. It used to return None here, and the caller's submit error was then
        booked as a rejection.
        """
        try:
            return self._lookup_existing_broker_order(intent, attempt, span)
        except Exception as lookup_exc:
            span.set_attribute("ratp.broker.status", "unknown")
            logger.error(
                "order_state_unknown_after_submit_failure",
                extra={
                    "client_order_id": intent.client_order_id,
                    "symbol": intent.symbol,
                    "side": intent.side.value,
                    "attempt": attempt,
                    "broker": "alpaca",
                    "submit_error": type(submit_error).__name__,
                    "lookup_error": type(lookup_exc).__name__,
                },
            )
            raise OrderStateUnknownError(
                f"order {intent.client_order_id} ({intent.symbol}) may be live at the broker: "
                f"submit failed with {type(submit_error).__name__} and the lookup failed "
                f"with {type(lookup_exc).__name__}",
                client_order_id=intent.client_order_id,
                symbol=intent.symbol,
            ) from submit_error

    def get_order_by_client_order_id(self, client_order_id: str) -> dict[str, Any] | None:
        """The broker's order for one of our client order ids, None if it has none."""
        return cast(
            dict[str, Any] | None, self.client.get_order_by_client_order_id(client_order_id)
        )

    def get_order(self, broker_order_id: str) -> dict[str, Any]:
        return cast(dict[str, Any], self.client.get_order_by_id(broker_order_id))

    def list_open_orders(self) -> list[dict[str, Any]]:
        return cast(list[dict[str, Any]], self.client.list_open_orders())

    def cancel_order(self, broker_order_id: str) -> None:
        self.client.cancel_order(broker_order_id)
