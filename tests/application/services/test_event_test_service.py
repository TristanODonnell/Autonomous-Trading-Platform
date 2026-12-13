"""run_event_reach and run_event_idea: what a run of the dividend month could see on a
daily history and its dividend dates, and the run itself, end to end on a made-up
market."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
import pytest

from autonomous_trading_platform.application.services import event_test_service as service
from autonomous_trading_platform.application.services.daily_history_loader import DailyHistory
from autonomous_trading_platform.application.services.dividend_dates_loader import DividendDates
from autonomous_trading_platform.application.services.earnings_dates_loader import EarningsDates
from autonomous_trading_platform.application.services.event_test_service import (
    EventTestError,
    EventTestSource,
    run_event_idea,
    run_event_reach,
)
from autonomous_trading_platform.application.services.history_screen_service import (
    HistoryScreenError,
    HistoryScreenSource,
)
from autonomous_trading_platform.research.event_test import ideas
from autonomous_trading_platform.research.event_test.gap import month_books
from autonomous_trading_platform.research.event_test.ideas import (
    DIVIDEND_MONTH,
    EARNINGS,
    EARNINGS_MONTH,
)
from autonomous_trading_platform.research.event_test.month_reach import (
    READ_OUT_NOWHERE,
    render_month_reach,
)
from autonomous_trading_platform.research.event_test.month_run import (
    A_PLACEBO,
    THE_RUN,
    render_month_run,
)
from autonomous_trading_platform.research.event_test.reading import PUBLISHED
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.research.signal_screen.history import (
    FAILURES,
    LEFT_OUT,
    LeftOut,
)
from autonomous_trading_platform.research.signal_screen.sensitivity import WINDOW
from tests.research.event_test.world import (
    A_CYCLE,
    CYCLE,
    FIRST_KNOWN,
    MONTH,
    MONTHS,
    SENSITIVITY,
    SESSIONS,
    SYMBOLS,
    dividend_dates,
    first_session,
    price_frame,
)

ALWAYS = [(date(2000, 1, 3), None)]
HISTORY = "daily_history_test"
HELD_MONTHS = MONTHS - FIRST_KNOWN  # 26
PAYERS = 3 * A_CYCLE  # 90
# No holiday in the made-up market: the longest month has 23 sessions.
LONGEST_MONTH = int(np.bincount(MONTH).max())


def _source(
    frame: pd.DataFrame | None = None,
    dates: pd.DataFrame | None = None,
    *,
    spells: dict[str, Any] | None = None,
    last_day: date | None = None,
    read_from: tuple[str, str] = (HISTORY, "c" * 64),
) -> EventTestSource:
    frame = price_frame() if frame is None else frame
    days = SESSIONS
    return EventTestSource(
        prices=HistoryScreenSource(
            history=DailyHistory(
                dataset_version_id=HISTORY,
                first_day=days[0],
                last_day=last_day or days[-1],
                feed="sip",
                index_name="sp500",
                content_hash="c" * 64,
                frame=frame,
            ),
            spells=spells if spells is not None else {symbol: ALWAYS for symbol in SYMBOLS},
            sessions_between=lambda first, last: [day for day in days if first <= day <= last],
            traded_feed="iex",
        ),
        dates=DividendDates(
            dataset_version_id="dividend_dates_test",
            content_hash="d" * 64,
            daily_history=read_from[0],
            daily_history_content_hash=read_from[1],
            frame=dividend_dates() if dates is None else dates,
        ),
    )


def _reach(source: EventTestSource | None = None, **more: Any) -> dict[str, Any]:
    settings = {"idea": DIVIDEND_MONTH, "flips": 1000, "failures": {}, "left_out": (), **more}
    return run_event_reach(source or _source(), **settings)


def _lay_out(source: EventTestSource | None = None, **more: Any):
    settings = {"idea": DIVIDEND_MONTH, "progress": None, "failures": {}, "left_out": (), **more}
    return service._lay_out(source or _source(), **settings)


def _keys(node: Any) -> set[str]:
    if isinstance(node, dict):
        return set(node) | {key for value in node.values() for key in _keys(value)}
    if isinstance(node, list):
        return {key for value in node for key in _keys(value)}
    return set()


# --------------------------------------------------------------------- end to end


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    said: list[str] = []
    # The made-up market pays 5 bp a session in the dividend month.
    found = _reach(_source(price_frame(seed=3, drift=0.0005)), plants=6, progress=said.append)
    found["said"] = said
    return found


def test_the_months_and_the_baskets_are_those_of_the_made_up_market(report):
    assert report["months"]["held"] == HELD_MONTHS
    assert (report["months"]["first"], report["months"]["last"]) == ("2017-03", "2019-04")
    assert report["baskets"]["predicted"] == {
        "fewest": A_CYCLE,
        "middle": float(A_CYCLE),
        "most": A_CYCLE,
    }
    assert report["baskets"]["others"]["middle"] == float(2 * A_CYCLE)
    assert report["baskets"]["names_ever_held"] == PAYERS
    assert report["sessions"]["counted"] == len(SESSIONS) - first_session(FIRST_KNOWN)
    assert report["luck"]["tested"] and report["reach"]["found_4_in_5"]["pct_a_year"] > 0
    assert report["placebos"]["tested"] == 6
    assert "each name's sensitivity to the market" in report["said"]
    assert "a drift planted on 6 placebos" in report["said"]


def test_the_report_says_what_was_read(report):
    source = report["source"]
    assert source["daily_history"] == {
        "dataset_version": HISTORY,
        "content_hash": "c" * 64,
        "feed": "sip",
        "traded_feed": "iex",
        "index": "sp500",
    }
    assert source["dividend_dates"] == {
        "dataset_version": "dividend_dates_test",
        "content_hash": "d" * 64,
        "rows": len(dividend_dates()),
        # Every payer pays in every third month of the forty.
        "name_months_paid": len(dividend_dates()),
    }
    assert (source["first_session"], source["last_session"]) == (
        SESSIONS[0].isoformat(),
        SESSIONS[-1].isoformat(),
    )
    assert source["sessions"] == len(SESSIONS) and source["names"] == len(SYMBOLS)
    assert source["holdout_start"] == HOLDOUT_START.isoformat()
    assert source["names_without_bars"] == [] and source["bars_not_read"] == 0
    assert source["failures"] == {}
    assert source["holdings"] == {
        "payers": HELD_MONTHS * PAYERS,
        "left_out": 0,
        "no_bar_at_entry": 0,
        "no_sensitivity": 0,
        "held": HELD_MONTHS * PAYERS,
    }
    assert source["left_out"]["entries"] == []
    # The dividend month counts every member: nothing is said of an index's.
    assert "index_members_out" not in source


def test_no_result_of_the_idea_is_in_the_report(report):
    assert not _keys(report) & set(READ_OUT_NOWHERE)
    text = render_month_reach(report)
    assert "No edge and no p-value of the idea is read out here." in text


# --------------------------------------------------------------------- how it is laid out


def test_each_names_sensitivity_is_read_from_its_own_moves():
    laid = _lay_out()
    books = month_books(laid.found, laid.returns)
    assert set(books.on_names) == {A_CYCLE} and set(books.off_names) == {2 * A_CYCLE}
    # A year of moves on a market that moves 1% a day: the slope is known to a tenth.
    last = laid.returns.sensitivity[-1]
    assert np.abs(last - SENSITIVITY).max() < 0.2
    assert np.corrcoef(last, SENSITIVITY)[0, 1] > 0.95
    # Not known before half a year of moves.
    assert not np.isfinite(laid.returns.sensitivity[100]).any()
    assert laid.returns.has_bar.all() and laid.returns.in_force.all()


def test_a_name_is_held_only_while_it_is_an_index_member_on_the_entry():
    joined = SESSIONS[first_session(20)]  # a member from month 20's first session
    spells = {symbol: ALWAYS for symbol in SYMBOLS} | {"C0N00": [(joined, None)]}
    held = _reach(_source(spells=spells))["source"]["holdings"]
    # Months 14 to 20 are entered before it is a member: seven fewer payer-months.
    assert held["payers"] == held["held"] == HELD_MONTHS * PAYERS - 7
    gone = {symbol: ALWAYS for symbol in SYMBOLS} | {"C0N00": []}
    assert _reach(_source(spells=gone))["baskets"]["names_ever_held"] == PAYERS - 1


def test_a_name_with_a_wrong_bar_is_out_while_anything_read_could_touch_it():
    """Out from the longest month before the bar: a holding entered that far back is
    still open on it. Out after it for as long as a prediction reads its dates:
    thirteen of the longest months, longer than the year a sensitivity is fitted on."""
    at = first_session(22) + 4
    entry = LeftOut("C0N00", SESSIONS[at], SESSIONS[at], "a bar the provider has wrong")
    laid = _lay_out(left_out=(entry,))
    assert LONGEST_MONTH == 23 and 13 * LONGEST_MONTH > WINDOW
    assert (laid.out_before, laid.out_after) == (LONGEST_MONTH, 13 * LONGEST_MONTH + 1)
    out = np.flatnonzero(~laid.returns.in_force[:, 0])
    assert (out[0], out[-1]) == (at - LONGEST_MONTH, at + 13 * LONGEST_MONTH + 1)
    assert laid.returns.in_force[:, 1:].all() and laid.members.all()

    report = _reach(left_out=(entry,))
    listed = report["source"]["left_out"]
    assert (listed["sessions_before"], listed["sessions_after"]) == (23, 300)
    assert listed["entries"] == [
        {
            "symbol": "C0N00",
            "first": SESSIONS[at].isoformat(),
            "last": SESSIONS[at].isoformat(),
            "why": "a bar the provider has wrong",
            "not_counted_from": SESSIONS[at - 23].isoformat(),
            "not_counted_to": SESSIONS[at + 300].isoformat(),
        }
    ]
    held = report["source"]["holdings"]
    # Entered in none of the months 22 to 36: its entries fall inside the span.
    assert held["left_out"] == 15 and held["held"] == HELD_MONTHS * PAYERS - 15
    assert held["payers"] == HELD_MONTHS * PAYERS


def test_a_named_failure_loses_everything_the_session_after_its_last():
    last = first_session(25) + 6
    frame = price_frame()
    failed = frame[~((frame["symbol"] == "C1N03") & (frame["session"] > SESSIONS[last]))]
    column = SYMBOLS.index("C1N03")
    laid = _lay_out(_source(failed), failures={"C1N03": SESSIONS[last]})
    assert laid.returns.moves[last + 1, column] == -1.0
    assert np.isnan(laid.returns.moves[last + 2 :, column]).all()
    # The loss is its holder's, and not in the market's move of the day: that is the
    # mean move of the names that traded.
    others = np.delete(laid.returns.moves[last + 1], column)
    assert laid.returns.market[last + 1] == pytest.approx(others.mean(), abs=1e-12)
    # Month 25 is one of its own (25 % 3 == 1): it is held, a dividend predicted.
    assert month_books(laid.found, laid.returns).on[last + 1, column]
    report = _reach(_source(failed), failures={"C1N03": SESSIONS[last]})
    assert report["source"]["failures"] == {"C1N03": SESSIONS[last].isoformat()}
    # From the month after, it has no bar to be entered at.
    assert report["source"]["holdings"]["no_bar_at_entry"] == MONTHS - 26


def test_a_ticker_with_no_bar_is_named_and_not_held():
    frame = price_frame()
    without = frame[frame["symbol"] != "C2N07"]
    report = _reach(_source(without))
    assert report["source"]["names_without_bars"] == ["C2N07"]
    assert report["source"]["names"] == len(SYMBOLS) - 1
    assert report["baskets"]["names_ever_held"] == PAYERS - 1
    assert CYCLE[SYMBOLS.index("C2N07")] == 2


# --------------------------------------------------------------------- refusals


def test_dates_read_from_another_history_are_refused():
    with pytest.raises(EventTestError, match="were read from daily history daily_history_old"):
        _reach(_source(read_from=("daily_history_old", "c" * 64)))
    # The same version id, and bars that have changed since the dates were read.
    with pytest.raises(EventTestError, match=r"\(eeeeeeeeeeee\), not from"):
        _reach(_source(read_from=(HISTORY, "e" * 64)))


def test_nothing_from_the_holdout_is_read():
    with pytest.raises(HistoryScreenError, match=f"nothing from {HOLDOUT_START} on may be read"):
        _reach(_source(last_day=HOLDOUT_START))
    dates = dividend_dates()
    dates.loc[0, "session"] = HOLDOUT_START + timedelta(days=1)
    with pytest.raises(EventTestError, match="hold a date on"):
        _reach(_source(dates=dates))


def test_an_idea_on_another_return_or_a_negative_number_of_placebos_is_refused():
    with pytest.raises(EventTestError, match="declared on the 'excess' return"):
        _reach(idea=replace(DIVIDEND_MONTH, returns="excess"))
    with pytest.raises(EventTestError, match="not negative"):
        _reach(plants=-1)


def test_a_history_with_no_session_or_a_slip_in_the_list_is_refused():
    empty = _source()
    no_sessions = replace(empty, prices=replace(empty.prices, sessions_between=lambda a, b: []))
    with pytest.raises(EventTestError, match="spans no session"):
        _reach(no_sessions)
    saturday = LeftOut("C0N00", date(2018, 3, 3), date(2018, 3, 3), "not a session")
    with pytest.raises(EventTestError, match="no\\s+session of the history is in that"):
        _reach(left_out=(saturday,))


# --------------------------------------------------------------------- the one run


def _run(source: EventTestSource | None = None, **more: Any) -> dict[str, Any]:
    settings = {"idea": DIVIDEND_MONTH, "failures": {}, "left_out": (), **more}
    return run_event_idea(source or _source(), **settings)


@pytest.fixture(scope="module")
def run() -> dict[str, Any]:
    said: list[str] = []
    # The same made-up market as the reach above: 5 bp a session in the dividend month.
    report = _run(_source(price_frame(seed=3, drift=0.0005)), progress=said.append)
    report["said"] = said
    return report


def test_the_run_finds_the_dividend_month_of_the_made_up_market(run):
    assert run["of"] == THE_RUN and run["settings"]["rehearsal"] is False
    assert run["idea"]["confirmed"] is True
    result = run["result"]
    assert result["edge"]["bp_a_session"] == pytest.approx(5.0, abs=2.0)
    assert result["p_value"] < 0.001
    assert run["reading"]["key"] == "finding_above_cost"
    assert run["reading"]["halves_above_zero"] == {"first_half": True, "second_half": True}
    # The predicted cycle is replaced whole each month, and one of the two others stays.
    assert run["cost"]["traded_a_turn"] == {"predicted": 2.0, "others": 1.0, "both": 3.0}
    assert run["cost"]["turns"] == HELD_MONTHS - 1
    assert "each name's sensitivity to the market" in run["said"]
    assert run["said"][-1] == "the gap and its luck"
    text = render_month_run(run)
    assert text.splitlines()[0].startswith("The one run of dividend_month")
    assert "  a finding: " in text


def test_the_run_is_laid_out_and_sourced_as_the_reach_is(run):
    """The same months, baskets and luck as the reach at the card's own settings, and
    the same account of what was read."""
    reach = _reach(_source(price_frame(seed=3, drift=0.0005)), flips=None)
    for part in ("months", "sessions", "baskets", "luck", "reach", "source"):
        assert run[part] == reach[part], part
    assert run["months"]["held"] == HELD_MONTHS
    assert run["source"]["holdings"]["held"] == HELD_MONTHS * PAYERS


def test_a_rehearsal_of_the_run_is_on_a_placebo_and_reads_no_result_of_the_idea(run):
    said: list[str] = []
    report = _run(
        _source(price_frame(seed=3, drift=0.0005)), placebo=True, flips=500, progress=said.append
    )
    assert report["of"] == A_PLACEBO
    assert report["settings"]["placebo"] is True and report["settings"]["rehearsal"] is True
    assert said[-1] == "the placebo's gap and its luck"
    assert report["months"] == run["months"] and report["baskets"] == run["baskets"]
    assert report["source"] == run["source"]
    # The made-up market pays 5 bp in the dividend month; the placebo shows luck.
    assert abs(report["result"]["edge"]["bp_a_session"]) < 2.5
    assert render_month_run(report).startswith("A rehearsal of the run of dividend_month")


def test_the_one_run_is_refused_before_anything_is_loaded():
    """A source that cannot be read at all: the refusal comes first."""
    nothing: Any = object()
    for other in ({"flips": 500}, {"seed": 7}):
        with pytest.raises(EventTestError, match="run at its card's own draws and seed"):
            _run(nothing, **other)
    with pytest.raises(EventTestError, match="is not the card that was confirmed"):
        _run(nothing, idea=replace(DIVIDEND_MONTH, lags=(3, 6)))
    with pytest.raises(EventTestError, match="has no confirmed card"):
        _run(nothing, idea=replace(DIVIDEND_MONTH, name="another"))
    # The card's own settings, said out loud, are not another look: it goes on to load.
    with pytest.raises(AttributeError):
        _run(nothing, flips=DIVIDEND_MONTH.flips, seed=DIVIDEND_MONTH.seed)


def test_the_run_reads_nothing_from_the_holdout_and_no_dates_of_another_history():
    with pytest.raises(HistoryScreenError, match=f"nothing from {HOLDOUT_START} on may be read"):
        _run(_source(last_day=HOLDOUT_START))
    with pytest.raises(EventTestError, match="were read from daily history daily_history_old"):
        _run(_source(read_from=("daily_history_old", "c" * 64)), placebo=True)


# --------------------------------------------------------------------- the earnings month


def _earnings_source(
    frame: pd.DataFrame | None = None, dates: pd.DataFrame | None = None
) -> EventTestSource:
    """The made-up market read as an earnings month's: every name of a cycle announces
    on the tenth session of its months, four times in any twelve."""
    announced = dividend_dates()[["symbol", "session"]] if dates is None else dates
    return replace(
        _source(frame),
        dates=EarningsDates(
            dataset_version_id="earnings_dates_test",
            content_hash="e" * 64,
            daily_history=HISTORY,
            daily_history_content_hash="c" * 64,
            frame=announced,
        ),
        events=EARNINGS,
    )


def test_what_a_run_of_the_earnings_month_could_see_is_worked_out_on_its_dates():
    report = _reach(_earnings_source(price_frame(seed=3, drift=0.0005)), idea=EARNINGS_MONTH)
    # A year before is the same cycle: the months and the baskets are the market's.
    assert report["months"]["held"] == HELD_MONTHS
    assert report["baskets"]["predicted"]["middle"] == float(A_CYCLE)
    assert report["baskets"]["others"]["middle"] == float(2 * A_CYCLE)
    assert report["idea"]["name"] == "earnings_month" and report["idea"]["confirmed"] is True
    source = report["source"]
    assert "dividend_dates" not in source
    assert source["earnings_dates"] == {
        "dataset_version": "earnings_dates_test",
        "content_hash": "e" * 64,
        "rows": len(dividend_dates()),
        "name_months_announced": len(dividend_dates()),
    }
    assert not _keys(report) & set(READ_OUT_NOWHERE)
    text = render_month_reach(report)
    assert text.startswith("What a run of earnings_month could see")
    assert ("results expected 30 (30 to 30); the other regular announcers 60 (60 to 60)") in text
    assert "dividend" not in text and "payer" not in text


def test_a_company_that_announces_a_fifth_time_is_not_held_while_its_year_holds_it():
    extra = pd.DataFrame(
        [(SYMBOLS[0], SESSIONS[first_session(20) + 3])], columns=["symbol", "session"]
    )
    dates = pd.concat([dividend_dates()[["symbol", "session"]], extra], ignore_index=True)
    laid = _lay_out(_earnings_source(dates=dates), idea=EARNINGS_MONTH)
    books = month_books(laid.found, laid.returns)
    held = books.on | books.off
    # Month 20's fifth is in the twelve months of months 22 to 33.
    assert not held[first_session(22) : first_session(34), 0].any()
    assert held[first_session(21) - 1, 0] and held[first_session(34), 0]
    assert held[first_session(25), 1]


def test_the_earnings_month_is_run_on_its_confirmed_card_and_on_no_other(monkeypatch):
    """The made-up market pays 5 bp a session in the month a company announces."""
    source = _earnings_source(price_frame(seed=3, drift=0.0005))
    run = _run(source, idea=EARNINGS_MONTH)
    assert run["of"] == THE_RUN and run["idea"]["confirmed"] is True
    assert run["result"]["edge"]["bp_a_session"] == pytest.approx(5.0, abs=2.0)
    assert run["reading"]["key"] == "finding_above_cost"
    # Held against the earnings paper's own figures, the largest tenth the nearer.
    beside = run["reading"]["beside_the_paper"]
    assert beside["pct_a_month"] == PUBLISHED["earnings_month"]["pct_a_month"]
    assert beside["nearer_ours"] == "largest_tenth"
    text = render_month_run(run)
    assert text.startswith(
        f"The one run of earnings_month (card {EARNINGS_MONTH.content_hash()[:12]})"
    )
    assert "less the other regular announcers, net of the market" in text
    assert "0.621% in the largest tenth of companies" in text
    assert "payer" not in text and "dividend" not in text
    # Another floor is another card: refused before anything is loaded.
    nothing: Any = object()
    with pytest.raises(EventTestError, match="is not the card that was confirmed"):
        _run(nothing, idea=replace(EARNINGS_MONTH, min_basket=10))
    # And declared to be measured again, the card itself is not run.
    monkeypatch.setattr(ideas, "MEASURED_ONLY", frozenset({"earnings_month"}))
    with pytest.raises(EventTestError, match="declared to be measured, not yet to be run"):
        _run(nothing, idea=EARNINGS_MONTH)


def test_the_earnings_month_is_rehearsed_on_a_placebo():
    source = _earnings_source(price_frame(seed=3, drift=0.0005))
    report = _run(source, idea=EARNINGS_MONTH, placebo=True, flips=500)
    assert report["of"] != A_PLACEBO and report["of"].startswith(
        "a placebo: every regular announcer's predicted months handed to another regular"
    )
    assert abs(report["result"]["edge"]["bp_a_session"]) < 2.5
    # The paper's size is beside the reading: its own two figures.
    assert (
        report["reading"]["beside_the_paper"]["pct_a_month"]
        == (PUBLISHED["earnings_month"]["pct_a_month"])
    )
    text = render_month_run(report)
    assert text.startswith("A rehearsal of the run of earnings_month on a placebo")
    assert "Every regular announcer's predicted months are handed to another" in text
    assert "less the other regular announcers, net of the market" in text
    assert "payer" not in text and "dividend" not in text


def test_an_idea_is_laid_out_on_the_kind_of_dates_its_card_names():
    with pytest.raises(
        EventTestError,
        match="earnings_month reads earnings dates; it was pointed at dividend dates",
    ):
        _reach(_source(), idea=EARNINGS_MONTH)
    with pytest.raises(
        EventTestError,
        match="dividend_month reads dividend dates; it was pointed at earnings dates",
    ):
        _reach(_earnings_source())
    with pytest.raises(EventTestError, match="reads 'filings' dates; there are none"):
        _reach(_source(), idea=replace(DIVIDEND_MONTH, events="filings"))
    # The dividend rule reads no exact count and no month before: a card that sets one
    # would say what is not done.
    for more in ({"exactly": 4}, {"not_month_before": True}):
        with pytest.raises(EventTestError, match="the dividend rule reads neither"):
            _reach(_source(), idea=replace(DIVIDEND_MONTH, **more))
    # Earnings dates laid on another history are refused as dividend dates are.
    other = replace(
        _earnings_source(),
        dates=replace(_earnings_source().dates, daily_history="daily_history_old"),
    )
    with pytest.raises(EventTestError, match="earnings dates earnings_dates_test were read from"):
        _reach(other, idea=EARNINGS_MONTH)


def test_one_dates_table_is_named_to_load_and_not_both():
    nothing: Any = object()
    for given in ({}, {"dividend_dates": "a", "earnings_dates": "b"}):
        with pytest.raises(EventTestError, match="reads one dates table"):
            service.event_test_source(nothing, daily_history=HISTORY, **given)


# --------------------------------------------------------------------- the two lists


def _with_its_own() -> tuple[EventTestSource, int, int]:
    """A source that brings an end written off and a day left out, as a bench does."""
    last = first_session(25) + 6
    frame = price_frame()
    failed = frame[~((frame["symbol"] == "C1N03") & (frame["session"] > SESSIONS[last]))]
    at = first_session(22) + 4
    entry = LeftOut("C0N00", SESSIONS[at], SESSIONS[at], "by the bench's rule")
    source = _source(failed)
    prices = replace(source.prices, failures={"C1N03": SESSIONS[last]}, left_out=(entry,))
    return replace(source, prices=prices), last, at


def test_a_source_made_without_them_reads_the_two_lists_made_by_hand():
    prices = _source().prices
    assert prices.failures is FAILURES and prices.left_out is LEFT_OUT


def test_a_reach_reads_the_ends_and_the_days_left_out_its_prices_bring():
    source, last, at = _with_its_own()
    report = run_event_reach(source, idea=DIVIDEND_MONTH, flips=1000)
    assert report["source"]["failures"] == {"C1N03": SESSIONS[last].isoformat()}
    entries = report["source"]["left_out"]["entries"]
    assert [(entry["symbol"], entry["first"]) for entry in entries] == [
        ("C0N00", SESSIONS[at].isoformat())
    ]
    # Given, they stand in place of the prices' own.
    given = _reach(source)
    assert given["source"]["failures"] == {}
    assert given["source"]["left_out"]["entries"] == []


def test_a_run_reads_the_ends_and_the_days_left_out_its_prices_bring():
    source, last, at = _with_its_own()
    report = run_event_idea(source, idea=DIVIDEND_MONTH, placebo=True, flips=200)
    assert report["source"]["failures"] == {"C1N03": SESSIONS[last].isoformat()}
    entries = report["source"]["left_out"]["entries"]
    assert [(entry["symbol"], entry["first"]) for entry in entries] == [
        ("C0N00", SESSIONS[at].isoformat())
    ]
    given = _run(source, placebo=True, flips=200)
    assert given["source"]["failures"] == {}
    assert given["source"]["left_out"]["entries"] == []


# ------------------------------------------------------- an index's members left out

OFF_INDEX = replace(DIVIDEND_MONTH, index_members_out=True)
# Five payers of each cycle, a name that never pays, and one that is no member here.
THE_INDEXS = frozenset(
    [f"C{cycle}N{index:02d}" for cycle in range(3) for index in range(5)] + ["Q00", "STRANGER"]
)
OUT = sorted(THE_INDEXS - {"STRANGER"})
LEFT = [symbol for symbol in SYMBOLS if symbol not in THE_INDEXS]


def _off_index(**given: Any) -> EventTestSource:
    return replace(_source(**given), of_index=THE_INDEXS)


def test_an_idea_that_leaves_the_indexs_members_out_counts_none_of_them():
    laid = _lay_out(_off_index(), idea=OFF_INDEX)
    # The members among them, in order: a stranger is nobody's member.
    assert laid.index_out == OUT and len(OUT) == 16
    out = np.array([name.symbol in THE_INDEXS for name in laid.names])
    assert out.sum() == 16
    assert not laid.members[:, out].any() and not laid.returns.in_force[:, out].any()
    assert laid.members[:, ~out].all() and laid.returns.in_force[:, ~out].all()
    books = month_books(laid.found, laid.returns)
    assert not (books.on | books.off)[:, out].any()
    assert set(books.on_names) == {A_CYCLE - 5} and set(books.off_names) == {2 * (A_CYCLE - 5)}
    # The list is in order, whatever order the history's members come in.
    backwards = _off_index(spells={symbol: ALWAYS for symbol in reversed(SYMBOLS)})
    assert _lay_out(backwards, idea=OFF_INDEX).index_out == OUT


def test_it_is_laid_out_to_the_digit_as_a_history_they_were_never_members_of():
    laid = _lay_out(_off_index(), idea=OFF_INDEX)
    without = _lay_out(_source(spells={symbol: ALWAYS for symbol in LEFT}))
    assert without.index_out is None
    for name in ("moves", "market", "sensitivity", "in_force", "has_bar"):
        assert np.array_equal(
            getattr(laid.returns, name), getattr(without.returns, name), equal_nan=True
        ), name
    assert np.array_equal(laid.members, without.members)
    # Their moves are not in the market's move: it is the mean move of the names left,
    # and not that of every member.
    out = np.array([name.symbol in THE_INDEXS for name in laid.names])
    assert np.allclose(laid.returns.market[1:], laid.returns.moves[1:][:, ~out].mean(axis=1))
    whole = _lay_out()
    assert np.allclose(whole.returns.market[1:], whole.returns.moves[1:].mean(axis=1))
    assert not np.allclose(laid.returns.market[1:], whole.returns.market[1:])


def test_the_report_says_how_many_members_are_left_out_and_which():
    found = _reach(_off_index(), idea=OFF_INDEX)
    assert found["source"]["index_members_out"] == {
        "names": 16,
        "sha256": hashlib.sha256("\n".join(OUT).encode("utf-8")).hexdigest(),
        "members_left": len(SYMBOLS) - 16,
    }
    assert found["idea"]["index_members_out"] is True
    assert found["baskets"]["names_ever_held"] == PAYERS - 15
    assert found["baskets"]["predicted"]["middle"] == float(A_CYCLE - 5)
    assert found["source"]["holdings"]["payers"] == HELD_MONTHS * (PAYERS - 15)
    assert found["source"]["holdings"]["held"] == HELD_MONTHS * (PAYERS - 15)
    # A rehearsal of the run says it as the reach does.
    rehearsed = _run(_off_index(), idea=OFF_INDEX, placebo=True, flips=200)
    assert rehearsed["source"]["index_members_out"] == found["source"]["index_members_out"]
    assert rehearsed["baskets"] == found["baskets"]
    # And in words, in the lines of the reach and of the run.
    line = (
        "Members that are the index's, not counted: 16 (the hash of their names "
        f"{found['source']['index_members_out']['sha256'][:12]}); members left: "
        f"{len(SYMBOLS) - 16}"
    )
    for text in (render_month_reach(found), render_month_run(rehearsed)):
        lines = text.splitlines()
        assert line in lines
        # Before the names a month, which are of the members left.
        assert lines[lines.index(line) + 1].startswith("Names a month: ")
    # Which they are is in the hash: another name out is another hash.
    other = replace(_source(), of_index=(THE_INDEXS - {"Q00"}) | {"Q01"})
    said = _reach(other, idea=OFF_INDEX)["source"]["index_members_out"]
    assert said["names"] == 16 and said["sha256"] != found["source"]["index_members_out"]["sha256"]


def test_an_idea_that_counts_every_member_does_not_read_which_are_the_indexs():
    plain, told = _reach(), _reach(_off_index())
    assert "index_members_out" not in told["source"]
    assert told["baskets"] == plain["baskets"] and told["reach"] == plain["reach"]
    assert told["source"] == plain["source"]
    assert told["baskets"]["names_ever_held"] == PAYERS
    assert "not counted" not in render_month_reach(told)


def test_leaving_them_out_is_refused_when_which_they_are_was_not_loaded():
    said = (
        "idea dividend_month leaves the index's members out; which names of daily "
        "history daily_history_test they are was not loaded"
    )
    with pytest.raises(EventTestError, match=said):
        _lay_out(idea=OFF_INDEX)
    with pytest.raises(EventTestError, match="was not loaded"):
        _reach(idea=OFF_INDEX)
    with pytest.raises(EventTestError, match="was not loaded"):
        _run(idea=OFF_INDEX, placebo=True, flips=200)
    # Loaded, and none of them a member: nothing is left out, and that is said.
    nobody = _reach(replace(_source(), of_index=frozenset({"STRANGER"})), idea=OFF_INDEX)
    assert nobody["source"]["index_members_out"]["names"] == 0
    assert nobody["source"]["index_members_out"]["members_left"] == len(SYMBOLS)
    assert nobody["baskets"] == _reach()["baskets"]
    assert "Members that are the index's, not counted: 0 (" in render_month_reach(nobody)
    # Loaded and empty, as of a bench that holds no member of the index, is not "not
    # loaded".
    assert _lay_out(replace(_source(), of_index=frozenset()), idea=OFF_INDEX).index_out == []


def test_the_dividend_month_off_the_index_is_run_on_its_confirmed_card_alone(monkeypatch):
    idea = ideas.DIVIDEND_MONTH_OFF_INDEX
    assert _reach(_off_index(), idea=idea)["source"]["index_members_out"]["names"] == 16
    # The one run, on the made-up market: the confirmed card at its own settings.
    report = _run(_off_index(frame=price_frame(seed=3, drift=0.0005)), idea=idea)
    assert report["idea"]["name"] == "dividend_month_off_index"
    assert report["idea"]["confirmed"] is True and report["settings"]["placebo"] is False
    assert report["source"]["index_members_out"]["names"] == 16
    assert report["baskets"]["names_ever_held"] == PAYERS - 15
    # Read beside the dividend paper, its figure for every stock at the same weight the
    # nearer: these are the names never in the index.
    beside = report["reading"]["beside_the_paper"]
    assert beside["pct_a_month"] == PUBLISHED["dividend_month"]["pct_a_month"]
    assert beside["nearer_ours"] == "same_weight"
    text = render_month_run(report)
    assert text.startswith("The one run of dividend_month_off_index (card 54c38df1a7d7)")
    assert "Members that are the index's, not counted: 16 (" in text
    assert "each held at the same weight: the second is the nearer." in text
    # A card changed after it was confirmed is another card: refused before anything is
    # loaded. So is the card itself while it is declared to be measured.
    nothing: Any = object()
    for changed in (replace(idea, lags=(3, 6)), replace(idea, index_members_out=False)):
        with pytest.raises(EventTestError, match="is not the card that was confirmed"):
            _run(nothing, idea=changed)
    monkeypatch.setattr(ideas, "MEASURED_ONLY", frozenset({idea.name}))
    with pytest.raises(EventTestError, match="is declared to be measured, not yet to be run"):
        _run(nothing, idea=idea)


def test_a_history_that_is_no_benchs_cannot_say_which_names_are_an_indexs(monkeypatch):
    history = _source().prices.history
    monkeypatch.setattr(service, "load_bench", lambda session, given, base_path=None: None)
    with pytest.raises(
        EventTestError, match="daily history daily_history_test is not a bench's: which of its"
    ):
        service._index_names(object(), history, None, None)  # type: ignore[arg-type]

    # A bench whose securities cannot be trusted stops the test: said as the test's own.
    def refuse(session, bench, *, constituents, base_path):
        raise service.BenchLoadError("bench bench_top2 was cut from securities x")

    monkeypatch.setattr(service, "load_bench", lambda session, given, base_path=None: "a bench")
    monkeypatch.setattr(service, "load_index_names", refuse)
    with pytest.raises(EventTestError, match="bench bench_top2 was cut from securities x"):
        service._index_names(object(), history, None, None)  # type: ignore[arg-type]
