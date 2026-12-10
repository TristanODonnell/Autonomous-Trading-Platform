"""run_history_screen: library v2 on a long daily history, end to end.

Two controls stand behind every other test here. A history with an effect planted in it
(the names that rose most over five sessions fall after) has to be found, among the rows
that rank names, and read into G10 as the rule says. A history of pure noise has to pass
nothing through the whole of v2.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
import pytest

from autonomous_trading_platform.application.services import history_screen_service
from autonomous_trading_platform.application.services.daily_history_loader import DailyHistory
from autonomous_trading_platform.application.services.history_screen_service import (
    HistoryScreenError,
    HistoryScreenSource,
    run_history_reach,
    run_history_screen,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.research.signal_screen.history import (
    FAILURES,
    HALVES,
    HISTORY_HORIZONS,
    LEFT_OUT,
    LeftOut,
    left_out_sessions,
)
from autonomous_trading_platform.research.signal_screen.libraries import V1, V2, V3
from autonomous_trading_platform.research.signal_screen.library import Library
from autonomous_trading_platform.research.signal_screen.panel import forward_grid
from autonomous_trading_platform.research.signal_screen.reach import (
    PLANT_MULTIPLES,
    READ_OUT_NOWHERE,
    render_reach,
    run_reach,
)
from autonomous_trading_platform.research.signal_screen.reading_history import (
    RULE_ON_ANOTHER_FEED,
    read_history_into_g10,
)
from autonomous_trading_platform.research.signal_screen.reading_score import (
    NO_EDGE_PAYS,
    no_edge_above,
)
from autonomous_trading_platform.research.signal_screen.reading_score import RULE as SCORE_RULE
from autonomous_trading_platform.research.signal_screen.report import render_report
from autonomous_trading_platform.research.signal_screen.screen import ScreenSettings

FIRST = date(2021, 1, 4)
ALWAYS = [(date(2000, 1, 3), None)]


def _weekdays(count: int, first: date = FIRST) -> list[date]:
    days: list[date] = []
    day = first
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def _closes(sessions: int, names: int, *, seed: int, reversal: float = 0.0) -> np.ndarray:
    """Closes of ``names`` names over ``sessions`` sessions. With ``reversal``, the
    return of session t falls by that much for each deviation a name's 5-session change,
    read at the close of t - 2, stands above the other names': a decision at the close
    of D that trades at the close of D + 1 earns it on D + 2, and not a day sooner."""
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0003, 0.015, (sessions, names))
    closes = np.empty((sessions, names))
    closes[0] = 100.0
    for t in range(1, sessions):
        moved = noise[t]
        if reversal and t >= 7:
            change = closes[t - 2] / closes[t - 7] - 1
            moved = moved - reversal * (change - change.mean()) / change.std()
        closes[t] = closes[t - 1] * (1 + moved)
    return closes


def _frame(days: list[date], closes: np.ndarray, *, seed: int = 1) -> pd.DataFrame:
    sessions, names = closes.shape
    volume = np.random.default_rng(seed).integers(1_000, 9_000, (sessions, names)).astype(float)
    return pd.DataFrame(
        {
            "symbol": np.repeat([f"N{index:02d}" for index in range(names)], sessions),
            "session": days * names,
            "adjusted_close": closes.T.reshape(-1),
            "adjusted_volume": volume.T.reshape(-1),
        }
    )


def _source(
    days, frame, *, spells=None, last_day=None, feed="iex", traded_feed=None
) -> HistoryScreenSource:
    symbols = sorted(frame["symbol"].unique())
    return HistoryScreenSource(
        history=DailyHistory(
            dataset_version_id="daily_history_test",
            first_day=days[0],
            last_day=last_day or days[-1],
            feed=feed,
            index_name="sp500",
            content_hash="c" * 64,
            frame=frame,
        ),
        spells=spells if spells is not None else {symbol: ALWAYS for symbol in symbols},
        sessions_between=lambda first, last: [day for day in days if first <= day <= last],
        traded_feed=traded_feed,
    )


def _rows(*ids: str) -> Library:
    """Some of v2's rows under v2's name: a rehearsal on the data v2 is declared for."""
    by_id = {row.id: row for row in V2.rows}
    return Library(name="v2", rows=tuple(by_id[row_id] for row_id in ids))


def _cell(report, row: str, horizon: str = "sessions:1", returns: str = "excess"):
    return next(
        cell
        for cell in report["cells"]
        if (cell["row"], cell["horizon"], cell["returns"]) == (row, horizon, returns)
    )


# --------------------------------------------------------------------- the two controls


@pytest.fixture(scope="module")
def planted():
    # 126 sessions before the first one observed, then 450: the slowest row here, held
    # 21 sessions, has its other days 148 sessions away and needs three times that.
    days = _weekdays(576)
    closes = _closes(576, 50, seed=7, reversal=0.0015)
    library = _rows("r.rev_1w_top", "r.rev_1w_bottom", "r.mom_6_1_top", "d.above_sma20")
    return run_history_screen(
        _source(days, _frame(days, closes)),
        library=library,
        settings=ScreenSettings(flips=2_000),
    )


def test_a_planted_reversal_is_found_among_the_rows_that_rank_names(planted):
    assert planted["summary"]["cells"] == 4 * 4 * 2 and planted["summary"]["tested"] == 32
    top = _cell(planted, "r.rev_1w_top")
    bottom = _cell(planted, "r.rev_1w_bottom")
    for cell in (top, bottom):
        assert cell["passes"] and cell["finding"] and cell["tradeable"]
        # Each half on its own, and most names.
        assert cell["edge_by_piece_bp"]["first_half"] > 0
        assert cell["edge_by_piece_bp"]["second_half"] > 0
        assert cell["names_positive"] > 0.5
        assert cell["p_value"] == pytest.approx(1 / (cell["flips"] + 1))
    # About 21 bp a session was planted in the top and the bottom fifth (1.4 deviations).
    assert 12 < top["edge_bp"] < 30 and 12 < bottom["edge_bp"] < 30
    # The top fifth is predicted lower: its return after a firing is under other days'.
    assert top["after_firing_bp"] < top["on_other_days_bp"]
    assert bottom["after_firing_bp"] > bottom["on_other_days_bp"]


def test_the_rows_with_nothing_planted_are_not_findings(planted):
    for row in ("r.mom_6_1_top", "d.above_sma20"):
        cells = [cell for cell in planted["cells"] if cell["row"] == row]
        assert len(cells) == 8 and not any(cell["finding"] for cell in cells), row


def test_the_planted_reversal_is_read_into_g10_as_the_rule_says(planted):
    reading = planted["reading"]
    assert reading["rule"].startswith("adopted by the user on 2026-11-27")
    assert reading["readable"] and reading["cost_bp"] == 2.0
    # The row that predicts higher picks the direction; it ranks names.
    assert [outcome["key"] for outcome in reading["applies"]] == ["ranking_tradeable"]
    assert reading["predicting_higher"] >= 1 and reading["predicting_lower"] >= 1
    assert all(entry["ranks"] for entry in reading["found"])
    assert {entry["row"] for entry in reading["found"]} == {"r.rev_1w_top", "r.rev_1w_bottom"}
    text = render_report(planted)
    assert "Reading into G10 (rule adopted by the user on 2026-11-27" in text
    assert "tradeable findings among the rows that rank names" in text
    assert "a finding, tradeable as is" in text
    # Amended by the user on 2026-11-28. A finding is a candidate, said beside the
    # findings; and each horizon's bar is the cost for every session held.
    assert reading["rule"].endswith(
        "amended by the user on 2026-11-28, before any daily bar was pulled"
    )
    assert "A finding is a candidate, not a result: of 40 made-up markets" in text
    assert [h["bar_bp"] for h in reading["by_horizon"]] == [2.0, 10.0, 20.0, 42.0]
    assert "bar (bp)" in text
    assert "stays under its bar, the cost for every session held at a 2 bp cost" in text


def test_what_the_screen_read_is_reported(planted):
    source = planted["source"]
    assert source["dataset_version"] == "daily_history_test" and source["feed"] == "iex"
    # The slowest of the four rows reaches back 126 sessions: every row is observed after.
    days = _weekdays(576)
    assert source["warmup_sessions"] == 126 and source["sessions"] == 450
    assert source["first_bar_day"] == days[0].isoformat()
    assert (source["first_session"], source["last_session"]) == (
        days[126].isoformat(),
        days[-1].isoformat(),
    )
    assert source["pieces"] == {
        "first_half": {
            "first": days[126].isoformat(),
            "last": days[350].isoformat(),
            "sessions": 225,
        },
        "second_half": {
            "first": days[351].isoformat(),
            "last": days[575].isoformat(),
            "sessions": 225,
        },
    }
    assert source["holdout_start"] == HOLDOUT_START.isoformat()
    assert source["names"] == 50 and source["names_without_bars"] == []
    assert source["bars_read"] == 576 * 50 and source["bars_not_read"] == 0
    # Every name has a bar every day; the last session's decision has no next day.
    assert source["names_counted_per_session"] == {"fewest": 0, "middle": 50.0, "most": 50}
    assert source["failures"] == {}
    daily = planted["scales"]["daily"]
    assert [h["key"] for h in daily["horizons"]] == [
        "sessions:1",
        "sessions:5",
        "sessions:10",
        "sessions:21",
    ]
    assert daily["sessions"] == 450 and daily["slots"] == 1 and daily["names"] == 50
    # 449 decisions a name; a return to N sessions after the entry needs N more days.
    assert [h["measured"] for h in daily["horizons"]] == [(449 - n) * 50 for n in (1, 5, 10, 21)]
    assert all(h["stale"] == 0 and h["written_off"] == 0 for h in daily["horizons"])
    assert planted["settings"]["pieces"] == ["first_half", "second_half"]
    assert planted["settings"]["declared"] is False  # 2,000 flips: a rehearsal


# --------------------------------------------------------------------- another feed
#
# Decided by the user on 2026-11-29: the screen, and nothing else, reads SIP daily bars
# from 2016, on a platform that trades on IEX.


def test_the_feeds_reach_the_reading_and_what_was_read_names_both():
    days = _weekdays(200)
    library = _rows("d.vol20_strong_up", "d.above_sma20", "r.rev_1w_top")
    source = _source(days, _frame(days, _closes(200, 30, seed=11)), feed="sip", traded_feed="iex")
    # 200 draws of luck: the smallest p-value there can be is 1 in 201, and passing
    # alone among 24 cells takes 1 in 240. Nothing passes, whatever the noise holds.
    report = run_history_screen(source, library=library, settings=ScreenSettings(flips=200))
    assert report["summary"]["cells"] == 24 and report["summary"]["passed"] == 0
    assert (report["source"]["feed"], report["source"]["traded_feed"]) == ("sip", "iex")
    reading = report["reading"]
    assert (reading["history_feed"], reading["traded_feed"]) == ("sip", "iex")
    assert reading["rule"] == RULE_ON_ANOTHER_FEED
    # The rows say which of them read volume: the rule holds those findings back.
    assert {row["id"]: row["reads_volume"] for row in report["rows"]} == {
        "d.vol20_strong_up": True,
        "d.above_sma20": False,
        "r.rev_1w_top": False,
    }
    assert reading["waiting_for_feed"] == 0 and reading["found_waiting"] == []
    # On the longer history no horizon reads "not enough data": it is the last word.
    assert reading["short_reads"] == "could not tell"
    assert {h["reads"] for h in reading["by_horizon"]} <= {"nothing there", "could not tell"}
    text = render_report(report)
    assert "Bars daily_history_test (feed sip), " in text
    assert "NOT THE FEED THE PLATFORM TRADES ON (iex): a screen-only exception" in text
    # No finding waits, so the table has no column for them.
    assert "wait for the feed" not in text


def test_on_the_platforms_own_feed_the_report_says_nothing_of_another(planted):
    assert planted["source"]["traded_feed"] is None
    assert planted["reading"]["waiting_for_feed"] == 0
    assert all(not cell["waits_for_feed"] for cell in planted["cells"])
    text = render_report(planted)
    assert "Bars daily_history_test (feed iex), " in text
    assert "NOT THE FEED" not in text and "wait for the feed" not in text


def test_a_finding_held_back_for_the_feed_is_shown_as_waiting(planted):
    """The planted reversal, read again as if its bottom-fifth row read volume and the
    bars were SIP's on a platform that trades on IEX. The row is still found; it is
    marked, and what is built from is what is left."""
    report = copy.deepcopy(planted)
    rows = [{**row, "reads_volume": row["id"] == "r.rev_1w_bottom"} for row in report["rows"]]
    report["reading"] = read_history_into_g10(
        cells=report["cells"],
        rows=rows,
        cost_bp=2.0,
        pieces=HALVES,
        history_feed="sip",
        traded_feed="iex",
    )
    report["source"] = {**report["source"], "feed": "sip", "traded_feed": "iex"}
    reading = report["reading"]
    assert {entry["row"] for entry in reading["found_waiting"]} == {"r.rev_1w_bottom"}
    assert {entry["row"] for entry in reading["found"]} == {"r.rev_1w_top"}
    assert reading["waiting_for_feed"] >= 1 and reading["predicting_higher"] == 0
    # The top fifth predicts lower: with the bottom fifth held back there is an exit
    # and no direction, where the same result on IEX read a ranking family.
    assert [outcome["key"] for outcome in reading["applies"]] == ["only_lower", "waits_for_feed"]
    held = _cell(report, "r.rev_1w_bottom")
    assert held["finding"] and held["waits_for_feed"] and not held["tradeable"]
    text = render_report(report)
    assert "a finding on volume the platform's feed does not carry: waits for the feed" in text
    assert "findings on rows that read volume, on a feed the platform does not trade on" in text
    assert "    rows: r.rev_1w_bottom at " in text
    # The table by horizon gains a column for them.
    assert "wait for the feed" in text
    # The run it was read from is as it was.
    assert _cell(planted, "r.rev_1w_bottom")["tradeable"]


@pytest.mark.parametrize("feed", ["iex", "sip"])
def test_the_feed_the_platform_trades_on_is_its_setting(monkeypatch, feed):
    monkeypatch.setenv("ALPACA_DATA_FEED", feed)
    assert history_screen_service._traded_feed() == feed


def test_noise_passes_nothing_through_the_whole_of_v2():
    """Five years of 40 names of noise, all 52 rows at all four horizons. Fewer draws
    of luck than declared (a rehearsal): the first threshold cannot be reached then, so this
    holds the wiring and the counts, and that nothing is read as found."""
    days = _weekdays(1_260)
    closes = _closes(1_260, 40, seed=11)
    report = run_history_screen(
        _source(days, _frame(days, closes)), library=V2, settings=ScreenSettings(flips=200)
    )
    library = report["library"]
    assert (library["name"], library["hash"], library["complete"]) == (
        "v2",
        V2.content_hash(),
        True,
    )
    summary = report["summary"]
    assert (
        summary["cells"] == 416 and summary["tested"] + sum(summary["not_tested"].values()) == 416
    )
    assert summary["passed"] == 0
    # Every one of the 52 rows has a value somewhere and holds somewhere.
    assert len(report["rows"]) == 52
    assert all(row["decisions_with_value"] > 0 for row in report["rows"])
    ranked = [row for row in report["rows"] if row.get("ranks")]
    assert len(ranked) == 12
    # A fifth of 40 names, every observed session with a next day: 8 a session.
    assert {row["decisions_held"] for row in ranked} == {8 * 1_007}
    # The slowest row (12 months back) sets the first observed session for all of them.
    assert report["source"]["warmup_sessions"] == 252 and report["source"]["sessions"] == 1_008
    momentum = _cell(report, "r.mom_12_1_top", "sessions:21")
    # Other days are further off than the 252 sessions the row reads back and the 21
    # it is held, together.
    assert momentum["tested"] and momentum["sessions_apart"] == 274
    # Every entry is a close, so a return held 21 sessions is measured against luck a
    # day at a time, in weeks: 1,008 sessions are 202 of them.
    assert (momentum["luck_parts"], momentum["flip_block_sessions"]) == ("days", 5)
    assert momentum["flip_blocks"] == 202 and momentum["flips"] == 200
    one_session = _cell(report, "r.mom_12_1_top", "sessions:1")
    assert (one_session["luck_parts"], one_session["flip_block_sessions"]) == ("sessions", 5)
    reading = report["reading"]
    assert reading["findings"] == 0 and reading["readable"]
    assert {outcome["key"] for outcome in reading["applies"]} <= {
        "nothing_there",
        "not_enough_data",
    }
    assert [h["cells_tested"] for h in reading["by_horizon"]] == [
        sum(1 for c in report["cells"] if c["tested"] and c["horizon"] == key)
        for key in ("sessions:1", "sessions:5", "sessions:10", "sessions:21")
    ]


# --------------------------------------------------------------------- who is counted


def test_a_name_is_counted_while_it_is_a_member_and_one_without_bars_is_named():
    days = _weekdays(400)
    closes = _closes(400, 30, seed=3)
    frame = _frame(days, closes)
    spells = {symbol: ALWAYS for symbol in sorted(frame["symbol"].unique())}
    # N00 leaves the index on session 200; ABSENT is a member the history has no bars of.
    spells["N00"] = [(date(2000, 1, 3), days[200])]
    spells["ABSENT"] = ALWAYS
    library = _rows("r.rev_1w_top", "d.above_sma20")
    report = run_history_screen(
        _source(days, frame, spells=spells),
        library=library,
        settings=ScreenSettings(flips=100),
    )
    source = report["source"]
    assert source["warmup_sessions"] == 20 and source["names"] == 30
    assert source["names_without_bars"] == ["ABSENT"]
    assert source["names_counted_per_session"]["most"] == 30
    # From the decision of session 199 on (it would trade on session 200) N00 is out.
    row = next(r for r in report["rows"] if r["id"] == "d.above_sma20")
    assert row["decisions_with_value"] == 29 * 379 + (199 - 20)


def test_holdings_in_a_failed_name_are_written_off_and_said_so():
    days = _weekdays(300)
    closes = _closes(300, 30, seed=5)
    frame = _frame(days, closes)
    # N03 trades for the last time on session 150.
    frame = frame[~((frame["symbol"] == "N03") & (frame["session"] > days[150]))]
    library = _rows("d.above_sma20")
    run = lambda failures: run_history_screen(  # noqa: E731
        _source(days, frame),
        library=library,
        settings=ScreenSettings(flips=100),
        failures=failures,
    )
    failed = run({"N03": days[150]})
    assert failed["source"]["failures"] == {"N03": days[150].isoformat()}
    horizons = {h["key"]: h for h in failed["scales"]["daily"]["horizons"]}
    # Entered on its last 1, 5, 10 and 21 days and still open after it.
    assert [horizons[f"sessions:{n}"]["written_off"] for n in (1, 5, 10, 21)] == [1, 5, 10, 21]
    # Named as nothing but an ending, the same holdings keep the last price.
    kept = run({})
    assert kept["source"]["failures"] == {}
    horizons = {h["key"]: h for h in kept["scales"]["daily"]["horizons"]}
    assert [horizons[f"sessions:{n}"]["written_off"] for n in (1, 5, 10, 21)] == [0, 0, 0, 0]
    assert [horizons[f"sessions:{n}"]["stale"] for n in (1, 5, 10, 21)] == [1, 5, 10, 21]


# --------------------------------------------------------------------- refusals


def test_a_library_is_run_on_the_data_it_was_declared_for():
    days = _weekdays(300)
    source = _source(days, _frame(days, _closes(300, 12, seed=2)))
    with pytest.raises(HistoryScreenError, match="library v1 is not declared for a daily history"):
        run_history_screen(source, library=V1)


def test_nothing_from_the_holdout_is_read():
    days = _weekdays(300)
    frame = _frame(days, _closes(300, 12, seed=2))
    library = _rows("d.above_sma20")
    with pytest.raises(HistoryScreenError, match=f"nothing from {HOLDOUT_START} on may be read"):
        run_history_screen(_source(days, frame, last_day=HOLDOUT_START), library=library)
    # A window that ends before the holdout, with one bar dated inside it.
    late = frame.copy()
    late.loc[late.index[-1], "session"] = HOLDOUT_START + timedelta(days=2)
    with pytest.raises(HistoryScreenError, match="holds a bar dated"):
        run_history_screen(_source(days, late), library=library)


def test_a_history_shorter_than_the_slowest_row_or_empty_is_refused():
    days = _weekdays(200)
    frame = _frame(days, _closes(200, 12, seed=2))
    with pytest.raises(HistoryScreenError, match="reaches back 252: no session is left"):
        run_history_screen(_source(days, frame), library=V2)
    nothing = frame.assign(adjusted_volume=0.0)
    with pytest.raises(HistoryScreenError, match="no name in the history has a bar with trades"):
        run_history_screen(_source(days, nothing), library=_rows("d.above_sma20"))


def test_a_named_failure_that_still_trades_stops_the_run():
    days = _weekdays(300)
    frame = _frame(days, _closes(300, 12, seed=2))
    with pytest.raises(HistoryScreenError, match="N03 is named as a failure that last traded"):
        run_history_screen(
            _source(days, frame), library=_rows("d.above_sma20"), failures={"N03": days[100]}
        )


# ------------------------------------------------------------ what the screen could see

REACH_ROWS = ("r.rev_1w_top", "r.rev_1w_bottom", "r.mom_6_1_top", "d.above_sma20")
REACH_SETTINGS = ScreenSettings(flips=2_000)


def _reversal_source() -> HistoryScreenSource:
    """The history of the ``planted`` fixture: 576 sessions of 50 names, the names that
    rose most over five sessions falling after."""
    days = _weekdays(576)
    return _source(days, _frame(days, _closes(576, 50, seed=7, reversal=0.0015)))


def _noise_source() -> HistoryScreenSource:
    days = _weekdays(576)
    return _source(days, _frame(days, _closes(576, 50, seed=21)))


def _keys(value, found: set[str] | None = None) -> set[str]:
    """Every key anywhere in a report."""
    found = set() if found is None else found
    if isinstance(value, dict):
        for key, inner in value.items():
            found.add(str(key))
            _keys(inner, found)
    elif isinstance(value, list):
        for inner in value:
            _keys(inner, found)
    return found


@pytest.fixture(scope="module")
def reach():
    """What four rows could see on noise, on all three kinds of return, as one of 8
    cells and of 48, with a drift planted on a placebo of every row."""
    return run_history_reach(
        _noise_source(),
        library=_rows(*REACH_ROWS),
        kinds=("excess", "raw", "residual"),
        cells_tried=(8, 48),
        plants=4,
        settings=REACH_SETTINGS,
    )


def test_what_the_screen_could_see_reads_out_no_edge_and_no_p_value(reach):
    keys = _keys(reach)
    assert not {key for key in keys for word in READ_OUT_NOWHERE if word in key}
    assert "no edge, p-value or hit rate" in reach["what"]
    # Four rows at four horizons on three kinds of return, every one tested.
    assert len(reach["cells"]) == 4 * 4 * 3 and all(cell["tested"] for cell in reach["cells"])
    assert reach["library"]["rows_run"] == 4 and reach["settings"]["cells_tried"] == [8, 48]
    assert reach["settings"]["returns"] == ["excess", "raw", "residual"]
    # The same history, sessions and halves as a run reads.
    source = reach["source"]
    assert (source["warmup_sessions"], source["sessions"], source["names"]) == (126, 450, 50)
    assert set(source["pieces"]) == set(HALVES)


def test_the_reach_of_a_cell_is_in_bp_a_holding_and_percent_a_year(reach):
    for cell in reach["cells"]:
        few, many = cell["reach"]["8"], cell["reach"]["48"]
        held = cell["sessions_held"]
        for one in (few, many):
            # Found four times in five takes more than passing alone does.
            assert one["found_4_in_5_bp"] > one["passes_alone_bp"] > 0
            assert one["found_4_in_5_a_year_pct"] == pytest.approx(
                one["found_4_in_5_bp"] * 252 / held / 100, abs=0.001
            )
        # The more cells a run tests, the more each has to show.
        assert many["passes_alone_bp"] > few["passes_alone_bp"]
        assert cell["luck_sd_bp"] > 0 and cell["flips"] == 2_000
    lines = {(line["returns"], line["horizon"]): line for line in reach["by_horizon"]}
    assert len(lines) == 3 * 4
    line = lines["excess", "sessions:5"]
    assert (line["cells"], line["tested"]) == (4, 4)
    # 2 bp for every session held is the same 5.04% a year at every horizon.
    assert {line["bar_a_year_pct"] for line in reach["by_horizon"]} == {5.04}
    found = line["found_4_in_5_a_year_pct"]["8"]
    assert found["cannot_pass"] == 0
    assert found["sharpest_quarter"] <= found["middle"] <= found["bluntest_quarter"]
    values = sorted(
        cell["reach"]["8"]["found_4_in_5_a_year_pct"]
        for cell in reach["cells"]
        if (cell["returns"], cell["horizon"]) == ("excess", "sessions:5")
    )
    assert found["middle"] == pytest.approx(np.median(values), abs=0.01)


def test_a_run_holds_every_cell_to_the_number_its_reach_gave(planted):
    """The screen is run and the reach worked out, apart, on the same history with an
    effect planted in it. Every cell's p-value passes alone when, and only when, its
    edge is above the number the reach gave it: on cells that pass and cells that do not."""
    could = run_history_reach(
        _reversal_source(),
        library=_rows(*REACH_ROWS),
        kinds=("excess", "raw"),
        cells_tried=(32,),
        settings=REACH_SETTINGS,
    )
    assert could["plants"]["placebos"] == [] and could["sensitivity"] is None
    sides = set()
    for cell in could["cells"]:
        ran = _cell(planted, cell["row"], cell["horizon"], cell["returns"])
        assert (cell["firings"], cell["flip_blocks"]) == (ran["firings"], ran["flip_blocks"])
        passes_alone = ran["p_value"] <= 1 / 32 * 0.10
        assert passes_alone == (ran["edge_bp"] > cell["reach"]["32"]["passes_alone_bp"])
        sides.add(passes_alone)
    assert sides == {True, False}


def test_a_drift_planted_on_placebos_is_found_as_often_as_the_reach_says(reach):
    plants = reach["plants"]
    assert plants["cells"] == 8 and plants["multiples"] == list(PLANT_MULTIPLES)
    # Never on raw returns: a placebo that keeps a row's days keeps its timing of the market.
    assert plants["kinds"] == ["excess", "residual"]
    assert len(plants["placebos"]) == 4 * 4 * 2
    assert {record["firings_of"] for record in plants["placebos"]} == set(REACH_ROWS)
    assert {record["placebo"] for record in plants["placebos"]} == {1}  # one a row
    for record in plants["placebos"]:
        if record["planted"]:
            assert record["target_bp"] > 0 and record["share_of_drift_measured"] > 0.05
            for read in record["multiples"].values():
                assert read["finding"] <= read["passes_alone"]  # a finding passes first
        else:
            assert record["reason"] and record["multiples"] == {}
    for summary in plants["summary"]:
        count = summary["planted"]
        assert count >= 12  # nearly every placebo could be planted on
        half, whole, more = (summary["multiples"][str(m)] for m in PLANT_MULTIPLES)
        # A drift of the reported size is expected to pass in four placebos of five,
        # by the definition of the number; half of it in few, half as much again in
        # nearly all. What the whole rule then found is near what was expected.
        assert whole["expected_to_pass"] == pytest.approx(0.8 * count, abs=0.05 * count)
        assert half["expected_to_pass"] < 0.45 * count < 0.95 * count < more["expected_to_pass"]
        assert half["passes_alone"] <= whole["passes_alone"] <= more["passes_alone"]
        assert more["passes_alone"] >= 0.85 * count and half["passes_alone"] <= 0.6 * count
        assert abs(whole["passes_alone"] - whole["expected_to_pass"]) <= 0.3 * count
        assert more["findings"] >= 0.7 * count


def test_the_residual_return_says_how_many_decisions_have_a_sensitivity(reach):
    known = reach["sensitivity"]
    assert (known["window_sessions"], known["fewest_days"]) == (252, 126)
    # Every name has 126 sessions of bars before the first one observed.
    assert known["decisions_with_one"] == known["decisions_counted"] > 0
    # Fifty names of noise each move with their own mean one for one, give or take.
    assert 0.7 < known["spread"]["middle"] < 1.3
    assert known["spread"]["5%"] < known["spread"]["middle"] < known["spread"]["95%"]
    # On noise with no market in it, taking the market off at a slope changes little.
    by = {(c["row"], c["horizon"], c["returns"]): c["luck_sd_bp"] for c in reach["cells"]}
    for (row, horizon, kind), spread in by.items():
        if kind == "residual":
            assert spread == pytest.approx(by[row, horizon, "excess"], rel=0.25)


def test_the_reach_is_shown_as_text(reach):
    text = render_reach(reach)
    assert text.startswith("What the screen could see: library v2, 4 of 4 rows")
    assert "NOT the declared settings" in text  # 2,000 draws, not the 10,000 declared
    assert "No edge, p-value or hit rate of any row is read out" in text
    assert "daily_history_test (feed iex), 450 sessions" in text
    assert (
        "less the other names" in text and "less the market at the name's own sensitivity" in text
    )
    assert "if 8" in text and "if 48" in text
    assert "The bar (the cost for every session held): 5.0% a year." in text
    assert "Planted on the real returns, on placebos" in text and "as one of 8 cells" in text
    assert len([line for line in text.splitlines() if "1.5" in line]) >= 2


def test_too_few_draws_for_the_control_cannot_pass_and_say_so():
    could = run_history_reach(
        _noise_source(),
        library=_rows("r.rev_1w_top"),
        kinds=("excess",),
        cells_tried=(5_000,),
        plants=1,
        settings=ScreenSettings(flips=500),
    )
    # 1 / 501 is the smallest p-value, and 0.1 / 5,000 is asked.
    for cell in could["cells"]:
        assert cell["reach"]["5000"] == {
            "passes_alone_bp": None,
            "found_4_in_5_bp": None,
            "passes_alone_a_year_pct": None,
            "found_4_in_5_a_year_pct": None,
        }
    line = could["by_horizon"][0]["found_4_in_5_a_year_pct"]["5000"]
    assert line == {
        "cannot_pass": 1,
        "sharpest_quarter": None,
        "middle": None,
        "bluntest_quarter": None,
    }
    assert "cannot pass" in render_reach(could)
    assert all(not record["planted"] for record in could["plants"]["placebos"])
    assert "cannot pass among 5000 cells" in could["plants"]["placebos"][0]["reason"]


def test_the_reach_reads_nothing_a_run_would_not():
    days = _weekdays(300)
    frame = _frame(days, _closes(300, 12, seed=2))
    asked = {"library": _rows("d.above_sma20"), "kinds": ("excess",), "cells_tried": (8,)}
    with pytest.raises(HistoryScreenError, match=f"nothing from {HOLDOUT_START} on may be read"):
        run_history_reach(_source(days, frame, last_day=HOLDOUT_START), **asked)
    with pytest.raises(HistoryScreenError, match="is not declared for a daily history"):
        run_history_reach(_source(days, frame), **{**asked, "library": V1})


def test_the_reach_refuses_what_it_cannot_measure():
    days = _weekdays(300)
    source = _source(days, _frame(days, _closes(300, 12, seed=2)))
    library = _rows("d.above_sma20")
    with pytest.raises(ValueError, match="the kinds of return are excess, raw, residual"):
        run_history_reach(source, library=library, kinds=("net",), cells_tried=(8,))
    with pytest.raises(ValueError, match="the kinds of return are"):
        run_history_reach(source, library=library, kinds=(), cells_tried=(8,))
    for cells_tried in ((), (0,), (2.5,)):
        with pytest.raises(ValueError, match="whole numbers of cells"):
            run_history_reach(source, library=library, kinds=("excess",), cells_tried=cells_tried)
    with pytest.raises(ValueError, match="plants cannot be negative"):
        run_history_reach(source, library=library, kinds=("excess",), cells_tried=(8,), plants=-1)
    # Handed panels with no sensitivities, the residual return cannot be measured.
    with pytest.raises(ValueError, match="needs each name's sensitivity"):
        run_reach(panels={"daily": None}, library=library, kinds=("residual",), cells_tried=(8,))


# --------------------------------------------------------------------- library v3


def test_a_library_that_is_only_measured_is_not_run(monkeypatch):
    # No library is held to this now (v3 was, until it was declared): one is put back.
    assert frozenset() == history_screen_service.MEASURED_ONLY
    monkeypatch.setattr(history_screen_service, "MEASURED_ONLY", frozenset({"v3"}))
    with pytest.raises(ValueError, match="library v3 is declared to be measured, not yet to be"):
        run_history_screen(_noise_source(), library=V3)
    # What it could see can still be worked out.
    could = run_history_reach(
        _noise_source(),
        library=V3,
        kinds=("residual",),
        cells_tried=(4,),
        settings=ScreenSettings(flips=200),
    )
    assert len(could["cells"]) == 4


def _long_noise_source() -> HistoryScreenSource:
    """1,100 sessions of 30 names. The score reaches back a year, and a firing is set
    against the same name's days more than a year away: a short history has none."""
    days = _weekdays(1_100)
    return _source(days, _frame(days, _closes(1_100, 30, seed=21)))


