"""A bench's members: how often a company files, which companies count, who counts on a
rank day, who is a member with a margin, the members' days, and the names."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from autonomous_trading_platform.research.signal_screen.history import members_in_force
from autonomous_trading_platform.universe.services.bench_members import (
    LEFT_OUT_CODES,
    MARGIN_PERCENT,
    SLACK_DAYS,
    SPAN_DAYS,
    YEARLY_AT_MOST,
    Companies,
    filing_by_the_day,
    kinds_of_companies,
    last_letters,
    members,
    names,
    reports_a_year,
    spells,
    stay_within,
)

EPOCH = date(1970, 1, 1)
# Four years to the day: 1461 days are 4 times 365.25.
FOUR_YEARS = 1461


def _day(number: int) -> date:
    return EPOCH + timedelta(days=number)


def _ints(values: list[int]) -> np.ndarray:
    return np.array(values, dtype=np.int64)


# A row of the company list: its company, the first and the last day of a stretch of
# reports, how many reports, and the industry code.
Row = tuple[int, int, int, int, str | None]


def _companies(
    rows: list[Row],
    *,
    yearly_at_most: float = YEARLY_AT_MOST,
    span_days: int = SPAN_DAYS,
    left_out_codes: tuple[str, ...] = LEFT_OUT_CODES,
) -> Companies:
    return kinds_of_companies(
        _ints([row[0] for row in rows]),
        _ints([row[1] for row in rows]),
        _ints([row[2] for row in rows]),
        _ints([row[3] for row in rows]),
        [row[4] for row in rows],
        yearly_at_most=yearly_at_most,
        span_days=span_days,
        left_out_codes=left_out_codes,
    )


# What a rank day holds, in the order of the ranks: (the security, whether it counts).
Day = list[tuple[int, bool]]


def _ranks(days: dict[int, Day]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The rank rows of ``days``: the rank day, the security, the rank, counted."""
    rank_day, security, rank, counted = [], [], [], []
    for on, rows in days.items():
        for place, (number, counts) in enumerate(rows, start=1):
            rank_day.append(on)
            security.append(number)
            rank.append(place)
            counted.append(counts)
    return _ints(rank_day), _ints(security), _ints(rank), np.array(counted, dtype=bool)


def _members(days: dict[int, Day], *, top: int, stay: int) -> dict[int, set[int]]:
    """Who is a member on each rank day."""
    rank_day, security, rank, counted = _ranks(days)
    inside = members(rank_day, security, rank, counted, top=top, stay=stay)
    return {on: set(security[inside & (rank_day == on)].tolist()) for on in days}


def _all_count(*securities: int) -> Day:
    return [(number, True) for number in securities]


# ------------------------------------------------------------- how often a company files


def test_the_settings_are_the_design_looks() -> None:
    assert (SLACK_DAYS, SPAN_DAYS, YEARLY_AT_MOST) == (400, 548, 1.6)
    assert LEFT_OUT_CODES == ("6221",)
    assert MARGIN_PERCENT == 20


def test_reports_a_year_are_the_gaps_between_the_reports_over_the_stretchs_years() -> None:
    # Five reports over four years are four gaps: one a year. Seventeen are four a year.
    rate = reports_a_year(_ints([0, 100]), _ints([FOUR_YEARS, 100 + FOUR_YEARS]), _ints([5, 17]))

    assert rate.tolist() == [1.0, 4.0]


def test_a_stretch_shorter_than_the_span_is_too_short_to_tell() -> None:
    rate = reports_a_year(_ints([0, 0]), _ints([SPAN_DAYS - 1, SPAN_DAYS]), _ints([7, 7]))

    assert np.isnan(rate[0])
    assert rate[1] == pytest.approx(6 / (SPAN_DAYS / 365.25))


def test_reports_a_year_takes_the_span_it_is_given() -> None:
    assert np.isnan(reports_a_year(_ints([0]), _ints([99]), _ints([3]), span_days=100)[0])
    assert not np.isnan(reports_a_year(_ints([0]), _ints([100]), _ints([3]), span_days=100)[0])


