from __future__ import annotations

import json
from urllib.parse import quote

# Datasource uids from infra/observability/grafana/provisioning/datasources/datasources.yaml
_TEMPO_DATASOURCE_UID = "tempo"
_LOKI_DATASOURCE_UID = "loki"

# Logs reach Loki over OTLP: service.name is a stream label, correlation_id is
# structured metadata. It is filtered after a stream selector, never used as one.
_LOKI_STREAM_SELECTOR = '{service_name=~".+"}'


def _quoted(value: str) -> str:
    """A double-quoted LogQL / TraceQL string literal."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _explore_link(datasource_uid: str, query: dict[str, str]) -> str:
    # The whole state is percent-encoded as one JSON document: Grafana reads a
    # raw "+" as a space, and a raw quote inside the query would end the JSON
    # string early.
    left = json.dumps({"datasource": datasource_uid, "queries": [query]}, separators=(",", ":"))
    return f"/explore?left={quote(left, safe='')}"


def tempo_link(correlation_id: str | None) -> str | None:
    if not correlation_id:
        return None
    return _explore_link(
        _TEMPO_DATASOURCE_UID,
        {"query": f"{{ratp.correlation_id={_quoted(correlation_id)}}}"},
    )


def loki_link(correlation_id: str | None) -> str | None:
    if not correlation_id:
        return None
    return _explore_link(
        _LOKI_DATASOURCE_UID,
        {"expr": f"{_LOKI_STREAM_SELECTOR} | correlation_id={_quoted(correlation_id)}"},
    )
