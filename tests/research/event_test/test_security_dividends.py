"""The sorting of dividend records to securities, on bars made by hand. A security's
restated closes carry the dividends its world says the provider applied to them, each
at the ratio given (its own, or another company's), rounded to the cent as the
provider's are. Every price and amount is made up."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from autonomous_trading_platform.research.event_test import security_dividends as module
from autonomous_trading_platform.research.event_test.dividend_dates import (
    CONFIRMED,
    DISAGREES,
    PRICE_ONLY,
    TOO_SMALL,
    price_steps,
)
from autonomous_trading_platform.research.event_test.security_dividends import (
    ANOTHER_SECURITY,
    FITS,
    MISSES,
    SMALL,
    judge,
    read_security_dividends,
    security_steps,
    segment,
    sort_records,
    ticker_days,
)

EPOCH = date(1970, 1, 1)
DAY = 17_000  # the first day of every world, counted from 1970-01-01
T, U, V, W, X, Y, Z = range(7)  # tickers, by number


class Bars:
    """Bars by hand. ``carried`` says what the provider restated a security's closes
    with: the ex-date and the part of the price taken off there."""

    def __init__(self) -> None:
        self.rows: list[tuple[int, int, float, float, int]] = []

    def add(
        self,
        security: int,
        days: range,
        close: float | Callable[[int], float],
        carried: dict[int, float] | None = None,
        lookup: int = 1,
    ) -> None:
        for day in days:
            price = close(day) if callable(close) else close
            factor = 1.0
            for ex_date, ratio in (carried or {}).items():
                if ex_date > day:
                    factor *= 1.0 - ratio
            self.rows.append((security, day, price, round(price * factor, 2), lookup))

    def steps(self) -> module.Steps:
        columns = list(zip(*sorted(self.rows), strict=True))
        return security_steps(*(np.array(column) for column in columns))


def _days(records: list[tuple[int, int, float]]) -> module.TickerDays:
    """Ticker-days of (ticker, day, cash), none of them special."""
    tick, day, cash = (np.array(column) for column in zip(*records, strict=True))
    return ticker_days(tick, day, cash, np.zeros(len(tick), dtype=bool))


def _rows(columns: dict[str, list]) -> list[tuple]:
    return list(
        zip(
            columns["security_id"],
            columns["day"],
            columns["verdict"],
            columns["tick"],
            columns["by_stretch"],
            columns["owner_id"],
            strict=True,
        )
    )


def _spans(sorting: module.Sorting) -> list[tuple[int, int, int, int, int]]:
    return [(s.tick, s.security, s.first_day, s.last_day, s.fits) for s in sorting.stretches]


# ------------------------------------------------------------------ the one test


def test_a_securitys_steps_are_the_steps_the_500s_dates_are_read_from() -> None:
    bars = Bars()
    bars.add(
        1,
        range(DAY, DAY + 40),
        lambda day: 50.0 + (day % 7) / 10,
        {DAY + 12: 0.01, DAY + 30: 0.012},
    )
    steps = bars.steps()

    history = pd.DataFrame(
        {
            "symbol": "ONE",
            "session": [EPOCH + timedelta(days=row[1]) for row in bars.rows],
            "close": [row[2] for row in bars.rows],
            "adjusted_close": [row[3] for row in bars.rows],
        }
    )
    theirs, not_read = price_steps(history)

    assert (steps.bars, steps.not_read, not_read) == (40, 0, 0)
    assert np.array_equal(steps.part, theirs["part"].to_numpy())
    assert np.array_equal(steps.allowance, theirs["allowance"].to_numpy())
    assert np.array_equal(steps.close_before, theirs["close_before"].to_numpy())
    # The two dividends are the only steps past what rounding can leave.
    past = np.abs(steps.part) > steps.allowance
    assert steps.day[past].tolist() == [DAY + 12, DAY + 30]
    assert steps.part[past] == pytest.approx([0.01, 0.012], abs=3e-4)


def test_a_bar_that_cannot_be_read_is_passed_over_and_no_step_crosses_two_lookups() -> None:
    bars = Bars()
    bars.add(1, range(DAY, DAY + 5), 50.0, lookup=1)
    bars.add(1, range(DAY + 5, DAY + 10), 50.0, {DAY + 5: 0.5}, lookup=2)
    bars.add(2, range(DAY, DAY + 4), 20.0)
    bars.rows[2] = (1, DAY + 2, 50.0, float("nan"), 1)
    steps = bars.steps()

    assert (steps.bars, steps.not_read) == (14, 1)
    # Security 1: days 1, 3 (over the bar not read) and 4 of the first lookup, four of
    # the second; no row on day 5, the first of another lookup. Security 2: three.
    assert steps.security.tolist() == [1] * 7 + [2] * 3
    assert steps.day[:7].tolist() == [DAY + 1, DAY + 3, DAY + 4, DAY + 6, DAY + 7, DAY + 8, DAY + 9]
    assert not bool((np.abs(steps.part) > steps.allowance).any())


def test_bars_out_of_order_or_twice_on_a_day_are_refused() -> None:
    days = np.array([DAY, DAY + 1, DAY + 1])
    ones = np.ones(3)
    with pytest.raises(ValueError, match="security then day order"):
        security_steps(np.array([1, 1, 1]), days, ones, ones, np.ones(3, dtype=int))
    with pytest.raises(ValueError, match="security then day order"):
        security_steps(np.array([2, 1, 1]), np.array([DAY, DAY, DAY + 1]), ones, ones, ones)
    with pytest.raises(ValueError, match="cannot be numbered"):
        security_steps(np.array([1]), np.array([1 << 16]), ones[:1], ones[:1], ones[:1])


def test_ticker_days_add_the_amounts_of_one_ticker_and_day() -> None:
    days = ticker_days(
        np.array([U, T, T, T, U]),
        np.array([DAY + 3, DAY + 9, DAY + 2, DAY + 9, DAY + 3]),
        np.array([0.25, 0.5, 0.4, 0.1, 0.25]),
        np.array([False, False, False, True, False]),
    )

    assert days.tick.tolist() == [T, T, U]
    assert days.day.tolist() == [DAY + 2, DAY + 9, DAY + 3]
    assert days.cash.tolist() == pytest.approx([0.4, 0.6, 0.5])
    assert days.single.tolist() == pytest.approx([0.4, 0.5, 0.25])
    assert days.records.tolist() == [1, 2, 2]
    assert days.special.tolist() == [False, True, False]
    assert len(ticker_days([], [], [], []).tick) == 0
    with pytest.raises(ValueError, match="positive number"):
        ticker_days(np.array([T]), np.array([DAY]), np.array([0.0]), np.array([False]))
    with pytest.raises(ValueError, match="cannot be numbered"):
        ticker_days(np.array([1 << 20]), np.array([DAY]), np.array([1.0]), np.array([False]))


def test_a_ticker_day_fits_by_its_records_added_or_by_the_largest_one() -> None:
    part, allowance, before = np.array([0.01]), np.array([0.0002]), np.array([50.0])

    def said(cash: float, single: float) -> int:
        return int(judge(part, allowance, before, np.array([cash]), np.array([single]))[0])

    assert said(0.5, 0.5) == FITS
    # The record filed twice: the day's records added are twice the step, one is it.
    assert said(1.0, 0.5) == FITS
    # A regular and a special dividend: added they are the step.
    assert said(0.5, 0.3) == FITS
    assert said(0.8, 0.8) == MISSES
    # A cent a share over fifty dollars cannot be told from rounding, and a step of a
    # hundredth is not it.
    assert said(0.01, 0.01) == MISSES
    nothing = judge(np.array([0.0001]), allowance, before, np.array([0.01]), np.array([0.01]))
    assert int(nothing[0]) == SMALL


# ------------------------------------------------------------------ the path


def test_the_owner_is_the_path_with_the_most_points_and_a_change_has_to_pay() -> None:
    none = [0.0] * 6
    held = segment(np.array([none, [1, 1, 1, 1, 1, 1]], dtype=float), 2.0)
    assert held.tolist() == [1] * 6

    # One fit of another's inside a run does not take the day: there and back is four.
    inside = segment(np.array([none, [1, 1, -1, 1, 1, 1], [0, 0, 1, 0, 0, 0]], dtype=float), 2.0)
    assert inside.tolist() == [1] * 6

    passed = segment(
        np.array([none, [1, 1, 1, -1, -1, -1], [-1, -1, -1, 1, 1, 1]], dtype=float), 2.0
    )
    assert passed.tolist() == [1, 1, 1, 2, 2, 2]

    # Misses that outweigh the fits leave no owner, and so does a tie with no owner.
    assert segment(np.array([none, [1, -1, -1, 0, 0, 0]], dtype=float), 2.0).tolist() == [0] * 6
    assert segment(np.array([[0.0], [0.0]]), 2.0).tolist() == [0]


# ------------------------------------------------------------------ the rule

FIRST = [DAY + 10, DAY + 20, DAY + 30, DAY + 40]
SECOND = [DAY + 60, DAY + 70, DAY + 80, DAY + 90]


def _letters_pass_on() -> tuple[module.Steps, module.TickerDays]:
    """Security 1 traded as T at fifty dollars and paid four dividends of fifty cents;
    it stopped, and security 2 took the letters at eighty dollars and paid four more.
    Security 2 has bars all along (it traded under other letters before), and the
    provider restated them with everything filed under T: security 1's dividends too,
    each at security 1's ratio."""
    bars = Bars()
    bars.add(1, range(DAY, DAY + 50), 50.0, dict.fromkeys(FIRST, 0.5 / 50.0))
    bars.add(
        2,
        range(DAY, DAY + 100),
        80.0,
        {**dict.fromkeys(FIRST, 0.5 / 50.0), **dict.fromkeys(SECOND, 0.5 / 80.0)},
    )
    return bars.steps(), _days([(T, day, 0.5) for day in FIRST + SECOND])


