"""The rule for reading the stage 2 screen into G10, adopted by the user on 2026-11-27
and amended by the user on 2026-11-28 (the bar of a "no findings" reading; what a
finding stands for), before any daily bar was pulled. Each test builds the cells of a
made-up result by hand and checks what the rule says of them."""

from __future__ import annotations

import pytest

from autonomous_trading_platform.research.signal_screen.history import HALVES
from autonomous_trading_platform.research.signal_screen.reading import is_finding
from autonomous_trading_platform.research.signal_screen.reading_history import (
    BAR,
    CANDIDATE,
    OUTCOMES,
    RULE,
    bar_bp_for,
    read_history_into_g10,
)

COST = 2.0
LABELS = {
    "sessions:1": "1 session",
    "sessions:5": "5 sessions",
    "sessions:10": "10 sessions",
    "sessions:21": "21 sessions",
}
ROWS = [
    {"id": "d.up_a", "predicts": "higher"},
    {"id": "d.up_b", "predicts": "higher"},
    {"id": "d.down_a", "predicts": "lower"},
    {"id": "r.top", "predicts": "higher", "ranks": True},
    {"id": "r.other", "predicts": "higher", "ranks": True},
    {"id": "r.bottom", "predicts": "lower", "ranks": True},
]


def _cell(
    row="d.up_a",
    horizon="sessions:5",
    returns="excess",
    *,
    passes=True,
    edge=30.0,
    first=20.0,
    second=40.0,
    names=0.8,
    luck_high=1.0,
    luck_top=3.0,
    tested=True,
):
    return {
        "row": row,
        "scale": "daily",
        "horizon": horizon,
        "horizon_label": LABELS[horizon],
        "returns": returns,
        "tested": tested,
        "passes": passes and tested,
        "edge_bp": edge if tested else None,
        "edge_less_cost_bp": edge - COST if tested else None,
        "edge_by_piece_bp": {"first_half": first, "second_half": second} if tested else {},
        "names_positive": names if tested else None,
        "luck_high_bp": luck_high if tested else None,
        "luck_top_bp": luck_top if tested else None,
    }


def _noise(row="d.up_a", horizon="sessions:5", **more):
    """A cell that was tested and did not pass."""
    return _cell(row, horizon, passes=False, edge=0.1, **more)


def _read(cells, pieces=HALVES):
    return read_history_into_g10(cells=cells, rows=ROWS, cost_bp=COST, pieces=pieces)


def _keys(reading):
    return [outcome["key"] for outcome in reading["applies"]]


# --------------------------------------------------------------------- a finding


@pytest.mark.parametrize(
    ("change", "finding"),
    [
        ({}, True),
        ({"passes": False}, False),
        ({"first": -0.1}, False),
        ({"second": 0.0}, False),
        ({"first": None}, False),  # too few firings in that half to say
        ({"names": 0.49}, False),
        ({"names": 0.5}, True),
        ({"names": None}, False),
    ],
)
def test_a_finding_passes_the_control_on_both_halves_and_in_half_the_names(change, finding):
    cell = _cell(**change)
    assert _read([cell])["cells_that_are_findings"] == int(finding)
    assert cell["finding"] is finding


def test_the_halves_are_what_is_asked_not_stage_ones_pieces():
    cell = _cell()
    cell["edge_by_piece_bp"] = {"selection": 9.0, "evaluation": 9.0}
    assert is_finding(cell)  # by stage 1's pieces it would be one
    assert not is_finding(cell, HALVES)
    _read([cell])
    assert cell["finding"] is False


def test_tradeable_is_a_finding_above_the_cost():
    above, at, under = _cell(edge=2.01), _cell("d.up_b", edge=2.0), _cell("r.top", edge=1.5)
    not_found = _cell("r.other", edge=50.0, names=0.2)
    reading = _read([above, at, under, not_found])
    assert [c["tradeable"] for c in (above, at, under, not_found)] == [True, False, False, False]
    assert reading["findings"] == 3 and reading["tradeable"] == 1 and reading["cost_bp"] == 2.0


def test_a_row_at_a_horizon_counts_once_on_either_return():
    cells = [
        _cell("r.top", "sessions:21", "excess", edge=1.0),
        _cell("r.top", "sessions:21", "raw", edge=40.0),
        _cell("r.top", "sessions:5", "excess"),
    ]
    reading = _read(cells)
    assert reading["findings"] == 2 and reading["cells_that_are_findings"] == 3
    month = next(e for e in reading["found"] if e["horizon"] == "sessions:21")
    # Tradeable on one of its two returns is tradeable.
    assert month["tradeable"] and month["returns"] == ["excess", "raw"] and month["ranks"]


# --------------------------------------------------------------------- the outcomes


