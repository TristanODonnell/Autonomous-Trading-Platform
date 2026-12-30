# Alerting and operator response

## Severity taxonomy

- `info`: informational operational events, expected state transitions, and successful recovery events.
- `warning`: degraded but recoverable runtime state, elevated latency, retry spikes, delayed ingestion, and stale jobs.
- `critical`: trading halt conditions, broker unavailability, reconciliation drift beyond critical thresholds, runtime cycle failures, freeze/kill-switch activation, and unrecoverable operational failures.

## Provisioning

Prometheus alert rules are provisioned from `infra/observability/prometheus/alerts/ratp-alerts.yaml`.
`docker-compose.yml` mounts that directory into the LGTM container at `/otel-lgtm/alerts`, and `infra/observability/prometheus-config.yaml` loads `/otel-lgtm/alerts/*.yaml`.

Alert rules use existing aggregate metrics only. They do not add `run_id`, `correlation_id`, `order_id`, or `symbol` as Prometheus labels.

## Caught faults (`ratp_incident_events_total`)

Code on the money path that catches a fault and carries on with a fallback calls
`observability/swallowed_faults.record_swallowed_fault`. It writes one log line (the
event name, with the exception) and adds one to `ratp_incident_events_total` with the
labels `component` and `incident_type` (the same event name). The fallback itself does
not change: a gate that read "closed" still reads "closed".

| `incident_type` | What happened | What the code did |
|---|---|---|
| `reconciliation.broker_account_fetch_failed`, `..._open_orders_fetch_failed`, `..._positions_fetch_failed` | The nightly broker reconciliation could not read the broker | The checks that needed it are recorded as FAILED and the report is FAILED |
| `live_trading_gate.check_errored_gate_closed` | A live gate could not be read (an error, not a refusal) | The gate reads closed |
| `risk_state_reader.broker_positions_unavailable` | Pre-trade caps could not read live positions | The caps use the ledger view, one tick old |
| `risk_state_reader.position_without_market_value` | A held position has no market value and no price, but has a cost | The exposure caps count it at cost |
| `risk_state_reader.position_exposure_unknown`, `pre_trade_risk.order_blocked_exposure_unknown` | A held position has no market value, no price and no cost | Orders that add exposure are refused until it has a price; orders that reduce a held position pass |
| `pre_trade_risk.percent_cap_no_equity_order_blocked` | A percent-of-equity cap (per symbol or per sector) is set and equity is zero or missing | An order that adds exposure is refused; one that reduces a held position passes |
| `pre_trade_risk.sector_cap_configured_not_enforced` | A sector cap is configured and the safety context was built without a sector map (the platform has no sector data source yet) | Orders that add exposure are refused until the cap is unset or a sector map is supplied; with `UNKNOWN_SECTOR_POLICY=warn_allow` they are let through |
| `portfolio_drawdown_governance.broker_equity_unavailable`, `..._unusable` | The drawdown breaker could not read a usable equity from the broker | The trading cycle (or the rebalance) is skipped for that run; the ledger is not measured in the account's place |
| `order_intent.skipped_missing_price` | An order (an exit included) had no price | The order is dropped for this bar |
| `corporate_actions.price_fetch_failed` | Prices for due corporate actions could not be fetched | The actions are applied without those prices |
| `stream_service.on_event_error` | A broker stream event could not be applied | The polling reconciliation books it later |
| `fill_quality.adverse_threshold_unreadable` | A stored adverse-fill threshold is not a number | The 10 bps fallback is used |
| `strategy_evaluation.symbols_skipped_no_context` | Names in the universe had no bars to evaluate | No signal for them this bar (logged at INFO, not alerted on) |

The rule `RATPSwallowedFaultsSustained` (warning) fires when any type except the last
keeps occurring for 15 minutes. To read the cause, search the logs for the `incident_type`.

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