def test_a_history_too_short_for_the_score_is_measured_as_not_tested():
    could = run_history_reach(
        _noise_source(),
        library=V3,
        kinds=("residual",),
        cells_tried=(4,),
        settings=ScreenSettings(flips=200),
    )
    assert [cell["tested"] for cell in could["cells"]] == [False] * 4
    assert (
        "324 sessions are too few for other days 254 sessions away" in (could["cells"][0]["reason"])
    )


@pytest.fixture(scope="module")
def reach_v3():
    """What v3's one row could see on noise, on the return it is declared for, as one
    of its own 4 cells, with a drift planted on its placebo."""
    return run_history_reach(
        _long_noise_source(),
        library=V3,
        kinds=("residual",),
        cells_tried=(4,),
        plants=1,
        settings=ScreenSettings(flips=1_000),
    )


def test_what_v3_could_see_is_four_cells_and_reads_out_no_result(reach_v3):
    keys = _keys(reach_v3)
    assert not {key for key in keys for word in READ_OUT_NOWHERE if word in key}
    assert reach_v3["library"]["name"] == "v3" and reach_v3["library"]["rows_run"] == 1
    cells = reach_v3["cells"]
    assert [(c["row"], c["returns"], c["tested"]) for c in cells] == [
        ("s.v2_ideas_top", "residual", True)
    ] * 4
    assert [c["sessions_held"] for c in cells] == [1, 5, 10, 21]
    # The score reaches back a year: 1,100 sessions less 252 are observed, on 30 names,
    # and a fifth of them are in the top each session.
    source = reach_v3["source"]
    assert (source["warmup_sessions"], source["sessions"], source["names"]) == (252, 848, 30)
    assert cells[0]["firings"] == pytest.approx(0.2 * 848 * 30, rel=0.05)
    for cell in cells:
        found = cell["reach"]["4"]
        assert 0 < found["passes_alone_bp"] < found["found_4_in_5_bp"]
        assert found["found_4_in_5_a_year_pct"] > 0
    # A drift is planted on the row's placebo at each horizon, and read by the rule.
    plants = reach_v3["plants"]
    assert plants["kinds"] == ["residual"] and len(plants["placebos"]) == 4
    assert {record["firings_of"] for record in plants["placebos"]} == {"s.v2_ideas_top"}
    text = render_reach(reach_v3)
    assert text.startswith("What the screen could see: library v3, 1 of 1 rows")
    assert "if 4" in text


