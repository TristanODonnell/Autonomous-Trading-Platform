"""Results announcements read from a company's filing list: which filings count, the
session each is first traded on, and which tickers are given a company at all."""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from autonomous_trading_platform.contracts.runtime.earnings_dates import (
    CompanyFiling,
    CompanyFilings,
    EarningsDatesReport,
)
from autonomous_trading_platform.research.event_test.earnings_dates import (
    AFTER_THE_CLOSE,
    BEFORE_THE_OPEN,
    COLUMNS,
    IN_THE_SESSION,
    history_tickers,
    is_announcement,
    listed_as,
    match_companies,
    read_earnings_dates,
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
