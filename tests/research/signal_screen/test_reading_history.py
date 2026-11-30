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
    COULD_NOT_TELL,
    LONGER_HISTORY_FEED,
    OUTCOMES,
    RULE,
    RULE_ON_ANOTHER_FEED,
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
    # Rows that read volume: on bars from another feed their findings wait.
    {"id": "d.vol_up", "predicts": "higher", "reads_volume": True},
    {"id": "d.vol_down", "predicts": "lower", "reads_volume": True},
]
# The longer history: SIP bars, on a platform that trades on IEX.
LONGER = {"history_feed": "sip", "traded_feed": "iex"}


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


def _read(cells, pieces=HALVES, **feeds):
    return read_history_into_g10(cells=cells, rows=ROWS, cost_bp=COST, pieces=pieces, **feeds)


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
        # Added by the user on 2026-11-29 for a history on another feed.
        "could_not_tell",
        "waits_for_feed",
    ]
    assert OUTCOMES["could_not_tell"][1].startswith("the last word for this library")
    assert OUTCOMES["waits_for_feed"][1].startswith("not candidates to build")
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


# --------------------------------------------------------------------- another feed
#
# Decided by the user on 2026-11-29, after the first run (IEX daily bars) read "not
# enough data" at every horizon and before any SIP bar was pulled: the screen, and
# nothing else, reads SIP daily bars from 2016. Library v2 is tested as it was.


def test_on_the_platforms_own_feed_the_rule_reads_as_it_did():
    """Bars from the feed the platform trades on, or no feed told: no finding waits and
    "not enough data" still reopens the feed question."""
    for feeds in ({}, {"history_feed": "iex", "traded_feed": "iex"}, {"history_feed": "iex"}):
        volume = _cell("d.vol_up")
        reading = _read([volume, _noise("r.top", "sessions:21", luck_high=60.0)], **feeds)
        assert volume["finding"] and volume["tradeable"] and not volume["waits_for_feed"]
        assert _keys(reading) == ["single_name_tradeable"]
        assert (reading["findings"], reading["waiting_for_feed"]) == (1, 0)
        assert reading["found_waiting"] == [] and reading["rule"] == RULE
        assert reading["short_reads"] == "not enough data"
        assert [h["waiting_for_feed"] for h in reading["by_horizon"]] == [0, 0]
        short = _read([_noise(horizon="sessions:21", luck_high=60.0)], **feeds)
        assert _keys(short) == ["not_enough_data"]
        assert short["by_horizon"][0]["reads"] == "not enough data"


def test_a_finding_on_volume_waits_where_the_bars_are_from_another_feed():
    """Kept in the test, held back in the reading: reported and marked, not a candidate
    to build, not counted tradeable, and its horizon is read on what can be built."""
    volume = _cell("d.vol_up", "sessions:5", edge=30.0, luck_high=1.0)
    reading = _read([volume, _noise("r.top", "sessions:5", luck_high=3.0)], **LONGER)
    # It is a finding of the screen; it cannot be traded as is on the platform's feed.
    assert volume["finding"] and volume["waits_for_feed"] and not volume["tradeable"]
    assert (reading["findings"], reading["tradeable"]) == (0, 0)
    assert (reading["waiting_for_feed"], reading["cells_waiting_for_feed"]) == (1, 1)
    assert reading["cells_that_are_findings"] == 0
    assert reading["found"] == [] and reading["predicting_higher"] == 0
    (waiting,) = reading["found_waiting"]
    assert (waiting["row"], waiting["horizon"], waiting["waits_for_feed"]) == (
        "d.vol_up",
        "sessions:5",
        True,
    )
    # The horizon: nothing that can be built, luck under the 10 bp bar, one that waits.
    (horizon,) = reading["by_horizon"]
    assert (horizon["findings"], horizon["tradeable"], horizon["waiting_for_feed"]) == (0, 0, 1)
    assert horizon["reads"] == "nothing there"
    assert _keys(reading) == ["nothing_there", "waits_for_feed"]
    held = reading["applies"][1]
    assert held["findings"] == 1 and held["rows"] == ["d.vol_up at 5 sessions"]
    assert held["direction"].startswith("not candidates to build")
    assert (reading["history_feed"], reading["traded_feed"]) == ("sip", "iex")


def test_a_finding_that_waits_picks_no_outcome_beside_one_that_can_be_built():
    volume, ranked = _cell("d.vol_up"), _cell("r.top")
    reading = _read([volume, ranked], **LONGER)
    # Without the hold-back both would be candidates and the order the user's.
    assert _keys(reading) == ["ranking_tradeable", "waits_for_feed"]
    assert [outcome["findings"] for outcome in reading["applies"]] == [1, 1]
    assert reading["note"] is None
    assert (reading["findings"], reading["tradeable"], reading["waiting_for_feed"]) == (1, 1, 1)
    assert [entry["row"] for entry in reading["found"]] == ["r.top"]
    assert ranked["tradeable"] and not ranked["waits_for_feed"]
    (horizon,) = reading["by_horizon"]
    assert (horizon["findings"], horizon["waiting_for_feed"]) == (1, 1)
    assert horizon["reads"] == "findings"