# ----------------------------------------------------------- library v3, declared and run

SCORE = "s.v2_ideas_top"
V3_SETTINGS = ScreenSettings(flips=1_000)  # as the ``reach_v3`` fixture


@pytest.fixture(scope="module")
def ran_v3():
    """Library v3 run on the noise ``reach_v3`` was measured on, at its settings."""
    return run_history_screen(_long_noise_source(), library=V3, settings=V3_SETTINGS)


def test_v3_is_run_on_the_residual_return_as_four_cells(ran_v3, reach_v3):
    assert ran_v3["library"]["name"] == "v3" and ran_v3["library"]["complete"]
    assert ran_v3["library"]["hash"] == V3.content_hash()
    assert ran_v3["settings"]["returns"] == ["residual"]
    cells = ran_v3["cells"]
    assert [(c["row"], c["returns"], c["tested"]) for c in cells] == [(SCORE, "residual", True)] * 4
    assert [c["horizon"] for c in cells] == [h.key for h in HISTORY_HORIZONS]
    assert ran_v3["summary"]["cells"] == ran_v3["summary"]["tested"] == 4
    # What was read is said as for a reach: the same history, and the same sensitivities.
    assert ran_v3["source"] == reach_v3["source"]
    assert ran_v3["sensitivity"] == reach_v3["sensitivity"]
    assert ran_v3["sensitivity"]["decisions_with_one"] > 0


