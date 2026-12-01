"""The rule for reading library v3 (one score, on the residual return) into G10, adopted
by the user on 2026-11-30 before any result of the score was read. Each test builds the
cells of a made-up result by hand, with a made-up reach beside them, and checks what the
rule says."""

from __future__ import annotations

import pytest

from autonomous_trading_platform.research.signal_screen.reading_history import BAR
from autonomous_trading_platform.research.signal_screen.reading_score import (
    CANDIDATE,
    CANNOT_PASS,
    NO_EDGE_PAYS,
    OUTCOMES,
    PASSES_NOT_A_FINDING,
    RULE,
    no_edge_above,
    read_score_into_g10,
)
from autonomous_trading_platform.research.signal_screen.report import render_report

COST = 2.0
ROW = "s.v2_ideas_top"
ROWS = [{"id": ROW, "predicts": "higher", "ranks": True, "reads_volume": False}]
HELD = {"sessions:1": 1, "sessions:5": 5, "sessions:10": 10, "sessions:21": 21}
# What the run on the SIP daily history could see, found four times in five, bp a
# holding: 6.42, 5.48, 4.88 and 4.19% a year (measured on B 2026-12-01 UTC).
MEASURED = {
    "sessions:1": 2.5476,
    "sessions:5": 10.8730,
    "sessions:10": 19.3651,
    "sessions:21": 34.9167,
}
PIECES = ("first_half", "second_half")


def _label(horizon: str) -> str:
    held = HELD[horizon]
    return f"{held} session" + ("" if held == 1 else "s")


def _cell(
    horizon="sessions:5",
    *,
    passes=False,
    edge=1.0,
    first=0.5,
    second=1.5,
    names=0.6,
    tested=True,
    row=ROW,
):
    return {
        "row": row,
        "scale": "daily",
        "horizon": horizon,
        "horizon_label": _label(horizon),
        "returns": "residual",
        "tested": tested,
        "passes": passes and tested,
        "edge_bp": edge if tested else None,
        "edge_less_cost_bp": edge - COST if tested else None,
        "edge_by_piece_bp": {"first_half": first, "second_half": second} if tested else {},
        "names_positive": names if tested else None,
        "luck_high_bp": 1.0 if tested else None,
        "luck_top_bp": 3.0 if tested else None,
    }


def _reach(found=MEASURED, *, row=ROW):
    return {
        (row, horizon, "residual"): {
            "passes_alone_bp": round(0.7 * bp, 4),
            "found_4_in_5_bp": bp,
        }
        for horizon, bp in found.items()
    }


def _read(cells, *, reach=None, rows=ROWS, pieces=PIECES):
    return read_score_into_g10(
        cells=cells,
        rows=rows,
        cost_bp=COST,
        pieces=pieces,
        reach=_reach() if reach is None else reach,
        history_feed="sip",
        traded_feed="iex",
    )


def _line(reading, horizon: str):
    return next(line for line in reading["by_horizon"] if line["horizon"] == horizon)


def _four(**at):
    """The run's four cells, none passing unless ``at`` says otherwise for a horizon."""
    return [_cell(horizon, **at.get(horizon.replace(":", "_"), {})) for horizon in HELD]


def test_with_nothing_found_each_horizon_says_what_the_run_could_have_seen():
    reading = _read(_four())
    assert reading["rule"] == RULE and reading["readable"] and reading["reads_against"] == "reach"
    assert (reading["findings"], reading["tradeable"]) == (0, 0)
    lines = {line["horizon"]: line for line in reading["by_horizon"]}
    # The bar is the cost for every session held: the same 5.04% a year at every horizon.
    assert reading["bar"] == BAR
    assert [lines[h]["bar_bp"] for h in HELD] == [2.0, 10.0, 20.0, 42.0]
    assert {lines[h]["bar_a_year_pct"] for h in HELD} == {5.04}
    assert [lines[h]["reach_a_year_pct"] for h in HELD] == [6.42, 5.48, 4.88, 4.19]
    # At 1 and 5 sessions the run could not have seen an edge the size of its costs.
    assert [lines[h]["sees_the_bar"] for h in HELD] == [False, False, True, True]
    assert (
        lines["sessions:1"]["reads"] == "no edge above 6.4% a year; a smaller one could not be told"
    )
    assert lines["sessions:5"]["reads"] == no_edge_above(5.48)
    assert lines["sessions:10"]["reads"] == lines["sessions:21"]["reads"] == NO_EDGE_PAYS
    # Both outcomes, each with its horizons; the second with the size it could see.
    applies = {outcome["key"]: outcome for outcome in reading["applies"]}
    assert list(applies) == ["no_edge_to_pay_costs", "no_edge_above_reach"]
    assert applies["no_edge_to_pay_costs"]["horizons"] == ["10 sessions", "21 sessions"]
    assert applies["no_edge_above_reach"]["horizons"] == [
        "1 session (6.4% a year)",
        "5 sessions (5.5% a year)",
    ]
    assert "the horizons read differently" in reading["note"]