@pytest.mark.parametrize(
    ("first", "last", "filings", "span_days", "said"),
    [
        ([0, 0], [900], [5], SPAN_DAYS, "not of one length"),
        ([0], [900], [5, 5], SPAN_DAYS, "not of one length"),
        ([10], [9], [5], SPAN_DAYS, "a last report is before its first"),
        ([0], [900], [0], SPAN_DAYS, "a stretch holds a report or more"),
        ([0], [900], [5], 0, "span_days must be at least 1"),
    ],
)
def test_reports_a_year_refuses_rows_that_cannot_be(
    first: list[int], last: list[int], filings: list[int], span_days: int, said: str
) -> None:
    with pytest.raises(ValueError, match=said):
        reports_a_year(_ints(first), _ints(last), _ints(filings), span_days=span_days)


# ---------------------------------------------------------------- which companies count


def test_a_company_filing_quarterly_counts_and_one_filing_once_a_year_does_not() -> None:
    found = _companies([(20, 0, FOUR_YEARS, 5, "3674"), (10, 0, FOUR_YEARS, 17, "3674")])

    # By number, rising, whatever the order of the rows.
    assert found.cik.tolist() == [10, 20]
    assert found.told.tolist() == [True, True]
    assert found.once_a_year.tolist() == [False, True]
    assert found.counts(_ints([10, 20])).tolist() == [True, False]
    # In the order asked, each as often as asked.
    assert found.counts(_ints([20, 10, 20])).tolist() == [False, True, False]


def test_a_company_on_the_line_files_once_a_year() -> None:
    rows: list[Row] = [(1, 0, FOUR_YEARS, 5, None)]

    assert _companies(rows, yearly_at_most=1.0).once_a_year.tolist() == [True]
    assert _companies(rows, yearly_at_most=0.99).once_a_year.tolist() == [False]


def test_a_company_too_new_to_tell_counts() -> None:
    found = _companies([(1, 0, SPAN_DAYS - 1, 2, None)])

    assert found.told.tolist() == [False]
    assert found.once_a_year.tolist() == [False]
    assert found.counts(_ints([1])).tolist() == [True]


def test_how_long_a_stretch_tells_is_the_span_given() -> None:
    # Three reports over 300 days: about two and a half a year.
    rows: list[Row] = [(1, 0, 300, 3, None)]

    assert _companies(rows).told.tolist() == [False]
    assert _companies(rows, span_days=300).told.tolist() == [True]
    assert _companies(rows, span_days=300, yearly_at_most=3.0).once_a_year.tolist() == [True]


def test_a_companys_best_stretch_says_how_often_it_files() -> None:
    found = _companies(
        [
            # Once a year under one ticker, quarterly under another: quarterly.
            (1, 0, FOUR_YEARS, 5, None),
            (1, 2000, 2000 + FOUR_YEARS, 17, None),
            # A stretch too short to tell beside one of once a year: once a year.
            (2, 0, 100, 9, None),
            (2, 0, FOUR_YEARS, 5, None),
            # The same two, the short one last: the order of the rows says nothing.
            (3, 0, FOUR_YEARS, 5, None),
            (3, 0, 100, 9, None),
        ]
    )

    assert found.cik.tolist() == [1, 2, 3]
    assert found.told.tolist() == [True, True, True]
    assert found.once_a_year.tolist() == [False, True, True]


def test_a_company_with_a_code_that_is_left_out_does_not_count() -> None:
    # The rows in no order of their companies, as the list may hold them.
    rows: list[Row] = [
        (5, 0, FOUR_YEARS, 17, "62210"),
        # A code on one of its rows is enough, and blanks around it are not read.
        (2, 0, FOUR_YEARS, 17, None),
        (1, 0, FOUR_YEARS, 17, "6221"),
        (4, 0, FOUR_YEARS, 17, None),
        (2, 0, FOUR_YEARS, 17, " 6221 "),
        (3, 0, FOUR_YEARS, 17, "6798"),
    ]
    asked = _ints([1, 2, 3, 4, 5])

    found = _companies(rows)
    assert found.coded.tolist() == [True, True, False, False, False]
    assert found.counts(asked).tolist() == [False, False, True, True, True]
    # Another bench: no property trust either, or no code left out at all.
    wider = _companies(rows, left_out_codes=("6221", "6798"))
    assert wider.counts(asked).tolist() == [False, False, False, True, True]
    assert _companies(rows, left_out_codes=()).counts(asked).tolist() == [True] * 5


def test_a_company_the_list_does_not_hold_is_an_error() -> None:
    found = _companies([(10, 0, FOUR_YEARS, 17, None), (30, 0, FOUR_YEARS, 17, None)])

    for missing in (5, 20, 40):
        with pytest.raises(ValueError, match="not in the company list"):
            found.counts(_ints([10, missing]))