def test_v3_is_read_against_what_its_own_run_could_see(ran_v3, reach_v3):
    """The reach beside each cell is the one the reach alone gives on the same history
    and settings, and the run holds the cell to it: it passes alone when, and only when,
    its edge is above that number."""
    reading = ran_v3["reading"]
    assert reading["rule"] == SCORE_RULE and reading["reads_against"] == "reach"
    assert reading["readable"] and reading["reach_cells"] == 4
    assert (reading["history_feed"], reading["traded_feed"]) == ("iex", None)
    lines = {line["horizon"]: line for line in reading["by_horizon"]}
    for cell, could in zip(ran_v3["cells"], reach_v3["cells"], strict=True):
        assert cell["reach"] == could["reach"]["4"]
        assert (cell["firings"], cell["flip_blocks"]) == (could["firings"], could["flip_blocks"])
        passes_alone = cell["p_value"] <= 1 / 4 * 0.10
        assert passes_alone == (cell["edge_bp"] > cell["reach"]["passes_alone_bp"])
        # One cell a horizon: the horizon's reach is the cell's.
        line = lines[cell["horizon"]]
        assert line["reach_bp"] == cell["reach"]["found_4_in_5_bp"]
        assert line["reach_a_year_pct"] == pytest.approx(
            could["reach"]["4"]["found_4_in_5_a_year_pct"], abs=0.001
        )
        assert line["bar_a_year_pct"] == 5.04
    # Noise: nothing is found, and each horizon says what the run could have seen.
    assert reading["findings"] == 0 and not any(cell["finding"] for cell in ran_v3["cells"])
    for line in lines.values():
        sees = line["reach_bp"] <= line["bar_bp"]
        assert line["sees_the_bar"] is sees
        assert line["reads"] == (NO_EDGE_PAYS if sees else no_edge_above(line["reach_a_year_pct"]))
    keys = {outcome["key"] for outcome in reading["applies"]}
    assert keys and keys <= {"no_edge_to_pay_costs", "no_edge_above_reach"}
    text = render_report(ran_v3)
    assert "Signal screen: library v3 (1 of 1 rows run)" in text
    assert f"Reading into G10 (rule {SCORE_RULE})" in text
    assert "found 4 in 5 (bp)" in text and "as one of its 4 cells" in text
    assert "daily closes, residual: less the market at the name's own sensitivity" in text


