"""Every Grafana dashboard JSON must load, and its queries must use the forms
that were checked against a real collector and a real Loki.

The mistakes this file exists to keep out ([1.8 #1], [1.8 #8], [1.8 #4]):

- a dashboard under ``provisioning/`` (Grafana serves ``dashboards/`` only), or
  one that names its datasource through an import variable such as
  ``${DS_PROMETHEUS}``, which file provisioning never resolves;
- a Loki query that parses the log body as JSON or looks for the correlation id
  in the log line (it is structured metadata), or that uses the empty ``{}``
  stream selector, which Loki rejects;
- a Prometheus query that reads a series the platform does not export.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

import pytest
import yaml

from tests.utilities.metric_inventory import COUNTER, HISTOGRAM, exported_series

REPO_ROOT = Path(__file__).resolve().parents[2]
GRAFANA_DIR = REPO_ROOT / "infra/observability/grafana"
DASHBOARD_DIR = GRAFANA_DIR / "dashboards"
DATASOURCES_YAML = GRAFANA_DIR / "provisioning/datasources/datasources.yaml"

LOKI_STREAM_SELECTOR = '{service_name=~".+"}'
# Drill-down links carry one id, so they match it exactly.
LOKI_LINK_QUERY = LOKI_STREAM_SELECTOR + ' | correlation_id="${correlation_id}"'
# Log panels show every line for the component while the textbox is empty and
# narrow to one id once it is filled in.
LOKI_PANEL_CORRELATION_FILTER = '| correlation_id=~".*$correlation_id.*"'
LOKI_PANEL_QUERY_RE = re.compile(
    r"^"
    + re.escape(LOKI_STREAM_SELECTOR)
    + r' \| component=~?"[^"]+" '
    + re.escape(LOKI_PANEL_CORRELATION_FILTER)
    + r"$"
)

ALL_DASHBOARD_FILES = sorted(GRAFANA_DIR.rglob("*.json"))


def _dashboard_id(path: Path) -> str:
    return str(path.relative_to(GRAFANA_DIR))


def _load(path: Path) -> dict:
    dashboard: dict = json.loads(path.read_text(encoding="utf-8"))
    return dashboard


def _walk(node: object) -> Iterator[dict]:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _provisioned_datasources() -> dict[str, str]:
    config = yaml.safe_load(DATASOURCES_YAML.read_text(encoding="utf-8"))
    return {datasource["uid"]: datasource["type"] for datasource in config["datasources"]}


def _targets(dashboard: dict, datasource_type: str) -> Iterator[tuple[str, dict]]:
    for panel in _walk(dashboard.get("panels", [])):
        for target in panel.get("targets", []) if isinstance(panel.get("targets"), list) else []:
            datasource = target.get("datasource") or panel.get("datasource") or {}
            if isinstance(datasource, dict) and datasource.get("type") == datasource_type:
                yield panel.get("title", "?"), target


def _explore_links(dashboard: dict) -> Iterator[str]:
    for node in _walk(dashboard):
        url = node.get("url")
        if isinstance(url, str) and url.startswith("/explore?"):
            yield url


def _explore_left_param(url: str) -> dict:
    """Decode ``left=`` the way Grafana does: ``+`` is a space, then percent-decoding."""
    query_string = url.split("?", 1)[1]
    assert query_string.startswith("left="), url
    raw = query_string[len("left=") :]
    left: dict = json.loads(unquote(raw.replace("+", "%20")))
    return left


def test_there_are_dashboards_to_check() -> None:
    assert len(ALL_DASHBOARD_FILES) >= 11


@pytest.mark.parametrize("path", ALL_DASHBOARD_FILES, ids=_dashboard_id)
def test_dashboard_parses_and_sits_where_grafana_serves_it(path: Path) -> None:
    dashboard = _load(path)

    assert path.parent == DASHBOARD_DIR, (
        f"{_dashboard_id(path)}: Grafana serves infra/observability/grafana/dashboards only "
        "(docker-compose mounts it at /var/lib/grafana/dashboards); "
        "provisioning/dashboards holds the provider YAML, not dashboards"
    )
    assert dashboard["uid"].startswith("ratp-")
    assert dashboard["title"]
    assert dashboard["panels"]


@pytest.mark.parametrize("path", ALL_DASHBOARD_FILES, ids=_dashboard_id)
def test_dashboard_names_provisioned_datasources_directly(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    dashboard = json.loads(text)
    provisioned = _provisioned_datasources()

    # "__inputs" and ${DS_*} only resolve in the UI's import dialog.
    assert "__inputs" not in dashboard
    assert "${DS_" not in text and "$DS_" not in text
    assert not [
        variable["name"]
        for variable in dashboard.get("templating", {}).get("list", [])
        if variable.get("type") == "datasource"
    ], "datasource variables are not used: name the provisioned uid"

    seen = 0
    for node in _walk(dashboard):
        if "datasource" not in node or node["datasource"] is None:
            continue
        datasource = node["datasource"]
        assert isinstance(datasource, dict), (_dashboard_id(path), datasource)
        uid, ds_type = datasource.get("uid"), datasource.get("type")
        if (uid, ds_type) == ("-- Grafana --", "grafana"):
            continue
        assert uid in provisioned, (_dashboard_id(path), datasource)
        assert provisioned[uid] == ds_type, (_dashboard_id(path), datasource)
        seen += 1
    assert seen > 0


@pytest.mark.parametrize("path", ALL_DASHBOARD_FILES, ids=_dashboard_id)
def test_loki_panel_queries_filter_structured_metadata(path: Path) -> None:
    for title, target in _targets(_load(path), "loki"):
        expr = target["expr"]
        where = (_dashboard_id(path), title, expr)

        assert expr.startswith(LOKI_STREAM_SELECTOR), where
        assert "| json" not in expr, where
        assert "|~" not in expr and "|=" not in expr, where
        assert LOKI_PANEL_QUERY_RE.match(expr), where


@pytest.mark.parametrize("path", ALL_DASHBOARD_FILES, ids=_dashboard_id)
def test_loki_explore_links_use_the_fixed_query(path: Path) -> None:
    loki_links = 0
    for url in _explore_links(_load(path)):
        left = _explore_left_param(url)
        if left["datasource"].lower() != "loki":
            continue
        loki_links += 1
        assert [query["expr"] for query in left["queries"]] == [LOKI_LINK_QUERY], (
            _dashboard_id(path),
            url,
        )
        # A raw "+" in the URL reaches Loki as a space: {service_name=~". "}.
        assert "+" not in url, (_dashboard_id(path), url)

    if any(link.get("title", "").startswith("Loki") for link in _load(path).get("links", [])):
        assert loki_links > 0


def test_generator_emits_the_same_loki_link() -> None:
    """make_dashboards.py rewrites three of the dashboards; it must not put the old link back."""
    source = (GRAFANA_DIR / "make_dashboards.py").read_text(encoding="utf-8")

    assert "| json" not in source
    assert '"expr":"{}' not in source


# --------------------------------------------------------------- Prometheus

ALERT_RULES = REPO_ROOT / "infra/observability/prometheus/alerts/ratp-alerts.yaml"

_QUOTED_RE = re.compile(r'"(?:[^"\\]|\\.)*"')
_RATP_SERIES_RE = re.compile(r"\bratp_[a-zA-Z0-9_]+")
_RATE_OF_RE = re.compile(r"\b(?:rate|irate|increase)\(\s*(ratp_[a-zA-Z0-9_]+)")
_QUANTILE_OF_RE = re.compile(
    r"histogram_quantile\(\s*[0-9.]+\s*,\s*sum by \(([^)]*)\) \(rate\((ratp_[a-zA-Z0-9_]+)"
)


def _prometheus_expressions() -> list[tuple[str, str]]:
    """(where, PromQL) for every dashboard target, dashboard variable and alert rule."""
    expressions = []
    for path in ALL_DASHBOARD_FILES:
        dashboard = _load(path)
        for title, target in _targets(dashboard, "prometheus"):
            expressions.append((f"{_dashboard_id(path)} / {title}", target["expr"]))
        for variable in dashboard.get("templating", {}).get("list", []):
            datasource = variable.get("datasource") or {}
            if isinstance(datasource, dict) and datasource.get("type") == "prometheus":
                expressions.append(
                    (f"{_dashboard_id(path)} / ${variable['name']}", str(variable["query"]))
                )
    rules = yaml.safe_load(ALERT_RULES.read_text(encoding="utf-8"))
    for group in rules["groups"]:
        for rule in group["rules"]:
            expressions.append((f"alert {rule['alert']}", rule["expr"]))
    return expressions


def test_there_are_prometheus_expressions_to_check() -> None:
    expressions = _prometheus_expressions()

    assert len([where for where, _ in expressions if where.startswith("alert ")]) >= 10
    assert len(expressions) >= 80


def test_every_ratp_series_a_panel_or_alert_reads_is_exported() -> None:
    """A query on a series that does not exist is an empty panel, or an alert that never fires.

    The names follow the collector's rules (unit suffixes included), so
    ``ratp_cash_drift_amount`` with unit USD is ``ratp_cash_drift_amount_USD_bucket``,
    and a histogram turned into a gauge loses its ``_bucket`` series.
    """
    exported = exported_series()

    unknown = sorted(
        (where, name)
        for where, expr in _prometheus_expressions()
        for name in _RATP_SERIES_RE.findall(_QUOTED_RE.sub('""', expr))
        if name not in exported
    )

    assert unknown == []


def test_rates_are_taken_of_counters_and_histograms_only() -> None:
    exported = exported_series()

    wrong = sorted(
        (where, name, exported[name].kind)
        for where, expr in _prometheus_expressions()
        for name in _RATE_OF_RE.findall(expr)
        if name in exported and exported[name].kind not in (COUNTER, HISTOGRAM)
    )

    assert wrong == []


def test_quantiles_read_histogram_buckets_grouped_by_le() -> None:
    exported = exported_series()
    quantiles = 0

    for where, expr in _prometheus_expressions():
        if "histogram_quantile" not in expr:
            continue
        matches = _QUANTILE_OF_RE.findall(expr)
        assert matches, (where, expr)
        for by_labels, series in matches:
            quantiles += 1
            assert series.endswith("_bucket"), (where, series)
            assert series in exported and exported[series].kind == HISTOGRAM, (where, series)
            assert "le" in [label.strip() for label in by_labels.split(",")], (where, expr)

    assert quantiles >= 20
