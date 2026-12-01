"""Dividend dates read from a daily history's two closes and the provider's records.

The prices are made up the way the provider restates them: a dividend scales every
earlier restated close by ``1 - d / close before``, and each restated close is rounded
to the nearest cent.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
import pytest

from autonomous_trading_platform.research.event_test.dividend_dates import (
    COLUMNS,
    CONFIRMED,
    DISAGREES,
    DIVIDENDS,
    HALF_CENT,
    LARGE_PRICE_ONLY,
    PRICE_ONLY,
    ROUNDING_SLACK,
    TOO_SMALL,
    VERDICTS,
    price_steps,
    read_dividend_dates,
)


def _days(count: int, first: date = date(2024, 1, 2)) -> list[date]:
    days: list[date] = []
    day = first
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


DAYS = _days(260)


def _name(
    symbol: str,
    *,
    seed: int,
    start: float = 100.0,
    pays: dict[int, float] | None = None,
    split_at: int | None = None,
    later: float = 1.0,
    cents: bool = True,
    days: list[date] = DAYS,
) -> pd.DataFrame:
    """One ticker's rows. ``pays``: the session a dividend goes ex on and its amount.
    ``split_at``: two for one on that session. ``later``: what events after the window
    have already scaled every restated close by. ``cents``: restated closes are rounded
    to a cent, as the provider's are."""
    rng = np.random.default_rng(seed)
    close = np.round(start * np.exp(np.cumsum(rng.normal(0, 0.012, len(days)))), 2)
    factor = np.full(len(days), later)
    if split_at is not None:
        close[split_at:] = np.round(close[split_at:] / 2, 2)
        factor[:split_at] *= 0.5
    for at, cash in (pays or {}).items():
        factor[:at] *= 1 - cash / close[at - 1]
    adjusted = close * factor
    return pd.DataFrame(
        {
            "symbol": symbol,
            "session": days,
            "close": close,
            "adjusted_close": np.round(adjusted, 2) if cents else adjusted,
        }
    )


def _records(*rows: tuple[Any, ...]) -> pd.DataFrame:
    """(ticker, ex-date, amount) or (ticker, ex-date, amount, special)."""
    return pd.DataFrame(
        [(row[0], row[1], row[2], row[3] if len(row) > 3 else False) for row in rows],
        columns=["symbol", "session", "cash", "special"],
    )


NO_RECORDS = _records()


def _verdicts(dates: pd.DataFrame) -> dict[tuple[str, date], str]:
    return {
        (symbol, day): verdict
        for symbol, day, verdict in zip(
            dates["symbol"], dates["session"], dates["verdict"], strict=True
        )
    }


# --------------------------------------------------------------------- the step


def test_a_dividend_steps_the_ratio_by_its_part_of_the_price_on_its_ex_date_only():
    history = _name("AAA", seed=1, pays={60: 0.50}, cents=False)
    steps, not_read = price_steps(history)
    # Every row but the first has a row before it.
    assert not_read == 0 and len(steps) == len(DAYS) - 1
    on_day = steps[steps["session"] == pd.Timestamp(DAYS[60])].iloc[0]
    assert on_day["close_before"] == history.loc[59, "close"]
    assert on_day["part"] == pytest.approx(0.50 / on_day["close_before"], rel=1e-9)
    others = steps[steps["session"] != pd.Timestamp(DAYS[60])]
    assert others["part"].abs().max() < 1e-12


def test_a_split_of_two_for_one_steps_it_by_a_half():
    steps, _ = price_steps(_name("AAA", seed=1, split_at=100, cents=False))
    on_day = steps[steps["session"] == pd.Timestamp(DAYS[100])].iloc[0]
    assert on_day["part"] == pytest.approx(0.5, abs=1e-12)