def test_a_planted_reversal_is_found_by_the_score_and_read_as_a_candidate():
    """Two of the score's six readings are reversal. With the names that rose most over
    five sessions falling after, the top fifth by the score earns more, and the rule
    reads it as a tradeable finding on the score."""
    days = _weekdays(1_100)
    source = _source(days, _frame(days, _closes(1_100, 30, seed=7, reversal=0.003)))
    report = run_history_screen(source, library=V3, settings=V3_SETTINGS)
    cell = _cell(report, SCORE, "sessions:1", "residual")
    assert cell["passes"] and cell["finding"] and cell["tradeable"]
    assert cell["edge_bp"] > cell["reach"]["passes_alone_bp"] > 0
    assert (
        cell["edge_by_piece_bp"]["first_half"] > 0 and cell["edge_by_piece_bp"]["second_half"] > 0
    )
    reading = report["reading"]
    assert [outcome["key"] for outcome in reading["applies"]] == ["score_tradeable"]
    assert "1 session" in reading["applies"][0]["horizons"]
    text = render_report(report)
    assert "tradeable findings on the score" in text and "a finding, tradeable as is" in text
    # Said beside the findings, with how often the rule reads one where there is none.
    assert (
        "A finding is a candidate, not a result: of 40 made-up markets with nothing in "
        "them, 2 read tradeable findings by this rule." in text
    )


