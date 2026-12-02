"""The one run of a month idea: its result, the halves, the cost and the reading, on a
made-up market; and what is refused."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from autonomous_trading_platform.research.event_test import ideas
from autonomous_trading_platform.research.event_test.gap import Returns
from autonomous_trading_platform.research.event_test.ideas import DIVIDEND_MONTH
from autonomous_trading_platform.research.event_test.month_reach import run_month_reach
from autonomous_trading_platform.research.event_test.month_run import (
    A_PLACEBO,
    THE_RUN,
    render_month_run,
    run_month_idea,
)
from autonomous_trading_platform.research.event_test.reading import NOT_IN_THE_COST, RULE
from tests.research.event_test.world import (
    A_CYCLE,
    FIRST_KNOWN,
    FOUND,
    IN_ITS_MONTH,
    MONTH,
    MONTHS,
    SESSIONS,
    first_session,
    made_up_returns,
    with_a_month_not_counted,
)

HELD_MONTHS = MONTHS - FIRST_KNOWN  # 26
FIRST_HELD = first_session(FIRST_KNOWN)
COUNTED = len(SESSIONS) - FIRST_HELD
# The made-up market pays 5 bp a session in the dividend month.
DRIFT = 0.0005


def _run(**more: Any) -> dict[str, Any]:
    settings = {"idea": DIVIDEND_MONTH, "sessions": SESSIONS, **more}
    return run_month_idea(FOUND, settings.pop("returns", made_up_returns(seed=1)), **settings)


def _drifting(by_session: np.ndarray, *, seed: int) -> Returns:
    """The made-up market with a drift in the dividend month that changes by session."""
    plain = made_up_returns(seed=seed)
    moves = plain.moves + by_session[:, None] * IN_ITS_MONTH
    return replace(plain, moves=moves, market=np.nanmean(moves, axis=1))


@pytest.fixture(scope="module")
def found() -> dict[str, Any]:
    return _run(returns=made_up_returns(seed=2, drift=DRIFT))


def test_an_edge_in_the_dividend_month_is_a_finding(found):
    assert found["of"] == THE_RUN
    assert found["settings"] == {
        "flips": DIVIDEND_MONTH.flips,
        "seed": DIVIDEND_MONTH.seed,
        "cells": 1,
        "q": 0.10,
        "rehearsal": False,
        "placebo": False,
    }
    assert found["idea"]["hash"] == DIVIDEND_MONTH.content_hash() and found["idea"]["confirmed"]
    result = found["result"]
    assert result["edge"]["bp_a_session"] == pytest.approx(DRIFT * 1e4, abs=2.0)
    # No draw of luck reaches it: the real pairing is the one in 10,001.
    assert result["p_value"] == pytest.approx(1 / 10_001, abs=1e-5)
    reading = found["reading"]
    assert reading["key"] == "finding_above_cost" and reading["rule"] == RULE
    assert reading["halves_above_zero"] == {"first_half": True, "second_half": True}
    assert reading["beside_the_paper"]["size"] == "the edge"


def test_the_two_baskets_own_returns_differ_by_the_edge(found):
    result = found["result"]
    predicted, others = result["baskets"]["predicted"], result["baskets"]["others"]
    for size in ("bp_a_session", "pct_a_month", "pct_a_year"):
        assert predicted[size] - others[size] == pytest.approx(result["edge"][size], abs=0.011)
    # The market's move holds a third of the drift: the predicted basket earns the rest
    # over it, and the other payers lose that third.
    assert predicted["bp_a_session"] > 0 > others["bp_a_session"]


def test_the_halves_are_the_sessions_counted_cut_in_two_in_order(found):
    halves = found["result"]["halves"]
    first, second = halves["first_half"], halves["second_half"]
    assert (first["sessions"], second["sessions"]) == (COUNTED // 2, COUNTED - COUNTED // 2)
    assert first["first"] == SESSIONS[FIRST_HELD].isoformat()
    assert first["last"] == SESSIONS[FIRST_HELD + COUNTED // 2 - 1].isoformat()
    assert second["first"] == SESSIONS[FIRST_HELD + COUNTED // 2].isoformat()
    assert second["last"] == SESSIONS[-1].isoformat()
    # The edge is the mean of the two, weighed by their sessions.
    whole = (
        first["edge"]["bp_a_session"] * first["sessions"]
        + second["edge"]["bp_a_session"] * second["sessions"]
    ) / COUNTED
    assert whole == pytest.approx(found["result"]["edge"]["bp_a_session"], abs=0.002)


def test_the_run_reads_the_luck_the_reach_was_read_from(found):
    """One seed and the same sizes of the weeks: what the run could see is what the
    reach said it could, to the last figure."""
    reach = run_month_reach(
        FOUND, made_up_returns(seed=2, drift=DRIFT), idea=DIVIDEND_MONTH, sessions=SESSIONS
    )
    for part in ("months", "sessions", "baskets", "luck", "reach"):
        assert found[part] == reach[part], part
    assert found["months"]["held"] == HELD_MONTHS and found["sessions"]["counted"] == COUNTED


def test_the_cost_is_counted_on_the_runs_own_baskets(found):
    # Each month the predicted cycle is replaced whole and one of the two others stays.
    assert found["cost"] == {
        "one_way_bp": 1.0,
        "turns": HELD_MONTHS - 1,
        "traded_a_turn": {"predicted": 2.0, "others": 1.0, "both": 3.0},
        "bp_a_month": {"predicted": 2.0, "others": 1.0, "both": 3.0},
        "pct_a_year": {"predicted": 0.24, "others": 0.12, "both": 0.36},
        "not_in_it": NOT_IN_THE_COST,
    }
    assert found["reading"]["cost"]["bp_a_month"] == 3.0
    dear = _run(returns=made_up_returns(seed=2, drift=DRIFT), one_way_cost=0.0005)
    assert dear["cost"]["bp_a_month"]["both"] == 15.0
    assert dear["reading"]["cost"]["bp_a_month"] == 15.0
    # The same edge is all spent at the same cost of a trade, whatever cost is asked.
    assert (
        dear["reading"]["cost"]["gone_at_bp_a_trade"]
        == found["reading"]["cost"]["gone_at_bp_a_trade"]
    )


def test_with_nothing_there_the_run_reads_no_edge_above_what_it_could_see():
    report = _run(returns=made_up_returns(seed=1))
    reading = report["reading"]
    assert reading["key"] == "no_edge_above_reach" and reading["passes"] is False
    assert report["result"]["p_value"] > 0.10
    could_see = report["reach"]["found_4_in_5"]
    assert reading["reads"] == (
        f"no edge above {could_see['pct_a_year']:.2f}% a year "
        f"({could_see['pct_a_month']:.3f}% a month) in the declared direction; a smaller "
        "one could not be told"
    )
    assert reading["beside_the_paper"]["size"] == "what the run could see"
    assert reading["beside_the_paper"]["size_pct_a_month"] == could_see["pct_a_month"]


def test_a_month_not_counted_does_not_thin_what_is_held_against_the_paper():
    """A held month with a basket too thin to count. The edge and what the run could see
    are sizes of a month whose sessions are all counted, and those are the sizes the
    reading holds against the paper's figure a month."""
    place = FIRST_KNOWN + 4
    thin = with_a_month_not_counted(made_up_returns(seed=1), place)
    report = _run(returns=thin)
    sessions = report["sessions"]
    assert sessions["held_and_not_counted"] == int((place == MONTH).sum())
    a_held_month = (sessions["counted"] + sessions["held_and_not_counted"]) / HELD_MONTHS
    assert a_held_month == COUNTED / HELD_MONTHS > sessions["a_month"]
    could_see = report["reach"]["found_4_in_5"]
    assert could_see["pct_a_month"] == pytest.approx(
        could_see["bp_a_session"] * a_held_month / 100, abs=0.001
    )
    reading = report["reading"]
    assert reading["key"] == "no_edge_above_reach"
    assert f"({could_see['pct_a_month']:.3f}% a month)" in reading["reads"]
    beside = reading["beside_the_paper"]
    assert beside["size_pct_a_month"] == could_see["pct_a_month"]
    nearer = beside["pct_a_month"][beside["nearer_ours"]]
    assert beside["share_of_it"][beside["nearer_ours"]] == round(
        could_see["pct_a_month"] / nearer, 2
    )
    assert "sessions held are not counted" in render_month_run(report)