def test_the_rule_and_its_outcomes_are_the_ones_adopted():
    assert RULE == (
        "adopted by the user on 2026-11-27 and amended by the user on 2026-11-28, "
        "before any daily bar was pulled"
    )
    assert list(OUTCOMES) == [
        "ranking_tradeable",
        "single_name_tradeable",
        "all_under_cost",
        "only_lower",
        "nothing_there",
        "not_enough_data",
    ]
    assert OUTCOMES["ranking_tradeable"][1].startswith("a daily ranking family")
    assert OUTCOMES["single_name_tradeable"][1].startswith("slower single-name strategies")
    assert OUTCOMES["all_under_cost"][1].startswith("nothing to build on")
    assert OUTCOMES["only_lower"][1].startswith("exits or filters")
    assert OUTCOMES["nothing_there"][1].startswith("no generator build on today's indicators")
    assert OUTCOMES["not_enough_data"][1].startswith("the feed question is reopened")


def test_tradeable_findings_among_the_ranking_rows_point_to_a_ranking_family():
    reading = _read([_cell("r.top"), _cell("r.other", "sessions:21"), _noise("d.up_a")])
    assert _keys(reading) == ["ranking_tradeable"]
    assert reading["applies"][0]["findings"] == 2 and reading["note"] is None
    assert reading["predicting_higher"] == 2 and reading["predicting_lower"] == 0


def test_tradeable_findings_among_v1s_daily_rows_point_to_single_name_strategies():
    reading = _read([_cell("d.up_a"), _noise("r.top")])
    assert _keys(reading) == ["single_name_tradeable"]
    assert reading["applies"][0]["findings"] == 1
    assert reading["found"][0]["ranks"] is False


def test_both_kinds_are_both_candidates_and_the_order_is_the_users():
    reading = _read([_cell("d.up_a"), _cell("d.up_b"), _cell("r.top")])
    assert _keys(reading) == ["ranking_tradeable", "single_name_tradeable"]
    assert [o["findings"] for o in reading["applies"]] == [1, 2]
    assert reading["note"] == "both are candidates: the order is chosen with the user"


def test_findings_all_under_the_cost_are_nothing_to_build_on():
    reading = _read([_cell("d.up_a", edge=1.0), _cell("r.top", edge=1.9)])
    assert _keys(reading) == ["all_under_cost"] and reading["applies"][0]["findings"] == 2
    # One tradeable finding of either kind and it is no longer "all under the cost".
    reading = _read([_cell("d.up_a", edge=1.0), _cell("r.top", edge=2.5)])
    assert _keys(reading) == ["ranking_tradeable"] and reading["applies"][0]["findings"] == 1


def test_only_rows_that_predict_lower_are_exits_or_filters():
    reading = _read([_cell("r.bottom"), _cell("d.down_a"), _noise("r.top")])
    assert _keys(reading) == ["only_lower"] and reading["applies"][0]["findings"] == 2
    assert reading["predicting_higher"] == 0 and reading["predicting_lower"] == 2


def test_rows_that_predict_lower_do_not_pick_the_direction_beside_ones_that_predict_higher():
    reading = _read([_cell("r.bottom"), _cell("d.up_a", edge=1.0)])
    assert _keys(reading) == ["all_under_cost"] and reading["applies"][0]["findings"] == 1
    assert reading["predicting_lower"] == 1


def test_the_bar_is_the_cost_for_every_session_held():
    """Amended by the user on 2026-11-28: the cost is paid once a trade, so the bare
    cost as the bar asks a row held 21 sessions for a quarter of a percent a year."""
    horizons = ("sessions:1", "sessions:5", "sessions:10", "sessions:21")
    assert [bar_bp_for(horizon, 2.0) for horizon in horizons] == [2.0, 10.0, 20.0, 42.0]
    # It follows the cost the run was given.
    assert bar_bp_for("sessions:10", 3.0) == 30.0
    # Never under the cost itself, whatever the horizon is called.
    assert bar_bp_for("sessions:0", 2.0) == 2.0 and bar_bp_for("bars:12", 2.0) == 2.0
    assert BAR == "the cost for every session held"