def test_a_history_too_short_for_the_score_is_run_and_reads_nothing():
    report = run_history_screen(_noise_source(), library=V3, settings=ScreenSettings(flips=200))
    assert [cell["tested"] for cell in report["cells"]] == [False] * 4
    reading = report["reading"]
    assert {line["reads"] for line in reading["by_horizon"]} == {"not tested"}
    assert reading["applies"] == [] and "no cell could be read" in reading["note"]


def test_v2_is_read_as_it_was_by_its_own_rule_on_its_own_returns(planted):
    assert planted["settings"]["returns"] == ["excess", "raw"]
    assert "sensitivity" not in planted and "reach_cells" not in planted["reading"]
    assert "reads_against" not in planted["reading"]
    assert all("reach" not in cell for cell in planted["cells"])


def test_a_library_of_one_row_can_have_several_placebos(reach_v3):
    """One placebo is one draw of luck at each horizon. Asked for three, the one row has
    three: its firings handed round the names three times over, each read on its own."""
    could = run_history_reach(
        _long_noise_source(),
        library=V3,
        kinds=("residual",),
        cells_tried=(4,),
        plants=3,
        settings=ScreenSettings(flips=1_000),
    )
    placebos = could["plants"]["placebos"]
    assert [(record["placebo"], record["horizon"]) for record in placebos] == [
        (number, f"sessions:{held}") for number in (1, 2, 3) for held in (1, 5, 10, 21)
    ]
    assert {record["firings_of"] for record in placebos} == {"s.v2_ideas_top"}
    assert could["plants"]["summary"][0]["placebos"] == 12
    # The first is the one a reach asked for with a single placebo has, and the cells
    # of the row itself do not move with the number of placebos.
    assert placebos[:4] == reach_v3["plants"]["placebos"]
    assert could["cells"] == reach_v3["cells"]
    # The others are other placebos: other names fire, and luck is as wide for them
    # give or take, not the same.
    reaches = {
        number: [r["target_bp"] for r in placebos if r["placebo"] == number] for number in (1, 2, 3)
    }
    assert all(all(reaches[number]) for number in reaches)
    assert reaches[1] != reaches[2] != reaches[3] != reaches[1]
    for one, other in zip(reaches[1], reaches[2], strict=True):
        assert other == pytest.approx(one, rel=0.5)


