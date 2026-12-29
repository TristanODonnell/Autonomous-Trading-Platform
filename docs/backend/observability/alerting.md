# Alerting and operator response

## Severity taxonomy

- `info`: informational operational events, expected state transitions, and successful recovery events.
- `warning`: degraded but recoverable runtime state, elevated latency, retry spikes, delayed ingestion, and stale jobs.
- `critical`: trading halt conditions, broker unavailability, reconciliation drift beyond critical thresholds, runtime cycle failures, freeze/kill-switch activation, and unrecoverable operational failures.

## Provisioning

Prometheus alert rules are provisioned from `infra/observability/prometheus/alerts/ratp-alerts.yaml`.
`docker-compose.yml` mounts that directory into the LGTM container at `/otel-lgtm/alerts`, and `infra/observability/prometheus-config.yaml` loads `/otel-lgtm/alerts/*.yaml`.

Alert rules use existing aggregate metrics only. They do not add `run_id`, `correlation_id`, `order_id`, or `symbol` as Prometheus labels.

## Routing (opt-in)

By default the rules route nowhere. `docker-compose.yml` starts no Alertmanager, the
Prometheus inside the LGTM container has no `alerting:` block and Grafana has no
provisioned contact point: a firing rule is visible in Grafana (Alerting, data
source-managed rules) and notifies nobody. That is the launch decision ("dashboard only
at launch; push channel later").

To send alerts somewhere:

1. Set `OWNER_ALERT_WEBHOOK_URL` in `.env`. It is the one value the routing needs and
   nothing in the repository supplies it.
2. `docker compose -f docker-compose.yml -f docker-compose.alerting.yml up -d alertmanager lgtm`

The overlay adds an `alertmanager` service (`prom/alertmanager`, not published on the
host) and mounts `infra/observability/prometheus-config.alerting.yaml` over the LGTM
container's Prometheus config, which is the base config plus
`alerting.alertmanagers -> alertmanager:9093`. Compose refuses to start the overlay while
`OWNER_ALERT_WEBHOOK_URL` is unset.

Routing lives in `infra/observability/alertmanager/alertmanager.yml`: every rule ends at
the one receiver `owner-contact-point`, grouped by `alertname` and `category`; `critical`
repeats hourly while firing, `warning` every 6 hours, anything else every 12; a firing
`critical` silences the `warning`s of the same category. The receiver is a generic
webhook (Alertmanager POSTs its JSON to the URL). For Slack, PagerDuty or email, replace
the receiver's `webhook_configs` block with that service's block and keep the name.

To check it after starting: `docker compose ... logs alertmanager` shows the config
loaded, and a rule that is firing in Grafana should arrive at the URL within a minute.
To stop routing, start the stack again without the overlay file.

## Operator response state

Operator alert state is persisted in `operational_alerts` and exposed through:

- `GET /api/v1/operations/alerts`
- `POST /api/v1/operations/alerts`
- `POST /api/v1/operations/alerts/{alert_id}/acknowledge`
- `POST /api/v1/operations/alerts/{alert_id}/resolve`
- `POST /api/v1/operations/alerts/{alert_id}/snooze`
- `POST /api/v1/operations/alerts/{alert_id}/unsnooze`
- `POST /api/v1/operations/alerts/{alert_id}/notes`

All operator actions generate audit events through the existing audit log infrastructure.

## Control linkage

Alert records can carry a `recommended_action` such as trading freeze, strategy pause, kill switch, or broker disablement. These recommendations are advisory unless an explicit operator-approved policy is added later. The API does not auto-trigger destructive controls.