def test_a_list_of_no_company() -> None:
    found = _companies([])

    assert found.cik.tolist() == []
    assert found.counts(_ints([])).tolist() == []
    with pytest.raises(ValueError, match="not in the company list"):
        found.counts(_ints([1]))


def test_the_company_lists_columns_are_of_one_length() -> None:
    with pytest.raises(ValueError, match="not of one length"):
        kinds_of_companies(_ints([1, 2]), _ints([0]), _ints([900]), _ints([5]), [None])
    with pytest.raises(ValueError, match="not of one length"):
        kinds_of_companies(_ints([1]), _ints([0]), _ints([900]), _ints([5]), [None, None])


# ------------------------------------------------------------------ who counts on a day


def test_a_company_is_filing_from_its_first_report_to_the_slack_after_its_last() -> None:
    first, last = 1000, 2000
    days = _ints([first - 1, first, last + SLACK_DAYS, last + SLACK_DAYS + 1])

    found = filing_by_the_day(
        days, _ints([0, 0, 0, 0]), _ints([0]), _ints([first]), _ints([last]), np.array([True])
    )

    assert found.tolist() == [False, True, True, False]


def test_the_slack_is_the_one_given() -> None:
    days = _ints([2000, 2001, 2010, 2011])

    def found(slack_days: int) -> np.ndarray:
        return filing_by_the_day(
            days,
            _ints([0, 0, 0, 0]),
            _ints([0]),
            _ints([1000]),
            _ints([2000]),
            np.array([True]),
            slack_days=slack_days,
        )

    assert found(0).tolist() == [True, False, False, False]
    assert found(10).tolist() == [True, True, True, False]


def test_only_a_company_that_counts_and_files_by_the_day_makes_a_security_count() -> None:
    # Security 1: a company that counts, filing. Security 2: one that does not count,
    # filing. Security 3: one that counts but stopped long ago, and one filing that
    # does not count. Security 4: two companies, the second counts and files.
    # Security 5: no company at all.
    found = filing_by_the_day(
        _ints([5000] * 5),
        _ints([1, 2, 3, 4, 5]),
        _ints([1, 2, 3, 3, 4, 4]),
        _ints([4000, 4000, 1000, 4000, 4000, 4500]),
        _ints([6000, 6000, 2000, 6000, 6000, 6000]),
        np.array([True, False, True, False, False, True]),
    )

    assert found.tolist() == [True, False, False, True, False]


def test_each_rank_day_is_asked_on_its_own() -> None:
    # A company's reports begin between the two rank days; another's ended long before
    # the second. The two securities change places in the ranks between the days.
    found = filing_by_the_day(
        _ints([1000, 1000, 3000, 3000]),
        _ints([7, 8, 8, 7]),
        _ints([7, 8]),
        _ints([2000, 500]),
        _ints([4000, 1500]),
        np.array([True, True]),
    )

    assert found.tolist() == [False, True, False, True]


def test_with_no_owner_no_security_counts() -> None:
    none = _ints([])

    found = filing_by_the_day(
        _ints([1000, 1000]), _ints([1, 2]), none, none, none, np.array([], dtype=bool)
    )

    assert found.tolist() == [False, False]
    assert (
        filing_by_the_day(none, none, _ints([1]), _ints([0]), _ints([9]), np.array([True])).tolist()
        == []
    )


def test_an_owner_of_a_security_with_no_rank_is_passed_over() -> None:
    found = filing_by_the_day(
        _ints([1000]),
        _ints([2]),
        _ints([2, 900]),
        _ints([0, 0]),
        _ints([5000, 5000]),
        np.array([True, True]),
    )

    assert found.tolist() == [True]


def test_who_counts_refuses_rows_that_cannot_be() -> None:
    one, yes = _ints([1]), np.array([True])
    with pytest.raises(ValueError, match="not a rank day after another"):
        filing_by_the_day(_ints([2000, 1000]), _ints([1, 1]), one, one, one, yes)
    with pytest.raises(ValueError, match="rank rows are not of one length"):
        filing_by_the_day(_ints([1000, 2000]), one, one, one, one, yes)
    with pytest.raises(ValueError, match="owners' columns are not of one length"):
        filing_by_the_day(_ints([1000]), one, one, _ints([1, 2]), one, yes)
    with pytest.raises(ValueError, match="slack_days must not be negative"):
        filing_by_the_day(_ints([1000]), one, one, one, one, yes, slack_days=-1)


