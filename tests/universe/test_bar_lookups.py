"""Which tickers a wider daily history asks bars for, and on which day each is looked up.
Arithmetic on small tables made here: nothing is read and nothing is asked."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from autonomous_trading_platform.contracts.runtime.bar_lookups import (
    FROM_SECURITIES,
    FROM_THE_INDEX,
    FROM_THE_LIST,
    FROM_TODAY,
    BarLookup,
)
from autonomous_trading_platform.universe.services.bar_lookups import (
    by_source,
    candidate_lookups,
    plan_parts,
    provider_ticker,
    securities_lookups,
)

END = date(2026, 5, 15)


def _listed(*rows: tuple[str, int, date, date]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": pd.Series([row[0] for row in rows], dtype=object),
            "cik": [row[1] for row in rows],
            "first_filed": pd.Series([row[2] for row in rows], dtype=object),
            "last_filed": pd.Series([row[3] for row in rows], dtype=object),
        }
    )


def _keys(lookups: list[BarLookup]) -> list[tuple[str, str]]:
    return [(lookup.asof.isoformat(), lookup.symbol) for lookup in lookups]


# --------------------------------------------------------------------- a ticker's spelling


@pytest.mark.parametrize(
    ("written", "asked"),
    [
        ("AAPL", "AAPL"),
        ("aapl", "AAPL"),
        (" F ", "F"),
        ("GOOGL", "GOOGL"),
        ("ABCDEF", "ABCDEF"),
        # A share class: the SEC writes a dash and the provider a dot.
        ("BRK-B", "BRK.B"),
        ("bf-b", "BF.B"),
    ],
)
def test_an_ordinary_share_is_written_as_the_provider_writes_it(written: str, asked: str):
    assert provider_ticker(written) == asked


@pytest.mark.parametrize(
    "written",
    [
        "ABR-PD",  # a preferred share: two letters after the dash
        "ADC-PA",
        "ABCDEFG",  # seven letters
        "BRK.B",  # the SEC does not write a dot
        "AB1",
        "A-B-C",
        "ABCDEF-A",  # six letters before a class
        "",
        "-",
    ],
)
def test_what_is_not_an_ordinary_share_is_not_asked_for(written: str):
    assert provider_ticker(written) is None


# --------------------------------------------------------------------- the lookups


def test_a_row_of_the_list_is_looked_up_on_its_first_and_on_its_last_day():
    listed = _listed(("AAA", 1, date(2016, 3, 1), date(2020, 5, 4)))
    found = candidate_lookups(listed, {}, {}, end=END)
    assert _keys(found) == [("2016-03-01", "AAA"), ("2020-05-04", "AAA")]
    assert all(lookup.sources == [FROM_THE_LIST] and lookup.ciks == [1] for lookup in found)


def test_a_row_of_one_report_is_looked_up_once():
    listed = _listed(("AAA", 1, date(2016, 3, 1), date(2016, 3, 1)))
    assert _keys(candidate_lookups(listed, {}, {}, end=END)) == [("2016-03-01", "AAA")]


def test_two_companies_of_one_ticker_on_one_day_are_one_lookup_that_names_both():
    listed = _listed(
        ("AAA", 7, date(2016, 3, 1), date(2020, 5, 4)),
        ("AAA", 3, date(2018, 2, 1), date(2020, 5, 4)),
    )
    found = candidate_lookups(listed, {}, {}, end=END)
    assert _keys(found) == [("2016-03-01", "AAA"), ("2018-02-01", "AAA"), ("2020-05-04", "AAA")]
    assert [lookup.ciks for lookup in found] == [[7], [3], [3, 7]]


def test_a_day_after_the_pulls_last_is_looked_up_on_the_last():
    listed = _listed(("AAA", 1, date(2016, 3, 1), date(2026, 6, 30)))
    found = candidate_lookups(listed, {}, {}, end=END)
    assert _keys(found) == [("2016-03-01", "AAA"), ("2026-05-15", "AAA")]


def test_a_ticker_of_today_is_looked_up_on_the_last_day_when_the_list_holds_its_company():
    listed = _listed(("AAA", 1, date(2016, 3, 1), date(2020, 5, 4)))
    today = {
        "NEW": 1,  # the company's ticker of today, which no file of its was named by
        "FUND": 99,  # a company the list does not hold: it files no report
        "brk-b": 1,
        "AAA-PA": 1,  # a preferred share
    }
    found = candidate_lookups(listed, today, {}, end=END)
    assert _keys(found) == [
        ("2016-03-01", "AAA"),
        ("2020-05-04", "AAA"),
        ("2026-05-15", "BRK.B"),
        ("2026-05-15", "NEW"),
    ]
    assert found[2].sources == [FROM_TODAY] and found[2].ciks == [1]
    assert found[3].sources == [FROM_TODAY] and found[3].ciks == [1]


def test_an_index_ticker_is_looked_up_on_its_day_as_the_file_writes_it():
    listed = _listed(("AAA", 1, date(2016, 3, 1), date(2020, 5, 4)))
    found = candidate_lookups(
        listed, {}, {"BRK.B": date(2026, 5, 15), "ZZZ": date(2019, 1, 31)}, end=END
    )
    index = [lookup for lookup in found if FROM_THE_INDEX in lookup.sources]
    assert _keys(index) == [("2019-01-31", "ZZZ"), ("2026-05-15", "BRK.B")]
    # The index knows no company number.
    assert all(lookup.ciks == [] for lookup in index)


def test_a_lookup_from_three_places_is_one_and_says_all_three():
    listed = _listed(("AAA", 1, date(2016, 3, 1), END))
    found = candidate_lookups(listed, {"AAA": 1}, {"AAA": END}, end=END)
    last = found[-1]
    assert (last.symbol, last.asof) == ("AAA", END)
    assert last.sources == sorted([FROM_THE_INDEX, FROM_THE_LIST, FROM_TODAY])
    assert last.ciks == [1]
    assert by_source(found) == {FROM_THE_LIST: 2, FROM_TODAY: 1, FROM_THE_INDEX: 1}


def test_the_lookups_come_in_day_then_ticker_order():
    listed = _listed(
        ("BBB", 2, date(2018, 1, 5), date(2019, 1, 5)),
        ("AAA", 1, date(2018, 1, 5), date(2017, 1, 5)),
    )
    found = candidate_lookups(listed, {}, {}, end=END)
    assert _keys(found) == [
        ("2017-01-05", "AAA"),
        ("2018-01-05", "AAA"),
        ("2018-01-05", "BBB"),
        ("2019-01-05", "BBB"),
    ]


def test_no_list_no_tickers_and_no_index_is_no_lookup():
    assert candidate_lookups(_listed(), {}, {}, end=END) == []
    assert by_source([]) == {FROM_THE_LIST: 0, FROM_TODAY: 0, FROM_THE_INDEX: 0}


# --------------------------------------------------------------------- the requests


def _lookup(symbol: str, day: date) -> BarLookup:
    return BarLookup(symbol=symbol, asof=day, sources=[FROM_THE_LIST], ciks=[1])


def test_the_lookups_of_securities_are_each_once_by_day_then_ticker_and_name_no_company():
    given = [
        ("SSS", date(2019, 12, 31)),
        ("KKK", date(2019, 7, 10)),
        ("AAA", date(2019, 12, 31)),
        ("KKK", date(2019, 7, 10)),
    ]

    lookups = securities_lookups(iter(given))

    assert [(lookup.symbol, lookup.asof) for lookup in lookups] == [
        ("KKK", date(2019, 7, 10)),
        ("AAA", date(2019, 12, 31)),
        ("SSS", date(2019, 12, 31)),
    ]
    assert all(lookup.sources == [FROM_SECURITIES] and lookup.ciks == [] for lookup in lookups)
    assert securities_lookups([]) == []
    # Counted under their own name beside the three the first pull reads.
    assert by_source(lookups)[FROM_SECURITIES] == 3


def test_the_tickers_of_one_day_go_together_and_two_days_never_share_a_request():
    lookups = [
        _lookup("BBB", date(2018, 1, 5)),
        _lookup("AAA", date(2018, 1, 5)),
        _lookup("AAA", date(2019, 1, 5)),
    ]
    parts = plan_parts(lookups, 50)
    assert [(part.name, part.asof, part.symbols) for part in parts] == [
        ("lookups-2018-01-05-000", date(2018, 1, 5), ["AAA", "BBB"]),
        ("lookups-2019-01-05-000", date(2019, 1, 5), ["AAA"]),
    ]


def test_a_day_of_more_tickers_than_a_request_holds_is_several_parts():
    day = date(2026, 5, 15)
    lookups = [_lookup(symbol, day) for symbol in ["EEE", "AAA", "CCC", "BBB", "DDD"]]
    parts = plan_parts(lookups, 2)
    assert [(part.name, part.symbols) for part in parts] == [
        ("lookups-2026-05-15-000", ["AAA", "BBB"]),
        ("lookups-2026-05-15-001", ["CCC", "DDD"]),
        ("lookups-2026-05-15-002", ["EEE"]),
    ]
    # Every lookup is in exactly one part.
    assert sorted(symbol for part in parts for symbol in part.symbols) == sorted(
        lookup.symbol for lookup in lookups
    )


def test_a_request_holds_at_least_one_ticker():
    with pytest.raises(ValueError, match="at least 1"):
        plan_parts([], 0)
    assert plan_parts([], 5) == []
