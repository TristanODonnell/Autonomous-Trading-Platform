"""[1.8 #9] The Loki and Tempo drill-down links returned by the runtime API."""

from __future__ import annotations

import json
from urllib.parse import unquote

from autonomous_trading_platform.observability.correlation_links import loki_link, tempo_link


def _left(url: str | None) -> dict:
    """Decode ``left=`` the way Grafana does: ``+`` is a space, then percent-decoding."""
    assert url is not None
    path, query_string = url.split("?", 1)
    assert path == "/explore"
    assert query_string.startswith("left=")
    left: dict = json.loads(unquote(query_string[len("left=") :].replace("+", "%20")))
    return left


def test_loki_link_filters_structured_metadata_not_a_stream_label() -> None:
    left = _left(loki_link("corr-123"))

    # correlation_id is OTLP structured metadata: {correlation_id="..."} as a
    # stream selector matches no stream at all.
    assert left["queries"] == [{"expr": '{service_name=~".+"} | correlation_id="corr-123"'}]
    assert left["datasource"] == "loki"


def test_loki_link_survives_grafana_url_decoding() -> None:
    url = loki_link("corr-123")
    assert url is not None

    # A raw "+" would reach Loki as {service_name=~". "}; raw quotes inside the
    # query would end the JSON string early.
    assert "+" not in url
    assert '"' not in url


def test_loki_link_escapes_the_id() -> None:
    left = _left(loki_link('a"b c+d'))

    assert left["queries"][0]["expr"] == '{service_name=~".+"} | correlation_id="a\\"b c+d"'


def test_tempo_link_is_valid_json_after_decoding() -> None:
    left = _left(tempo_link("corr-123"))

    assert left["queries"] == [{"query": '{ratp.correlation_id="corr-123"}'}]
    assert left["datasource"] == "tempo"


def test_links_are_none_without_a_correlation_id() -> None:
    assert loki_link(None) is None
    assert loki_link("") is None
    assert tempo_link(None) is None