@pytest.mark.parametrize("start", [0.9, 4.0, 30.0, 400.0])
@pytest.mark.parametrize("later", [0.21, 0.61, 1.0])
def test_rounding_to_a_cent_never_passes_the_allowance(start: float, later: float):
    """The rule rests on this: with no event, nothing rounding leaves is read as a date.
    From a restated price of 19 cents to one of $400."""
    for seed in range(6):
        history = _name("AAA", seed=seed, start=start, later=later)
        steps, _ = price_steps(history)
        assert (steps["part"].abs() <= steps["allowance"]).all()
        dates, report = read_dividend_dates(history, NO_RECORDS)
        assert dates.empty
        assert (report["other_way_count"], report["split_like_count"]) == (0, 0)


def test_the_allowance_is_the_furthest_rounding_can_go_and_not_half_a_cent_over_each():
    """At a restated price of ten cents the furthest the ratio can be off is more than
    half a cent over each close: 9.51 and 9.49 restated by a hundredth are 0.0951 and
    0.0949, and round to 0.10 and 0.09."""
    history = pd.DataFrame(
        {
            "symbol": "LOW",
            "session": DAYS[:2],
            "close": [9.51, 9.49],
            "adjusted_close": [0.10, 0.09],
        }
    )
    steps, _ = price_steps(history)
    step = steps.iloc[0]
    half_a_cent_over_each = ROUNDING_SLACK * (HALF_CENT / 0.10 + HALF_CENT / 0.09)
    assert abs(step["part"]) > half_a_cent_over_each
    assert abs(step["part"]) <= step["allowance"]
    dates, report = read_dividend_dates(history, NO_RECORDS)
    assert dates.empty and report["other_way_count"] == 0


def test_a_low_price_gets_a_wider_allowance():
    low, _ = price_steps(_name("LOW", seed=4, start=5.0))
    high, _ = price_steps(_name("HIGH", seed=4, start=300.0))
    assert low["allowance"].min() > 20 * high["allowance"].max()


# --------------------------------------------------------------------- the verdicts


def test_a_record_with_a_step_of_its_amount_is_confirmed():
    history = _name("AAA", seed=2, pays={60: 0.40, 123: 0.40})
    records = _records(("AAA", DAYS[60], 0.40), ("AAA", DAYS[123], 0.40))
    dates, report = read_dividend_dates(history, records)
    assert list(dates.columns) == COLUMNS
    assert _verdicts(dates) == {("AAA", DAYS[60]): CONFIRMED, ("AAA", DAYS[123]): CONFIRMED}
    first = dates.iloc[0]
    assert (first["cash"], first["records"], first["special"]) == (0.40, 1, False)
    assert first["close_before"] == history.loc[59, "close"]
    assert first["part"] == pytest.approx(0.40 / first["close_before"], abs=first["allowance"])
    assert (
        report["confirmed"],
        report["price_only"],
        report["too_small"],
        report["disagrees"],
    ) == (
        2,
        0,
        0,
        0,
    )
    assert (report["records"], report["record_days"], report["record_days_outside"]) == (2, 2, 0)
    assert (report["names"], report["names_with_dates"]) == (1, 1)
    assert report["sessions_read"] == len(DAYS) - 1


def test_a_dividend_too_small_to_tell_from_rounding_is_kept_as_too_small():
    """A cent on $300 is a thirtieth of a thousandth of the price, and so is rounding."""
    history = _name("AAA", seed=3, start=300.0, pays={60: 0.01})
    dates, report = read_dividend_dates(history, _records(("AAA", DAYS[60], 0.01)))
    assert _verdicts(dates) == {("AAA", DAYS[60]): TOO_SMALL}
    assert (report["too_small"], report["names_with_dates"]) == (1, 1)
    # Without its record nothing marks the day.
    alone, _ = read_dividend_dates(history, NO_RECORDS)
    assert alone.empty


def test_the_same_part_of_the_price_is_seen_at_a_high_price_and_not_at_a_low_one():
    """A fifth of a percent: at $400 it stands far above rounding, at a restated $2 it
    cannot be told from it."""
    high = _name("HIGH", seed=5, start=400.0, pays={60: 0.80})
    low = _name("LOW", seed=5, start=4.0, later=0.5, pays={60: 0.008})
    high_dates, _ = read_dividend_dates(high, _records(("HIGH", DAYS[60], 0.80)))
    low_dates, _ = read_dividend_dates(low, _records(("LOW", DAYS[60], 0.008)))
    assert _verdicts(high_dates) == {("HIGH", DAYS[60]): CONFIRMED}
    assert _verdicts(low_dates) == {("LOW", DAYS[60]): TOO_SMALL}