def test_no_findings_is_read_horizon_by_horizon_against_the_cost_for_every_session_held():
    cells = [
        # 1 session, bar 2 bp: luck's upper end at the middle cell is 1.5 bp, under it.
        _noise("d.up_a", "sessions:1", luck_high=1.0),
        _noise("r.top", "sessions:1", luck_high=1.5),
        _noise("r.other", "sessions:1", luck_high=9.0),
        # 5 sessions, bar 10 bp: 9.9 bp is over the bare cost and under the bar.
        _noise("r.top", "sessions:5", luck_high=9.9),
        # 10 sessions, bar 20 bp: luck at the bar has reached it.
        _noise("r.top", "sessions:10", luck_high=20.0),
        # 21 sessions, bar 42 bp: an edge worth trading could sit inside 45 bp.
        _noise("d.up_a", "sessions:21", luck_high=30.0),
        _noise("r.top", "sessions:21", luck_high=45.0),
        _noise("r.other", "sessions:21", luck_high=50.0),
    ]
    reading = _read(cells)
    assert _keys(reading) == ["nothing_there", "not_enough_data"]
    assert reading["applies"][0]["horizons"] == ["1 session", "5 sessions"]
    assert reading["applies"][1]["horizons"] == ["10 sessions", "21 sessions"]
    assert reading["note"].startswith("the horizons read differently")
    assert reading["findings"] == 0 and reading["bar"] == BAR
    by = {h["horizon"]: h for h in reading["by_horizon"]}
    assert [h["bar_bp"] for h in by.values()] == [2.0, 10.0, 20.0, 42.0]
    assert by["sessions:1"]["luck_reaches_bp"] == 1.5 and by["sessions:1"]["luck_stays_under_bar"]
    # The bar decides, not the bare cost: 9.9 bp is over 2 and reads "nothing there".
    assert (
        by["sessions:5"]["luck_stays_under_bar"] and not by["sessions:5"]["luck_stays_under_cost"]
    )
    assert by["sessions:5"]["reads"] == "nothing there"
    assert not by["sessions:10"]["luck_stays_under_bar"]
    assert by["sessions:21"]["luck_reaches_bp"] == 45.0
    assert by["sessions:21"]["reads"] == "not enough data"


def test_the_rehearsal_on_noise_would_read_nothing_there_at_every_horizon():
    """Where luck reached on made-up prices with nothing in them (0.9, 4.0, 7.4 and
    13.0 bp): under the bare cost only the first could read "nothing there"."""
    reached = {"sessions:1": 0.9, "sessions:5": 4.0, "sessions:10": 7.4, "sessions:21": 13.0}
    reading = _read([_noise(horizon=horizon, luck_high=luck) for horizon, luck in reached.items()])
    assert _keys(reading) == ["nothing_there"] and reading["note"] is None
    assert [h["reads"] for h in reading["by_horizon"]] == ["nothing there"] * 4
    assert [h["luck_stays_under_cost"] for h in reading["by_horizon"]] == [
        True,
        False,
        False,
        False,
    ]


def test_no_findings_with_every_horizon_reading_the_same_is_one_outcome():
    empty = _read(
        [_noise(horizon="sessions:1", luck_high=0.5), _noise(horizon="sessions:5", luck_high=1.9)]
    )
    assert _keys(empty) == ["nothing_there"] and empty["note"] is None
    assert empty["applies"][0]["horizons"] == ["1 session", "5 sessions"]
    short = _read(
        [
            _noise(horizon="sessions:10", luck_high=20.0),
            _noise(horizon="sessions:21", luck_high=60.0),
        ]
    )
    assert _keys(short) == ["not_enough_data"] and short["note"] is None
    assert short["applies"][0]["horizons"] == ["10 sessions", "21 sessions"]


def test_a_cell_that_passes_and_is_not_a_finding_leaves_its_horizon_to_luck():
    """Passing the control in one half only is not a finding: the horizon is read as if
    nothing was found there."""
    reading = _read([_cell("r.top", "sessions:5", second=-3.0, luck_high=12.0)])
    assert _keys(reading) == ["not_enough_data"] and reading["findings"] == 0


def test_a_finding_is_a_candidate_and_the_reading_says_so():
    """Decided by the user on 2026-11-28: of 40 made-up markets with nothing in them one
    read tradeable findings by this rule, so a finding steers a build and the research
    pipeline's gates, the holdout included, are what confirm it."""
    assert CANDIDATE.startswith("a finding is a candidate, not a result")
    assert "of 40 made-up markets" in CANDIDATE and "the holdout included" in CANDIDATE
    # Said with findings and without: the rule is the same before the result is known.
    assert _read([_cell("r.top")])["finding_means"] == CANDIDATE
    assert _read([_noise("r.top")])["finding_means"] == CANDIDATE
    # What is a finding, and what is tradeable, did not move.
    found, under = _cell("r.top", edge=2.01), _cell("r.other", edge=2.0)
    reading = _read([found, under])
    assert (reading["findings"], reading["tradeable"]) == (2, 1)


def test_a_run_with_no_cell_tested_reads_nothing():
    reading = _read([_cell(tested=False), _cell("r.top", tested=False)])
    assert reading["applies"] == [] and reading["note"] == "no cell was tested: nothing can be read"


@pytest.mark.parametrize(
    "pieces", [(), ("first_half",), ("second_half",), ("selection", "evaluation")]
)
def test_the_rule_is_not_read_without_both_halves(pieces):
    cell = _cell("r.top")
    reading = _read([cell], pieces=pieces)
    assert reading["readable"] is False and reading["applies"] == []
    assert reading["note"].startswith("not read: the rule needs the first and the second half")
    assert cell["finding"] is False and cell["tradeable"] is False
    assert reading["findings"] == 0