def test_letters_that_pass_on_are_two_stretches_and_the_carried_steps_are_named() -> None:
    steps, days = _letters_pass_on()
    sorting = sort_records(steps, days, [(1, T), (2, T)])

    assert _spans(sorting) == [(T, 1, FIRST[0], FIRST[-1], 4), (T, 2, SECOND[0], SECOND[-1], 4)]
    assert sorting.owner.tolist() == [1] * 4 + [2] * 4
    assert all(stretch.looked_up for stretch in sorting.stretches)

    columns, report = read_security_dividends(steps, days, sorting)
    assert _rows(columns) == [
        *[(1, day, CONFIRMED, T, True, -1) for day in FIRST],
        # Security 1's dividends in security 2's restated closes: not its own.
        *[(2, day, ANOTHER_SECURITY, T, False, 1) for day in FIRST],
        *[(2, day, CONFIRMED, T, True, -1) for day in SECOND],
    ]
    assert columns["cash"] == [0.5] * 12 and columns["records"] == [1] * 12
    assert columns["part"][4] == pytest.approx(0.5 / 50.0, abs=3e-4)
    assert (report[CONFIRMED], report[ANOTHER_SECURITY], report["rows"]) == (8, 4, 12)
    assert report["by_stretch"] == {CONFIRMED: 8, TOO_SMALL: 0, DISAGREES: 0}
    # Each carried step is the size of its owner's own step that day.
    assert report["false_steps_of_the_owners_size"] == 4
    assert report["most_false_steps"] == [{"security_id": 2, "steps": 4}]
    assert report["false_step_securities"] == 1
    assert report["steps_read_as"] == {ANOTHER_SECURITY: 4, "stretch_confirmed": 8}
    assert (report["tickers_with_one_owner"], report["tickers_with_two_owners"]) == (0, 1)
    assert (report["stretches"], report["stretches_looked_up"]) == (2, 2)
    assert [row["year"] for row in report["by_year"]] == [2016]