def test_a_record_with_no_step_is_another_companys_and_disagrees():
    history = _name("CCC", seed=6)
    dates, report = read_dividend_dates(history, _records(("CCC", DAYS[90], 0.50)))
    assert _verdicts(dates) == {("CCC", DAYS[90]): DISAGREES}
    row = dates.iloc[0]
    assert abs(row["part"]) <= row["allowance"] and row["cash"] == 0.50
    assert report["names_with_dates"] == 0
    assert report["disagreeing"] == [
        {"symbol": "CCC", "dates": 1, "first": DAYS[90], "last": DAYS[90]}
    ]


def test_a_record_whose_step_is_of_another_size_disagrees():
    """A price series restated with another company's dividend: the step is there, and
    it is not the record's amount over this price."""
    history = _name("FFF", seed=7, pays={60: 1.00})
    dates, report = read_dividend_dates(history, _records(("FFF", DAYS[60], 0.15)))
    assert _verdicts(dates) == {("FFF", DAYS[60]): DISAGREES}
    assert (report["disagrees"], report["confirmed"], report["price_only"]) == (1, 0, 0)


def test_a_step_with_no_record_is_price_only():
    """A company whose records sit under another ticker: its dividends are in the prices."""
    history = _name("MOV", seed=8, pays={60: 0.40, 123: 0.40})
    dates, report = read_dividend_dates(history, NO_RECORDS)
    assert _verdicts(dates) == {("MOV", DAYS[60]): PRICE_ONLY, ("MOV", DAYS[123]): PRICE_ONLY}
    row = dates.iloc[0]
    assert pd.isna(row["cash"]) and row["records"] == 0 and row["special"] is None
    assert (report["price_only"], report["names_with_dates"]) == (2, 1)
    assert report["price_only_name_count"] == 1
    assert report["price_only_names"] == [
        {"symbol": "MOV", "dates": 2, "first": DAYS[60], "last": DAYS[123]}
    ]
    assert report["price_only_near_a_record"] == 0


def test_a_record_a_session_off_disagrees_and_its_step_is_counted_as_near_one():
    history = _name("AAA", seed=9, pays={60: 0.40})
    dates, report = read_dividend_dates(history, _records(("AAA", DAYS[59], 0.40)))
    assert _verdicts(dates) == {("AAA", DAYS[59]): DISAGREES, ("AAA", DAYS[60]): PRICE_ONLY}
    assert report["price_only_near_a_record"] == 1


def test_a_large_step_with_no_record_is_kept_and_listed():
    """Four percent of the price is more than a usual dividend: price only, and named in
    the report for a look."""
    history = _name("BIG", seed=10, pays={60: 4.00})
    dates, report = read_dividend_dates(history, NO_RECORDS)
    assert _verdicts(dates) == {("BIG", DAYS[60]): PRICE_ONLY}
    assert dates.iloc[0]["part"] >= LARGE_PRICE_ONLY
    assert report["large_price_only_count"] == 1
    (listed,) = report["large_price_only"]
    assert (listed["symbol"], listed["session"]) == ("BIG", DAYS[60])


# --------------------------------------------------------------------- not a dividend


def test_a_split_is_not_a_dividend_with_its_record_or_without():
    history = _name("SPL", seed=11, split_at=100)
    with_record, told = read_dividend_dates(history, NO_RECORDS, [("SPL", DAYS[100])])
    assert with_record.empty
    assert (told["other_record_steps"], told["split_like_count"]) == (1, 0)
    without, untold = read_dividend_dates(history, NO_RECORDS)
    assert without.empty
    assert (untold["other_record_steps"], untold["split_like_count"]) == (0, 1)
    (step,) = untold["split_like_steps"]
    assert (step["symbol"], step["session"]) == ("SPL", DAYS[100])
    assert step["part"] == pytest.approx(0.5, abs=0.001)


