# autonomous_trading_platform/execution/clients/alpaca_broker_client.py

from collections.abc import Iterator, Sequence
from datetime import datetime
from time import perf_counter
from typing import Any, cast
from uuid import uuid4

import httpx
from opentelemetry.trace import StatusCode

from autonomous_trading_platform.config.broker_config_validator import (
    ALPACA_DATA_BASE_URL,
    ALPACA_LIVE_BASE_URL,
    ALPACA_PAPER_BASE_URL,
)
from autonomous_trading_platform.config.settings import Settings
from autonomous_trading_platform.execution.errors import BrokerOrderRejectedError
from autonomous_trading_platform.observability.enums import SpanTimespan
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.observability.metric_labels import broker_labels
from autonomous_trading_platform.observability.metrics import (
    ratp_broker_api_failures_total,
    ratp_broker_api_latency_seconds,
    ratp_broker_api_requests_total,
)
from autonomous_trading_platform.observability.tracing import start_span

COMPONENT = "execution.broker_client"

logger = get_logger(__name__)

# Account activities on the Trading API (fills, dividends, fees, journals). Read-only.
# The query parameters and response fields are the ones alpaca-py 0.43.2 uses for this
# resource (TradeActivity / NonTradeActivity, GetAccountActivitiesRequest). That library
# only wraps the Broker-API route (/v1/accounts/activities); the Trading-API route below
# is the one Alpaca documents for a single account and could not be re-read from the
# build environment (docs host not reachable), so `atp ledger export-activity` reports a
# 404 from it in plain words instead of an empty export.
ACCOUNT_ACTIVITIES_PATH = "/v2/account/activities"
ACCOUNT_ACTIVITIES_PAGE_SIZE = 100

# 4xx statuses that mean "try again later", not "this order is refused".
_RETRYABLE_CLIENT_STATUSES = frozenset({408, 429})
_REJECTION_BODY_LIMIT = 500