def test_a_dividend_under_a_securitys_own_letters_is_not_offered_to_other_letters() -> None:
    """Two funds pay the same amount on the same days at the same price. Each is looked
    up under its own letters; a third ticker no one was looked up under pays the same."""
    bars = Bars()
    carried = dict.fromkeys(FIRST, 0.3 / 30.0)
    bars.add(3, range(DAY, DAY + 50), 30.0, carried)
    bars.add(4, range(DAY, DAY + 50), 30.0, carried)
    days = _days([(tick, day, 0.3) for tick in (U, V, W) for day in FIRST])
    sorting = sort_records(bars.steps(), days, [(3, U), (4, V)])

    assert _spans(sorting) == [(U, 3, FIRST[0], FIRST[-1], 4), (V, 4, FIRST[0], FIRST[-1], 4)]
    # 24 fits in all: 8 of a security under its own letters; 16 under other letters, on
    # days its own letters speak for.
    assert (sorting.counts["fits"], sorting.counts["fits_not_offered"]) == (24, 16)
    assert sorting.counts["pairs_of_other_letters"] == 0
    assert sorting.owner.tolist() == [3] * 4 + [4] * 4 + [-1] * 4


def _old_letters(fits: int) -> tuple[module.Steps, module.TickerDays]:
    """Security 5 was looked up under W. Its first dividends were filed under X, the
    letters it had before, which no security was looked up under."""
    under_x = FIRST[:fits]
    bars = Bars()
    bars.add(5, range(DAY, DAY + 100), 40.0, dict.fromkeys(under_x + SECOND, 0.4 / 40.0))
    return bars.steps(), _days(
        [(X, day, 0.4) for day in under_x] + [(W, day, 0.4) for day in SECOND]
    )