def test_a_gap_the_other_way_does_not_pass_and_is_not_a_finding_turned_round():
    report = _run(returns=made_up_returns(seed=2, drift=-DRIFT))
    assert report["result"]["edge"]["bp_a_session"] < -2.0
    assert report["result"]["p_value"] > 0.99
    assert report["reading"]["key"] == "no_edge_above_reach"


def test_an_edge_gone_by_the_second_half_passes_and_is_not_a_finding():
    by_session = np.zeros(len(SESSIONS))
    cut = FIRST_HELD + COUNTED // 2
    by_session[FIRST_HELD:cut] = 0.0016  # 16 bp a session, then 6 the other way
    by_session[cut:] = -0.0006
    report = _run(returns=_drifting(by_session, seed=3))
    halves = report["result"]["halves"]
    assert halves["first_half"]["edge"]["bp_a_session"] > 10
    assert halves["second_half"]["edge"]["bp_a_session"] < -2
    reading = report["reading"]
    assert reading["key"] == "passes_not_a_finding" and reading["passes"] is True
    assert reading["halves_above_zero"] == {"first_half": True, "second_half": False}
    assert reading["reads"].endswith("and not above zero on the second half")


def test_a_rehearsal_is_a_placebo_and_reads_no_result_of_the_idea(found):
    """The market pays 5 bp a session in the dividend month. On a placebo both baskets
    hold names truly in theirs, and what is read is luck."""
    report = _run(returns=made_up_returns(seed=2, drift=DRIFT), placebo=True, flips=500)
    assert report["of"] == A_PLACEBO
    assert report["settings"]["placebo"] is True and report["settings"]["rehearsal"] is True
    assert report["luck"]["draws"] == 500
    # The same months and the same sizes of basket as the run's.
    assert report["months"] == found["months"] and report["baskets"] == found["baskets"]
    assert abs(report["result"]["edge"]["bp_a_session"]) < 0.5 * DRIFT * 1e4
    assert report["result"]["edge"] != found["result"]["edge"]
    # At the card's own settings it is still a placebo, and says so.
    own = _run(returns=made_up_returns(seed=2, drift=DRIFT), placebo=True)
    assert own["of"] == A_PLACEBO and own["settings"]["rehearsal"] is False
    text = render_month_run(report)
    assert text.splitlines()[0].startswith("A rehearsal of the run of dividend_month on a placebo")
    assert "no result of the idea" in text and "500 draws" in text
    assert "The one run of" not in text


