from __future__ import annotations

import atexit
import logging
import os
import socket
from collections.abc import Sequence

from opentelemetry import metrics, trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import Histogram, MeterProvider
from opentelemetry.sdk.metrics.export import MetricReader, PeriodicExportingMetricReader
from opentelemetry.sdk.metrics.view import ExplicitBucketHistogramAggregation, View
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

logger = logging.getLogger(__name__)


def resolve_logging_handler() -> type[logging.Handler] | None:
    """The handler that turns stdlib log records into OTLP logs, wherever this
    OpenTelemetry keeps it.

    Up to 1.45 it is ``opentelemetry.sdk._logs.LoggingHandler`` (the boxes run
    the pinned 1.41.0). 1.46 removed it from the SDK and ships it in the
    separate ``opentelemetry-instrumentation-logging`` package. Returns None
    when neither is there: this module must still import, because nearly
    everything imports it, and a missing handler only costs the log export.
    """
    handler: type[logging.Handler] | None = None
    try:
        from opentelemetry.sdk._logs import LoggingHandler as sdk_handler

        handler = sdk_handler
    except ImportError:
        try:
            from opentelemetry.instrumentation.logging.handler import (
                LoggingHandler as instrumentation_handler,
            )

            handler = instrumentation_handler
        except ImportError:
            pass
    return handler


LoggingHandler = resolve_logging_handler()


def attach_log_export(
    logger_provider: object,
    handler_class: type[logging.Handler] | None,
    *,
    target: logging.Logger | None = None,
) -> bool:
    """Send ``target``'s records (the root logger's by default) to ``logger_provider``.

    Returns False, with a warning, when this OpenTelemetry has no logging
    handler: traces and metrics still export, logs do not reach Loki.
    """
    target = target if target is not None else logging.getLogger()
    if handler_class is None:
        logger.warning(
            "otel_log_export_disabled: no LoggingHandler in this OpenTelemetry install; "
            "logs will not reach Loki. OpenTelemetry 1.46+ needs the "
            "opentelemetry-instrumentation-logging package."
        )
        return False
    if not any(isinstance(h, handler_class) for h in target.handlers):
        # Both homes of the handler take (level, logger_provider).
        target.addHandler(handler_class(level=logging.INFO, logger_provider=logger_provider))  # type: ignore[call-arg]
    return True


# Every duration in observability/metrics.py is recorded in seconds with unit="s".
# The SDK's default histogram boundaries (0, 5, 10, 25 ... 10000) are sized for
# milliseconds: a 200 ms broker call landed in (0, 5] and p95 read about 4.75 s
# whatever the real latency was. The first eleven boundaries are the usual
# second-scale latency set; the tail keeps cycle, job and research-stage
# durations (minutes to hours) out of the +Inf bucket, where a quantile would
# read a flat 10 s.
SECONDS_UNIT = "s"
SECONDS_HISTOGRAM_BOUNDARIES: tuple[float, ...] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1,
    2.5,
    5,
    10,
    30,
    60,
    120,
    300,
    600,
    1800,
    3600,
    7200,
)


def metric_views() -> list[View]:
    """Views applied to every MeterProvider this platform builds.

    Selects on the instrument unit, not the name, so histograms of dollars,
    counts and ratios keep the default boundaries.
    """
    return [
        View(
            instrument_type=Histogram,
            instrument_unit=SECONDS_UNIT,
            aggregation=ExplicitBucketHistogramAggregation(boundaries=SECONDS_HISTOGRAM_BOUNDARIES),
        )
    ]


def build_meter_provider(
    resource: Resource, metric_readers: Sequence[MetricReader]
) -> MeterProvider:
    return MeterProvider(
        resource=resource,
        metric_readers=list(metric_readers),
        views=metric_views(),
    )


def setup_telemetry(service_name: str) -> None:
    grpc_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317")
    http_logs_endpoint = os.getenv(
        "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT",
        "http://localhost:4318/v1/logs",
    )

    # OTEL_SERVICE_NAME lets one image run as ratp-api / ratp-scheduler / ratp-worker
    # (set per service in docker-compose.yml); HOST_NAME is the box, not the container.
    resource = Resource.create(
        {
            "service.name": os.getenv("OTEL_SERVICE_NAME") or service_name,
            "service.namespace": "autonomous_trading_platform",
            "deployment.environment": os.getenv("APP_ENV", "dev"),
            "host.name": os.getenv("HOST_NAME") or socket.gethostname(),
        }
    )

    # Traces
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=grpc_endpoint, insecure=True))
    )
    trace.set_tracer_provider(tracer_provider)

    # Metrics
    metric_reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=grpc_endpoint, insecure=True),
        export_interval_millis=5000,
    )
    meter_provider = build_meter_provider(resource, [metric_reader])
    metrics.set_meter_provider(meter_provider)

    # Logs
    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(endpoint=http_logs_endpoint))
    )
    set_logger_provider(logger_provider)

    attach_log_export(logger_provider, LoggingHandler)

    # Short-lived CLI/backtest processes can exit before the batch processors'
    # background threads get a scheduled export cycle — flush explicitly on exit
    # so traces/metrics/logs from the process's final seconds aren't dropped.
    atexit.register(tracer_provider.shutdown)
    atexit.register(meter_provider.shutdown)
    atexit.register(logger_provider.shutdown)