# ----------------------------------------------------------------------------- the margin


def test_the_margin_is_in_whole_numbers() -> None:
    assert stay_within(1000) == 1200
    assert stay_within(1000, 0) == 1000
    assert stay_within(3, 50) == 4
    assert stay_within(7, 20) == 8
    assert stay_within(1, 20) == 1
    with pytest.raises(ValueError, match="top must be at least 1"):
        stay_within(0)
    with pytest.raises(ValueError, match="margin_percent must not be negative"):
        stay_within(10, -1)


def test_the_members_are_the_first_of_those_who_count() -> None:
    # The most traded of all does not count: it takes no place.
    found = _members({100: [(9, False), (1, True), (2, True), (3, True)]}, top=2, stay=2)

    assert found == {100: {1, 2}}


def test_a_member_stays_within_the_margin_and_no_one_comes_in_by_it() -> None:
    found = _members(
        {
            100: _all_count(1, 2, 3, 4),
            # 1 holds a place of the top. 2 fell to the last place, past the margin. 4
            # is third: within the margin, but it was no member.
            130: _all_count(3, 1, 4, 2),
            # 1 fell to the third place: a member the day before, it stays, and the
            # bench holds one more than its top.
            160: _all_count(3, 4, 1, 2),
        },
        top=2,
        stay=3,
    )

    assert found == {100: {1, 2}, 130: {3, 1}, 160: {3, 4, 1}}


def test_with_no_margin_the_members_are_the_top_each_day() -> None:
    days = {100: _all_count(1, 2, 3, 4), 130: _all_count(3, 1, 4, 2), 160: _all_count(3, 4, 1, 2)}

    assert _members(days, top=2, stay=2) == {100: {1, 2}, 130: {3, 1}, 160: {3, 4}}


def test_a_member_that_does_not_count_for_a_day_comes_back_only_within_the_top() -> None:
    first: Day = _all_count(1, 2, 3)
    last: Day = _all_count(2, 1, 3)

    # 1 is second on the middle day, within the margin: it stays, and stays again.
    stayed = _members({100: first, 130: _all_count(2, 1, 3), 160: last}, top=1, stay=2)
    assert stayed == {100: {1}, 130: {2, 1}, 160: {2, 1}}
    # With no bar on the middle day it is out, and the margin does not take it back.
    no_bar = _members(
        {100: first, 130: [(2, True), (1, False), (3, True)], 160: last}, top=1, stay=2
    )
    assert no_bar == {100: {1}, 130: {2}, 160: {2}}
    # With no rank at all on the middle day: the same.
    no_rank = _members({100: first, 130: _all_count(2, 3), 160: last}, top=1, stay=2)
    assert no_rank == {100: {1}, 130: {2}, 160: {2}}


def test_one_that_does_not_count_frees_its_place_for_the_next() -> None:
    days = {100: [(1, True), (2, False), (3, True), (4, True)]}

    assert _members(days, top=2, stay=2) == {100: {1, 3}}


def test_fewer_count_than_the_bench_holds() -> None:
    assert _members({100: [(1, True), (2, False)]}, top=5, stay=6) == {100: {1}}
    assert _members({100: [(1, False), (2, False)]}, top=5, stay=6) == {100: set()}


def test_no_rank_rows_no_members() -> None:
    none = _ints([])

    assert members(none, none, none, np.array([], dtype=bool), top=2, stay=3).tolist() == []


def _naive(days: dict[int, Day], top: int, stay: int) -> dict[int, set[int]]:
    """The rule said the long way: lists and sets, a day after another."""
    found: dict[int, set[int]] = {}
    before: set[int] = set()
    for on, rows in days.items():
        counted = [number for number, counts in rows if counts]
        now = set(counted[:top]) | (set(counted[:stay]) & before)
        found[on] = now
        before = now
    return found