def test_the_idea_is_run_at_its_cards_own_settings_and_nowhere_else():
    """The edge of a gap is the same at any draws and seed: a run at others would read
    the idea's result under the name of a rehearsal."""
    for other in ({"flips": 500}, {"seed": 7}, {"flips": 500, "seed": 7}):
        with pytest.raises(ValueError, match="run at its card's own draws and seed"):
            _run(**other)
    # The card's own, said out loud, are the card's own.
    assert _run(flips=DIVIDEND_MONTH.flips, seed=DIVIDEND_MONTH.seed)["of"] == THE_RUN


def test_a_card_that_is_not_the_one_confirmed_is_not_run(monkeypatch):
    changed = replace(DIVIDEND_MONTH, lags=(3, 6))
    with pytest.raises(ValueError, match="is not the card that was confirmed"):
        _run(idea=changed)
    with pytest.raises(ValueError, match="has no confirmed card"):
        _run(idea=replace(DIVIDEND_MONTH, name="another"))
    # A rehearsal on a placebo reads no result, so any card may be rehearsed.
    assert _run(idea=changed, placebo=True)["of"] == A_PLACEBO
    monkeypatch.setattr(ideas, "MEASURED_ONLY", frozenset({"dividend_month"}))
    with pytest.raises(ValueError, match="declared to be measured, not yet to be run"):
        _run()
    assert _run(placebo=True)["idea"]["measured_only"] is True


def test_baskets_too_thin_to_count_a_day_are_said_not_tested():
    thin = replace(DIVIDEND_MONTH, min_basket=A_CYCLE + 1)
    report = _run(idea=thin, placebo=True)
    assert report["sessions"]["counted"] == 0 and report["result"] is None
    assert report["luck"]["tested"] is False and report["reach"] is None
    assert report["reading"]["key"] == "not_tested"
    # Who is held does not hang on the days counted: the cost is still the baskets'.
    assert report["cost"]["traded_a_turn"]["both"] == 3.0
    text = render_month_run(report)
    assert "Not tested: 0 sessions counted" in text and "Reading (" in text


def test_the_lines_say_the_result_the_halves_the_cost_and_the_reading(found):
    text = render_month_run(found)
    lines = text.splitlines()
    card = DIVIDEND_MONTH.content_hash()[:12]
    assert lines[0] == f"The one run of dividend_month (card {card})"
    assert lines[1] == f"  {DIVIDEND_MONTH.said}"
    assert "Months held: 26 (2017-03 to 2019-04)" in text
    assert "The gap, the predicted basket less the other payers, net of the market:" in text
    for label in (
        "the edge:",
        "the predicted basket alone:",
        "the other payers alone:",
        f"the first half ({COUNTED // 2} sessions,",
        f"the second half ({COUNTED - COUNTED // 2} sessions,",
        "passes alone above:",
        "found four times in five at:",
    ):
        (line,) = [line for line in lines if label in line]
        assert "% a year" in line and "% a month" in line and "bp a session" in line
    assert (
        "against luck: p = 0.0001 (one-sided: a predicted month is declared to do better)" in text
    )
    assert "Trading the baskets, at 1 bp a trade one way, over 25 turns of the month:" in text
    assert "the predicted 2.000, the others 1.000" in text
    assert "both baskets, as the gap holds them: 3.00 bp a month (0.360% a year)" in text
    assert "as a book that only buys would hold it: 2.00 bp a month (0.240% a year)" in text
    assert f"Reading ({RULE}):" in text and "  a finding: " in text
    assert "A rehearsal" not in text
