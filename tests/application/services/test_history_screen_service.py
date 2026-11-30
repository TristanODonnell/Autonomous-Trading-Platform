"""run_history_screen: library v2 on a long daily history, end to end.

Two controls stand behind every other test here. A history with an effect planted in it
(the names that rose most over five sessions fall after) has to be found, among the rows
that rank names, and read into G10 as the rule says. A history of pure noise has to pass
nothing through the whole of v2.
"""

from __future__ import annotations

import copy
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from autonomous_trading_platform.application.services import history_screen_service
from autonomous_trading_platform.application.services.daily_history_loader import DailyHistory
from autonomous_trading_platform.application.services.history_screen_service import (
    HistoryScreenError,
    HistoryScreenSource,
    run_history_screen,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.research.signal_screen.history import HALVES
from autonomous_trading_platform.research.signal_screen.libraries import V1, V2
from autonomous_trading_platform.research.signal_screen.library import Library
from autonomous_trading_platform.research.signal_screen.reading_history import (
    RULE_ON_ANOTHER_FEED,
    read_history_into_g10,
)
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