def test_a_reach_exactly_at_the_bar_reads_as_one_that_sees_it():
    reading = _read(_four(), reach=_reach({**MEASURED, "sessions:5": 10.0}))
    line = next(line for line in reading["by_horizon"] if line["horizon"] == "sessions:5")
    assert line["sees_the_bar"] and line["reads"] == NO_EDGE_PAYS


def test_a_finding_passes_the_control_holds_on_each_half_and_in_half_the_names():
    good = {"passes": True, "edge": 30.0, "first": 20.0, "second": 40.0, "names": 0.8}
    reading = _read(_four(sessions_10=good))
    assert (reading["findings"], reading["tradeable"], reading["predicting_higher"]) == (1, 1, 1)
    assert [outcome["key"] for outcome in reading["applies"]] == ["score_tradeable"]
    assert reading["applies"][0]["horizons"] == ["10 sessions"]
    assert reading["finding_means"] == CANDIDATE
    lines = {line["horizon"]: line for line in reading["by_horizon"]}
    assert lines["sessions:10"]["reads"] == "findings"
    # The other horizons are still read against what the run could see there.
    assert lines["sessions:21"]["reads"] == NO_EDGE_PAYS
    assert lines["sessions:1"]["reads"] == no_edge_above(6.42)

    # Without the control it is no finding, and the horizon says what could be seen.
    reading = _read(_four(sessions_10={**good, "passes": False}))
    assert reading["findings"] == 0
    assert _line(reading, "sessions:10")["reads"] == NO_EDGE_PAYS


def test_a_cell_that_passes_without_a_half_or_most_names_is_neither_a_finding_nor_no_edge():
    good = {"passes": True, "edge": 30.0, "first": 20.0, "second": 40.0, "names": 0.8}
    for lacking in (
        {"first": -1.0},  # the first half
        {"second": 0.0},  # the second half
        {"names": 0.4},  # most names lack it
    ):
        cells = _four(sessions_10={**good, **lacking})
        reading = _read(cells)
        assert (reading["findings"], reading["tradeable"]) == (0, 0), lacking
        assert not cells[2]["finding"] and not cells[2]["tradeable"]
        # The run saw an edge there: the horizon does not read "no edge".
        assert _line(reading, "sessions:10")["reads"] == PASSES_NOT_A_FINDING
        assert _line(reading, "sessions:21")["reads"] == NO_EDGE_PAYS
        applies = {outcome["key"]: outcome for outcome in reading["applies"]}
        assert list(applies) == [
            "passes_not_a_finding",
            "no_edge_to_pay_costs",
            "no_edge_above_reach",
        ]
        assert applies["passes_not_a_finding"]["horizons"] == ["10 sessions"]
        assert applies["no_edge_to_pay_costs"]["horizons"] == ["21 sessions"]


def test_a_finding_under_the_cost_is_nothing_to_build():
    small = {"passes": True, "edge": 1.5, "first": 1.0, "second": 2.0, "names": 0.7}
    cells = _four(sessions_1=small)
    reading = _read(cells)
    assert (reading["findings"], reading["tradeable"]) == (1, 0)
    assert [outcome["key"] for outcome in reading["applies"]] == ["all_under_cost"]
    assert cells[0]["finding"] and not cells[0]["tradeable"]


