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
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import Histogram, MeterProvider
from opentelemetry.sdk.metrics.export import MetricReader, PeriodicExportingMetricReader
from opentelemetry.sdk.metrics.view import ExplicitBucketHistogramAggregation, View
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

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

    root_logger = logging.getLogger()
    if not any(isinstance(h, LoggingHandler) for h in root_logger.handlers):
        root_logger.addHandler(LoggingHandler(level=logging.INFO, logger_provider=logger_provider))

    # Short-lived CLI/backtest processes can exit before the batch processors'
    # background threads get a scheduled export cycle — flush explicitly on exit
    # so traces/metrics/logs from the process's final seconds aren't dropped.
    atexit.register(tracer_provider.shutdown)
    atexit.register(meter_provider.shutdown)
    atexit.register(logger_provider.shutdown)
