"""A long history of daily bars: what is a bar, when a decision trades, who is counted,
and what a holding is worth when its name stops trading."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from autonomous_trading_platform.research.signal_screen.history import (
    FAILURES,
    HALVES,
    HISTORY_HORIZONS,
    LEFT_OUT,
    HistoryBarsError,
    LeftOut,
    build_history_bars,
    build_history_panel,
    halves,
    history_decisions,
    left_out_sessions,
    members_in_force,
)
from autonomous_trading_platform.research.signal_screen.libraries import V2
from autonomous_trading_platform.research.signal_screen.panel import (
    Horizon,
    forward_grid,
    forward_returns,
)
from autonomous_trading_platform.research.signal_screen.screen import (
    RETURN_KINDS,
    ScreenSettings,
)

FIRST = date(2023, 1, 2)


def _sessions(count: int) -> list[date]:
    return [FIRST + timedelta(days=index) for index in range(count)]


def _bars(closes, *, symbol="AAA", sessions=None, volume=None, skip=(), failures=None):
    """A bar on each session from the first, one close each; ``skip``: sessions with no bar."""
    sessions = sessions or _sessions(len(closes))
    days = [day for index, day in enumerate(sessions[: len(closes)]) if index not in skip]
    kept = [close for index, close in enumerate(closes) if index not in skip]
    return build_history_bars(
        symbol=symbol,
        days=days,
        close=kept,
        volume=[1_000.0] * len(kept) if volume is None else volume,
        sessions=sessions,
        failures=FAILURES if failures is None else failures,
    )


def _returns(bars, horizon: int, sessions: int):
    made = history_decisions(bars)
    final = np.zeros(sessions, dtype="datetime64[ns]")
    return forward_returns(bars, made.entry_bar, Horizon("sessions", horizon), final)


# --------------------------------------------------------------------- a bar


def test_a_bar_is_a_session_day_with_trades_and_a_price():
    sessions = _sessions(6)
    off_session = FIRST - timedelta(days=3)
    bars = build_history_bars(
        symbol="AAA",
        # Out of order, with a day that is not a session, a day with no trades, a
        # price of zero and a price that is not a number.
        days=[sessions[2], sessions[0], off_session, sessions[1], sessions[3], sessions[4]],
        close=[12.0, 10.0, 9.0, 11.0, 0.0, np.nan],
        volume=[300.0, 100.0, 50.0, 0.0, 400.0, 500.0],
        sessions=sessions,
    )
    assert len(bars) == 2 and bars.bars_not_read == 4
    assert bars.close.tolist() == [10.0, 12.0] and bars.volume.tolist() == [100.0, 300.0]
    assert bars.session.tolist() == [0, 2] and bars.slot.tolist() == [0, 0]
    assert bars.session_last_bar.tolist() == [0, -1, 1, -1, -1, -1]
    assert bars.last_bar_through.tolist() == [0, 0, 1, 1, 1, 1]
    # Adjusted closes are one series: no split terms, no dividends beside them.
    assert bars.terms.tolist() == [1.0, 1.0] and bars.dividends_paid.tolist() == [0.0, 0.0]
    assert (bars.restated_close == bars.close).all()
    assert bars.holds_to_last_close and bars.worthless_after is None
    assert bars.timestamps.astype("datetime64[D]").tolist() == [sessions[0], sessions[2]]


def test_of_two_bars_of_one_day_the_last_given_is_kept():
    sessions = _sessions(3)
    bars = build_history_bars(
        symbol="AAA",
        days=[sessions[1], sessions[0], sessions[1]],
        close=[11.0, 10.0, 11.5],
        volume=[1.0, 1.0, 1.0],
        sessions=sessions,
    )
    assert bars.close.tolist() == [10.0, 11.5] and bars.bars_not_read == 1


def test_a_name_with_no_bars_or_uneven_columns():
    empty = build_history_bars(symbol="AAA", days=[], close=[], volume=[], sessions=_sessions(4))
    assert len(empty) == 0 and empty.session_last_bar.tolist() == [-1] * 4
    assert len(history_decisions(empty)) == 0
    with pytest.raises(ValueError, match="the same length"):
        build_history_bars(
            symbol="AAA", days=[FIRST], close=[1.0, 2.0], volume=[1.0], sessions=_sessions(2)
        )


# --------------------------------------------------------------------- a decision


def test_a_decision_reads_one_close_and_trades_at_the_next_sessions():
    bars = _bars([10.0, 11.0, 12.0, 13.0, 14.0])
    made = history_decisions(bars)
    assert made.entry_bar.tolist() == [1, 2, 3, 4, -1]  # the last day has no next session
    assert made.session.tolist() == [0, 1, 2, 3, 4] and made.slot.tolist() == [0] * 5
    assert made.indicator_input.close.tolist() == [10.0, 11.0, 12.0, 13.0, 14.0]
    assert made.indicator_input.decision_terms.tolist() == [1.0] * 5

    # One session after the entry: bought at the close of D+1, valued at the close of D+2.
    one, stale = _returns(bars, 1, 5)
    assert one[:3] == pytest.approx([12 / 11 - 1, 13 / 12 - 1, 14 / 13 - 1])
    assert np.isnan(one[3:]).all()  # the exit would be after the last session loaded
    assert not stale.any()
    # The close the decision read is not in its return.
    moved = _bars([99.0, 11.0, 12.0, 13.0, 14.0])
    assert _returns(moved, 1, 5)[0][0] == pytest.approx(one[0])


def test_no_bar_on_the_next_session_is_no_entry():
    bars = _bars([10.0, 11.0, 12.0, 13.0, 14.0], skip=(2,))
    made = history_decisions(bars)
    # Bars on sessions 0, 1, 3, 4. The decision of session 1 would trade on session 2.
    assert made.session.tolist() == [0, 1, 3, 4]
    assert made.entry_bar.tolist() == [1, -1, 3, -1]


# --------------------------------------------------------------------- a name that stops


def test_a_day_without_a_bar_at_the_exit_is_valued_at_the_last_close_before_it():
    bars = _bars([10.0, 11.0, 12.0, 13.0, 14.0, 15.0], skip=(3,))
    two, stale = _returns(bars, 2, 6)
    # Decision 0: in at session 1 (11), out at session 3, which has no bar: valued at
    # session 2's close, and counted as stale.
    assert two[0] == pytest.approx(12 / 11 - 1) and stale[0]
    # Decision 1: in at session 2 (12), out at session 4 (14), a day with a bar.
    assert two[1] == pytest.approx(14 / 12 - 1) and not stale[1]


def test_a_name_taken_over_is_valued_at_its_last_price():
    """Bars end on session 3 and the sessions go on: the last price is about what
    holders were paid."""
    bars = _bars([50.0, 51.0, 94.0, 94.5], sessions=_sessions(12))
    five, stale = _returns(bars, 5, 12)
    assert five[0] == pytest.approx(94.5 / 51 - 1) and stale[0]
    assert five[1] == pytest.approx(94.5 / 94 - 1) and stale[1]
    # Bought at the last close, never traded again: no gain, no loss.
    assert five[2] == 0.0 and stale[2]
    assert np.isnan(five[3])  # the last day's decision has no bar to trade on
    # The same holdings one session out, while the name still trades.
    one, stale_one = _returns(bars, 1, 12)
    assert one[:2] == pytest.approx([94 / 51 - 1, 94.5 / 94 - 1]) and not stale_one[:2].any()


def test_a_holding_still_open_after_a_failures_last_day_is_worth_nothing():
    sessions = _sessions(12)
    failed_on = sessions[3]
    bars = _bars([280.0, 268.0, 267.0, 106.0], sessions=sessions, failures={"AAA": failed_on})
    assert bars.worthless_after == 3
    one, _ = _returns(bars, 1, 12)
    # In at session 1, out at session 2: the name still trades, an ordinary return.
    assert one[0] == pytest.approx(267 / 268 - 1)
    # In at session 2, out at session 3, its last day: still an ordinary return.
    assert one[1] == pytest.approx(106 / 267 - 1)
    # In at session 3 (its last close), out at session 4: everything is lost.
    assert one[2] == -1.0
    assert np.isnan(one[3])  # no bar on session 4 to trade on: no entry
    five, _ = _returns(bars, 5, 12)
    assert five[:3].tolist() == [-1.0, -1.0, -1.0]
    # Without the name on the list the same holdings keep their last price.
    kept = _bars([280.0, 268.0, 267.0, 106.0], sessions=sessions, failures={})
    assert kept.worthless_after is None
    assert _returns(kept, 5, 12)[0][:3] == pytest.approx([106 / 268 - 1, 106 / 267 - 1, 0.0])


def test_the_days_a_halted_name_is_filled_with_are_not_bars():
    """Signature Bank: its last trade at 70.00, then hundreds of days at 70.00 with a
    volume of zero. They are dropped, so its bars end where its trading did."""
    sessions = _sessions(10)
    bars = build_history_bars(
        symbol="SBNY",
        days=sessions[:8],
        close=[104.0, 103.0, 90.0, 70.0, 70.0, 70.0, 70.0, 70.0],
        volume=[124.0, 157.0, 359.0, 1128.0, 0.0, 0.0, 0.0, 0.0],
        sessions=sessions,
        failures={"SBNY": sessions[3]},
    )
    assert len(bars) == 4 and bars.bars_not_read == 4 and bars.worthless_after == 3
    assert _returns(bars, 1, 10)[0][:3].tolist() == pytest.approx([90 / 103 - 1, 70 / 90 - 1, -1.0])


def test_a_failure_with_trades_after_its_named_last_day_is_refused():
    sessions = _sessions(6)
    with pytest.raises(HistoryBarsError, match=r"last traded on 2023-01-04.*2023-01-05"):
        _bars([5.0, 4.0, 3.0, 2.0], sessions=sessions, failures={"AAA": sessions[2]})
    # A named last day on a day that is not a session: the last session before it.
    weekend = _bars([5.0, 4.0], sessions=sessions[:2] + sessions[4:], failures={"AAA": sessions[3]})
    assert weekend.worthless_after == 1


def test_the_failures_are_the_three_named_with_the_user():
    """Fixed on 2026-11-27 (research plan, stage 2, decision 3): the last day each
    traded on the feed. A change here changes what holdings in them are worth."""
    named = {
        "SIVB": date(2023, 3, 9),
        "SBNY": date(2023, 3, 10),
        "FRC": date(2023, 4, 28),
    }
    assert dict(FAILURES) == named


def test_five_minute_bars_keep_their_own_rule():
    """The two fields a long history sets are off for every other name."""
    from autonomous_trading_platform.research.signal_screen.bars import build_name_bars

    plain = build_name_bars(
        symbol="AAA", timestamps=[], close=[], volume=[], actions=[], sessions=_sessions(2)
    )
    assert plain.holds_to_last_close is False and plain.worthless_after is None


# --------------------------------------------------------------------- who is counted


def test_a_spell_runs_from_its_first_day_up_to_the_day_the_name_left():
    sessions = _sessions(10)
    table = members_in_force(
        {
            "IN": [(sessions[2], sessions[5])],
            "STAYS": [(date(2001, 1, 1), None)],
            "TWICE": [(date(2001, 1, 1), sessions[1]), (sessions[7], None)],
            "LATER": [(sessions[9] + timedelta(days=5), None)],
        },
        ["IN", "STAYS", "TWICE", "LATER", "UNKNOWN"],
        sessions,
    )
    assert table.shape == (10, 5)
    assert table[:, 0].tolist() == [False, False, True, True, True] + [False] * 5
    assert table[:, 1].all()
    assert table[:, 2].tolist() == [True] + [False] * 6 + [True] * 3
    assert not table[:, 3].any() and not table[:, 4].any()


def test_a_decision_is_counted_when_its_name_is_a_member_on_the_entrys_session():
    sessions = _sessions(8)
    names = [
        _bars([10.0 + i for i in range(8)], symbol="AAA", sessions=sessions),
        _bars([20.0 + i for i in range(8)], symbol="BBB", sessions=sessions),
    ]
    # AAA is a member throughout; BBB from session 4 on.
    in_force = members_in_force(
        {"AAA": [(sessions[0], None)], "BBB": [(sessions[4], None)]}, ["AAA", "BBB"], sessions
    )
    panel = build_history_panel(names=names, sessions=sessions, first_observed=2, in_force=in_force)
    assert panel.scale == "daily" and panel.slots == 1 and panel.shape == (6, 1, 2)
    # AAA: decisions of sessions 2 to 6 (the last has no next session).
    assert panel.counted[0].tolist() == [False, False, True, True, True, True, True, False]
    # BBB: the decision of session 3 trades on session 4, its first day as a member.
    assert panel.counted[1].tolist() == [False, False, False, True, True, True, True, False]
    grid = panel.grid([np.arange(8.0), np.arange(8.0) + 100])
    assert grid[:, 0, 0].tolist()[:5] == [2.0, 3.0, 4.0, 5.0, 6.0] and np.isnan(grid[5, 0, 0])
    assert np.isnan(grid[0, 0, 1]) and grid[1:5, 0, 1].tolist() == [103.0, 104.0, 105.0, 106.0]
    # Bars from before a name joined still warm its indicators up.
    assert panel.decisions[1].indicator_input.close.tolist()[:4] == [20.0, 21.0, 22.0, 23.0]


# ------------------------------------------------------------ bars the provider has wrong


def _out(table) -> list[int]:
    """The sessions a one-name table leaves the name out on."""
    return [int(session) for session in np.flatnonzero(table[:, 0])]


def _left_out(entries, names, sessions, *, hold=3, bars=5, back=4):
    return left_out_sessions(
        entries, names, sessions, longest_hold=hold, reach_bars=bars, reach_sessions=back
    )


def test_a_name_is_out_from_the_longest_hold_before_a_listed_day_until_no_look_back_reads_it():
    sessions = _sessions(40)
    name = _bars([10.0 + i for i in range(40)], sessions=sessions)
    day = [LeftOut("AAA", sessions[20], sessions[20], "a false move")]
    table, spans = _left_out(day, [name], sessions)
    # A decision that trades on session 17 and holds 3 is valued at the close of the
    # 20th. The decision 5 bars after the day is made on the 25th and trades on the
    # 26th: the last that reads the day's bar. The sensitivity, fitted on 4 sessions,
    # would let the name back a session sooner; the later of the two holds.
    assert _out(table) == list(range(17, 27))
    assert (spans[0].first_session, spans[0].last_session) == (17, 26)
    # With a longer window for the sensitivity than the look-back, that one holds.
    table, _ = _left_out(day, [name], sessions, back=9)
    assert _out(table) == list(range(17, 31))


def test_a_look_back_is_counted_in_the_names_own_bars_not_in_sessions():
    sessions = _sessions(40)
    # No bar on sessions 22, 23 and 24: the fifth bar after the 20th is on the 28th.
    name = _bars([10.0 + i for i in range(40)], sessions=sessions, skip=(22, 23, 24))
    table, _ = _left_out([LeftOut("AAA", sessions[20], sessions[20], "x")], [name], sessions)
    assert _out(table) == list(range(17, 30))
    # A stretch that ends on a day without a bar: counted from the name's last bar in
    # it, the 21st, whose fifth bar after is on the 29th.
    table, _ = _left_out([LeftOut("AAA", sessions[18], sessions[23], "x")], [name], sessions)
    assert _out(table) == list(range(15, 31))
    # Fewer bars after it than the look-back: every later decision reads it.
    table, spans = _left_out([LeftOut("AAA", sessions[36], sessions[36], "x")], [name], sessions)
    assert _out(table) == list(range(33, 40)) and spans[0].last_session == 39


def test_a_stretch_can_run_from_the_first_session_or_to_the_last():
    sessions = _sessions(40)
    names = [
        _bars([10.0] * 40, symbol="AAA", sessions=sessions),
        _bars([20.0] * 40, symbol="BBB", sessions=sessions),
    ]
    table, spans = _left_out(
        [
            LeftOut("AAA", None, sessions[6], "another company's prices"),
            LeftOut("BBB", sessions[30], None, "x"),
        ],
        names,
        sessions,
    )
    assert np.flatnonzero(table[:, 0]).tolist() == list(range(0, 13))
    assert np.flatnonzero(table[:, 1]).tolist() == list(range(27, 40))
    assert [(span.first_session, span.last_session) for span in spans] == [(0, 12), (27, 39)]
    # Two entries of one name: out on the sessions of either.
    table, _ = _left_out(
        [
            LeftOut("AAA", sessions[5], sessions[5], "x"),
            LeftOut("AAA", sessions[9], sessions[9], "y"),
        ],
        names,
        sessions,
    )
    assert np.flatnonzero(table[:, 0]).tolist() == list(range(2, 16)) and not table[:, 1].any()


def test_an_entry_the_history_does_not_hold_leaves_nothing_out():
    sessions = _sessions(40)
    name = _bars([10.0] * 40, sessions=sessions)
    before, after = FIRST - timedelta(days=30), sessions[-1] + timedelta(days=30)
    table, spans = _left_out(
        [
            LeftOut("ZZZ", sessions[20], sessions[20], "a ticker with no bar here"),
            LeftOut("AAA", before, before, "a day before the history"),
            LeftOut("AAA", after, None, "a stretch after it"),
        ],
        [name],
        sessions,
    )
    assert not table.any()
    assert [(span.first_session, span.last_session) for span in spans] == [(None, None)] * 3
    assert [span.entry.symbol for span in spans] == ["ZZZ", "AAA", "AAA"]
    # A stretch that starts before the history is held from its first session.
    table, _ = _left_out([LeftOut("AAA", before, sessions[2], "x")], [name], sessions)
    assert _out(table) == list(range(0, 9))


def test_a_listed_day_that_is_not_a_session_is_refused():
    """A day inside the history that names no session is a slip in the list: nothing
    would be left out for it, and saying nothing would leave the wrong bar in."""
    weekdays = [day for day in _sessions(40) if day.weekday() < 5]
    name = _bars([10.0] * len(weekdays), sessions=weekdays)
    saturday = next(day for day in _sessions(40) if day.weekday() == 5)
    with pytest.raises(HistoryBarsError, match=f"AAA is left out from {saturday} to {saturday}"):
        _left_out([LeftOut("AAA", saturday, saturday, "x")], [name], weekdays)
    with pytest.raises(ValueError, match="left out from"):
        LeftOut("AAA", weekdays[3], weekdays[2], "ends before it starts")
    with pytest.raises(ValueError, match="a ticker and a reason"):
        LeftOut("AAA", weekdays[3], weekdays[3], "")
    with pytest.raises(ValueError, match="not negative"):
        _left_out([], [name], weekdays, hold=-1)


def test_the_bars_left_out_are_the_listed_days_and_stretches():
    """Thirteen days and four stretches named with the user on 2026-11-29 (research
    plan, "The SIP pull"); five more days by the same line, found on 2026-11-30 when the
    user decided a name stays out until no look-back reads a listed day. A change here
    changes which decisions every run on a long daily history counts."""
    days = {
        ("TGNA", date(2017, 6, 1)),
        ("APTV", date(2017, 12, 5)),
        ("KDP", date(2018, 7, 10)),
        ("EQT", date(2018, 11, 13)),
        ("DWDP", date(2019, 6, 3)),
        ("IR", date(2020, 3, 2)),
        ("ARNC", date(2020, 4, 1)),
        ("UTX", date(2020, 4, 3)),
        ("AIV", date(2020, 11, 3)),
        ("AIV", date(2020, 12, 15)),
        ("FTI", date(2021, 2, 16)),
        ("MMM", date(2024, 4, 1)),
        ("FTV", date(2025, 6, 30)),
        # The five of 2026-11-30.
        ("WRK", date(2016, 5, 16)),
        ("XRX", date(2017, 1, 3)),
        ("DD", date(2019, 6, 3)),
        ("TT", date(2020, 3, 2)),
        ("RTX", date(2020, 4, 3)),
    }
    stretches = {
        ("IR", date(2017, 5, 12), date(2020, 3, 2)),
        ("DD", None, date(2017, 8, 31)),
        ("ARNC", date(2020, 4, 1), None),
        ("KORS", None, date(2018, 9, 18)),
    }
    listed = {(entry.symbol, entry.first, entry.last) for entry in LEFT_OUT}
    assert listed == {(symbol, day, day) for symbol, day in days} | stretches
    assert len(LEFT_OUT) == len(listed) == 22
    assert all(entry.why for entry in LEFT_OUT)
    # A name that failed is written off, not left out: the two lists do not meet.
    assert not {entry.symbol for entry in LEFT_OUT} & set(FAILURES)


def test_the_grid_of_returns_counts_the_stale_and_the_written_off():
    sessions = _sessions(10)
    rng = np.random.default_rng(5)
    names = [
        _bars(list(100 + rng.normal(0, 1, 10).cumsum()), symbol=f"N{i}", sessions=sessions)
        for i in range(6)
    ]
    names.append(_bars([50.0, 51.0, 52.0, 53.0], symbol="TAKEN", sessions=sessions))
    names.append(
        _bars(
            [9.0, 8.0, 7.0, 3.0],
            symbol="FAILED",
            sessions=sessions,
            failures={"FAILED": sessions[3]},
        )
    )
    in_force = np.ones((10, 8), dtype=bool)
    panel = build_history_panel(names=names, sessions=sessions, first_observed=0, in_force=in_force)
    grid = forward_grid(panel, Horizon("sessions", 2))
    assert grid.raw.shape == (10, 1, 8)
    # TAKEN: decisions 0, 1, 2 have entries (sessions 1, 2, 3). Two sessions later:
    # session 3 (a bar), then 4 and 5 (none: stale).
    assert grid.raw[:3, 0, 6] == pytest.approx([53 / 51 - 1, 53 / 52 - 1, 0.0])
    # FAILED: in at 8, out at its last day; then two holdings open after it.
    assert grid.raw[:3, 0, 7] == pytest.approx([3 / 8 - 1, -1.0, -1.0])
    assert grid.stale == 4 and grid.written_off == 2
    # Less the mean of the names with a return over the same sessions.
    for session in range(3):
        row = grid.raw[session, 0]
        assert grid.excess[session, 0] == pytest.approx(row - np.nanmean(row))


# --------------------------------------------------------------------- what is declared


def test_a_return_held_several_sessions_is_one_session_returns_one_after_the_other():
    """Every entry is a close, so the return held 5 sessions from an entry is the five
    one-session returns from that entry on, compounded. The measure of luck for a held
    return rests on this (``statistics.py``): the panel says so, and here it is checked."""
    sessions = _sessions(30)
    rng = np.random.default_rng(9)
    names = [
        _bars(
            list(100 * np.exp(rng.normal(0, 0.02, 30).cumsum())), symbol=f"N{i}", sessions=sessions
        )
        for i in range(12)
    ]
    panel = build_history_panel(
        names=names, sessions=sessions, first_observed=0, in_force=np.ones((30, 12), dtype=bool)
    )
    assert panel.entries_at_close is True
    steps = forward_grid(panel, Horizon("sessions", 1)).raw[:, 0, :]
    for hold in (5, 10):
        held = forward_grid(panel, Horizon("sessions", hold)).raw[:, 0, :]
        measured = np.flatnonzero(np.isfinite(held[:, 0]))
        # A decision trades the next session and is held `hold` more.
        assert len(measured) == 30 - 1 - hold
        for decision in measured:
            chained = np.prod(1 + steps[decision : decision + hold], axis=0) - 1
            np.testing.assert_allclose(held[decision], chained, rtol=0, atol=1e-12)


def test_the_halves_split_the_observed_sessions_in_order():
    even = halves(10)
    assert list(even) == list(HALVES) == ["first_half", "second_half"]
    assert even["first_half"].tolist() == [True] * 5 + [False] * 5
    assert (even["first_half"] ^ even["second_half"]).all()
    odd = halves(7)
    assert odd["first_half"].sum() == 3 and odd["second_half"].sum() == 4


def test_the_horizons_and_the_number_of_cells_are_the_ones_declared():
    assert [horizon.key for horizon in HISTORY_HORIZONS] == [
        "sessions:1",
        "sessions:5",
        "sessions:10",
        "sessions:21",
    ]
    cells = len(V2.rows) * len(HISTORY_HORIZONS) * len(RETURN_KINDS)
    assert cells == 416
    # Benjamini-Hochberg's first threshold is q / cells: the declared flips reach under it.
    settings = ScreenSettings()
    assert 1 / (settings.flips + 1) < settings.q / cells