def test_a_volume_row_that_predicts_lower_waits_too_and_is_no_exit():
    reading = _read([_cell("d.vol_down", luck_high=1.0)], **LONGER)
    assert _keys(reading) == ["nothing_there", "waits_for_feed"]
    assert reading["predicting_lower"] == 0 and reading["waiting_for_feed"] == 1


def test_a_row_at_a_horizon_that_waits_counts_once_on_either_return():
    cells = [
        _cell("d.vol_up", "sessions:5", "excess", luck_high=1.0),
        _cell("d.vol_up", "sessions:5", "raw", luck_high=1.0),
        _cell("d.vol_up", "sessions:21", "raw", luck_high=1.0),
    ]
    reading = _read(cells, **LONGER)
    assert (reading["waiting_for_feed"], reading["cells_waiting_for_feed"]) == (2, 3)
    assert [h["waiting_for_feed"] for h in reading["by_horizon"]] == [1, 1]


def test_only_rows_that_read_volume_wait_and_only_on_another_feed():
    # A row that reads prices is a candidate on any feed.
    ranked = _cell("r.top")
    assert _keys(_read([ranked], **LONGER)) == ["ranking_tradeable"]
    assert not ranked["waits_for_feed"]
    # After the platform's own switch the volume is the volume it trades on.
    volume = _cell("d.vol_up")
    switched = _read([volume], history_feed="sip", traded_feed="sip")
    assert _keys(switched) == ["single_name_tradeable"] and not volume["waits_for_feed"]
    # The feeds are compared as names, however they are written.
    assert _keys(_read([_cell("d.vol_up")], history_feed="IEX", traded_feed=" iex ")) == [
        "single_name_tradeable"
    ]
    # A cell that passes and is not a finding does not wait: there is nothing to hold.
    one_half = _cell("d.vol_up", second=-3.0, luck_high=1.0)
    reading = _read([one_half], **LONGER)
    assert not one_half["waits_for_feed"] and reading["waiting_for_feed"] == 0
    assert _keys(reading) == ["nothing_there"]


def test_not_enough_data_on_the_longer_history_is_the_last_word():
    """ "The last word for this library" (the user, 2026-11-29): the horizon reads
    "could not tell", which is not "nothing there", and the feed question is not
    reopened a second time."""
    assert LONGER_HISTORY_FEED == "sip" and COULD_NOT_TELL == "could not tell"

    def cells():
        return [
            _noise("r.top", "sessions:1", luck_high=2.1),  # reaches the 2 bp bar
            _noise("r.top", "sessions:5", luck_high=9.6),  # under the 10 bp bar
            _noise("r.top", "sessions:21", luck_high=30.4),  # under the 42 bp bar
        ]

    reading = _read(cells(), **LONGER)
    assert _keys(reading) == ["nothing_there", "could_not_tell"]
    assert reading["applies"][0]["horizons"] == ["5 sessions", "21 sessions"]
    assert reading["applies"][1]["horizons"] == ["1 session"]
    assert reading["applies"][1]["direction"].startswith("the last word for this library")
    assert "which is not 'nothing there'" in reading["applies"][1]["direction"]
    assert "feed question" not in reading["applies"][1]["direction"]
    assert [h["reads"] for h in reading["by_horizon"]] == [
        "could not tell",
        "nothing there",
        "nothing there",
    ]
    assert reading["short_reads"] == "could not tell"
    assert reading["note"].startswith("the horizons read differently")
    # The same cells on the first history: the question is reopened, as adopted.
    first = _read(cells(), history_feed="iex", traded_feed="iex")
    assert _keys(first) == ["nothing_there", "not_enough_data"]
    assert first["by_horizon"][0]["reads"] == "not enough data"
    # It follows the history, not the platform: once both are SIP there is still no
    # longer history to ask for.
    assert _keys(_read(cells(), history_feed="sip", traded_feed="sip")) == [
        "nothing_there",
        "could_not_tell",
    ]


def test_the_rule_says_when_it_was_amended_for_another_feed():
    assert RULE_ON_ANOTHER_FEED.startswith(RULE)
    assert RULE_ON_ANOTHER_FEED.endswith(
        "amended on 2026-11-29 for a history on another feed, after the first run was read "
        "and before any of its bars was pulled"
    )
    assert _read([_noise()], **LONGER)["rule"] == RULE_ON_ANOTHER_FEED
    assert _read([_noise()], history_feed="sip", traded_feed="sip")["rule"] == RULE_ON_ANOTHER_FEED
    assert _read([_noise()], history_feed="iex", traded_feed="sip")["rule"] == RULE_ON_ANOTHER_FEED
    assert _read([_noise()], history_feed="iex", traded_feed="iex")["rule"] == RULE
    assert _read([_noise()])["rule"] == RULE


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
