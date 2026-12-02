"""What a run of a month idea could see: read from luck, with no result of the idea."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from autonomous_trading_platform.research.event_test import gap as gap_module
from autonomous_trading_platform.research.event_test.ideas import DIVIDEND_MONTH
from autonomous_trading_platform.research.event_test.month_reach import (
    READ_OUT_NOWHERE,
    render_month_reach,
    run_month_reach,
)
from tests.research.event_test.world import (
    A_CYCLE,
    FIRST_KNOWN,
    FOUND,
    MONTH,
    MONTHS,
    SESSIONS,
    first_session,
    made_up_returns,
    with_a_month_not_counted,
)


def _keys(node: Any) -> set[str]:
    """Every key of a report, at any depth."""
    if isinstance(node, dict):
        return set(node) | {key for value in node.values() for key in _keys(value)}
    if isinstance(node, list):
        return {key for value in node for key in _keys(value)}
    return set()


def _reach(**more: Any) -> dict[str, Any]:
    settings = {"idea": DIVIDEND_MONTH, "sessions": SESSIONS, "flips": 2000, **more}
    return run_month_reach(FOUND, settings.pop("returns", made_up_returns(seed=1)), **settings)


def test_the_report_says_what_was_held_and_counted():
    report = _reach()
    held = MONTHS - FIRST_KNOWN
    counted = len(SESSIONS) - first_session(FIRST_KNOWN)
    assert report["months"] == {
        "held": held,
        "first": "2017-03",
        "last": "2019-04",
        "not_known": FIRST_KNOWN,
    }
    assert report["sessions"] == {
        "counted": counted,
        "first": SESSIONS[first_session(FIRST_KNOWN)].isoformat(),
        "last": SESSIONS[-1].isoformat(),
        "held_and_not_counted": 0,
        "a_month": round(counted / held, 2),
    }
    assert report["baskets"] == {
        "predicted": {"fewest": A_CYCLE, "middle": float(A_CYCLE), "most": A_CYCLE},
        "others": {"fewest": 2 * A_CYCLE, "middle": float(2 * A_CYCLE), "most": 2 * A_CYCLE},
        "names_ever_held": 3 * A_CYCLE,
    }
    assert report["luck"] == {
        "tested": True,
        "reason": None,
        "draws": 2000,
        "blocks": -(-counted // 5),
        "block_sessions": 5,
    }
    assert report["idea"]["hash"] == DIVIDEND_MONTH.content_hash()
    assert report["placebos"] is None


def test_the_reach_is_one_size_said_three_ways():
    report = _reach()
    reach = report["reach"]
    assert reach["found_share"] == 0.8
    a_month = report["sessions"]["a_month"]
    for name in ("passes_alone", "found_4_in_5", "luck_sd"):
        size = reach[name]
        assert size["pct_a_year"] == pytest.approx(size["bp_a_session"] * 252 / 100, abs=0.006)
        assert size["pct_a_month"] == pytest.approx(size["bp_a_session"] * a_month / 100, abs=0.001)
    # To be found four times in five an edge has to stand well clear of the bar.
    assert (
        reach["found_4_in_5"]["bp_a_session"]
        > reach["passes_alone"]["bp_a_session"]
        > reach["luck_sd"]["bp_a_session"]
        > 0
    )


def test_a_size_a_month_is_of_a_month_whose_sessions_are_all_counted():
    """One held month has a basket too thin to count: its sessions are held and not
    counted. A gap a session is still the size a month it was. Spread over the month
    that is not counted it would read smaller, and smaller beside a paper's figure."""
    place = FIRST_KNOWN + 4
    in_month = int((place == MONTH).sum())
    report = _reach(returns=with_a_month_not_counted(made_up_returns(seed=1), place))
    held = MONTHS - FIRST_KNOWN
    all_held = len(SESSIONS) - first_session(FIRST_KNOWN)
    sessions = report["sessions"]
    assert (sessions["counted"], sessions["held_and_not_counted"]) == (
        all_held - in_month,
        in_month,
    )
    # The sessions counted a month stay a fact of the count.
    assert sessions["a_month"] == round((all_held - in_month) / held, 2)
    for name in ("passes_alone", "found_4_in_5", "luck_sd"):
        size = report["reach"][name]
        a_held_month = size["bp_a_session"] * all_held / held / 100
        assert size["pct_a_month"] == pytest.approx(a_held_month, abs=0.001)
        assert size["pct_a_month"] > size["bp_a_session"] * sessions["a_month"] / 100
        assert size["pct_a_year"] == pytest.approx(size["bp_a_session"] * 252 / 100, abs=0.006)
    text = render_month_reach(report)
    assert (
        f"  {in_month} sessions held are not counted (a basket under 20 names, or the "
        f"market's move not known): a size a month is of the {all_held / held:.2f} sessions "
        "a month holds"
    ) in text
    # With every held session counted there is one figure, and nothing to say.
    assert "are not counted" not in render_month_reach(_reach())


