"""The dividend dates of a security, read from a few rows of security dividends made by
hand. Every price and amount is made up.

A row is one security and day as the sorting stores it (``SECURITY_DIVIDENDS_SCHEMA``).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
import pytest

from autonomous_trading_platform.research.event_test.adjusted_pair import (
    FalseStep,
    adjusted_pair,
)
from autonomous_trading_platform.research.event_test.dividend_dates import (
    COLUMNS,
    CONFIRMED,
    DISAGREES,
    PRICE_ONLY,
    TOO_SMALL,
    step_and_allowance,
)
from autonomous_trading_platform.research.event_test.predicted_month import predicted_months
from autonomous_trading_platform.research.event_test.security_dividend_dates import (
    DATE_COLUMNS,
    STEP_LEFT,
    security_dividend_dates,
)
from autonomous_trading_platform.research.event_test.security_dividends import (
    ANOTHER_SECURITY,
    leaves_a_step,
    owner_steps,
    rest_of_a_step,
)

EPOCH = date(1970, 1, 1)
DAY = date(2019, 3, 14)
ALLOWANCE = 0.0005
# The payer's own step, and a step that holds it and 2% of the security's own.
PAYERS = 0.01
BOTH = 1.0 - (1.0 - PAYERS) * (1.0 - 0.02)


def _row(security: int, verdict: str, **given: Any) -> dict[str, Any]:
    """One row of the security dividends: a confirmed dividend of 1% unless said."""
    no_record = verdict == PRICE_ONLY
    row: dict[str, Any] = {
        "security_id": security,
        "session": DAY,
        "verdict": verdict,
        "symbol": None if no_record else "AAA",
        "by_stretch": not no_record,
        "owner_id": None,
        "part": PAYERS,
        "allowance": ALLOWANCE,
        "close_before": 20.0,
        "cash": None if no_record else 0.2,
        "records": 0 if no_record else 1,
        "special": None if no_record else False,
    }
    row.update(given)
    return row


def _rows(*rows: dict[str, Any]) -> pd.DataFrame:
    return pd.DataFrame(list(rows), columns=list(_row(1, CONFIRMED)))


def _carried(security: int, payer: int, **given: Any) -> dict[str, Any]:
    """A step read as another security's dividend: the payer's, under shared letters."""
    return _row(security, ANOTHER_SECURITY, owner_id=payer, by_stretch=False, **given)


# ------------------------------------------------------------------ the security's own


def test_a_day_read_as_the_securitys_dividend_is_a_date_as_it_stands() -> None:
    rows = _rows(
        _row(1, CONFIRMED, cash=0.21, records=2),
        _row(2, PRICE_ONLY, part=0.012),
        _row(3, TOO_SMALL, part=0.0004, cash=0.008),
    )
    dates, counts = security_dividend_dates(rows)

    # The dividend dates' own columns, the security in the ticker's place.
    assert list(dates.columns) == ["security_id", *COLUMNS[1:], STEP_LEFT]
    assert dates["security_id"].tolist() == [1, 2, 3]
    assert dates["verdict"].tolist() == [CONFIRMED, PRICE_ONLY, TOO_SMALL]
    assert dates["session"].tolist() == [DAY, DAY, DAY]
    # Every number is the row's own.
    for name in ("part", "allowance", "close_before"):
        assert dates[name].tolist() == rows[name].tolist()
    assert dates["cash"].tolist()[0] == 0.21 and np.isnan(dates["cash"].tolist()[1])
    assert dates["records"].tolist() == [2, 0, 1]
    assert dates["special"].tolist() == [False, None, False]
    assert dates[STEP_LEFT].tolist() == [False, False, False]
    assert counts == {
        "rows": 3,
        "dates": 3,
        CONFIRMED: 1,
        PRICE_ONLY: 1,
        TOO_SMALL: 1,
        "steps_left": 0,
        "special": 0,
        "securities": 3,
        DISAGREES: 0,
        "anothers_steps": 0,
        "steps_left_of_a_splits_size": 0,
    }


def test_a_record_that_disagrees_is_no_date() -> None:
    dates, counts = security_dividend_dates(
        _rows(_row(1, CONFIRMED), _row(2, DISAGREES, part=0.03))
    )

    assert dates["security_id"].tolist() == [1]
    assert (counts["dates"], counts[DISAGREES], counts["securities"]) == (1, 1, 1)


def test_no_rows_give_no_dates() -> None:
    dates, counts = security_dividend_dates(_rows())

    assert list(dates.columns) == DATE_COLUMNS and len(dates) == 0
    assert counts["rows"] == counts["dates"] == counts["securities"] == 0


# ------------------------------------------------------------------ another's step


def test_anothers_step_of_the_payers_own_size_is_no_date() -> None:
    dates, counts = security_dividend_dates(_rows(_row(1, CONFIRMED), _carried(2, 1)))

    assert dates["security_id"].tolist() == [1]
    assert (counts["anothers_steps"], counts["steps_left"]) == (1, 0)


def test_anothers_step_that_leaves_a_step_is_a_date_read_as_price_only() -> None:
    # Security 2's step holds security 1's dividend and 2% of its own.
    rows = _rows(
        _row(1, CONFIRMED, allowance=0.0004),
        _carried(2, 1, part=BOTH, cash=0.4, records=1, special=True, close_before=30.0),
    )
    dates, counts = security_dividend_dates(rows)

    assert dates["security_id"].tolist() == [1, 2]
    mine = dates.iloc[1]
    assert (mine["verdict"], mine["session"], bool(mine[STEP_LEFT])) == (PRICE_ONLY, DAY, True)
    # The rest of the step, and what rounding can leave in the two steps together.
    assert mine["part"] == pytest.approx(0.02, abs=1e-12)
    assert mine["allowance"] == pytest.approx(ALLOWANCE + 0.0004, abs=1e-15)
    assert mine["close_before"] == 30.0
    # The record of the day is the payer's: none of it is the date's.
    assert np.isnan(mine["cash"]) and mine["records"] == 0 and mine["special"] is None
    # The payer's own date is as it was.
    assert dates.iloc[0]["part"] == PAYERS and not dates.iloc[0][STEP_LEFT]
    assert (counts["dates"], counts[CONFIRMED], counts[PRICE_ONLY]) == (2, 1, 1)
    assert (counts["steps_left"], counts["anothers_steps"], counts["securities"]) == (1, 0, 2)


@pytest.mark.parametrize(
    ("part", "a_date"),
    [
        # More than the payer's by just what rounding can leave in the two: no more.
        (PAYERS + 2 * ALLOWANCE, False),
        (PAYERS + 2 * ALLOWANCE + 1e-6, True),
        # Less than the payer's own: nothing of the security's is in it.
        (PAYERS - 3 * ALLOWANCE, False),
    ],
)
def test_the_rest_has_to_be_more_than_rounding_can_leave(part: float, a_date: bool) -> None:
    dates, counts = security_dividend_dates(_rows(_row(1, CONFIRMED), _carried(2, 1, part=part)))

    assert (2 in dates["security_id"].tolist()) is a_date
    assert counts["steps_left"] == int(a_date)


def test_a_payer_with_no_row_of_its_own_that_day_leaves_no_date() -> None:
    other_day = DAY + timedelta(days=1)
    # The payer's row is of another day; and a payer whose own row is another's step too.
    rows = _rows(
        _row(1, CONFIRMED, session=other_day),
        _carried(2, 1, part=BOTH),
        _carried(3, 4, part=BOTH),
        _carried(4, 3, part=PAYERS),
    )
    dates, counts = security_dividend_dates(rows)

    assert dates["security_id"].tolist() == [1]
    assert (counts["steps_left"], counts["anothers_steps"]) == (0, 3)


def test_a_payer_whose_step_is_nothing_leaves_no_date() -> None:
    # A payer's row too small to tell, with no step at all: nothing to take out, so
    # nothing is known to be left.
    rows = _rows(_row(1, TOO_SMALL, part=0.0), _carried(2, 1, part=BOTH))
    dates, _ = security_dividend_dates(rows)

    assert dates["security_id"].tolist() == [1]


def test_a_rest_of_a_splits_size_is_no_date() -> None:
    rows = _rows(_row(1, CONFIRMED), _carried(2, 1, part=1.0 - (1.0 - PAYERS) * 0.85))
    dates, counts = security_dividend_dates(rows)

    assert dates["security_id"].tolist() == [1]
    assert (counts["steps_left"], counts["steps_left_of_a_splits_size"]) == (0, 1)
    assert counts["anothers_steps"] == 1


def test_the_payer_is_found_among_many_rows_and_days() -> None:
    # Security 5 carries security 2's dividends on two days, with its own on the second.
    later = DAY + timedelta(days=91)
    rows = _rows(
        _row(1, CONFIRMED, part=0.03),
        _row(2, CONFIRMED),
        _row(2, CONFIRMED, session=later, part=0.011),
        _row(3, DISAGREES, session=later),
        _carried(5, 2),
        _carried(5, 2, session=later, part=1.0 - (1.0 - 0.011) * (1.0 - 0.015)),
        _row(9, TOO_SMALL, session=later),
    )
    dates, counts = security_dividend_dates(rows)

    assert list(zip(dates["security_id"], dates["session"], strict=True)) == [
        (1, DAY),
        (2, DAY),
        (2, later),
        (5, later),
        (9, later),
    ]
    assert dates.iloc[3]["part"] == pytest.approx(0.015, abs=1e-12)
    assert (counts["steps_left"], counts["anothers_steps"], counts[DISAGREES]) == (1, 1, 1)


@pytest.mark.parametrize(
    "rows",
    [
        _rows(_row(2, CONFIRMED), _row(1, CONFIRMED)),
        _rows(_row(1, CONFIRMED), _row(1, PRICE_ONLY)),
        _rows(_row(1, CONFIRMED, session=DAY + timedelta(days=1)), _row(1, CONFIRMED)),
    ],
)
def test_rows_out_of_order_or_a_day_twice_are_an_error(rows: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="one a security and day"):
        security_dividend_dates(rows)


# ------------------------------------------------------------------ what reads them


def test_a_test_reads_the_dates_under_a_benchs_names_and_no_special() -> None:
    # One security: a dividend in January, a special in February, and in April its own
    # dividend in the same step as another's.
    april = date(2019, 4, 11)
    rows = _rows(
        _row(1, CONFIRMED, session=april),
        _row(7, CONFIRMED, session=date(2019, 1, 10)),
        _row(7, CONFIRMED, session=date(2019, 2, 12), special=True),
        _carried(7, 1, session=april, part=BOTH),
    )
    dates, counts = security_dividend_dates(rows)
    assert counts["special"] == 1 and counts["dates"] == 4

    named = dates.rename(columns={"security_id": "symbol"})
    named["symbol"] = named["symbol"].map({1: "PAYER", 7: "SEVEN"})
    sessions = [day.date() for day in pd.bdate_range("2019-01-02", "2020-06-30")]
    found = predicted_months(named[COLUMNS], ["PAYER", "SEVEN"], sessions)

    seven = found.paid[:, 1]
    # January and April of 2019, and not the special's February.
    assert np.flatnonzero(seven).tolist() == [0, 3]
    # Without the rest of April's step the security has no dividend that month.
    without = named[~named[STEP_LEFT]]
    assert np.flatnonzero(
        predicted_months(without[COLUMNS], ["PAYER", "SEVEN"], sessions).paid[:, 1]
    ).tolist() == [0]


# ------------------------------------------------------------------ one test, two readers

FIRST_DAY = 18_000
CLOSES = [20.0, 20.4, 20.2, 20.6, 20.8, 21.0]


def _bars(mine: float) -> dict[str, np.ndarray]:
    """Two securities of six bars. The first pays 1% on the fourth day; the second's
    restated closes carry ``mine`` there (what its earlier closes are multiplied by)."""
    columns: dict[str, list[float]] = {name: [] for name in ("security", "day", "close", "adj")}
    for number, closes, ratio in (
        (1, [40.0, 40.2, 40.4, 40.0, 40.2, 40.6], 0.99),
        (2, CLOSES, mine),
    ):
        columns["security"] += [number] * 6
        columns["day"] += [FIRST_DAY + at for at in range(6)]
        columns["close"] += closes
        columns["adj"] += [round(c * (ratio if at < 3 else 1.0), 2) for at, c in enumerate(closes)]
    return {name: np.array(values, dtype=float) for name, values in columns.items()}


def _step_of(bars: dict[str, np.ndarray], security: int) -> tuple[float, float]:
    at = int(np.flatnonzero(bars["security"] == security)[3])
    part, allowance = step_and_allowance(
        bars["close"][at], bars["adj"][at], bars["close"][at - 1], bars["adj"][at - 1]
    )
    return float(part), float(allowance)


@pytest.mark.parametrize(("mine", "left"), [(0.99, 0), (0.99 * 0.98, 1)])
def test_a_date_is_read_where_the_adjusted_pair_leaves_a_step_and_nowhere_else(
    mine: float, left: int
) -> None:
    bars = _bars(mine)
    (theirs, their_allowance), (part, allowance) = _step_of(bars, 1), _step_of(bars, 2)
    on = EPOCH + timedelta(days=FIRST_DAY + 3)
    rows = _rows(
        _row(1, CONFIRMED, session=on, part=theirs, allowance=their_allowance),
        _carried(2, 1, session=on, part=part, allowance=allowance),
    )

    dates, counts = security_dividend_dates(rows)
    pair = adjusted_pair(
        bars["security"],
        bars["day"],
        bars["close"],
        np.full(12, 1_000.0),
        bars["adj"],
        bars["security"] * 10,
        false_steps=[
            FalseStep(
                security=2,
                day=FIRST_DAY + 3,
                part=part,
                allowance=allowance,
                owner_part=theirs,
                owner_allowance=their_allowance,
            )
        ],
    )

    assert counts["steps_left"] == pair.counts["false_steps_leaving_a_step"] == left
    assert pair.counts["false_steps_level"] == 1 - left
    if left:
        # The date's part is the step the pair leaves in the price.
        factor = (pair.adjusted_close / bars["close"])[bars["security"] == 2]
        assert dates.iloc[1]["part"] == pytest.approx(1.0 - factor[2] / factor[3], abs=1e-12)


# ------------------------------------------------------------------ the shared pieces


def test_the_payers_step_is_given_on_anothers_rows_alone() -> None:
    security = [1, 1, 2, 3, 4]
    day = [10, 11, 10, 10, 10]
    part = [0.01, 0.02, 0.03, 0.04, 0.05]
    allowance = [0.001, 0.002, 0.003, 0.004, 0.005]
    # Security 2's step is security 1's; 3's is 4's and 4's is 3's (no row of its own).
    owner = [-1, -1, 1, 4, 3]
    false = [False, False, True, True, True]

    owner_part, owner_allowance = owner_steps(security, day, part, allowance, owner, false)

    assert owner_part[2] == 0.01 and owner_allowance[2] == 0.001
    assert (
        np.isnan(owner_part[[0, 1, 3, 4]]).all() and np.isnan(owner_allowance[[0, 1, 3, 4]]).all()
    )


def test_a_payer_past_the_last_row_has_no_step() -> None:
    owner_part, _ = owner_steps([1], [10], [0.01], [0.001], [9], [True])
    assert np.isnan(owner_part).all()


def test_a_step_is_left_only_past_the_payers_and_the_rounding_of_both() -> None:
    assert bool(leaves_a_step(0.03, 0.001, 0.01, 0.001))
    assert not bool(leaves_a_step(0.012, 0.001, 0.01, 0.001))
    assert not bool(leaves_a_step(0.03, 0.001, 0.0, 0.001))
    assert not bool(leaves_a_step(0.03, 0.001, -0.01, 0.001))
    assert not bool(leaves_a_step(0.03, 0.001, np.nan, np.nan))
    assert leaves_a_step(
        np.array([0.03, 0.012]), np.array([0.001, 0.001]), np.array([0.01, 0.01]), 0.001
    ).tolist() == [True, False]


def test_the_rest_is_what_the_step_takes_once_the_payers_ratio_is_out() -> None:
    assert rest_of_a_step(BOTH, PAYERS) == pytest.approx(0.02, abs=1e-12)
    assert rest_of_a_step(PAYERS, PAYERS) == 0.0