def _random_days(seed: int) -> dict[int, Day]:
    """Fourteen rank days of thirty securities: each day some have no rank, and some
    of the ranked do not count."""
    draw = np.random.default_rng(seed)
    days: dict[int, Day] = {}
    for at in range(14):
        ranked = draw.permutation(30)[: int(draw.integers(18, 31))]
        days[1000 + 30 * at] = [(int(number), bool(draw.random() < 0.85)) for number in ranked]
    return days


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize(("top", "stay"), [(1, 1), (5, 5), (5, 6), (8, 12), (10, 30), (40, 48)])
def test_the_members_are_the_naive_rules_on_ranks_drawn_by_chance(
    seed: int, top: int, stay: int
) -> None:
    days = _random_days(seed)

    found = _members(days, top=top, stay=stay)

    assert found == _naive(days, top, stay)
    for on, rows in days.items():
        counted = sum(counts for _, counts in rows)
        assert min(top, counted) <= len(found[on]) <= min(stay, counted)


def test_the_members_refuse_rows_that_cannot_be() -> None:
    rank_day, security, rank, counted = _ranks({100: _all_count(1, 2), 130: _all_count(2, 1)})

    with pytest.raises(ValueError, match="top must be at least 1"):
        members(rank_day, security, rank, counted, top=0, stay=3)
    with pytest.raises(ValueError, match="stay must not be less than top"):
        members(rank_day, security, rank, counted, top=3, stay=2)
    with pytest.raises(ValueError, match="not of one length"):
        members(rank_day, security[:-1], rank, counted, top=1, stay=1)
    with pytest.raises(ValueError, match="not of one length"):
        members(rank_day, security, rank, counted[:-1], top=1, stay=1)
    with pytest.raises(ValueError, match="not a rank day after another"):
        members(rank_day[::-1], security, rank, counted, top=1, stay=1)
    with pytest.raises(ValueError, match="not by rising rank"):
        members(rank_day, security, _ints([2, 1, 1, 2]), counted, top=1, stay=1)
    with pytest.raises(ValueError, match="not by rising rank"):
        members(rank_day, security, _ints([1, 1, 1, 2]), counted, top=1, stay=1)
    with pytest.raises(ValueError, match="ranked twice on a day"):
        members(rank_day, _ints([1, 1, 2, 1]), rank, counted, top=1, stay=1)
    with pytest.raises(ValueError, match="number is negative"):
        members(rank_day, _ints([1, -2, 2, 1]), rank, counted, top=1, stay=1)


# ----------------------------------------------------------------------- a member's days


def test_a_spell_runs_from_the_rank_day_a_member_came_in_to_the_one_it_left() -> None:
    rank_day = _ints([100, 100, 100, 100, 130, 130, 130, 160, 160, 160, 160])
    security = _ints([5, 6, 7, 8, 5, 6, 7, 5, 6, 7, 8])
    member = np.array([1, 1, 1, 0, 1, 1, 0, 0, 1, 1, 0], dtype=bool)

    found = spells(rank_day, security, member)

    assert found == {
        # A member on two rank days, out on the third.
        5: [(100, 160)],
        # Still a member on the last rank day: no last day.
        6: [(100, None)],
        # Out for a rank day and back: two spells, oldest first.
        7: [(100, 130), (160, None)],
    }
    # 8 was never a member: it is not in the answer.
    assert 8 not in found


def test_a_member_with_no_rank_on_the_next_rank_day_left_on_it() -> None:
    # Security 5 has a row on the first rank day only: the days come from every row.
    found = spells(
        _ints([100, 100, 130, 160]), _ints([5, 6, 6, 6]), np.array([True, False, False, True])
    )

    assert found == {5: [(100, 130)], 6: [(160, None)]}


def test_no_member_no_spell() -> None:
    none = _ints([])

    assert spells(none, none, np.array([], dtype=bool)) == {}
    assert spells(_ints([100, 130]), _ints([1, 1]), np.array([False, False])) == {}


def test_the_spells_refuse_rows_that_cannot_be() -> None:
    with pytest.raises(ValueError, match="member twice on a day"):
        spells(_ints([100, 100]), _ints([1, 1]), np.array([True, True]))
    with pytest.raises(ValueError, match="not of one length"):
        spells(_ints([100, 100]), _ints([1]), np.array([True, True]))