# ------------------------------------------------------------ bars the provider has wrong

WRONG_SESSIONS, WRONG_NAMES = 760, 20


def _wrong_bars():
    """One made-up history twice: as it is, and with the bars of five names made wrong
    in the ways the provider's are; and the list that names those bars.

    The list does its work when nothing that is counted can tell the two apart."""
    days = _weekdays(WRONG_SESSIONS)
    right = _closes(WRONG_SESSIONS, WRONG_NAMES, seed=5)
    wrong = right.copy()
    other = np.random.default_rng(99)
    # A false move on one day: every close before it in other terms. Twice is exact in
    # floating point, so a reading wholly on one side of the day is the same to the bit.
    wrong[:300, 3] *= 2.0
    # Another company's prices over a stretch,
    wrong[280:331, 5] = other.uniform(20.0, 400.0, 51)
    # one wrong close, in a name with four weeks without a bar after it,
    wrong[290, 7] *= 0.25
    # another company's prices from the first session,
    wrong[:271, 9] = other.uniform(20.0, 400.0, 271)
    # and to the last.
    wrong[700:, 11] = other.uniform(20.0, 400.0, WRONG_SESSIONS - 700)
    listed = (
        LeftOut("N03", days[300], days[300], "a false move"),
        LeftOut("N05", days[280], days[330], "another company's prices"),
        LeftOut("N07", days[290], days[290], "one wrong close"),
        LeftOut("N09", None, days[270], "another company's prices from the first session"),
        LeftOut("N11", days[700], None, "and to the last"),
    )

    def source(closes: np.ndarray) -> HistoryScreenSource:
        frame = _frame(days, closes)
        halted = (frame["symbol"] == "N07") & frame["session"].isin(days[400:421])
        frame.loc[halted, "adjusted_volume"] = 0.0
        return _source(days, frame)

    return source(right), source(wrong), listed


def _read(source, listed, *, library=V2, also=V3.rows) -> dict[str, np.ndarray]:
    """Everything a counted decision reads, as the service lays it out: who is counted,
    every row, each sensitivity to the market, each return over every horizon."""
    loaded = history_screen_service._load(
        source, library=library, progress=None, failures={}, left_out=listed
    )
    panel = loaded.panel
    counted = np.isfinite(panel.grid([np.ones(len(made)) for made in panel.decisions]))
    sensitivity = history_screen_service._sensitivity(loaded)
    read = {"counted": counted, "sensitivity": np.where(counted, sensitivity, np.nan)}
    for row in (*library.on_scale("daily"), *also):
        read[f"row {row.id}"] = row.grid(panel)
    for horizon in HISTORY_HORIZONS:
        after = forward_grid(panel, horizon, sensitivity=sensitivity)
        read[f"raw {horizon.key}"] = after.raw
        read[f"excess {horizon.key}"] = after.excess
        read[f"residual {horizon.key}"] = after.residual
    return read


# A sensitivity is fitted on sums over a year, each the difference of two running sums
# (``sensitivity._over_window``). A running sum that has passed a wrong bar keeps its
# dust in the last bits: 6e-14 at most here, where one wrong bar read moves a
# sensitivity by a hundredth or more. Everything else is compared to the bit.
DUST = 1e-9


def _apart(one: dict[str, np.ndarray], other: dict[str, np.ndarray]) -> set[str]:
    """What differs between two readings of a history."""
    assert one.keys() == other.keys()
    apart = set()
    for key in one:
        if key == "sensitivity" or key.startswith("residual "):
            same = np.allclose(one[key], other[key], rtol=0.0, atol=DUST, equal_nan=True)
        else:
            same = np.array_equal(one[key], other[key], equal_nan=True)
        if not same:
            apart.add(key)
    return apart


def _one_short(margin: str):
    """``left_out_sessions`` with one of its three margins a step shorter."""

    def shorter(entries, names, sessions, **margins):
        margins[margin] -= 1
        return left_out_sessions(entries, names, sessions, **margins)

    return shorter


@pytest.fixture(scope="module")
def wrong_bars():
    return _wrong_bars()


def test_nothing_that_is_counted_reads_a_bar_that_is_left_out(wrong_bars):
    """All 52 rows of v2 and the score of v3, each name's sensitivity to the market, and
    the three kinds of return over the four horizons: the same whether the listed bars
    are right or wrong. To the last bit, but for the sensitivity and the residual return
    made with it, which are the same to rounding (``DUST``)."""
    right, wrong, listed = wrong_bars
    as_it_is, with_wrong_bars = _read(right, listed), _read(wrong, listed)
    assert len(as_it_is) == 2 + 53 + 4 * 3
    assert _apart(as_it_is, with_wrong_bars) == set()
    # The test can tell: with nothing left out, the wrong bars reach nearly everything.
    seen = _apart(_read(right, ()), _read(wrong, ()))
    assert {"sensitivity", "row s.v2_ideas_top", "row r.mom_12_1_top", "row d.above_sma20"} <= seen
    assert {
        f"{kind} {h.key}" for kind in ("raw", "excess", "residual") for h in HISTORY_HORIZONS
    } <= seen
    assert "counted" not in seen  # who is counted never depended on a price


def test_a_name_comes_back_no_sooner_than_it_can(wrong_bars, monkeypatch):
    """Each margin a step shorter lets a wrong bar through: the longest holding before a
    listed bar, and the slowest row's look-back after it, in the name's own bars."""
    right, wrong, listed = wrong_bars
    monkeypatch.setattr(history_screen_service, "left_out_sessions", _one_short("longest_hold"))
    seen = _apart(_read(right, listed), _read(wrong, listed))
    # The decision that trades 21 sessions before a listed bar is valued on it.
    assert "raw sessions:21" in seen and "raw sessions:10" not in seen
    assert not {key for key in seen if key.startswith("row ")}

    monkeypatch.setattr(history_screen_service, "left_out_sessions", _one_short("reach_bars"))
    seen = _apart(_read(right, listed), _read(wrong, listed))
    # The decision 252 bars after a wrong close reads it: a year's momentum starts there.
    assert seen and all(key.startswith("row ") for key in seen)
    assert {"row r.mom_12_1_top", "row r.mom_12_1_bottom", "row s.v2_ideas_top"} & seen