def test_three_fits_under_other_letters_are_a_stretch() -> None:
    steps, days = _old_letters(3)
    sorting = sort_records(steps, days, [(5, W)])

    assert _spans(sorting) == [(W, 5, SECOND[0], SECOND[-1], 4), (X, 5, FIRST[0], FIRST[2], 3)]
    old = sorting.stretches[1]
    assert (old.looked_up, old.on_record) == (False, False)
    assert sorting.counts["stretches_by_fits_alone"] == 1

    columns, report = read_security_dividends(steps, days, sorting)
    assert _rows(columns) == [
        *[(5, day, CONFIRMED, X, True, -1) for day in FIRST[:3]],
        *[(5, day, CONFIRMED, W, True, -1) for day in SECOND],
    ]
    assert report["securities_with_dividends"] == 1


def test_two_fits_under_other_letters_need_a_change_of_name_on_record() -> None:
    steps, days = _old_letters(2)

    without = sort_records(steps, days, [(5, W)])
    assert _spans(without) == [(W, 5, SECOND[0], SECOND[-1], 4)]
    assert without.counts["left_out_for_few_fits"] == 1
    # The two steps are still the security's own: a step and no record under its
    # letters. They fit a dividend under letters that are not shown to be its own.
    columns, report = read_security_dividends(steps, days, without)
    assert _rows(columns)[:2] == [(5, day, PRICE_ONLY, -1, False, -1) for day in FIRST[:2]]
    assert columns["cash"][:2] == [None, None] and columns["special"][:2] == [None, None]
    assert (report[PRICE_ONLY], report["price_only_fitting_other_letters"]) == (2, 2)

    named = sort_records(steps, days, [(5, W)], renames=[(X, W)])
    assert _spans(named) == [(W, 5, SECOND[0], SECOND[-1], 4), (X, 5, FIRST[0], FIRST[1], 2)]
    assert named.stretches[1].on_record is True
    assert named.counts["stretches_on_record"] == 1


def test_a_security_has_one_ticker_at_a_time() -> None:
    """The same four dividends sit under two tickers the security was not looked up
    under. It has no record under its own letters those days, so both are offered."""
    bars = Bars()
    bars.add(5, range(DAY, DAY + 100), 40.0, dict.fromkeys(FIRST + SECOND, 0.4 / 40.0))
    days = _days(
        [(X, day, 0.4) for day in FIRST]
        + [(Y, day, 0.4) for day in FIRST]
        + [(W, day, 0.4) for day in SECOND]
    )

    sorting = sort_records(bars.steps(), days, [(5, W)])
    assert _spans(sorting) == [(W, 5, SECOND[0], SECOND[-1], 4), (X, 5, FIRST[0], FIRST[-1], 4)]
    assert sorting.counts["left_out_inside_a_stronger"] == 1

    # A change of name on record is stronger than the ticker's place in the letters.
    named = sort_records(bars.steps(), days, [(5, W)], renames=[(Y, W)])
    assert _spans(named) == [(W, 5, SECOND[0], SECOND[-1], 4), (Y, 5, FIRST[0], FIRST[-1], 4)]


