"""[1.8 #4, 7.10 #9] State is exported as a gauge, not as a histogram.

A histogram of "paused or not" exports bucket counts: how many evaluations saw
a value at or below each boundary since the process started. The current
value cannot be read from that, and with the default boundaries a peak equity
above 10,000 USD only ever landed in +Inf.
"""

from __future__ import annotations

import pytest
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from autonomous_trading_platform.observability import metrics as ratp_metrics
from tests.utilities.metric_inventory import (
    GAUGE,
    declared_instruments,
    prometheus_series,
)

STATE_METRICS = (
    "ratp_portfolio_governance_paused",
    "ratp_portfolio_peak_equity",
    "ratp_drawdown_governance_state",
    "ratp_research_stage_survivors_entered",
    "ratp_research_stage_survivors_passed",
)


def _points(reader: InMemoryMetricReader, name: str) -> dict[tuple, float]:
    data = reader.get_metrics_data()
    if data is None:
        return {}
    for resource_metrics in data.resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                if metric.name == name:
                    assert type(metric.data).__name__ == "Gauge"
                    return {
                        tuple(sorted(point.attributes.items())): point.value
                        for point in metric.data.data_points
                    }
    return {}


@pytest.fixture
def meter_and_reader():
    reader = InMemoryMetricReader()
    provider = MeterProvider(metric_readers=[reader])
    yield provider.get_meter("test"), reader
    provider.shutdown()


def test_state_metrics_are_declared_as_gauges() -> None:
    kinds = {instrument.name: instrument.kind for instrument in declared_instruments()}

    assert {name: kinds[name] for name in STATE_METRICS} == dict.fromkeys(STATE_METRICS, GAUGE)


def test_state_metrics_keep_a_plain_prometheus_name() -> None:
    """Unit "1" on a gauge is exported with a _ratio suffix; these must not get one."""
    by_name = {instrument.name: instrument for instrument in declared_instruments()}

    assert {name: sorted(prometheus_series(by_name[name])) for name in STATE_METRICS} == {
        "ratp_portfolio_governance_paused": ["ratp_portfolio_governance_paused"],
        "ratp_portfolio_peak_equity": ["ratp_portfolio_peak_equity_USD"],
        "ratp_drawdown_governance_state": ["ratp_drawdown_governance_state"],
        "ratp_research_stage_survivors_entered": ["ratp_research_stage_survivors_entered"],
        "ratp_research_stage_survivors_passed": ["ratp_research_stage_survivors_passed"],
    }


def test_no_gauge_declares_unit_one() -> None:
    assert [
        instrument.name
        for instrument in declared_instruments()
        if instrument.kind == GAUGE and instrument.unit == "1"
    ] == []


def test_gauge_reports_nothing_until_a_value_is_set(meter_and_reader) -> None:
    meter, reader = meter_and_reader
    ratp_metrics.LastValueGauge(name="g", description="d", unit="", owner=meter)

    assert _points(reader, "g") == {}


def test_gauge_keeps_reporting_the_last_value_on_every_collection(meter_and_reader) -> None:
    """The scrape between two evaluations must still see the state."""
    meter, reader = meter_and_reader
    gauge = ratp_metrics.LastValueGauge(name="g", description="d", unit="", owner=meter)

    gauge.set(1.0)

    assert _points(reader, "g") == {(): 1.0}
    assert _points(reader, "g") == {(): 1.0}

    gauge.set(0.0)

    assert _points(reader, "g") == {(): 0.0}
    assert gauge.current() == 0.0


def test_gauge_keeps_one_value_per_attribute_set(meter_and_reader) -> None:
    meter, reader = meter_and_reader
    gauge = ratp_metrics.LastValueGauge(name="g", description="d", unit="", owner=meter)

    gauge.set(1, {"strategy_id": "a"})
    gauge.set(4, {"strategy_id": "b"})
    gauge.set(0, {"strategy_id": "a"})

    assert _points(reader, "g") == {
        (("strategy_id", "a"),): 0,
        (("strategy_id", "b"),): 4,
    }
    assert gauge.current({"strategy_id": "b"}) == 4
    assert gauge.current({"strategy_id": "missing"}) is None
