"""
[8.8 #3] The 18 alert rules have somewhere to go, once the owner names it.

Found: Prometheus (inside the LGTM container) loads the rules and had no
``alerting:`` block, there is no Alertmanager service and Grafana has no
provisioned contact point, so a firing alert notified nobody.

The routing is an opt-in overlay (``docker-compose.alerting.yml``): the pre-launch
plan launches "dashboard only", so the base deployment must stay as it is. The
overlay's only owner-supplied value is ``OWNER_ALERT_WEBHOOK_URL``; no address is
committed.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ALERT_RULES = Path("infra/observability/prometheus/alerts/ratp-alerts.yaml")
PROM_CONFIG = Path("infra/observability/prometheus-config.yaml")
PROM_ALERTING_CONFIG = Path("infra/observability/prometheus-config.alerting.yaml")
ALERTMANAGER_CONFIG = Path("infra/observability/alertmanager/alertmanager.yml")
BASE_COMPOSE = Path("docker-compose.yml")
ALERTING_COMPOSE = Path("docker-compose.alerting.yml")
ENV_EXAMPLE = Path(".env.example")

OWNER_SETTING = "OWNER_ALERT_WEBHOOK_URL"
CONTACT_FILE = f"/etc/alertmanager/contact/{OWNER_SETTING}"


def _load(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _rules() -> list[dict]:
    return [rule for group in _load(ALERT_RULES)["groups"] for rule in group["rules"]]


def _matches(matchers: list[str], labels: dict[str, str]) -> bool:
    for matcher in matchers:
        found = re.fullmatch(r'\s*(\w+)\s*=\s*"([^"]*)"\s*', matcher)
        assert found, f"only plain equality matchers are understood here: {matcher!r}"
        if labels.get(found.group(1)) != found.group(2):
            return False
    return True


def _receiver_for(route: dict, labels: dict[str, str]) -> str:
    for child in route.get("routes", []):
        if _matches(child.get("matchers", []), labels):
            inherited = {**child, "receiver": child.get("receiver", route["receiver"])}
            return _receiver_for(inherited, labels)
    return str(route["receiver"])


def _uncommented(path: Path) -> str:
    return "\n".join(
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    )


def test_every_alert_rule_reaches_a_receiver_that_notifies_the_owner() -> None:
    config = _load(ALERTMANAGER_CONFIG)
    receivers = {receiver["name"]: receiver for receiver in config["receivers"]}
    rules = _rules()

    assert len(rules) == 18
    for rule in rules:
        receiver = receivers[_receiver_for(config["route"], rule["labels"])]
        notifiers = [key for key in receiver if key.endswith("_configs") and receiver[key]]
        assert notifiers, f"{rule['alert']} is routed to a receiver that notifies nobody"


def test_critical_alerts_repeat_more_often_than_the_rest() -> None:
    route = _load(ALERTMANAGER_CONFIG)["route"]
    critical = next(
        child for child in route["routes"] if 'severity = "critical"' in child["matchers"]
    )

    assert critical["repeat_interval"] == "1h"
    assert route["repeat_interval"] == "12h"


def test_the_contact_point_is_the_owners_setting_and_no_address_is_committed() -> None:
    config = _load(ALERTMANAGER_CONFIG)
    (receiver,) = config["receivers"]

    assert receiver["name"] == "owner-contact-point"
    assert receiver["webhook_configs"] == [{"url_file": CONTACT_FILE, "send_resolved": True}]
    for path in (ALERTMANAGER_CONFIG, ALERTING_COMPOSE, PROM_ALERTING_CONFIG):
        text = _uncommented(path)
        assert not re.search(r"https?://", text), f"{path} carries a hard-coded address"
        assert "@" not in text, f"{path} carries what looks like an address"


def test_the_overlay_refuses_to_start_without_the_owners_setting() -> None:
    alertmanager = _load(ALERTING_COMPOSE)["services"]["alertmanager"]

    required = "${" + OWNER_SETTING + ":?"
    assert alertmanager["environment"][OWNER_SETTING].startswith(required)
    entrypoint = " ".join(alertmanager["entrypoint"])
    assert OWNER_SETTING in entrypoint
    assert CONTACT_FILE in entrypoint
    assert "--config.file=/etc/alertmanager/alertmanager.yml" in entrypoint
    assert any(
        volume.startswith("./infra/observability/alertmanager/alertmanager.yml:")
        for volume in alertmanager["volumes"]
    )
    assert "ports" not in alertmanager, "Alertmanager must not be published on the host"
    assert f"# {OWNER_SETTING}=" in ENV_EXAMPLE.read_text(encoding="utf-8")


def test_the_overlay_points_prometheus_at_alertmanager() -> None:
    overlay = _load(ALERTING_COMPOSE)
    alerting = _load(PROM_ALERTING_CONFIG)

    assert overlay["services"]["lgtm"]["volumes"] == [
        "./infra/observability/prometheus-config.alerting.yaml:/otel-lgtm/prometheus.yaml:ro"
    ]
    assert alerting["alerting"] == {
        "alertmanagers": [{"static_configs": [{"targets": ["alertmanager:9093"]}]}]
    }
    # Same Prometheus otherwise: the two files may not drift apart.
    without_alerting = {key: value for key, value in alerting.items() if key != "alerting"}
    assert without_alerting == _load(PROM_CONFIG)


def test_the_base_deployment_is_unchanged_dashboard_only() -> None:
    """Routing is opt-in: docker-compose.yml alone starts no Alertmanager."""
    base = _load(BASE_COMPOSE)

    assert "alertmanager" not in base["services"]
    assert "alerting" not in _load(PROM_CONFIG)
    assert (
        "./infra/observability/prometheus-config.yaml:/otel-lgtm/prometheus.yaml:ro"
        in base["services"]["lgtm"]["volumes"]
    )