@pytest.mark.parametrize("seed", range(4))
def test_a_test_reads_the_spells_as_the_members_were(seed: int) -> None:
    """The spells are read by ``members_in_force``, as an index's are: on every rank
    day it says a member exactly where the rule did."""
    days = _random_days(seed)
    rank_day, security, rank, counted = _ranks(days)
    inside = members(rank_day, security, rank, counted, top=8, stay=12)

    found = spells(rank_day, security, inside)

    symbols = [str(number) for number in range(30)]
    sessions = [_day(on) for on in days]
    read = members_in_force(
        {
            str(number): [
                (_day(first), None if left is None else _day(left)) for first, left in runs
            ]
            for number, runs in found.items()
        },
        symbols,
        sessions,
    )
    told = np.zeros((len(sessions), len(symbols)), dtype=bool)
    told[np.searchsorted(np.array(list(days)), rank_day[inside]), security[inside]] = True
    assert read.tolist() == told.tolist()
    assert told.any()
    assert not told.all()


# ------------------------------------------------------------------------------ the names


def test_the_last_letters_are_the_piece_that_ends_last() -> None:
    assert last_letters([(100, "OLD"), (200, "NEW")]) == "NEW"
    assert last_letters([(200, "NEW"), (100, "OLD")]) == "NEW"
    assert last_letters([(100, "ONE")]) == "ONE"
    with pytest.raises(ValueError, match="a piece or more"):
        last_letters([])


def test_a_name_is_the_letters_and_the_number_only_where_two_share_them() -> None:
    assert names([4, 9, 17], ["ABC", "XYZ", "ABC"]) == ["ABC#4", "XYZ", "ABC#17"]
    assert names([1, 2, 3], ["A", "B.C", "AB"]) == ["A", "B.C", "AB"]
    assert names([], []) == []


def test_every_security_has_a_name_of_its_own() -> None:
    draw = np.random.default_rng(7)
    letters = [
        "ABCDE"[int(at)] * int(size)
        for at, size in zip(draw.integers(0, 5, 200), draw.integers(1, 3, 200), strict=True)
    ]

    found = names(list(range(200)), letters)

    assert len(set(found)) == 200
    assert all(name.split("#")[0] == held for name, held in zip(found, letters, strict=True))


def test_the_names_refuse_what_cannot_be_named() -> None:
    with pytest.raises(ValueError, match="a security has letters"):
        names([1, 2], ["A"])
    with pytest.raises(ValueError, match="named twice"):
        names([1, 1], ["A", "B"])
    with pytest.raises(ValueError, match="letters are not empty"):
        names([1, 2], ["A", ""])
    with pytest.raises(ValueError, match="letters are not empty"):
        names([1, 2], ["A", "B#2"])


# ---------------------------------------------------------------------------- end to end


def test_a_small_bench_from_the_company_list_to_the_spells() -> None:
    """Four securities over three rank days, the top two with a margin of one.

    1: a US company, most traded throughout. 2: a foreign company (once a year), second
    most traded: never a member. 3: a US company bought out after the second rank day:
    ranked on the third, with no bar. 4: a US company whose first report comes after the
    first rank day."""
    listed = _companies(
        [
            (11, 0, FOUR_YEARS, 17, "3674"),
            (22, 0, FOUR_YEARS, 5, "3674"),
            (33, 0, FOUR_YEARS, 17, "2834"),
            (44, 1010, 1010 + FOUR_YEARS, 17, "7372"),
        ]
    )
    owner_security = _ints([1, 2, 3, 4])
    owner_counts = listed.counts(_ints([11, 22, 33, 44]))
    order = [1, 2, 3, 4]
    rank_day = _ints([1000] * 4 + [1030] * 4 + [1060] * 4)
    security = _ints(order * 3)
    rank = _ints([1, 2, 3, 4] * 3)
    has_bar = np.array([True] * 4 + [True] * 4 + [True, True, False, True])

    filing = filing_by_the_day(
        rank_day,
        security,
        owner_security,
        _ints([0, 0, 0, 1010]),
        _ints([FOUR_YEARS, FOUR_YEARS, FOUR_YEARS, 1010 + FOUR_YEARS]),
        owner_counts,
    )
    inside = members(rank_day, security, rank, filing & has_bar, top=2, stay=3)

    assert owner_counts.tolist() == [True, False, True, True]
    assert filing.tolist() == [True, False, True, False] + [True, False, True, True] * 2
    assert spells(rank_day, security, inside) == {
        1: [(1000, None)],
        3: [(1000, 1060)],
        4: [(1060, None)],
    }
    assert names(order, ["AAA", "FOR", "AAA", "NEW"]) == ["AAA#1", "FOR", "AAA#3", "NEW"]
