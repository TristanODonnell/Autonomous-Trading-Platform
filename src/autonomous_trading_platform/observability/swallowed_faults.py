"""
One place to say "this fault was caught and the code went on".

Several money-path helpers catch an exception and fall back (return None,
read a gate as closed, skip a symbol). The fallback is often right; the
silence is not: a broker fetch that fails every night, or a gate that is
closed because the database is down and not because it is disarmed, looked
exactly like a healthy run.

``record_swallowed_fault`` leaves the fallback to the caller and makes the
fault visible: one log line with the exception, and one increment of
``ratp_incident_events_total`` labelled with the component and the event.
It never raises, so adding it to a handler cannot change what the handler
decides.
"""

from __future__ import annotations

import logging
from typing import Any

from autonomous_trading_platform.observability.metric_labels import component_labels
from autonomous_trading_platform.observability.metrics import incident_events


def record_swallowed_fault(
    logger: logging.Logger,
    event: str,
    *,
    component: str,
    level: int = logging.WARNING,
    exc: BaseException | None = None,
    count: int = 1,
    **context: Any,
) -> None:
    """
    Log ``event`` and count it. Safe to call from any ``except`` block.

    Args:
        logger: the caller's logger, so the line carries the caller's name.
        event: stable dotted event name; also the counter's ``incident_type``.
        component: the counter's ``component`` label (e.g. "execution.reconciliation").
        level: log level; WARNING unless the caller says otherwise.
        exc: the caught exception, logged with its traceback when given.
        count: how many faults this call stands for (e.g. symbols skipped).
        context: extra fields for the log line. Never put secrets here.
    """
    try:
        extra = {"component": component, **context}
        if exc is not None:
            extra["error"] = str(exc)
            extra["error_type"] = type(exc).__name__
        logger.log(
            level,
            event,
            extra=extra,
            exc_info=(type(exc), exc, exc.__traceback__) if exc is not None else None,
        )
    except Exception:  # pragma: no cover - logging must not break the caller
        logging.getLogger(__name__).debug("swallowed_fault.log_failed", exc_info=True)

    try:
        if count > 0:
            incident_events.add(count, {**component_labels(component), "incident_type": event})
    except Exception:  # pragma: no cover - metrics must not break the caller
        logging.getLogger(__name__).debug("swallowed_fault.metric_failed", exc_info=True)