def test_no_result_of_the_idea_is_read_out_or_worked_out(monkeypatch):
    """The made-up market pays in the dividend month. Nothing in the report says so,
    and the p-value of the idea is never computed."""

    def never(*args: Any, **kwargs: Any) -> float:
        raise AssertionError("the reach worked out a p-value of the idea")

    monkeypatch.setattr(gap_module, "p_value_of", never)
    report = _reach(returns=made_up_returns(seed=2, drift=0.0005))
    assert READ_OUT_NOWHERE == (
        "edge",
        "p_value",
        "hit_rate",
        "after_firing",
        "other_days",
        "all_bars",
    )
    assert not _keys(report) & set(READ_OUT_NOWHERE)
    assert "No edge and no p-value of the idea is read out here." in render_month_reach(report)


def test_an_edge_the_size_of_the_reach_hardly_moves_the_reach():
    """Luck reads how large each week's gap is, and not which way it points. A true
    edge makes every week's gap a little larger, so the reach is not quite blind to its
    size: at an edge the run would find four times in five, by a few per cent; at one
    more than twice that, by a fifth."""
    plain = _reach(returns=made_up_returns(seed=2))["reach"]["found_4_in_5"]
    drift = plain["bp_a_session"] / 1e4
    same = _reach(returns=made_up_returns(seed=2, drift=drift))["reach"]["found_4_in_5"]
    assert same["pct_a_year"] == pytest.approx(plain["pct_a_year"], rel=0.05)
    large = _reach(returns=made_up_returns(seed=2, drift=0.0005))["reach"]["found_4_in_5"]
    assert 2 * drift < 0.0005
    assert 1.05 < large["pct_a_year"] / plain["pct_a_year"] < 1.35


def test_other_draws_or_another_seed_make_it_a_rehearsal():
    assert _reach()["settings"] == {
        "flips": 2000,
        "seed": DIVIDEND_MONTH.seed,
        "cells": 1,
        "q": 0.10,
        "rehearsal": True,
    }
    assert _reach(seed=7)["settings"]["rehearsal"] is True
    declared = _reach(flips=None)
    assert declared["settings"]["rehearsal"] is False
    assert declared["luck"]["draws"] == DIVIDEND_MONTH.flips == 10_000
    assert "A rehearsal" in render_month_reach(_reach())
    assert "A rehearsal" not in render_month_reach(declared)


def test_baskets_too_thin_to_count_a_day_are_said_not_tested():
    thin = replace(DIVIDEND_MONTH, min_basket=A_CYCLE + 1)
    report = _reach(idea=thin, placebos=5)
    assert report["sessions"]["counted"] == 0 and report["sessions"]["first"] is None
    assert report["sessions"]["held_and_not_counted"] == len(SESSIONS) - first_session(FIRST_KNOWN)
    assert report["luck"]["tested"] is False and report["reach"] is None
    assert report["placebos"] is None
    assert "Not tested: 0 sessions counted" in render_month_reach(report)


def test_a_drift_planted_on_placebos_is_counted_against_what_is_expected():
    said: list[str] = []
    report = _reach(placebos=12, flips=500, progress=said.append)
    assert said == ["a drift planted on 12 placebos"]
    placebos = report["placebos"]
    assert (placebos["made"], placebos["tested"]) == (12, 12)
    assert placebos["nothing_planted"]["expected"] == pytest.approx(1.2, abs=0.15)
    assert [planted["times_found_4_in_5"] for planted in placebos["planted"]] == [0.5, 1.0, 1.5]
    for planted in placebos["planted"]:
        assert 0 <= planted["found"] <= 12
    assert placebos["planted"][1]["expected"] == pytest.approx(9.6, abs=0.3)
    text = render_month_reach(report)
    assert "Planted check on 12 placebos (of 12 made):" in text
    assert 'a drift of 1.0 times the placebo\'s own "found four times in five"' in text
    assert not _keys(report) & set(READ_OUT_NOWHERE)


def test_the_lines_say_the_months_the_baskets_and_the_sizes():
    text = render_month_reach(_reach())
    lines = text.splitlines()
    card = DIVIDEND_MONTH.content_hash()[:12]
    assert lines[0] == f"What a run of dividend_month could see (card {card})"
    assert "Months held: 26 (2017-03 to 2019-04)" in text
    assert "a dividend predicted 30 (30 to 30); the other payers 60 (60 to 60)" in text
    assert "As one of 1 cell(s), 10% of passes allowed to be luck:" in text
    for label in ("passes alone above", "found four times in five at", "luck is this wide"):
        (line,) = [line for line in lines if label in line]
        assert "% a year" in line and "% a month" in line and "bp a session" in line
