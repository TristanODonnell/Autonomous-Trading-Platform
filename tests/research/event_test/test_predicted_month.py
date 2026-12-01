"""Which months a dividend is predicted in, from a name's own past ex-dates."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from autonomous_trading_platform.research.event_test.predicted_month import (
    LAGS,
    NEAREST_MONTH,
    PAYER_MONTHS,
    month_number,
    predicted_months,
)

# Thirty calendar months of weekdays, from the first session of 2016.
SESSIONS = [day.date() for day in pd.bdate_range("2016-01-04", "2018-06-29")]
FIRST = month_number(SESSIONS[0])


def _dates(*rows: tuple) -> pd.DataFrame:
    """(symbol, day, verdict) or (symbol, day, verdict, special)."""
    filled = [(*row, None) if len(row) == 3 else row for row in rows]
    return pd.DataFrame(filled, columns=["symbol", "session", "verdict", "special"])


def _month(year: int, month: int) -> int:
    """The place of a calendar month among the months of ``SESSIONS``."""
    return month_number(date(year, month, 1)) - FIRST


def test_neighbouring_months_are_one_apart_across_a_year_end():
    assert month_number(date(2017, 1, 3)) - month_number(date(2016, 12, 30)) == 1
    assert month_number(date(2016, 2, 29)) == month_number(date(2016, 2, 1))
    assert month_number(date(2018, 6, 1)) - month_number(date(2016, 6, 30)) == 24


def test_the_months_are_laid_on_the_sessions():
    found = predicted_months(_dates(), ["AAA"], SESSIONS)
    assert len(found.months) == 30 and found.months[0] == FIRST
    assert found.session_month[0] == 0 and found.session_month[-1] == 29
    # Every session of January 2017 is in the thirteenth month.
    january = [i for i, day in enumerate(SESSIONS) if (day.year, day.month) == (2017, 1)]
    assert set(found.session_month[january]) == {12}
    assert not found.paid.any() and not found.predicted.any() and not found.payer.any()


def test_a_dividend_is_predicted_three_six_nine_and_twelve_months_after_a_payment():
    found = predicted_months(_dates(("AAA", date(2016, 2, 11), "confirmed")), ["AAA"], SESSIONS)
    paid = _month(2016, 2)
    assert np.flatnonzero(found.paid[:, 0]).tolist() == [paid]
    assert LAGS == (3, 6, 9, 12)
    assert np.flatnonzero(found.predicted[:, 0]).tolist() == [paid + lag for lag in LAGS]


def test_a_payer_has_paid_in_the_twelve_months_that_end_two_back():
    found = predicted_months(_dates(("AAA", date(2016, 2, 29), "confirmed")), ["AAA"], SESSIONS)
    paid = _month(2016, 2)
    assert (NEAREST_MONTH, PAYER_MONTHS) == (2, 12)
    # Not the month after the payment: that month is decided before February is over.
    assert np.flatnonzero(found.payer[:, 0]).tolist() == list(range(paid + 2, paid + 14))


def test_a_quarterly_payer_is_predicted_in_its_own_months_and_is_a_payer_throughout():
    days = [date(year, month, 15) for year in (2016, 2017, 2018) for month in (2, 5, 8, 11)]
    found = predicted_months(
        _dates(*(("AAA", day, "confirmed") for day in days)), ["AAA"], SESSIONS
    )
    for place in np.flatnonzero(found.known):
        month = (FIRST + place) % 12 + 1
        assert found.predicted[place, 0] == (month in (2, 5, 8, 11)), month
        assert found.payer[place, 0]


def test_what_the_table_reads_as_a_dividend_is_a_payment_and_nothing_else_is():
    day = date(2016, 3, 10)
    dates = _dates(
        ("OK1", day, "confirmed"),
        ("OK2", day, "price_only"),
        ("OK3", day, "too_small"),
        ("NO1", day, "disagrees"),
        ("NO2", day, "confirmed", True),  # a special dividend
        ("OK4", day, "confirmed", False),
        ("NO3", day, "something_else"),
    )
    symbols = ["OK1", "OK2", "OK3", "OK4", "NO1", "NO2", "NO3"]
    found = predicted_months(dates, symbols, SESSIONS)
    assert found.paid[_month(2016, 3)].tolist() == [True, True, True, True, False, False, False]


def test_a_table_with_no_special_column_reads_every_dividend_as_a_payment():
    dates = _dates(("AAA", date(2016, 3, 10), "confirmed")).drop(columns=["special"])
    assert predicted_months(dates, ["AAA"], SESSIONS).paid[_month(2016, 3), 0]


def test_a_date_of_another_ticker_or_outside_the_months_is_not_read():
    dates = _dates(
        ("ZZZ", date(2016, 3, 10), "confirmed"),
        ("AAA", date(2015, 12, 15), "confirmed"),
        ("AAA", date(2018, 7, 2), "confirmed"),
    )
    assert not predicted_months(dates, ["AAA", "BBB"], SESSIONS).paid.any()


def test_a_prediction_is_known_once_every_month_it_reads_is_covered():
    """The furthest month read is thirteen back (a payer's), and the first month of the
    dates may be cut short: the fifteenth month is the first known."""
    found = predicted_months(_dates(), ["AAA"], SESSIONS)
    assert np.flatnonzero(found.known)[0] == 14 and found.known[14:].all()
    longer = predicted_months(_dates(), ["AAA"], SESSIONS, lags=(3, 18))
    assert np.flatnonzero(longer.known)[0] == 19
    shorter = predicted_months(_dates(), ["AAA"], SESSIONS, lags=(3,), payer_months=3)
    assert np.flatnonzero(shorter.known)[0] == 5


@pytest.mark.parametrize("seed", range(5))
def test_nothing_from_the_month_before_on_is_read(seed: int):
    """A month's holdings are decided before the month before it is over. Whatever is
    paid from then on changes nothing of the month."""
    rng = np.random.default_rng(seed)
    symbols = [f"N{index}" for index in range(12)]
    rows = [
        (symbol, day, "confirmed")
        for symbol in symbols
        for day in SESSIONS[:: int(rng.integers(40, 90))]
    ]
    full = predicted_months(_dates(*rows), symbols, SESSIONS)
    for place in (15, 20, 29):
        cut = month_number(SESSIONS[0]) + place - 1  # the month before, and all after
        earlier = [row for row in rows if month_number(row[1]) < cut]
        seen = predicted_months(_dates(*earlier), symbols, SESSIONS)
        assert (seen.predicted[place] == full.predicted[place]).all()
        assert (seen.payer[place] == full.payer[place]).all()


def test_what_cannot_be_laid_out_is_refused():
    with pytest.raises(ValueError, match="no session"):
        predicted_months(_dates(), ["AAA"], [])
    with pytest.raises(ValueError, match="named twice"):
        predicted_months(_dates(), ["AAA", "AAA"], SESSIONS)
    with pytest.raises(ValueError, match="not in order"):
        predicted_months(_dates(), ["AAA"], SESSIONS[::-1])
    with pytest.raises(ValueError, match="at least 2 back"):
        predicted_months(_dates(), ["AAA"], SESSIONS, lags=(1, 3))
    with pytest.raises(ValueError, match="at least 2 back"):
        predicted_months(_dates(), ["AAA"], SESSIONS, lags=())
    with pytest.raises(ValueError, match="at least one month"):
        predicted_months(_dates(), ["AAA"], SESSIONS, payer_months=0)
