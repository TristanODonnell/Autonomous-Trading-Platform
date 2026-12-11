"""Results announcements read from a company's filing list: which filings count, the
session each is first traded on, and which tickers are given a company at all."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from autonomous_trading_platform.contracts.runtime.bench import BenchMember
from autonomous_trading_platform.contracts.runtime.earnings_dates import (
    CompanyFiling,
    CompanyFilings,
    EarningsDatesReport,
)
from autonomous_trading_platform.contracts.runtime.securities import Security, SecurityOwner
from autonomous_trading_platform.research.event_test.earnings_dates import (
    AFTER_THE_CLOSE,
    BEFORE_THE_OPEN,
    COLUMNS,
    GRACE_DAYS,
    IN_THE_SESSION,
    NAMED_ANNOUNCES_NOTHING,
    NAMED_TOOK_OVER,
    NAMED_WAS_FILING,
    NONE_NAMED,
    ONE_OWNER,
    OwnedName,
    history_tickers,
    is_announcement,
    listed_as,
    match_companies,
    owned_names,
    read_earnings_dates,
    read_owned_earnings_dates,
    read_windows,
    traded_on,
)

NEW_YORK = ZoneInfo("America/New_York")
# Weekdays of two whole years and a day: no holiday in this market.
SESSIONS = [day.date() for day in pd.bdate_range("2023-01-02", "2025-01-01")]
DAYS = np.array(SESSIONS, dtype="datetime64[D]")
FIRST, LAST = SESSIONS[0], SESSIONS[-1]


def _at(day: date, clock: str = "07:00") -> datetime:
    """A time of day in New York, as the SEC stamps it: in UTC."""
    hour, minute = (int(part) for part in clock.split(":"))
    local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=NEW_YORK)
    return local.astimezone(UTC)


def _filing(
    day: date,
    clock: str = "07:00",
    *,
    form: str = "8-K",
    items: tuple[str, ...] = ("2.02", "9.01"),
    accession: str | None = None,
) -> CompanyFiling:
    return CompanyFiling(
        form=form,
        items=list(items),
        accepted_at=_at(day, clock),
        accession=accession or f"acc-{day.isoformat()}-{clock}",
    )


def _session(day: date) -> date:
    assert day in SESSIONS, day
    return day


# --------------------------------------------------------------------- one filing


def test_an_announcement_is_a_form_8k_under_item_202():
    assert is_announcement(_filing(FIRST))
    assert is_announcement(_filing(FIRST, items=("2.02",)))
    # Another item, a quarterly report, and an amended form are not.
    assert not is_announcement(_filing(FIRST, items=("5.02", "9.01")))
    assert not is_announcement(_filing(FIRST, form="10-Q", items=()))
    assert not is_announcement(_filing(FIRST, form="8-K/A"))
    # An item is matched whole: 12.02 is not 2.02.
    assert not is_announcement(_filing(FIRST, items=("12.02",)))


def test_a_filing_is_traded_on_its_day_or_on_the_next_session_after_the_close():
    wednesday, thursday, friday = date(2023, 3, 1), date(2023, 3, 2), date(2023, 3, 3)
    monday = date(2023, 3, 6)
    place = SESSIONS.index

    assert traded_on(_at(wednesday, "07:00"), DAYS) == (place(wednesday), BEFORE_THE_OPEN)
    assert traded_on(_at(wednesday, "09:30"), DAYS) == (place(wednesday), IN_THE_SESSION)
    assert traded_on(_at(wednesday, "15:59"), DAYS) == (place(wednesday), IN_THE_SESSION)
    # At the close and after it, the news is first traded the session after.
    assert traded_on(_at(wednesday, "16:00"), DAYS) == (place(thursday), AFTER_THE_CLOSE)
    assert traded_on(_at(wednesday, "16:30"), DAYS) == (place(thursday), AFTER_THE_CLOSE)
    assert traded_on(_at(friday, "17:05"), DAYS) == (place(monday), AFTER_THE_CLOSE)
    # A day that is no session: the next one, whatever the hour.
    saturday = date(2023, 3, 4)
    assert traded_on(_at(saturday, "10:00"), DAYS)[0] == place(monday)
    assert traded_on(_at(saturday, "18:00"), DAYS)[0] == place(monday)


def test_the_hour_is_new_yorks_in_summer_and_in_winter():
    """The SEC's stamp is in UTC: 16:30 in New York is 21:30 there in winter and 20:30
    in summer, and after the close both times."""
    winter, summer = date(2023, 2, 1), date(2023, 8, 2)
    for day, hour in ((winter, 21), (summer, 20)):
        stamp = datetime(day.year, day.month, day.day, hour, 30, tzinfo=UTC)
        assert traded_on(stamp, DAYS) == (SESSIONS.index(day) + 1, AFTER_THE_CLOSE)
    with pytest.raises(ValueError, match="carries its zone"):
        traded_on(datetime(2023, 2, 1, 21, 30), DAYS)


def test_a_filing_outside_the_sessions_has_no_place():
    assert traded_on(_at(date(2022, 12, 30)), DAYS)[0] == -1
    assert traded_on(_at(LAST, "16:30"), DAYS)[0] == len(DAYS)
    assert traded_on(_at(date(2025, 6, 2)), DAYS)[0] == len(DAYS)
    assert traded_on(_at(FIRST), np.array([], dtype="datetime64[D]"))[0] == -1


# --------------------------------------------------------------------- whose filings


def _tickers(**asof: date) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": list(asof),
            "first": [FIRST] * len(asof),
            "last": [LAST] * len(asof),
            "asof": list(asof.values()),
        }
    )


def test_a_ticker_is_matched_by_the_secs_own_spelling():
    assert (listed_as("brk.b"), listed_as("BF/B"), listed_as("AAA")) == ("BRK-B", "BF-B", "AAA")
    tickers = _tickers(**{"AAA": LAST, "BRK.B": LAST, "GONE": LAST})
    matched, missing = match_companies(tickers, {"aaa": 1, "BRK-B": 2, "ELSE": 3})
    assert matched == {"AAA": 1, "BRK.B": 2} and missing == ["GONE"]


def test_history_tickers_gives_each_tickers_bars_and_the_day_it_was_looked_up():
    history = pd.DataFrame(
        {
            "symbol": ["BBB", "AAA", "AAA", "BBB"],
            "session": [SESSIONS[5], SESSIONS[3], SESSIONS[9], SESSIONS[7]],
            "asof": [SESSIONS[7], SESSIONS[20], SESSIONS[20], SESSIONS[7]],
        }
    )
    found = history_tickers(history)
    assert found.to_dict("list") == {
        "symbol": ["AAA", "BBB"],
        "first": [SESSIONS[3], SESSIONS[5]],
        "last": [SESSIONS[9], SESSIONS[7]],
        "asof": [SESSIONS[20], SESSIONS[7]],
    }


QUARTERS_2023 = [date(2023, 2, 1), date(2023, 5, 3), date(2023, 8, 2), date(2023, 11, 1)]
QUARTERS_2024 = [date(2024, 2, 7), date(2024, 5, 1), date(2024, 8, 7), date(2024, 11, 6)]


def _world() -> tuple[pd.DataFrame, dict[str, int], dict[int, CompanyFilings]]:
    tickers = _tickers(
        AAA=LAST,  # a regular announcer, before the open
        CLASSA=LAST,  # two share classes of one company
        CLASSB=LAST,
        GONE=LAST,  # the list does not hold it
        TAKEN=date(2023, 6, 30),  # looked up in 2023; the list's company first filed in 2024
        EMPTY=LAST,  # a company with no filing at all
    )
    listed = {"AAA": 10, "CLASSA": 20, "CLASSB": 20, "TAKEN": 30, "EMPTY": 40, "OTHER": 99}
    regular = [_filing(day) for day in QUARTERS_2023 + QUARTERS_2024]
    companies = {
        10: CompanyFilings(
            cik=10,
            first_filed=date(1999, 1, 4),
            filings=[
                *regular,
                # Not announcements.
                _filing(date(2023, 2, 3), form="10-Q", items=()),
                _filing(date(2023, 3, 15), items=("5.02",)),
                _filing(date(2023, 2, 2), form="8-K/A"),
                # A second one on a session that has one: later in the day.
                _filing(QUARTERS_2023[0], "08:30", accession="second-of-the-day"),
                # A fifth in 2024, between two quarters.
                _filing(date(2024, 6, 12), "16:30"),
                # First traded after the last session, and from before the first.
                _filing(LAST, "16:30"),
                _filing(date(2022, 11, 2)),
            ],
        ),
        20: CompanyFilings(
            cik=20,
            first_filed=date(2010, 5, 5),
            filings=[_filing(day, "16:05") for day in QUARTERS_2023],
        ),
        30: CompanyFilings(
            cik=30, first_filed=date(2024, 1, 10), filings=[_filing(date(2024, 3, 1))]
        ),
        40: CompanyFilings(cik=40, first_filed=None, filings=[]),
    }
    return tickers, listed, companies


def test_the_rows_are_one_a_ticker_a_session_with_the_first_filing_of_it():
    dates, _ = read_earnings_dates(*_world(), SESSIONS)
    assert list(dates.columns) == COLUMNS
    assert sorted(set(dates["symbol"])) == ["AAA", "CLASSA", "CLASSB"]

    aaa = dates[dates["symbol"] == "AAA"]
    # Four a year, and the one between two quarters, traded the session after it came.
    assert aaa["session"].tolist() == [
        *QUARTERS_2023,
        *QUARTERS_2024[:2],
        _session(date(2024, 6, 13)),
        *QUARTERS_2024[2:],
    ]
    assert set(aaa["cik"]) == {10}
    first = aaa.iloc[0]
    # Two filings on the first session: one row, the earlier one's time and number.
    assert first["filings"] == 2 and first["accepted_at"] == _at(QUARTERS_2023[0], "07:00")
    assert first["accession"] == f"acc-{QUARTERS_2023[0].isoformat()}-07:00"
    assert aaa["filings"].tolist()[1:] == [1] * 8

    # Both share classes carry the company's dates, each the session after the close.
    for symbol in ("CLASSA", "CLASSB"):
        rows = dates[dates["symbol"] == symbol]
        assert rows["session"].tolist() == [
            SESSIONS[SESSIONS.index(day) + 1] for day in QUARTERS_2023
        ]
        assert set(rows["cik"]) == {20}


def test_the_report_says_who_was_matched_and_what_was_read():
    _, fields = read_earnings_dates(*_world(), SESSIONS)
    report = EarningsDatesReport.model_validate(fields)
    assert (report.tickers, report.matched, report.companies) == (6, 3, 2)
    assert (report.not_on_the_list, report.not_on_the_list_tickers) == (1, ["GONE"])
    # A company that had filed nothing by the look-up day, or has no filing at all.
    assert (report.later_company, report.later_company_tickers) == (2, ["EMPTY", "TAKEN"])
    # AAA: 8 regular, 1 more that day, 1 between quarters, 1 too late, 1 too early.
    # Each share class: 4.
    assert (report.filings, report.filings_in_window) == (12 + 4 + 4, 10 + 4 + 4)
    assert (report.announcements, report.filings_on_a_counted_session) == (9 + 4 + 4, 1)
    assert report.names_with_dates == 3
    assert (report.before_the_open, report.in_the_session, report.after_the_close) == (9, 0, 9)
    assert [(year.year, year.announcements, year.names) for year in report.by_year] == [
        (2023, 12, 3),
        (2024, 5, 1),
    ]
    # Whole years of bars, by announcements in the year: AAA has 4 and 5, each share
    # class 4 and 0. The year the sessions only touch is not a whole one.
    assert report.name_years == {"0": 2, "4": 3, "5": 1}


def test_a_ticker_with_bars_for_part_of_a_year_is_not_counted_in_it():
    tickers, listed, companies = _world()
    tickers.loc[tickers["symbol"] == "AAA", "first"] = date(2023, 6, 1)
    _, fields = read_earnings_dates(tickers, listed, companies, SESSIONS)
    assert fields["name_years"] == {"0": 2, "4": 2, "5": 1}


def test_sessions_out_of_order_are_refused_and_no_ticker_gives_no_rows():
    tickers, listed, companies = _world()
    with pytest.raises(ValueError, match="not in order"):
        read_earnings_dates(tickers, listed, companies, [SESSIONS[1], SESSIONS[0]])
    dates, fields = read_earnings_dates(tickers, {}, {}, SESSIONS)
    assert dates.empty and list(dates.columns) == COLUMNS
    assert (fields["matched"], fields["not_on_the_list"], fields["announcements"]) == (0, 6, 0)


# ------------------------------------------------------- a bench: whose filings are read

# The days a name has bars on, unless a test says otherwise.
BEGINS, ENDS = date(2023, 1, 2), date(2024, 12, 31)
GRACE = timedelta(days=GRACE_DAYS)
ONE_DAY = timedelta(days=1)
LONG_AGO = date(1998, 2, 2)


def _owner(cik: int, first: date = BEGINS, last: date = ENDS) -> SecurityOwner:
    return SecurityOwner(cik=cik, first_filed=first, last_filed=last)


def _name(
    *owners: SecurityOwner,
    named: tuple[int, ...] = (),
    symbol: str = "NNN",
    first: date = BEGINS,
    last: date = ENDS,
) -> OwnedName:
    return OwnedName(symbol=symbol, first=first, last=last, owners=owners, named_today=named)


def test_one_owner_is_read_on_every_day_of_the_name() -> None:
    # Its reports under the letters cover three months of the two years: no matter.
    owner = _owner(1, date(2023, 3, 1), date(2023, 6, 1))
    for named in ((), (1,)):
        assert read_windows(_name(owner, named=named), {1: None}, {1: None}) == (
            {1: (BEGINS, ENDS)},
            ONE_OWNER,
        )


def test_a_named_owner_that_was_filing_already_is_read_alone() -> None:
    name = _name(_owner(1), _owner(2), named=(2,))
    announced = {1: date(2023, 2, 7), 2: date(2023, 8, 8)}
    # The other announces first, and its reports cover every day: it is not read.
    for began in (LONG_AGO, BEGINS):
        assert read_windows(name, {1: LONG_AGO, 2: began}, announced) == (
            {2: (BEGINS, ENDS)},
            NAMED_WAS_FILING,
        )
    # A day later, and the named one began to file after the name's bars begin.
    windows, kind = read_windows(name, {1: LONG_AGO, 2: BEGINS + ONE_DAY}, announced)
    assert kind == NAMED_TOOK_OVER and set(windows) == {1, 2}


def test_a_named_owner_that_began_later_takes_over_at_its_first_announcement() -> None:
    took_over = date(2024, 2, 6)
    name = _name(_owner(1), _owner(2, date(2023, 11, 10), ENDS), named=(2,))
    windows, kind = read_windows(
        name, {1: LONG_AGO, 2: date(2023, 9, 1)}, {1: date(2023, 2, 7), 2: took_over}
    )
    assert kind == NAMED_TOOK_OVER
    # The named one on every day; the other up to the day before, and not on it.
    assert windows == {2: (BEGINS, ENDS), 1: (BEGINS, took_over - ONE_DAY)}


def test_before_the_takeover_another_owner_is_read_between_its_own_reports_only() -> None:
    old = _owner(1, date(2023, 5, 1), date(2023, 8, 10))
    never = _owner(3, date(2024, 6, 3), date(2024, 9, 2))
    name = _name(old, _owner(2), never, named=(2,))
    windows, kind = read_windows(
        name,
        {1: LONG_AGO, 2: date(2023, 6, 1), 3: LONG_AGO},
        {1: date(2023, 5, 9), 2: date(2024, 2, 6), 3: date(2024, 6, 4)},
    )
    assert kind == NAMED_TOOK_OVER
    # The grace at each end of its reports; the third owner's reports all come after
    # the takeover, and it is not read at all.
    assert windows == {
        2: (BEGINS, ENDS),
        1: (date(2023, 5, 1) - GRACE, date(2023, 8, 10) + GRACE),
    }
    assert GRACE_DAYS == 100 and windows[1] == (date(2023, 1, 21), date(2023, 11, 18))


def test_a_named_owner_that_announces_nothing_leaves_the_others_between_their_reports() -> None:
    other = _owner(1, date(2023, 5, 1), date(2023, 8, 10))
    name = _name(other, _owner(2), named=(2,))
    expected = {2: (BEGINS, ENDS), 1: (date(2023, 1, 21), date(2023, 11, 18))}
    # It began to file after the name's bars begin, or has no filing of any form.
    for began in (date(2023, 6, 1), None):
        assert read_windows(name, {1: LONG_AGO, 2: began}, {1: date(2023, 5, 9), 2: None}) == (
            expected,
            NAMED_ANNOUNCES_NOTHING,
        )


def test_two_named_owners_are_both_read_and_the_earlier_takeover_cuts() -> None:
    name = _name(_owner(1), _owner(2), _owner(3), named=(2, 3))
    later = {1: LONG_AGO, 2: date(2023, 6, 1), 3: date(2023, 7, 3)}
    windows, kind = read_windows(
        name, later, {1: date(2023, 2, 7), 2: date(2024, 2, 6), 3: date(2023, 11, 7)}
    )
    assert kind == NAMED_TOOK_OVER
    assert windows == {
        2: (BEGINS, ENDS),
        3: (BEGINS, ENDS),
        1: (BEGINS, date(2023, 11, 7) - ONE_DAY),
    }
    # One of the two was filing already: the security was its company's all along.
    windows, kind = read_windows(
        name, {**later, 3: LONG_AGO}, {1: date(2023, 2, 7), 2: date(2024, 2, 6), 3: None}
    )
    assert (windows, kind) == ({2: (BEGINS, ENDS), 3: (BEGINS, ENDS)}, NAMED_WAS_FILING)


def test_with_no_owner_named_each_is_read_between_its_own_reports() -> None:
    first = _owner(1, date(2023, 5, 1), date(2023, 8, 10))
    second = _owner(2, date(2024, 3, 1), date(2024, 12, 20))
    began = {1: LONG_AGO, 2: LONG_AGO}
    announced = {1: date(2023, 5, 9), 2: date(2024, 5, 7)}
    expected = {
        1: (date(2023, 1, 21), date(2023, 11, 18)),
        # The grace does not reach past the name's last bar.
        2: (date(2024, 3, 1) - GRACE, ENDS),
    }
    assert read_windows(_name(first, second), began, announced) == (expected, NONE_NAMED)
    # A company the list names that is not an owner of the security names no owner.
    assert read_windows(_name(first, second, named=(9,)), began, announced) == (
        expected,
        NONE_NAMED,
    )


def test_an_owner_whose_reports_miss_the_names_days_is_not_read() -> None:
    name = _name(
        _owner(1, date(2022, 1, 3), BEGINS - GRACE - ONE_DAY),
        _owner(2, date(2022, 1, 3), BEGINS - GRACE),
        _owner(3, ENDS + GRACE, date(2025, 12, 1)),
        _owner(4, ENDS + GRACE + ONE_DAY, date(2025, 12, 1)),
    )
    windows, kind = read_windows(name, dict.fromkeys(range(1, 5), LONG_AGO), {})
    # A hundred days is still its own; a hundred and one is not.
    assert (windows, kind) == ({2: (BEGINS, BEGINS), 3: (ENDS, ENDS)}, NONE_NAMED)


def test_a_benchs_names_carry_their_securities_owners() -> None:
    tickers = pd.DataFrame(
        {
            "symbol": ["NEW#7", "ONE"],
            "first": [pd.Timestamp(2023, 3, 1), date(2023, 1, 2)],
            "last": [pd.Timestamp(2024, 6, 28), date(2024, 12, 31)],
            "asof": [date(2024, 12, 31)] * 2,
        }
    )
    members = [
        BenchMember(name="ONE", security_id=3),
        BenchMember(name="NEW#7", security_id=7),
        BenchMember(name="NEVER", security_id=8),
    ]

    def security(number: int, owners: list[SecurityOwner], named: list[int]) -> Security:
        return Security(
            security_id=number,
            owners=owners,
            named_today=named,
            # Not the days of the history's bars: those are what a name is read on.
            first_session=date(2020, 1, 2),
            last_session=date(2025, 6, 30),
            bars=1,
            traded_bars=1,
        )

    securities = [
        security(7, [_owner(2, BEGINS, date(2023, 8, 10)), _owner(3)], [3]),
        security(3, [_owner(1)], []),
        security(8, [_owner(5)], [5]),
    ]
    # A member with no bar in the history is not a name of it.
    assert owned_names(tickers, members, securities) == [
        OwnedName(
            symbol="NEW#7",
            first=date(2023, 3, 1),
            last=date(2024, 6, 28),
            owners=(_owner(2, BEGINS, date(2023, 8, 10)), _owner(3)),
            named_today=(3,),
        ),
        OwnedName(symbol="ONE", first=BEGINS, last=ENDS, owners=(_owner(1),)),
    ]
    with pytest.raises(ValueError, match="'ONE', no member"):
        owned_names(tickers, members[1:], securities)
    with pytest.raises(ValueError, match="'NEW#7' is security 7"):
        owned_names(tickers, members, securities[1:])


Q = [
    date(2023, 2, 7),
    date(2023, 5, 9),
    date(2023, 8, 8),
    date(2023, 11, 7),
    date(2024, 2, 6),
    date(2024, 5, 7),
    date(2024, 8, 6),
    date(2024, 11, 5),
]
TOGETHER_DAY = date(2023, 6, 13)


def _filed(cik: int | str, days: list[date], clock: str = "07:00") -> list[CompanyFiling]:
    return [_filing(day, clock, accession=f"{cik}-{day.isoformat()}-{clock}") for day in days]


def _bench() -> tuple[list[OwnedName], dict[int, CompanyFilings]]:
    """Seven names of a bench, one for each way a name's owners are read."""
    names = [
        # A name for a filing two owners made together every time.
        _name(_owner(8), _owner(9), symbol="TOGETHER"),
        # One owner, whose reports cover a part of the name's days; the name's bars end
        # in June 2024.
        _name(
            _owner(1, date(2023, 3, 1), date(2023, 6, 1)),
            symbol="ONE",
            last=date(2024, 6, 28),
        ),
        # A new company took the security over in November 2023.
        _name(
            _owner(2, date(2022, 11, 1), date(2023, 8, 10)),
            _owner(3, date(2023, 11, 10), date(2024, 11, 8)),
            named=(3,),
            symbol="NEW#7",
        ),
        # Another company names its files by the same letters.
        _name(_owner(4), _owner(5), named=(4,), symbol="PAIR"),
        # No longer traded, and two companies announce.
        _name(
            _owner(6, date(2023, 2, 1), date(2023, 11, 1)),
            _owner(7, date(2023, 2, 1), date(2023, 8, 1)),
            symbol="DEAD",
            last=date(2023, 12, 29),
        ),
        _name(_owner(10), symbol="QUIET"),
        _name(symbol="NOBODY"),
    ]
    together = _filing(TOGETHER_DAY, "07:00", accession="together-1")
    every_time = _filed("together", Q)
    companies = {
        1: CompanyFilings(
            cik=1,
            first_filed=LONG_AGO,
            filings=[
                *_filed(1, Q[:1]),
                *_filed(1, Q[:1], "08:30"),
                *_filed(1, Q[1:2], "16:30"),
                *_filed(1, Q[2:7]),
                _filing(date(2023, 3, 1), items=("5.02",), accession="1-other"),
            ],
        ),
        # Its last comes three days after the new company's first.
        2: CompanyFilings(
            cik=2, first_filed=LONG_AGO, filings=_filed(2, [*Q[:3], date(2023, 11, 10)])
        ),
        3: CompanyFilings(cik=3, first_filed=date(2023, 6, 1), filings=_filed(3, Q[3:])),
        4: CompanyFilings(cik=4, first_filed=LONG_AGO, filings=_filed(4, Q)),
        5: CompanyFilings(
            cik=5,
            first_filed=LONG_AGO,
            filings=_filed(5, [day + timedelta(days=14) for day in Q]),
        ),
        6: CompanyFilings(cik=6, first_filed=LONG_AGO, filings=[*_filed(6, Q[:4]), together]),
        # Its last comes more than a hundred days after its last report.
        7: CompanyFilings(
            cik=7,
            first_filed=LONG_AGO,
            filings=[
                together,
                *_filed(
                    7, [date(2023, 3, 7), date(2023, 6, 6), date(2023, 9, 5), date(2023, 12, 5)]
                ),
            ],
        ),
        8: CompanyFilings(cik=8, first_filed=LONG_AGO, filings=list(every_time)),
        9: CompanyFilings(cik=9, first_filed=LONG_AGO, filings=list(every_time)),
        10: CompanyFilings(cik=10, first_filed=None, filings=[]),
    }
    return names, companies


