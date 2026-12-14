"""The rule a month idea's one result is read by, on numbers made by hand."""

from __future__ import annotations

from typing import Any

import pytest

from autonomous_trading_platform.research.event_test.reading import (
    CANDIDATE,
    FIGURES,
    ONE_WAY_COST,
    OUTCOMES,
    PUBLISHED,
    RULE,
    read_month_result,
    reading_lines,
)

A_MONTH = 21.0  # sessions counted a month
BAR = 0.00004  # passes alone above 0.4 bp a session
COULD_SEE = 0.00008  # found four times in five at 0.8 bp a session
PAPER = PUBLISHED["dividend_month"]


def _read(**more: Any) -> dict[str, Any]:
    """A gap of 1 bp a session, 21 bp a month, above zero on both halves; the two
    baskets trade 3.0 of themselves a month between them."""
    given = {
        "tested": True,
        "edge": 0.0001,
        "passes_alone": BAR,
        "found_4_in_5": COULD_SEE,
        "half_edges": {"first_half": 0.00012, "second_half": 0.00008},
        "sessions_a_month": A_MONTH,
        "traded_a_month": 3.0,
        "published": PAPER,
        **more,
    }
    return read_month_result(**given)


def test_the_rule_the_cost_and_the_papers_size_are_the_ones_adopted():
    assert RULE == "adopted by the user on 2026-12-01, before any result of the idea was read"
    # In or out at 1 bp of notional, what the simulator charges.
    assert pytest.approx(0.0001) == ONE_WAY_COST
    assert PAPER["pct_a_month"] == {"weighted_by_size": 0.280, "same_weight": 0.366}
    assert PAPER["nearer_ours"] == "weighted_by_size"
    assert "Table 3" in PAPER["where"] and "1927 to 2011" in PAPER["where"]


def test_a_gap_that_passes_and_is_above_zero_on_both_halves_is_a_finding():
    reading = _read()
    assert reading["key"] == "finding_above_cost" and reading["rule"] == RULE
    assert reading["passes"] is True
    assert reading["halves_above_zero"] == {"first_half": True, "second_half": True}
    assert reading["reads"] == (
        "a finding: 2.52% a year (0.210% a month), above zero on both halves; above the "
        "3.00 bp a month that trading the two baskets costs at 1 bp a trade"
    )
    # A candidate to build, and nothing more.
    assert reading["direction"] == CANDIDATE and "the holdout included" in CANDIDATE
    # 21 bp a month less 3.0 parts traded at 1 bp; all spent at 7 bp a trade.
    cost = reading["cost"]
    assert (cost["bp_a_month"], cost["edge_less_cost_bp_a_month"]) == (3.0, 18.0)
    assert cost["above_the_cost"] is True and cost["gone_at_bp_a_trade"] == 7.0
    assert "borrowing shares to sell short" in cost["not_in_it"]


def test_a_finding_is_said_with_the_papers_size_beside_it():
    beside = _read()["beside_the_paper"]
    assert beside["size"] == "the edge" and beside["size_pct_a_month"] == 0.21
    assert beside["pct_a_month"] == PAPER["pct_a_month"] and beside["where"] == PAPER["where"]
    # 0.21 of 0.28 and of 0.366.
    assert beside["share_of_it"] == {"weighted_by_size": 0.75, "same_weight": 0.57}
    assert _read(published=None)["beside_the_paper"] is None


def test_a_finding_under_the_cost_of_its_trades_names_nothing_to_build():
    reading = _read(one_way_cost=0.001)  # 10 bp a trade: 30 bp a month against 21
    assert reading["key"] == "finding_under_cost"
    assert "under the 30.00 bp a month" in reading["reads"]
    assert reading["cost"]["above_the_cost"] is False
    assert reading["cost"]["edge_less_cost_bp_a_month"] == -9.0
    assert reading["direction"].startswith("nothing to build as it stands")
    # The cost of a trade at which the edge is gone does not depend on the cost asked.
    assert reading["cost"]["gone_at_bp_a_trade"] == 7.0


