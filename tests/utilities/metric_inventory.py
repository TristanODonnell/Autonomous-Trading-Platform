"""Read the instruments declared in observability/metrics.py without importing it,
and name the Prometheus series each one becomes.

The naming rules below are the OpenTelemetry Collector ``prometheus`` exporter's
(``add_metric_suffixes`` on, as in infra/observability/otel-collector-config.yaml).
They were checked against the exporter itself: every instrument was emitted
through the SDK into collector 0.161.0 (the version docker-compose.yml pins) and
the scraped series names matched ``prometheus_series`` for all of them.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
METRICS_SOURCE = REPO_ROOT / "src/autonomous_trading_platform/observability/metrics.py"

HISTOGRAM = "histogram"
COUNTER = "counter"
UP_DOWN_COUNTER = "up_down_counter"
GAUGE = "gauge"

# How each constructor in metrics.py is exported.
_KIND_BY_FACTORY = {
    "create_histogram": HISTOGRAM,
    "create_counter": COUNTER,
    "create_up_down_counter": UP_DOWN_COUNTER,
    "create_observable_gauge": GAUGE,
    "_LastValueGauge": GAUGE,
}

_UNIT_SUFFIX = {"s": "seconds", "d": "days", "1": "", "": ""}
_PER_UNIT_SUFFIX = {"s": "second"}


@dataclass(frozen=True)
class DeclaredInstrument:
    kind: str
    name: str
    description: str
    unit: str
    lineno: int


def declared_instruments(source: Path = METRICS_SOURCE) -> list[DeclaredInstrument]:
    tree = ast.parse(source.read_text(encoding="utf-8"))
    declared = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        factory = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
        if factory not in _KIND_BY_FACTORY:
            continue
        keywords = {kw.arg: kw.value for kw in node.keywords}
        if "name" not in keywords:
            continue
        try:
            name = ast.literal_eval(keywords["name"])
        except ValueError:
            # A helper that forwards its own ``name`` argument, not a declaration.
            continue
        declared.append(
            DeclaredInstrument(
                kind=_KIND_BY_FACTORY[factory],
                name=name,
                description=ast.literal_eval(keywords["description"])
                if "description" in keywords
                else "",
                unit=ast.literal_eval(keywords["unit"]) if "unit" in keywords else "",
                lineno=node.lineno,
            )
        )
    return sorted(declared, key=lambda instrument: instrument.lineno)


def prometheus_base_name(instrument: DeclaredInstrument) -> str:
    """The metric family name the collector exposes for one instrument."""
    tokens = instrument.name.split("_")
    main_unit, _, per_unit = instrument.unit.partition("/")
    if main_unit and "{" not in main_unit:
        suffix = _UNIT_SUFFIX.get(main_unit, main_unit)
        if suffix and suffix not in tokens:
            tokens.append(suffix)
    if per_unit and "{" not in per_unit:
        tokens += ["per", _PER_UNIT_SUFFIX.get(per_unit, per_unit)]
    if instrument.kind == COUNTER and tokens[-1] != "total":
        tokens.append("total")
    if instrument.kind == GAUGE and instrument.unit == "1":
        # Gauges only: an up-down counter with unit "1" keeps its bare name.
        tokens.append("ratio")
    return "_".join(tokens)


def prometheus_series(instrument: DeclaredInstrument) -> set[str]:
    base = prometheus_base_name(instrument)
    if instrument.kind == HISTOGRAM:
        return {f"{base}_bucket", f"{base}_sum", f"{base}_count"}
    return {base}


def exported_series(source: Path = METRICS_SOURCE) -> dict[str, DeclaredInstrument]:
    """Every Prometheus series name the platform can export, mapped to its instrument."""
    series: dict[str, DeclaredInstrument] = {}
    for instrument in declared_instruments(source):
        for name in prometheus_series(instrument):
            series[name] = instrument
    return series