def _of(dates: pd.DataFrame, symbol: str) -> list[tuple[date, int, int]]:
    rows = dates[dates["symbol"] == symbol]
    return list(zip(rows["session"], rows["cik"], rows["filings"], strict=True))


def test_a_benchs_rows_are_one_a_name_a_session_in_name_then_session_order() -> None:
    names, companies = _bench()
    dates, _ = read_owned_earnings_dates(names, companies, SESSIONS)
    assert list(dates.columns) == COLUMNS
    # Whatever order the names are handed over in.
    assert list(dict.fromkeys(dates["symbol"])) == ["DEAD", "NEW#7", "ONE", "PAIR", "TOGETHER"]
    again, _ = read_owned_earnings_dates(names[::-1], companies, SESSIONS)
    pd.testing.assert_frame_equal(dates, again)
    for _, rows in dates.groupby("symbol"):
        assert rows["session"].is_monotonic_increasing and rows["session"].is_unique


def test_one_owners_filings_are_read_on_the_names_days_and_no_others() -> None:
    dates, _ = read_owned_earnings_dates(*_bench(), SESSIONS)
    one = dates[dates["symbol"] == "ONE"]
    # Two on the first session are one row; the one after the close is the next
    # session's; the one in August 2024 comes after the name's last bar.
    assert _of(dates, "ONE") == [
        (Q[0], 1, 2),
        (SESSIONS[SESSIONS.index(Q[1]) + 1], 1, 1),
        (Q[2], 1, 1),
        (Q[3], 1, 1),
        (Q[4], 1, 1),
        (Q[5], 1, 1),
    ]
    first = one.iloc[0]
    assert first["accession"] == f"1-{Q[0].isoformat()}-07:00"
    assert first["accepted_at"] == _at(Q[0], "07:00")