def test_a_finding_whose_trades_could_not_be_counted_says_so():
    for traded in (None, 0.0):
        reading = _read(traded_a_month=traded)
        assert reading["key"] == "finding_cost_not_known" and reading["cost"] is None
        assert (
            reading["reads"]
            == "a finding: 2.52% a year (0.210% a month), above zero on both halves"
        )


@pytest.mark.parametrize(
    ("halves", "lacking"),
    [
        ({"first_half": 0.0003, "second_half": -0.0001}, "second half"),
        ({"first_half": -0.0001, "second_half": 0.0003}, "first half"),
        # Zero is not above zero, and a half that could not be measured does not count.
        ({"first_half": 0.0002, "second_half": 0.0}, "second half"),
        ({"first_half": 0.0002, "second_half": None}, "second half"),
        ({"first_half": 0.0002}, "second half"),
        ({}, "first half and second half"),
    ],
)
def test_a_pass_with_a_half_not_above_zero_is_not_a_finding(halves, lacking):
    reading = _read(half_edges=halves)
    assert reading["key"] == "passes_not_a_finding" and reading["passes"] is True
    assert reading["reads"] == (
        "passes the control, not a finding: 2.52% a year (0.210% a month), and not "
        f"above zero on the {lacking}"
    )
    assert reading["cost"] is None
    assert "not a candidate to build, and not 'no edge'" in reading["direction"]
    # Still said beside the paper: the run did see an edge.
    assert reading["beside_the_paper"]["size"] == "the edge"


@pytest.mark.parametrize("edge", [0.00003, BAR, 0.0, -0.0002])
def test_a_gap_that_does_not_pass_reads_no_edge_above_what_the_run_could_see(edge):
    """Under the bar, on it, nothing, and the other way: none passes, and a gap the
    other way is not a finding turned round."""
    reading = _read(edge=edge, half_edges={"first_half": edge, "second_half": edge})
    assert reading["key"] == "no_edge_above_reach" and reading["passes"] is False
    # 0.8 bp a session: 2.02% a year, 0.168% a month. The size is the reach, not the edge.
    assert reading["reads"] == (
        "no edge above 2.02% a year (0.168% a month) in the declared direction; a smaller "
        "one could not be told"
    )
    assert reading["halves_above_zero"] is None and reading["cost"] is None
    beside = reading["beside_the_paper"]
    assert beside["size"] == "what the run could see" and beside["size_pct_a_month"] == 0.168
    assert beside["share_of_it"] == {"weighted_by_size": 0.6, "same_weight": 0.46}
    assert "which is not 'nothing there'" in reading["direction"]


def test_a_run_that_could_not_pass_or_was_not_tested_says_which():
    cannot = _read(passes_alone=None, found_4_in_5=None)
    assert cannot["key"] == "cannot_pass" and cannot["passes"] is None
    assert cannot["reads"] == "could not pass: too few draws of luck for the control"
    not_tested = read_month_result(
        tested=False, reason="0 sessions counted, in fewer than 8 blocks"
    )
    assert not_tested["key"] == "not_tested"
    assert not_tested["reads"] == "not tested: 0 sessions counted, in fewer than 8 blocks"
    assert not_tested["beside_the_paper"] is None and not_tested["cost"] is None


def test_every_reading_is_one_of_the_named_outcomes():
    readings = [
        _read(),
        _read(one_way_cost=0.001),
        _read(traded_a_month=None),
        _read(half_edges={}),
        _read(edge=0.0),
        _read(passes_alone=None),
        read_month_result(tested=False, reason="too short"),
    ]
    assert {reading["key"] for reading in readings} == set(OUTCOMES)
    for reading in readings:
        assert (reading["outcome"], reading["direction"]) == OUTCOMES[reading["key"]]


