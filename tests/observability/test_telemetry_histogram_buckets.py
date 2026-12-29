"""[1.8 #7] Histograms recorded in seconds must get second-scale buckets.

The OpenTelemetry default boundaries (0, 5, 10, 25 ... 10000) are sized for
milliseconds. Every latency this platform records is in seconds, so a 200 ms
broker call landed in the first (0, 5] bucket and ``histogram_quantile(0.95)``
interpolated to about 4.75 s whatever the real latency was.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.resources import Resource

from autonomous_trading_platform.observability import telemetry

METRICS_SOURCE = Path("src/autonomous_trading_platform/observability/metrics.py")

BACKLOG_BOUNDARIES = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)
OTEL_DEFAULT_BOUNDARIES = (0, 5, 10, 25, 50, 75, 100, 250, 500, 750, 1000, 2500, 5000, 7500, 10000)


def _collect(reader: InMemoryMetricReader) -> dict[str, Any]:
    data = reader.get_metrics_data()
    points: dict[str, Any] = {}
    for resource_metrics in data.resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                points[metric.name] = metric.data.data_points[0]
    return points


@pytest.fixture
def provider_and_reader():
    reader = InMemoryMetricReader()
    provider = telemetry.build_meter_provider(Resource.create({}), [reader])
    yield provider, reader
    provider.shutdown()


def test_seconds_histogram_is_exported_with_second_scale_boundaries(provider_and_reader) -> None:
    provider, reader = provider_and_reader
    histogram = provider.get_meter("test").create_histogram(
        "ratp_broker_api_latency_seconds", unit="s"
    )
    histogram.record(0.2)

    point = _collect(reader)["ratp_broker_api_latency_seconds"]

    assert tuple(point.explicit_bounds[: len(BACKLOG_BOUNDARIES)]) == BACKLOG_BOUNDARIES
    assert tuple(point.explicit_bounds) == telemetry.SECONDS_HISTOGRAM_BOUNDARIES
    # 0.2 s falls in (0.1, 0.25], not in a bucket that tops out at 5 s.
    bucket_index = point.bucket_counts.index(1)
    assert point.explicit_bounds[bucket_index - 1] == 0.1
    assert point.explicit_bounds[bucket_index] == 0.25


def test_boundaries_are_sorted_and_extend_past_ten_seconds_for_long_jobs() -> None:
    boundaries = telemetry.SECONDS_HISTOGRAM_BOUNDARIES

    assert list(boundaries) == sorted(set(boundaries))
    assert boundaries[: len(BACKLOG_BOUNDARIES)] == BACKLOG_BOUNDARIES
    # Cycle, job and research-stage durations run for minutes to hours; with a
    # 10 s top boundary their p95 would read a flat 10 s.
    assert boundaries[-1] >= 3600


def test_long_duration_lands_in_a_finite_bucket(provider_and_reader) -> None:
    provider, reader = provider_and_reader
    histogram = provider.get_meter("test").create_histogram(
        "ratp_trading_cycle_duration_seconds", unit="s"
    )
    histogram.record(45.0)

    point = _collect(reader)["ratp_trading_cycle_duration_seconds"]

    bucket_index = point.bucket_counts.index(1)
    assert bucket_index < len(point.explicit_bounds), "45 s fell into the +Inf bucket"
    assert point.explicit_bounds[bucket_index - 1] < 45.0 <= point.explicit_bounds[bucket_index]


def test_non_seconds_histogram_keeps_the_default_boundaries(provider_and_reader) -> None:
    """Dollar drift and count histograms are not durations: leave them alone.

    The drift alerts compare a quantile of ``ratp_cash_drift_amount`` with 100
    USD, which a 10 s ceiling would make unreachable.
    """
    provider, reader = provider_and_reader
    histogram = provider.get_meter("test").create_histogram("ratp_cash_drift_amount", unit="USD")
    histogram.record(150.0)

    point = _collect(reader)["ratp_cash_drift_amount"]

    assert tuple(point.explicit_bounds) == OTEL_DEFAULT_BOUNDARIES


def _declared_histograms() -> list[tuple[str, str | None]]:
    tree = ast.parse(METRICS_SOURCE.read_text(encoding="utf-8"))
    declared = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if getattr(node.func, "attr", None) != "create_histogram":
            continue
        keywords = {kw.arg: kw.value for kw in node.keywords}
        name = ast.literal_eval(keywords["name"])
        unit = ast.literal_eval(keywords["unit"]) if "unit" in keywords else None
        declared.append((name, unit))
    return declared


def test_every_seconds_histogram_declares_the_unit_the_view_matches_on() -> None:
    """The View selects on ``unit="s"``; a ``*_seconds`` histogram with another
    unit would silently fall back to the millisecond-sized defaults."""
    declared = _declared_histograms()
    assert len(declared) > 50

    wrong = [
        (name, unit)
        for name, unit in declared
        if name.endswith("_seconds") != (unit == telemetry.SECONDS_UNIT)
    ]

    assert wrong == []