def test_the_company_before_is_read_up_to_the_takeover_and_the_named_one_from_it() -> None:
    dates, _ = read_owned_earnings_dates(*_bench(), SESSIONS)
    # The old company's filing three days after the takeover is not the security's.
    assert _of(dates, "NEW#7") == [*[(day, 2, 1) for day in Q[:3]], *[(day, 3, 1) for day in Q[3:]]]


def test_a_company_that_only_shares_the_letters_is_not_read() -> None:
    dates, _ = read_owned_earnings_dates(*_bench(), SESSIONS)
    assert _of(dates, "PAIR") == [(day, 4, 1) for day in Q]


def test_with_no_owner_named_both_are_read_and_a_filing_made_together_is_one() -> None:
    dates, _ = read_owned_earnings_dates(*_bench(), SESSIONS)
    assert _of(dates, "DEAD") == [
        (Q[0], 6, 1),
        (date(2023, 3, 7), 7, 1),
        (Q[1], 6, 1),
        (date(2023, 6, 6), 7, 1),
        # Made together: once, as the owner's with the lower number.
        (TOGETHER_DAY, 6, 1),
        (Q[2], 6, 1),
        (date(2023, 9, 5), 7, 1),
        (Q[3], 6, 1),
        # December's, more than a hundred days after that owner's last report: not read.
    ]
    assert _of(dates, "TOGETHER") == [(day, 8, 1) for day in Q]