def test_a_reading_as_lines():
    lines = reading_lines(_read())
    assert lines[0] == f"Reading ({RULE}):"
    assert lines[1].startswith("  a finding: 2.52% a year")
    text = "\n".join(lines)
    assert "The edge would be gone at a cost of 7.0 bp a trade one way." in text
    assert f"What follows: {CANDIDATE}." in text
    assert "0.280% a month weighted by size, 0.366% with every stock the same weight." in text
    assert "The edge, 0.210% a month, is 75% of the first and 57% of the second." in text

    text = "\n".join(reading_lines(_read(edge=0.0)))
    assert "What the run could see, 0.168% a month, is 60% of the first and 46% of the" in text
    assert "would be gone" not in text
    # With no paper beside it, the reading and what follows are all there is.
    assert len(reading_lines(read_month_result(tested=False, reason="too short"))) == 3


def test_every_paper_has_two_figures_each_with_a_name_and_one_of_them_the_nearer():
    for idea, paper in PUBLISHED.items():
        figures = paper["pct_a_month"]
        assert len(figures) == 2 and set(figures) <= set(FIGURES), idea
        assert paper["nearer_ours"] in figures, idea


def test_the_earnings_papers_size_is_said_by_its_own_two_figures():
    """The paper weights by size throughout: its two figures are every size of company
    and the largest tenth, and index members are nearer the second."""
    paper = PUBLISHED["earnings_month"]
    assert paper["pct_a_month"] == {"all_sizes": 0.613, "largest_tenth": 0.621}
    assert paper["nearer_ours"] == "largest_tenth"
    assert "Tables IV and V" in paper["where"] and "1973 to 2004" in paper["where"]
    text = "\n".join(reading_lines(_read(published=paper)))
    assert (
        "0.613% a month over companies of every size, 0.621% in the largest tenth of companies."
    ) in text
    assert (
        "The edge, 0.210% a month, is 34% of the first and 34% of the second. Index "
        "members are large companies: the second is the nearer."
    ) in text
    # The dividend paper's lines are as they were: its first figure is the nearer.
    assert "the first is the nearer." in "\n".join(reading_lines(_read()))


def test_the_dividend_month_off_the_index_is_read_beside_the_same_paper():
    """Its names are the ones never in the index, each at the same weight: the paper's
    figure with every stock at the same weight is the nearer, and the lines say why."""
    from autonomous_trading_platform.research.event_test.ideas import IDEAS

    # Every idea is read beside a paper.
    assert set(PUBLISHED) == set(IDEAS)
    paper = PUBLISHED["dividend_month_off_index"]
    assert paper["where"] == PAPER["where"] and paper["pct_a_month"] == PAPER["pct_a_month"]
    assert PAPER["nearer_ours"] == "weighted_by_size" and paper["nearer_ours"] == "same_weight"
    reading = _read(published=paper)
    assert reading["beside_the_paper"]["why_nearer"] == paper["why_nearer"]
    assert reading["beside_the_paper"]["nearer_ours"] == "same_weight"
    text = "\n".join(reading_lines(reading))
    assert (
        "The names never in the index are smaller companies, each held at the same "
        "weight: the second is the nearer."
    ) in text
    assert "Index members are large companies" not in text
    # The earnings month off the index: the earnings paper's figures, the one over
    # companies of every size the nearer, and the lines say why.
    earnings = PUBLISHED["earnings_month_off_index"]
    assert {k: earnings[k] for k in ("where", "pct_a_month")} == {
        k: PUBLISHED["earnings_month"][k] for k in ("where", "pct_a_month")
    }
    assert earnings["nearer_ours"] == "all_sizes"
    text = "\n".join(reading_lines(_read(published=earnings)))
    assert ("The names never in the index are smaller companies: the first is the nearer.") in text
    # A paper that does not say why is read as before, and carries no reason.
    assert "why_nearer" not in _read()["beside_the_paper"]
    assert "Index members are large companies: the first is the nearer." in "\n".join(
        reading_lines(_read())
    )