def test_the_sensitivity_keeps_a_name_out_where_the_rows_would_let_it_back(wrong_bars, monkeypatch):
    """Two rows that look back 20 bars at most. A name's sensitivity to the market is
    fitted on a year of its moves, and that year is what keeps it out."""
    right, wrong, listed = wrong_bars
    quick = {"library": _rows("r.rev_1w_top", "d.above_sma20"), "also": ()}
    assert _apart(_read(right, listed, **quick), _read(wrong, listed, **quick)) == set()
    monkeypatch.setattr(history_screen_service, "left_out_sessions", _one_short("reach_sessions"))
    seen = _apart(_read(right, listed, **quick), _read(wrong, listed, **quick))
    assert "sensitivity" in seen and not {key for key in seen if key.startswith("row ")}
    assert {key for key in seen if key.startswith("residual ")}
    assert not {key for key in seen if key.startswith(("raw ", "excess "))}


def test_a_reach_says_what_was_left_out_and_is_the_same_on_the_wrong_bars(wrong_bars):
    right, wrong, listed = wrong_bars
    asked = {
        "library": _rows("r.mom_12_1_top", "r.rev_1w_bottom", "d.sma_20over100"),
        "kinds": ("excess", "residual"),
        "cells_tried": (24,),
        "plants": 2,
        "settings": ScreenSettings(flips=200),
        "left_out": listed,
    }
    could, on_wrong_bars = run_history_reach(right, **asked), run_history_reach(wrong, **asked)
    assert could == on_wrong_bars

    left_out = could["source"]["left_out"]
    assert (left_out["sessions_before"], left_out["bars_after"], left_out["sessions_after"]) == (
        21,
        252,
        253,
    )
    days = _weekdays(WRONG_SESSIONS)
    entries = {entry["symbol"]: entry for entry in left_out["entries"]}
    assert list(entries) == ["N03", "N05", "N07", "N09", "N11"]
    assert entries["N03"] == {
        "symbol": "N03",
        "first": days[300].isoformat(),
        "last": days[300].isoformat(),
        "why": "a false move",
        "not_counted_from": days[279].isoformat(),
        "not_counted_to": days[553].isoformat(),
    }
    assert (entries["N05"]["not_counted_from"], entries["N05"]["not_counted_to"]) == (
        days[259].isoformat(),
        days[583].isoformat(),
    )
    # 21 sessions without a bar: the 252nd bar after the wrong close is that much later.
    assert entries["N07"]["not_counted_to"] == days[290 + 252 + 21 + 1].isoformat()
    assert (entries["N09"]["first"], entries["N09"]["not_counted_from"]) == (
        None,
        days[0].isoformat(),
    )
    assert (entries["N11"]["last"], entries["N11"]["not_counted_to"]) == (
        None,
        days[-1].isoformat(),
    )
    # A decision is counted by the session it trades on, from the 253rd on; the last
    # session's has no session to trade on.
    by_name = left_out["by_name"]
    assert by_name == {
        "N03": 553 - 279 + 1,
        "N05": 583 - 259 + 1,
        # Less the decisions of the sessions without a bar, and the one before them.
        "N07": 564 - 269 + 1 - 22,
        "N09": 523 - 253 + 1,
        "N11": 759 - 679 + 1,
    }
    taken = sum(by_name.values())
    assert left_out["decisions_not_counted"] == taken
    counted = could["sensitivity"]["decisions_counted"]
    assert left_out["share_of_decisions"] == pytest.approx(taken / (taken + counted), abs=1e-6)
    assert taken + counted == (WRONG_SESSIONS - 253) * WRONG_NAMES - 22
    text = render_reach(could)
    assert (
        f"Left out for bars the provider has wrong: {taken:,} decisions "
        f"({taken / (taken + counted):.2%}) of 5 names (N03, N05, N07, N09, N11), each from "
        "21 sessions before a listed bar until no look-back reads it." in text
    )


def test_the_listed_bars_are_left_out_of_every_run_and_touch_no_made_up_history(planted, reach):
    """There is no switch: a run and a reach read the history with the list of
    ``history.LEFT_OUT``. No ticker of it is in a made-up history, so nothing is taken
    from the other tests here."""
    for report in (planted, reach):
        left_out = report["source"]["left_out"]
        assert [entry["symbol"] for entry in left_out["entries"]] == [e.symbol for e in LEFT_OUT]
        assert all(entry["not_counted_from"] is None for entry in left_out["entries"])
        assert left_out["decisions_not_counted"] == 0 and left_out["by_name"] == {}
    line = "Left out for bars the provider has wrong: nothing (no listed bar is read)."
    assert line in render_report(planted) and line in render_reach(reach)


def test_a_slip_in_the_list_stops_the_run():
    days = _weekdays(300)
    source = _source(days, _frame(days, _closes(300, 12, seed=2)))
    saturday = days[4] + timedelta(days=1)
    with pytest.raises(HistoryScreenError, match="N03 is left out from .* no session"):
        run_history_screen(
            source,
            library=_rows("d.above_sma20"),
            left_out=[LeftOut("N03", saturday, saturday, "not a session")],
        )


# ------------------------------------------------------------ the two lists


def _with_its_own() -> tuple[HistoryScreenSource, date, date]:
    """A source that brings an end written off and a day left out, as a bench does."""
    days = _weekdays(300)
    frame = _frame(days, _closes(300, 30, seed=5))
    # N03 trades for the last time on session 150.
    frame = frame[~((frame["symbol"] == "N03") & (frame["session"] > days[150]))]
    source = replace(
        _source(days, frame),
        failures={"N03": days[150]},
        left_out=(LeftOut("N07", days[200], days[200], "by the bench's rule"),),
    )
    return source, days[150], days[200]


def test_a_source_made_without_them_reads_the_two_lists_made_by_hand():
    days = _weekdays(30)
    source = _source(days, _frame(days, _closes(30, 5, seed=1)))
    assert source.failures is FAILURES and source.left_out is LEFT_OUT


def test_a_screen_reads_the_ends_and_the_days_left_out_its_source_brings():
    source, failed_on, out_on = _with_its_own()
    settings = ScreenSettings(flips=100)
    run = run_history_screen(source, library=_rows("d.above_sma20"), settings=settings)
    assert run["source"]["failures"] == {"N03": failed_on.isoformat()}
    entries = run["source"]["left_out"]["entries"]
    assert [(entry["symbol"], entry["first"]) for entry in entries] == [("N07", out_on.isoformat())]
    # Given, they stand in place of the source's own.
    given = run_history_screen(
        source, library=_rows("d.above_sma20"), settings=settings, failures={}, left_out=()
    )
    assert given["source"]["failures"] == {} and given["source"]["left_out"]["entries"] == []


def test_a_reach_reads_the_ends_and_the_days_left_out_its_source_brings():
    source, failed_on, out_on = _with_its_own()
    asked: dict[str, Any] = {
        "library": _rows("d.above_sma20"),
        "kinds": ("excess",),
        "cells_tried": (8,),
        "settings": ScreenSettings(flips=100),
    }
    could = run_history_reach(source, **asked)
    assert could["source"]["failures"] == {"N03": failed_on.isoformat()}
    entries = could["source"]["left_out"]["entries"]
    assert [(entry["symbol"], entry["first"]) for entry in entries] == [("N07", out_on.isoformat())]
    given = run_history_reach(source, failures={}, left_out=(), **asked)
    assert given["source"]["failures"] == {} and given["source"]["left_out"]["entries"] == []