def test_a_benchs_report_says_how_the_owners_were_read() -> None:
    _, fields = read_owned_earnings_dates(*_bench(), SESSIONS)
    report = EarningsDatesReport.model_validate(fields)
    assert (report.tickers, report.matched, report.companies) == (7, 6, 10)
    # A name with no owner at all.
    assert (report.not_on_the_list, report.not_on_the_list_tickers) == (1, ["NOBODY"])
    assert (report.later_company, report.later_company_tickers) == (0, [])
    # Each company's filings once: 8, 4, 5, 8, 8, 5, 5, 8, 8 and none.
    assert report.filings == 59
    # Read: ONE 7, NEW#7 8, PAIR 8, DEAD 8, TOGETHER 8; two of ONE's are one session's.
    assert (report.filings_in_window, report.announcements) == (39, 38)
    assert report.filings_on_a_counted_session == 1
    assert report.names_with_dates == 5
    assert (report.before_the_open, report.in_the_session, report.after_the_close) == (38, 0, 1)
    assert [(year.year, year.announcements, year.names) for year in report.by_year] == [
        (2023, 24, 5),
        (2024, 14, 4),
    ]
    # DEAD has eight in its one whole year; ONE's bars end in June of its second.
    assert report.name_years == {"0": 2, "4": 7, "7+": 1}

    owners = report.owners
    assert owners is not None
    assert (owners.one_owner, owners.named_was_filing, owners.named_took_over) == (2, 1, 1)
    assert (owners.named_announces_nothing, owners.none_named) == (0, 2)
    # Two owners announce for DEAD. TOGETHER's two file every filing together: told.
    assert (owners.not_told_apart, owners.not_told_apart_names) == (1, ["DEAD"])
    # The old company's after the takeover, the eight of the company that shares the
    # letters, and the one outside its owner's reports.
    assert owners.filings_not_read == 1 + 8 + 1
    assert (owners.without_dates, owners.without_dates_names) == (1, ["QUIET"])
    assert owners.grace_days == GRACE_DAYS