def test_a_small_step_on_the_day_of_another_kind_of_record_is_not_a_dividend():
    """A spin-off worth two percent of the price steps the ratio as a dividend would."""
    history = _name("SPN", seed=12, pays={60: 2.00})
    dates, report = read_dividend_dates(history, NO_RECORDS, [("SPN", DAYS[60])])
    assert dates.empty and report["other_record_steps"] == 1


def test_a_day_with_a_dividend_record_and_another_record_is_not_judged():
    history = _name("TWO", seed=13, pays={60: 0.40}, split_at=60)
    dates, report = read_dividend_dates(
        history, _records(("TWO", DAYS[60], 0.40)), [("TWO", DAYS[60])]
    )
    assert dates.empty
    assert (report["record_days_with_another_record"], report["disagrees"]) == (1, 0)


def test_a_step_the_other_way_is_counted_and_is_no_date():
    """The restated close gains on the close as traded: nothing a dividend does."""
    history = _name("ODD", seed=14)
    history.loc[:79, "adjusted_close"] = np.round(history.loc[:79, "adjusted_close"] * 1.01, 2)
    dates, report = read_dividend_dates(history, NO_RECORDS)
    assert dates.empty and report["other_way_count"] == 1
    (step,) = report["other_way_steps"]
    assert (step["symbol"], step["session"]) == ("ODD", DAYS[80])
    assert step["part"] == pytest.approx(-0.01, abs=0.001)


# --------------------------------------------------------------------- the records


def test_two_records_of_one_day_are_one_date_with_the_amounts_added():
    history = _name("AAA", seed=15, pays={60: 0.40})
    records = _records(("AAA", DAYS[60], 0.25), ("AAA", DAYS[60], 0.15, True))
    dates, report = read_dividend_dates(history, records)
    assert _verdicts(dates) == {("AAA", DAYS[60]): CONFIRMED}
    row = dates.iloc[0]
    assert row["cash"] == pytest.approx(0.40) and row["records"] == 2 and row["special"] is True
    assert (report["records"], report["record_days"], report["special_days"]) == (2, 1, 1)


def test_a_record_on_a_day_with_no_row_to_step_from_is_outside():
    history = _name("AAA", seed=16)
    saturday = DAYS[3] + timedelta(days=1)
    assert saturday.weekday() == 5
    records = _records(
        ("AAA", saturday, 0.40),  # no bar that day
        ("AAA", DAYS[0], 0.40),  # the first row: nothing before it
        ("AAA", DAYS[0] - timedelta(days=30), 0.40),  # before the history
        ("ZZZ", DAYS[60], 0.40),  # a ticker the history does not hold
    )
    dates, report = read_dividend_dates(history, records)
    assert dates.empty
    assert (report["record_days"], report["record_days_outside"]) == (4, 4)


def test_an_amount_that_is_not_a_positive_number_is_an_error():
    history = _name("AAA", seed=17)
    for amount in (0.0, -0.4, float("nan")):
        with pytest.raises(ValueError, match="a positive number"):
            read_dividend_dates(history, _records(("AAA", DAYS[60], amount)))


# --------------------------------------------------------------------- the rows


def test_rows_that_cannot_be_read_are_left_out_and_make_no_date():
    history = _name("AAA", seed=18, pays={60: 0.40})
    history.loc[30, "close"] = 0.0
    history.loc[31, "adjusted_close"] = float("nan")
    history.loc[32, "adjusted_close"] = 0.004  # not a price rounded to a cent
    again = pd.concat([history, history.iloc[[10]]], ignore_index=True)
    steps, not_read = price_steps(again)
    assert not_read == 4
    # The row after the gap steps from the last row read before it.
    after = steps[steps["session"] == pd.Timestamp(DAYS[33])].iloc[0]
    assert after["session_before"] == pd.Timestamp(DAYS[29])
    dates, report = read_dividend_dates(again, _records(("AAA", DAYS[60], 0.40)))
    assert _verdicts(dates) == {("AAA", DAYS[60]): CONFIRMED}
    assert report["rows_not_read"] == 4