class AlpacaBrokerClient:
    def __init__(self, settings: Settings) -> None:
        self.api_key = settings.broker_api_key
        self.secret_key = settings.broker_api_secret
        self.base_url = settings.alpaca_base_url
        # Market data is served from a different host than trading. Test doubles often pass a
        # bare namespace as settings, hence the defaults.
        self.data_base_url = str(
            getattr(settings, "alpaca_data_base_url", ALPACA_DATA_BASE_URL)
        ).rstrip("/")
        self.data_feed = str(getattr(settings, "alpaca_data_feed", "iex"))

        if not self.api_key or not self.secret_key:
            raise ValueError("Missing Alpaca credentials for the configured trading environment.")
        if self.base_url not in {ALPACA_PAPER_BASE_URL, ALPACA_LIVE_BASE_URL}:
            raise ValueError(f"Invalid Alpaca base URL: {self.base_url}.")

        self.client = httpx.Client(
            base_url=self.base_url,
            headers={
                "APCA-API-KEY-ID": self.api_key,
                "APCA-API-SECRET-KEY": self.secret_key,
                "accept": "application/json",
                "Content-Type": "application/json",
            },
        )

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------

    def submit_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = self._raw_request(
            "POST", "/v2/orders", endpoint_tag="orders.submit", json=payload
        )
        status = response.status_code
        if 400 <= status < 500 and status not in _RETRYABLE_CLIENT_STATUSES:
            # The broker understood the order and refused it (insufficient buying power,
            # nothing to sell, bad parameters). Surface the body: it is the only place
            # the reason is stated, and raise_for_status() would drop it.
            body = response.text[:_REJECTION_BODY_LIMIT]
            symbol = payload.get("symbol")
            logger.warning(
                "alpaca_broker_client.order_rejected",
                extra={
                    "symbol": symbol,
                    "side": payload.get("side"),
                    "qty": payload.get("qty"),
                    "status_code": status,
                    "body": body,
                },
            )
            raise BrokerOrderRejectedError(
                f"Broker rejected order for {symbol}: HTTP {status} {body}",
                status_code=status,
                body=body,
                symbol=str(symbol) if symbol is not None else None,
            )
        response.raise_for_status()
        return cast(dict[str, Any], response.json())

    def get_order_by_id(self, order_id: str) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            self._request("GET", f"/v2/orders/{order_id}", endpoint_tag="orders.get"),
        )

    def get_order_by_client_order_id(self, client_order_id: str) -> dict[str, Any] | None:
        """
        Fetch an order by client_order_id. Returns None if not found (404).
        Used for idempotency verification before retrying ambiguous submissions.

        Route: ``GET /v2/orders:by_client_order_id?client_order_id=...``, the one the
        official alpaca-py SDK sends. ``/v2/orders/{id}`` takes the broker's own order
        id: a client order id put there is an unknown order, so every lookup came back
        404 and was read as "the order did not land" ([3.8 #2]).
        Any answer other than 200 or 404 raises: it leaves the question open.
        """
        response = self._raw_request(
            "GET",
            "/v2/orders:by_client_order_id",
            endpoint_tag="orders.get_by_client_order_id",
            params={"client_order_id": client_order_id},
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return cast(dict[str, Any], response.json())

    def list_open_orders(self) -> list[dict[str, Any]]:
        return cast(
            list[dict[str, Any]],
            self._request(
                "GET",
                "/v2/orders",
                endpoint_tag="orders.list_open",
                params={"status": "open"},
            ),
        )

    def cancel_order(self, order_id: str) -> None:
        self._request("DELETE", f"/v2/orders/{order_id}", endpoint_tag="orders.cancel")

    # ------------------------------------------------------------------
    # Account & Positions
    # ------------------------------------------------------------------

    def get_account(self) -> dict[str, Any]:
        """
        Fetch the current account details from Alpaca.

        Key fields returned:
            equity          — total account equity (cash + market value of positions)
            cash            — settled cash available
            buying_power    — available buying power
            portfolio_value — alias for equity in most Alpaca account types
        """
        return cast(dict[str, Any], self._request("GET", "/v2/account", endpoint_tag="account.get"))

    def get_positions(self) -> list[dict[str, Any]]:
        """
        Fetch all open positions from Alpaca.

        Each position dict includes:
            symbol          — ticker
            qty             — number of shares held (string)
            avg_entry_price — average cost basis (string)
            market_value    — current market value (string)
            unrealized_pl   — unrealized P&L (string)
            current_price   — latest price for this position (string)
        """
        return cast(
            list[dict[str, Any]],
            self._request("GET", "/v2/positions", endpoint_tag="positions.list"),
        )

    def get_account_activities(
        self,
        *,
        after: datetime | None = None,
        until: datetime | None = None,
        activity_types: Sequence[str] | None = None,
        page_token: str | None = None,
        page_size: int = ACCOUNT_ACTIVITIES_PAGE_SIZE,
    ) -> list[dict[str, Any]]:
        """One page of account activities, oldest first, exactly as the broker returns them.

        Trade activities (``activity_type`` = ``FILL``) carry ``transaction_time``,
        ``order_id``, ``side``, ``qty``, ``price``, ``cum_qty``, ``leaves_qty``;
        non-trade activities carry ``date`` and ``net_amount``. ``page_token`` is the
        ``id`` of the last activity of the previous page.
        """
        params: dict[str, Any] = {"direction": "asc", "page_size": page_size}
        if after is not None:
            params["after"] = after.isoformat()
        if until is not None:
            params["until"] = until.isoformat()
        if activity_types:
            params["activity_types"] = ",".join(activity_types)
        if page_token is not None:
            params["page_token"] = page_token
        return cast(
            list[dict[str, Any]],
            self._request(
                "GET",
                ACCOUNT_ACTIVITIES_PATH,
                endpoint_tag="account.activities",
                params=params,
            ),
        )

    def iter_account_activities(
        self,
        *,
        after: datetime | None = None,
        until: datetime | None = None,
        activity_types: Sequence[str] | None = None,
        page_size: int = ACCOUNT_ACTIVITIES_PAGE_SIZE,
    ) -> Iterator[dict[str, Any]]:
        """Every account activity in the window, following the broker's paging."""
        page_token: str | None = None
        while True:
            page = self.get_account_activities(
                after=after,
                until=until,
                activity_types=activity_types,
                page_token=page_token,
                page_size=page_size,
            )
            if not page:
                return
            yield from page
            next_token = str(page[-1].get("id") or "")
            if not next_token or next_token == page_token:
                # No id to continue from: stop rather than fetch the same page for ever.
                return
            page_token = next_token

    def get_position(self, symbol: str) -> dict[str, Any] | None:
        """
        Fetch a single open position by symbol.
        Returns None if no position exists for that symbol (404).
        """
        response = self._raw_request(
            "GET",
            f"/v2/positions/{symbol}",
            endpoint_tag="positions.get",
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return cast(dict[str, Any], response.json())

    # ------------------------------------------------------------------
    # Market Data
    # ------------------------------------------------------------------

    def get_latest_quotes(self, symbols: list[str]) -> dict[str, Any]:
        """
        Fetch the latest quotes for a list of symbols via the Alpaca
        market data API.

        Returns a dict keyed by symbol, each value containing:
            ap   — ask price (float)
            bp   — bid price (float)
            as_  — ask size
            bs   — bid size
            t    — timestamp

        Uses the mid-price (ask + bid / 2) for sizing — callers should
        extract via get_mid_prices() helper below.

        Served by the market-data host (``data_base_url``), not the trading host.
        """
        params = {"symbols": ",".join(symbols), "feed": self.data_feed}
        data = cast(
            dict[str, Any],
            self._request(
                "GET",
                "/v2/stocks/quotes/latest",
                endpoint_tag="market_data.latest_quotes",
                data_api=True,
                params=params,
            ),
        )
        return cast(dict[str, Any], data.get("quotes", {}))

    def get_latest_trades(self, symbols: list[str]) -> dict[str, Any]:
        """
        Fetch the latest trade price for a list of symbols.

        Returns a dict keyed by symbol, each value containing:
            p   — trade price (float)
            s   — trade size
            t   — timestamp

        Served by the market-data host (``data_base_url``), not the trading host.
        """
        params = {"symbols": ",".join(symbols), "feed": self.data_feed}
        data = cast(
            dict[str, Any],
            self._request(
                "GET",
                "/v2/stocks/trades/latest",
                endpoint_tag="market_data.latest_trades",
                data_api=True,
                params=params,
            ),
        )
        return cast(dict[str, Any], data.get("trades", {}))

    def _request(
        self,
        method: str,
        path: str,
        *,
        endpoint_tag: str,
        data_api: bool = False,
        **kwargs: Any,
    ) -> Any:
        response = self._raw_request(
            method, path, endpoint_tag=endpoint_tag, data_api=data_api, **kwargs
        )
        response.raise_for_status()
        if response.status_code == 204:
            return None
        return response.json()

    def _raw_request(
        self,
        method: str,
        path: str,
        *,
        endpoint_tag: str,
        data_api: bool = False,
        **kwargs: Any,
    ) -> httpx.Response:
        """Send one request; ``data_api=True`` routes it to the market-data host.

        An absolute URL makes httpx ignore the client's trading ``base_url``.
        """
        url = f"{self.data_base_url}{path}" if data_api else path
        request_id = f"ratp-{uuid4()}"
        headers = dict(kwargs.pop("headers", {}) or {})
        headers["X-RATP-Request-ID"] = request_id
        base_labels = broker_labels(
            component=COMPONENT,
            broker="alpaca",
            endpoint=endpoint_tag,
        )

        with start_span(
            "broker_http_request",
            timespan=SpanTimespan.REQUEST,
            broker="alpaca",
            broker_endpoint=endpoint_tag,
            http_method=method.upper(),
            http_route=path,
            request_id=request_id,
        ) as span:
            start = perf_counter()
            ratp_broker_api_requests_total.add(1, {**base_labels, "status": "started"})
            try:
                response = self.client.request(method, url, headers=headers, **kwargs)
                latency = perf_counter() - start
                status = str(response.status_code)
                response_labels = {**base_labels, "status": status}
                ratp_broker_api_latency_seconds.record(
                    latency,
                    response_labels,
                )
                span.set_attribute("http.status_code", response.status_code)
                span.set_attribute("ratp.broker.status", status)
                span.set_attribute("ratp.broker_api_latency_seconds", latency)
                if response.is_error:
                    ratp_broker_api_failures_total.add(
                        1,
                        response_labels,
                    )
                    span.set_status(StatusCode.ERROR, f"HTTP {response.status_code}")
                return response
            except Exception as exc:
                latency = perf_counter() - start
                error_labels = {**base_labels, "status": "error"}
                ratp_broker_api_latency_seconds.record(latency, error_labels)
                ratp_broker_api_failures_total.add(1, error_labels)
                span.set_attribute("ratp.broker.status", "error")
                span.record_exception(exc)
                span.set_status(StatusCode.ERROR, str(exc))
                raise

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def close(self) -> None:
        self.client.close()
