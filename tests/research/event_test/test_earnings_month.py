"""The months a company's results are expected in, from its own past announcements."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from autonomous_trading_platform.research.event_test.earnings_month import (
    DECIDED_BEFORE,
    EXACTLY,
    LAGS,
    MONTHS,
    expected_months,
)
from autonomous_trading_platform.research.event_test.gap import month_books
from tests.research.event_test.world import MONTH, SESSIONS, first_session, made_up_returns
from tests.research.event_test.world import MONTHS as SPAN

SYMBOLS = ["REG", "FIVE", "MOVED", "LATE", "EDGE", "NEVER"]
PLACE = {symbol: index for index, symbol in enumerate(SYMBOLS)}
FIRST_KNOWN = 14


def _tenth(month: int) -> date:
    """The tenth session of the month at ``month``."""
    day: date = SESSIONS[int(np.flatnonzero(month == MONTH)[9])]
    return day


def _dates() -> pd.DataFrame:
    """REG announces every third month. FIVE does too, and once more in month 20.
    MOVED, LATE and EDGE announce in months 1, 4, 7, ... and each brings month 25's
    announcement forward into month 24: MOVED early in it, EDGE on the very session
    month 25 is decided on, LATE on the session after (the month's last)."""
    rows: list[tuple[str, date]] = []
    for month in range(SPAN):
        if month % 3 == 0:
            rows += [("REG", _tenth(month)), ("FIVE", _tenth(month))]
        if month % 3 == 1 and month != 25:
            rows += [(symbol, _tenth(month)) for symbol in ("MOVED", "LATE", "EDGE")]
    rows.append(("FIVE", _tenth(20)))
    decided = first_session(25) - DECIDED_BEFORE
    rows += [
        ("MOVED", SESSIONS[first_session(24) + 4]),
        ("EDGE", SESSIONS[decided]),
        ("LATE", SESSIONS[decided + 1]),
    ]
    return pd.DataFrame(rows, columns=["symbol", "session"])


FOUND = expected_months(_dates(), SYMBOLS, SESSIONS)


def test_the_rule_is_the_published_one():
    assert (LAGS, EXACTLY, MONTHS, DECIDED_BEFORE) == ((12,), 4, 12, 2)


def test_results_are_expected_a_year_after_an_announcement():
    reg = PLACE["REG"]
    assert FOUND.paid.shape == FOUND.predicted.shape == FOUND.payer.shape == (SPAN, 6)
    assert np.array_equal(np.flatnonzero(FOUND.paid[:, reg]), np.arange(0, SPAN, 3))
    # Expected where it announced twelve months before: every third month from the 12th.
    assert np.array_equal(np.flatnonzero(FOUND.predicted[:, reg]), np.arange(12, SPAN, 3))
    assert not FOUND.predicted[:, PLACE["NEVER"]].any()
    # A month's prediction is known once every month it reads is covered.
    assert np.array_equal(FOUND.known, np.arange(SPAN) >= FIRST_KNOWN)
    assert np.array_equal(FOUND.session_month, MONTH)


def test_a_regular_announcer_has_exactly_four_in_the_twelve_months_that_end_two_back():
    known = np.arange(SPAN) >= FIRST_KNOWN
    assert FOUND.payer[known, PLACE["REG"]].all()
    assert not FOUND.payer[:, PLACE["NEVER"]].any()
    # FIVE has a fifth in month 20: it is not counted while a month's twelve hold it,
    # the months from two after it (22) to thirteen after it (33).
    five = FOUND.payer[:, PLACE["FIVE"]]
    assert not five[22:34].any() and five[FIRST_KNOWN:22].all() and five[34:].all()
    # With no number asked for, any announcement in the twelve months counts.
    loose = expected_months(_dates(), SYMBOLS, SESSIONS, exactly=None)
    assert loose.payer[known, PLACE["FIVE"]].all() and not loose.payer[:, PLACE["NEVER"]].any()


def test_an_announcement_already_seen_in_the_month_before_takes_the_expectation_away():
    """All three announced in month 13 and are regular in month 25; each announced again
    in month 24. The decision of month 25, a session before the last of month 24, sees
    the ones first traded on or before its own session."""
    for symbol in ("MOVED", "LATE", "EDGE"):
        assert FOUND.paid[13, PLACE[symbol]] and FOUND.payer[25, PLACE[symbol]]
    assert not FOUND.predicted[25, PLACE["MOVED"]]
    assert not FOUND.predicted[25, PLACE["EDGE"]]
    # First traded on the month's last session: the decision was made a session before.
    assert FOUND.predicted[25, PLACE["LATE"]]
    # Nothing else is touched: month 22 is expected of all three, as it was.
    assert FOUND.predicted[22, [PLACE[s] for s in ("MOVED", "LATE", "EDGE")]].all()

    # Without the option, a year before decides alone.
    plain = expected_months(_dates(), SYMBOLS, SESSIONS, not_month_before=False)
    assert plain.predicted[25, [PLACE[s] for s in ("MOVED", "LATE", "EDGE")]].all()


def test_a_name_no_longer_expected_is_held_with_the_others_and_not_dropped():
    returns = made_up_returns()
    returns = type(returns)(
        moves=returns.moves[:, : len(SYMBOLS)],
        market=returns.market,
        sensitivity=returns.sensitivity[:, : len(SYMBOLS)],
        in_force=returns.in_force[:, : len(SYMBOLS)],
        has_bar=returns.has_bar[:, : len(SYMBOLS)],
    )
    books = month_books(FOUND, returns)
    day = first_session(25)
    on = {SYMBOLS[index] for index in np.flatnonzero(books.on[day])}
    off = {SYMBOLS[index] for index in np.flatnonzero(books.off[day])}
    assert on == {"LATE"}
    # FIVE is not a regular announcer in month 25, and NEVER never is.
    assert off == {"MOVED", "EDGE", "REG"}


def test_a_date_of_another_ticker_or_outside_the_months_is_not_read():
    more = pd.concat(
        [
            _dates(),
            pd.DataFrame(
                [("ELSE", _tenth(3)), ("REG", date(2015, 6, 1)), ("REG", date(2030, 1, 2))],
                columns=["symbol", "session"],
            ),
        ],
        ignore_index=True,
    )
    again = expected_months(more, SYMBOLS, SESSIONS)
    for name in ("paid", "predicted", "payer", "known"):
        assert np.array_equal(getattr(again, name), getattr(FOUND, name)), name


def test_what_cannot_be_laid_out_is_refused():
    dates = _dates()
    with pytest.raises(ValueError, match="no session"):
        expected_months(dates, SYMBOLS, [])
    with pytest.raises(ValueError, match="named twice"):
        expected_months(dates, ["REG", "REG"], SESSIONS)
    # The month before is not over when a month is decided: no whole month nearer than
    # two back is read.
    for lags in ((1,), (), (0, 12)):
        with pytest.raises(ValueError, match="at least 2 back"):
            expected_months(dates, SYMBOLS, SESSIONS, lags=lags)
    with pytest.raises(ValueError, match="at least one month"):
        expected_months(dates, SYMBOLS, SESSIONS, months=0)
    with pytest.raises(ValueError, match="at least one announcement"):
        expected_months(dates, SYMBOLS, SESSIONS, exactly=0)
    with pytest.raises(ValueError, match="not in order"):
        expected_months(dates, SYMBOLS, [SESSIONS[40], SESSIONS[0]])
