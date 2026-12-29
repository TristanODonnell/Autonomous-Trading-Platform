from autonomous_trading_platform.common.errors import BrokerServiceUnavailableError


class ExecutionError(RuntimeError):
    """Base class for execution-domain failures."""


class InvalidOrderTransitionError(ExecutionError):
    """Raised when an order lifecycle event is invalid for the current state."""


class InvalidStrategyTransitionError(ExecutionError):
    """Raised when a strategy lifecycle event is invalid for the current state."""


class OrderNotAllowedForSubmissionError(ExecutionError):
    """Raised when an order submission is blocked by pre-trade controls."""


class BrokerStartupHealthCheckError(ExecutionError):
    """Raised when broker startup health checks fail closed."""


class InvalidBrokerCredentialsError(BrokerStartupHealthCheckError):
    """Raised when broker credentials are rejected by the broker."""


class BrokerRuntimeSyncError(ExecutionError):
    """Raised when broker runtime synchronization fails closed."""


class BrokerOrderNotFoundError(ExecutionError):
    """Raised when broker returns 404 for a known broker_order_id during reconciliation."""


class BrokerOrderRejectedError(ExecutionError):
    """Raised when the broker refuses an order outright (HTTP 4xx on submit).

    The request was understood and turned down (insufficient buying power, no position
    to sell, bad parameters), so retrying cannot help and the rest of the tick's intents
    must still go out. Carries the broker's status code and response body, which is the
    only place the reason is stated.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        body: str,
        symbol: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body
        self.symbol = symbol


class OrderStateUnknownError(BrokerServiceUnavailableError):
    """A submit failed in a way that may have reached the broker, and the lookup that
    would settle it failed too: the order may be live.

    It is neither a rejection nor a clean failure. The caller must keep the order as
    unconfirmed (not rejected, not sent again) until reconciliation has the broker's
    answer. A broker-availability failure, so the tick is retried, not frozen.
    """

    def __init__(self, message: str, *, client_order_id: str, symbol: str | None = None) -> None:
        super().__init__(message)
        self.client_order_id = client_order_id
        self.symbol = symbol


class SubmitRetryStoppedByHaltError(ExecutionError):
    """A submit failed, and before it was tried again trading was halted (kill switch,
    pause, freeze, controls unreadable): the next try was not sent.

    Whether the failed tries reached the broker is as known as it was before the halt:
    the lookup after an ambiguous failure found nothing. The caller leaves the order as
    it was written before the send (unconfirmed) so that reconciliation asks the broker
    once more, and goes on to the next intent, which the halt check then blocks.
    """

    def __init__(
        self,
        message: str,
        *,
        halt_reason: str,
        client_order_id: str,
        attempts_sent: int,
        symbol: str | None = None,
    ) -> None:
        super().__init__(message)
        self.halt_reason = halt_reason
        self.client_order_id = client_order_id
        self.attempts_sent = attempts_sent
        self.symbol = symbol


class FillsNotAppliedError(RuntimeError):
    """Saved fills could not be applied to positions and cash, so the books are short
    of the broker. The tick ends here, unsuccessful: nothing is evaluated or sent on
    those books. The fills stay marked unapplied and the next reconciliation applies
    them.

    Deliberately not an ``ExecutionError``: that would freeze trading until a person
    clears it, and a frozen tick does not reconcile. This block lifts by itself when
    the fills are in the books, and stays as long as they are not.
    """

    def __init__(self, *, unapplied_fill_count: int, stage: str) -> None:
        self.unapplied_fill_count = unapplied_fill_count
        self.stage = stage
        super().__init__(
            f"fills_not_applied: {unapplied_fill_count} saved fill(s) are not in positions "
            f"and cash ({stage}); no order is sent until they are"
        )