def test_the_rows_come_in_any_order_and_a_session_is_a_date():
    history = _name("AAA", seed=19, pays={60: 0.40})
    shuffled = history.sample(frac=1.0, random_state=5).reset_index(drop=True)
    dates, _ = read_dividend_dates(shuffled, _records(("AAA", DAYS[60], 0.40)))
    assert _verdicts(dates) == {("AAA", DAYS[60]): CONFIRMED}
    assert type(dates.iloc[0]["session"]) is date
    # Sessions given as timestamps read the same.
    stamped = history.assign(session=pd.to_datetime(history["session"]))
    same, _ = read_dividend_dates(stamped, _records(("AAA", pd.Timestamp(DAYS[60]), 0.40)))
    assert _verdicts(same) == _verdicts(dates)


def test_a_history_with_no_rows_reads_as_nothing():
    empty = pd.DataFrame({"symbol": [], "session": [], "close": [], "adjusted_close": []})
    dates, report = read_dividend_dates(empty, NO_RECORDS)
    assert dates.empty and list(dates.columns) == COLUMNS
    assert (report["names"], report["sessions_read"], report["by_year"]) == (0, 0, [])


# --------------------------------------------------------------------- the report


def test_the_report_counts_each_year_and_names_the_tickers_to_look_at():
    days = _days(400)
    assert (days[60].year, days[300].year) == (2024, 2025)
    history = pd.concat(
        [
            _name("AAA", seed=20, pays={60: 0.40, 300: 0.40}, days=days),
            _name("MOV", seed=21, pays={60: 0.30, 123: 0.30, 300: 0.30}, days=days),
            _name("CCC", seed=22, days=days),
        ],
        ignore_index=True,
    )
    records = _records(
        ("AAA", days[60], 0.40),
        ("AAA", days[300], 0.40),
        ("CCC", days[90], 0.50),
        ("CCC", days[310], 0.50),
    )
    dates, report = read_dividend_dates(history, records)
    assert len(dates) == 7 and set(dates["verdict"]) <= set(VERDICTS)
    assert report["by_year"] == [
        {"year": 2024, "confirmed": 1, "price_only": 2, "too_small": 0, "disagrees": 1},
        {"year": 2025, "confirmed": 1, "price_only": 1, "too_small": 0, "disagrees": 1},
    ]
    assert (report["names"], report["names_with_dates"]) == (3, 2)
    assert report["disagreeing"] == [
        {"symbol": "CCC", "dates": 2, "first": days[90], "last": days[310]}
    ]
    assert report["price_only_names"] == [
        {"symbol": "MOV", "dates": 3, "first": days[60], "last": days[300]}
    ]


@pytest.mark.parametrize("seed", range(5))
def test_the_planted_dividends_are_found_and_nothing_else_is(seed: int):
    """The measurement in small: four names from $8 to $350, a dividend of half a percent
    a quarter, half of them with a record. Every planted date is read and no other."""
    planted: set[tuple[str, date]] = set()
    frames, rows = [], []
    for index, start in enumerate((8.0, 40.0, 120.0, 350.0)):
        symbol = f"N{index}"
        base = _name(symbol, seed=100 * seed + index, start=start)
        pays = {
            at: round(0.005 * float(base.loc[at - 1, "close"]), 2) for at in (40, 103, 166, 229)
        }
        frames.append(_name(symbol, seed=100 * seed + index, start=start, pays=pays))
        for at, cash in pays.items():
            planted.add((symbol, DAYS[at]))
            if index % 2 == 0:
                rows.append((symbol, DAYS[at], cash))
    dates, report = read_dividend_dates(pd.concat(frames, ignore_index=True), _records(*rows))
    found = _verdicts(dates)
    assert set(found) == planted
    assert set(found.values()) <= set(DIVIDENDS)
    assert (report["confirmed"], report["price_only"]) == (8, 8)
    assert (report["disagrees"], report["other_way_count"], report["split_like_count"]) == (0, 0, 0)