def test_a_dividend_too_small_to_tell_is_the_looked_up_securitys_when_it_alone_holds_the_day() -> (
    None
):
    cent = [(Z, DAY + 10, 0.01), (Z, DAY + 20, 0.01)]
    bars = Bars()
    bars.add(6, range(DAY, DAY + 30), 400.0, {DAY + 10: 0.01 / 400.0, DAY + 20: 0.01 / 400.0})
    steps, days = bars.steps(), _days(cent)
    sorting = sort_records(steps, days, [(6, Z)])

    # Nothing fits, so there is no stretch; the day has no owner.
    assert sorting.stretches == [] and sorting.owner.tolist() == [-1, -1]
    columns, report = read_security_dividends(steps, days, sorting)
    assert _rows(columns) == [
        (6, DAY + 10, TOO_SMALL, Z, False, -1),
        (6, DAY + 20, TOO_SMALL, Z, False, -1),
    ]
    assert report["by_stretch"][TOO_SMALL] == 0 and report[TOO_SMALL] == 2
    assert report["steps_read_as"] == {}

    # Two securities looked up under the letters, both with a bar that day: whose the
    # cent is cannot be said.
    bars.add(7, range(DAY, DAY + 30), 300.0)
    steps = bars.steps()
    both = sort_records(steps, days, [(6, Z), (7, Z)])
    columns, report = read_security_dividends(steps, days, both)
    assert _rows(columns) == []
    assert report["unowned_with_two_holders"] == 4


def test_a_record_inside_a_stretch_that_the_step_is_not_is_kept_as_disagreeing() -> None:
    """Five dividends under the security's letters; the third is filed at twice what
    the price shows."""
    on = [DAY + 10, DAY + 20, DAY + 30, DAY + 40, DAY + 50]
    bars = Bars()
    bars.add(8, range(DAY, DAY + 60), 50.0, dict.fromkeys(on, 0.5 / 50.0))
    days = _days([(T, day, 1.0 if day == on[2] else 0.5) for day in on])
    steps = bars.steps()
    sorting = sort_records(steps, days, [(8, T)])

    assert _spans(sorting) == [(T, 8, on[0], on[-1], 4)]
    columns, report = read_security_dividends(steps, days, sorting)
    assert [row[2] for row in _rows(columns)] == [
        CONFIRMED,
        CONFIRMED,
        DISAGREES,
        CONFIRMED,
        CONFIRMED,
    ]
    assert all(row[4] for row in _rows(columns))
    assert report["by_stretch"] == {CONFIRMED: 4, TOO_SMALL: 0, DISAGREES: 1}


def test_steps_that_are_no_dividend_are_counted_and_make_no_row() -> None:
    split, renamed, large, lone = DAY + 10, DAY + 20, DAY + 30, DAY + 40
    bars = Bars()
    bars.add(
        9,
        range(DAY, DAY + 50),
        lambda day: 100.0 if day < split else 50.0,
        {split: 0.5, renamed: 0.01, large: 0.25, lone: 0.01},
    )
    steps = bars.steps()
    days = _days([(U, DAY + 5, 1.0)])  # another ticker's: nothing of security 9's
    sorting = sort_records(steps, days, [(9, T)])

    columns, report = read_security_dividends(
        steps,
        days,
        sorting,
        splits=[(T, split, 0.5)],
        other_days=[(T, split), (T, renamed)],
    )
    # The lone step is the only row: a step of a dividend's size, and no record.
    assert _rows(columns) == [(9, lone, PRICE_ONLY, -1, False, -1)]
    assert report["steps_read_as"] == {
        "other_record": 1,
        PRICE_ONLY: 1,
        "split_like_no_record": 1,
        "split_on_record": 1,
    }
    assert (report["steps"], report["price_only_fitting_other_letters"]) == (4, 0)


