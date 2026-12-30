"""Checks on the instruments declared in observability/metrics.py."""

from __future__ import annotations

from collections import defaultdict

from tests.utilities.metric_inventory import declared_instruments

# [1.8 #3] named these as copy-pasted or empty. On this branch each has had its
# own full description since it was first committed; all eight wrap the text in
# parentheses over several lines, which a line-by-line reader sees as empty.
NAMED_IN_BACKLOG_1_8_3 = (
    "ratp_position_scaling_absent_total",
    "ratp_average_portfolio_correlation",
    "ratp_diversification_ratio",
    "ratp_mvo_turnover",
    "ratp_correlation_cluster_count",
    "ratp_portfolio_volatility_estimate",
    "ratp_strategy_risk_contribution",
    "ratp_risk_budget_utilization",
)


def test_the_inventory_reads_every_instrument() -> None:
    declared = declared_instruments()

    assert len(declared) > 250
    assert {name for name in NAMED_IN_BACKLOG_1_8_3} <= {instrument.name for instrument in declared}


def test_instrument_names_are_unique() -> None:
    names = [instrument.name for instrument in declared_instruments()]

    assert sorted({name for name in names if names.count(name) > 1}) == []


def test_every_instrument_has_a_description() -> None:
    too_short = [
        (instrument.name, instrument.description)
        for instrument in declared_instruments()
        if len(instrument.description.strip()) < 20
    ]

    assert too_short == []


def test_no_two_instruments_share_a_description() -> None:
    """A description pasted from the metric above says the wrong thing in Grafana's tooltip."""
    by_description: dict[str, list[str]] = defaultdict(list)
    for instrument in declared_instruments():
        by_description[instrument.description.strip().lower()].append(instrument.name)

    shared = {text: names for text, names in by_description.items() if len(names) > 1}

    assert shared == {}