def test_filings_off_a_names_days_or_off_the_sessions_are_not_read() -> None:
    begins, ends = date(2023, 3, 1), date(2024, 6, 28)
    names = [
        _name(_owner(1), symbol="LATE", first=begins, last=ends),
        # A name with a bar on every session, the first and the last.
        _name(_owner(1), symbol="WHOLE", first=SESSIONS[0], last=SESSIONS[-1]),
    ]
    companies = {
        1: CompanyFilings(
            cik=1,
            first_filed=LONG_AGO,
            filings=[
                # Before the history's first session, and after its last one's close.
                *_filed(1, [date(2022, 11, 8)]),
                *_filed(1, [SESSIONS[-1]], "16:30"),
                # Before the name's first bar, and after its last.
                *_filed(1, [Q[0], Q[6]]),
                # On the day of its first bar, and of its last.
                *_filed(1, [begins, Q[2], ends]),
            ],
        )
    }
    dates, fields = read_owned_earnings_dates(names, companies, SESSIONS)
    assert _of(dates, "LATE") == [(begins, 1, 1), (Q[2], 1, 1), (ends, 1, 1)]
    # The two off the sessions are on no session: not the first one, and not the last.
    assert _of(dates, "WHOLE") == [(day, 1, 1) for day in (Q[0], begins, Q[2], ends, Q[6])]
    # Every filing of the kind is counted, once for the company. The two off LATE's
    # days are no owner's filings on its days: there is nothing of a name's unread.
    assert (fields["filings"], fields["filings_in_window"]) == (7, 3 + 5)
    assert fields["owners"]["filings_not_read"] == 0