def test_each_cell_carries_what_the_run_could_see_of_it():
    cells = _four()
    _read(cells)
    assert [cell["reach"]["found_4_in_5_bp"] for cell in cells] == list(MEASURED.values())
    assert all(
        cell["reach"]["passes_alone_bp"] < cell["reach"]["found_4_in_5_bp"] for cell in cells
    )


def test_a_cell_that_could_not_pass_or_was_not_tested_is_said_so():
    # Too few draws of luck for the control: the reach has no number.
    none = {(ROW, "sessions:1", "residual"): {"passes_alone_bp": None, "found_4_in_5_bp": None}}
    reading = _read(_four(), reach={**_reach(), **none})
    line = reading["by_horizon"][0]
    assert (
        line["reads"] == CANNOT_PASS and line["reach_bp"] is None and line["sees_the_bar"] is None
    )

    reading = _read([_cell(horizon, tested=False) for horizon in HELD])
    assert {line["reads"] for line in reading["by_horizon"]} == {"not tested"}
    assert reading["applies"] == [] and "no cell could be read" in reading["note"]


def test_without_both_halves_nothing_is_read():
    good = {"passes": True, "edge": 30.0, "first": 20.0, "second": 40.0, "names": 0.8}
    reading = _read(_four(sessions_10=good), pieces=("first_half",))
    assert not reading["readable"] and reading["findings"] == 0 and reading["applies"] == []
    assert "needs the first and the second half" in reading["note"]


def test_a_row_that_reads_volume_has_no_word_in_this_rule():
    rows = [{"id": ROW, "predicts": "higher", "reads_volume": True}]
    with pytest.raises(ValueError, match="no word for a row that reads volume"):
        _read(_four(), rows=rows)


def test_a_row_that_predicts_lower_picks_no_direction():
    good = {"passes": True, "edge": 30.0, "first": 20.0, "second": 40.0, "names": 0.8}
    rows = [{"id": ROW, "predicts": "lower"}]
    reading = _read(_four(sessions_5=good), rows=rows)
    assert [outcome["key"] for outcome in reading["applies"]] == ["only_lower"]


def test_every_outcome_says_where_it_sends_g10():
    assert set(OUTCOMES) == {
        "score_tradeable",
        "all_under_cost",
        "only_lower",
        "passes_not_a_finding",
        "no_edge_to_pay_costs",
        "no_edge_above_reach",
    }
    assert all(outcome and direction for outcome, direction in OUTCOMES.values())
    assert "not 'nothing there'" in OUTCOMES["no_edge_above_reach"][1]
    assert "not 'no edge'" in OUTCOMES["passes_not_a_finding"][1]


def test_the_report_shows_each_horizon_beside_its_reach_and_its_bar():
    cells = _four()
    reading = _read(cells)
    reading["reach_cells"] = 4
    report = {
        "library": {"name": "v3", "hash": "8" * 64, "rows": 1, "rows_run": 1, "complete": True},
        "settings": {
            "declared": True,
            "q": 0.10,
            "flips": 10_000,
            "round_trip_cost": 0.0002,
            "returns": ["residual"],
        },
        "summary": {
            "cells": 4,
            "tested": 4,
            "passed": 0,
            "expected_luck_among_passed": 0.0,
            "not_tested": {},
        },
        "rows": [{"id": ROW, "scale": "daily", "predicts": "higher", "condition": "the score"}],
        "cells": [{**cell, "p_value": 0.4} for cell in cells],
        "scales": {
            "daily": {"horizons": [{"key": h, "label": _label(h)} for h in HELD]},
        },
        "reading": reading,
    }
    text = render_report(report)
    assert f"Reading into G10 (rule {RULE})" in text
    assert "less the market at the name's own sensitivity" in text
    assert "found 4 in 5 (bp)" in text and "passes alone (bp)" in text
    assert "no edge above 6.4% a year; a smaller one could not be told" in text
    assert "no edge large enough to pay its costs" in text
    assert "it finds four times in five as one of its 4 cells" in text
    assert "'passes the control, not a finding': not a candidate, and not 'no edge'" in text
    assert "The score is read once on this history" in text
    # The sentence of the long daily history's rule is not said of this one.
    assert "luck's upper end" not in text