def test_no_records_and_no_bars_are_an_empty_answer() -> None:
    bars = Bars()
    bars.add(1, range(DAY, DAY + 5), 50.0)
    steps = bars.steps()
    none = ticker_days([], [], [], [])
    sorting = sort_records(steps, none, [(1, T)])
    columns, report = read_security_dividends(steps, none, sorting)
    assert sorting.stretches == [] and _rows(columns) == []
    assert (report["rows"], report["ticker_days"], report["step_rows"]) == (0, 0, 4)

    nothing = security_steps([], [], [], [], [])
    sorting = sort_records(nothing, _days([(T, DAY, 0.5)]), [(1, T)])
    columns, report = read_security_dividends(nothing, _days([(T, DAY, 0.5)]), sorting)
    assert _rows(columns) == [] and sorting.owner.tolist() == [-1]


def test_misses_that_outweigh_the_fits_leave_the_letters_with_no_owner() -> None:
    """One dividend fits; the next three records under the letters are on days the
    security has bars and no step (another company's, not in the securities)."""
    later = [DAY + 20, DAY + 30, DAY + 40]
    bars = Bars()
    bars.add(5, range(DAY, DAY + 50), 40.0, {DAY + 10: 0.4 / 40.0})
    steps = bars.steps()
    days = _days([(T, DAY + 10, 0.4), *[(T, day, 0.4) for day in later]])
    sorting = sort_records(steps, days, [(5, T)])

    # One fit less three misses is under nothing: no stretch, no owner.
    assert sorting.stretches == [] and sorting.owner.tolist() == [-1] * 4
    columns, report = read_security_dividends(steps, days, sorting)
    assert _rows(columns) == [
        (5, DAY + 10, CONFIRMED, T, False, -1),
        *[(5, day, DISAGREES, T, False, -1) for day in later],
    ]
    assert report["by_stretch"] == {CONFIRMED: 0, TOO_SMALL: 0, DISAGREES: 0}
    # Only the first is a step: the other three are records the price does not show.
    assert report["steps_read_as"] == {"looked_up_confirmed": 1}


def test_a_day_the_own_letters_speak_for_does_not_lengthen_a_stretch_of_other_letters() -> None:
    """Three dividends under the old letters X, then four under W. The first of W's
    is filed under X too: that day is W's to explain, and X's stretch ends before it."""
    steps, days = _old_letters(3)
    twice = _days(
        [(X, day, 0.4) for day in FIRST[:3]]
        + [(X, SECOND[0], 0.4)]
        + [(W, day, 0.4) for day in SECOND]
    )
    sorting = sort_records(steps, twice, [(5, W)])

    assert _spans(sorting) == [(W, 5, SECOND[0], SECOND[-1], 4), (X, 5, FIRST[0], FIRST[2], 3)]
    # X's ticker-day on W's first day has no owner.
    under_x = sorting.owner[twice.tick == X].tolist()
    assert under_x == [5, 5, 5, -1]
    columns, _ = read_security_dividends(steps, twice, sorting)
    assert _rows(columns)[3] == (5, SECOND[0], CONFIRMED, W, True, -1)
    assert len(_rows(columns)) == 7


def test_a_record_filed_twice_is_confirmed_at_the_amount_the_step_shows() -> None:
    on = [DAY + 10, DAY + 20, DAY + 30]
    bars = Bars()
    bars.add(8, range(DAY, DAY + 40), 50.0, dict.fromkeys(on, 0.5 / 50.0))
    steps = bars.steps()
    # The second day's record is there twice: added they are a dollar, one is the step.
    days = _days([(T, day, 0.5) for day in on] + [(T, on[1], 0.5)])
    sorting = sort_records(steps, days, [(8, T)])

    columns, report = read_security_dividends(steps, days, sorting)
    assert [row[2] for row in _rows(columns)] == [CONFIRMED] * 3
    assert columns["cash"] == [0.5, 0.5, 0.5] and columns["records"] == [1, 2, 1]
    assert report["confirmed_by_the_largest_record"] == 1