def test_an_owner_is_read_on_the_first_and_the_last_day_of_its_window() -> None:
    opens, closes = date(2023, 2, 7), date(2023, 11, 7)
    names = [_name(_owner(1, opens + GRACE, closes - GRACE), _owner(2))]
    companies = {
        1: CompanyFilings(
            cik=1,
            first_filed=LONG_AGO,
            filings=_filed(1, [date(2023, 2, 6), opens, closes, date(2023, 11, 8)]),
        ),
        2: CompanyFilings(cik=2, first_filed=LONG_AGO, filings=[]),
    }
    dates, fields = read_owned_earnings_dates(names, companies, SESSIONS)
    # A hundred days before its first report and after its last, and not a session more.
    assert _of(dates, "NNN") == [(opens, 1, 1), (closes, 1, 1)]
    assert fields["owners"]["filings_not_read"] == 2


def test_a_company_of_two_names_is_read_for_each_and_counted_once() -> None:
    names = [_name(_owner(1), symbol="CLASSA"), _name(_owner(1), symbol="CLASSB")]
    companies = {1: CompanyFilings(cik=1, first_filed=LONG_AGO, filings=_filed(1, Q[:4]))}
    dates, fields = read_owned_earnings_dates(names, companies, SESSIONS)
    for symbol in ("CLASSA", "CLASSB"):
        assert _of(dates, symbol) == [(day, 1, 1) for day in Q[:4]]
    assert (fields["companies"], fields["filings"], fields["filings_in_window"]) == (1, 4, 8)


def test_a_named_owner_with_no_announcement_leaves_the_other_to_be_read() -> None:
    names = [_name(_owner(1), _owner(2), named=(2,))]
    companies = {
        1: CompanyFilings(cik=1, first_filed=LONG_AGO, filings=_filed(1, Q[:4])),
        2: CompanyFilings(cik=2, first_filed=date(2023, 6, 1), filings=[]),
    }
    dates, fields = read_owned_earnings_dates(names, companies, SESSIONS)
    assert _of(dates, "NNN") == [(day, 1, 1) for day in Q[:4]]
    assert fields["owners"][NAMED_ANNOUNCES_NOTHING] == 1
    # One owner is read from: nothing to tell apart, and it is not a name of none named.
    assert (fields["owners"][NONE_NAMED], fields["owners"]["not_told_apart"]) == (0, 0)


def test_a_bench_in_bad_order_or_with_a_name_twice_is_refused_and_none_gives_no_rows() -> None:
    names, companies = _bench()
    with pytest.raises(ValueError, match="not in order"):
        read_owned_earnings_dates(names, companies, [SESSIONS[1], SESSIONS[0]])
    with pytest.raises(ValueError, match="two names"):
        read_owned_earnings_dates([*names, names[0]], companies, SESSIONS)
    dates, fields = read_owned_earnings_dates([], {}, SESSIONS)
    assert dates.empty and list(dates.columns) == COLUMNS
    assert (fields["tickers"], fields["announcements"], fields["companies"]) == (0, 0, 0)
