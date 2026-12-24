"""Fixed lists of names: Lane 1's six funds, what a list refuses, finding a list by its
name, and a list as a membership in which every name is a member on every day."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from autonomous_trading_platform.application.services.daily_history_service import lookup_days
from autonomous_trading_platform.universe.services.index_constituents_service import (
    load_sp500_constituents,
)
from autonomous_trading_platform.universe.services.name_lists import (
    ALWAYS,
    FABER_FUNDS,
    NAME_LISTS,
    NameList,
    name_list,
    name_list_constituents,
)

FIRST = date(2023, 3, 1)
END = date(2023, 3, 31)
# Out of order on purpose: a membership answers with the names sorted.
UNSORTED = NameList(name="testlist", symbols=("ZZZ", "AAA", "MMM"), said="three made-up names")


def test_the_faber_list_is_the_six_funds_that_were_decided():
    assert FABER_FUNDS.name == "faber_funds"
    assert FABER_FUNDS.symbols == ("SPY", "EFA", "IEF", "DBC", "VNQ", "BIL")


@pytest.mark.parametrize(
    ("name", "symbols", "said", "refusal"),
    [
        ("", ("AAA",), "a line", "has a name and a line"),
        ("testlist", ("AAA",), "", "has a name and a line"),
        ("testlist", (), "a line", "has no names"),
        ("testlist", ("AAA", "BBB", "AAA"), "a line", "names a ticker twice"),
        ("testlist", ("aaa",), "a line", "'aaa' is not a ticker in capitals"),
        ("testlist", (" AAA",), "a line", "' AAA' is not a ticker in capitals"),
        ("testlist", ("AAA ",), "a line", "'AAA ' is not a ticker in capitals"),
        ("testlist", ("AAA", ""), "a line", "'' is not a ticker in capitals"),
    ],
)
def test_a_list_that_is_not_well_formed_is_refused(
    name: str, symbols: tuple[str, ...], said: str, refusal: str
):
    with pytest.raises(ValueError, match=refusal):
        NameList(name=name, symbols=symbols, said=said)


def test_a_list_is_found_by_its_name():
    assert name_list("faber_funds") is FABER_FUNDS


def test_a_name_no_list_has_is_an_error_that_says_which_lists_exist():
    with pytest.raises(ValueError, match="no list of names is called 'nope'") as refused:
        name_list("nope")
    assert f"the lists are: {', '.join(sorted(NAME_LISTS))}" in str(refused.value)
    assert "faber_funds" in str(refused.value)


@pytest.mark.parametrize("day", [date(1950, 1, 3), ALWAYS, date(2026, 5, 15)])
def test_every_name_of_a_list_is_a_member_on_every_day(day: date):
    constituents = name_list_constituents(UNSORTED)
    assert constituents.index_name == "testlist"
    assert constituents.members_as_of(day) == ["AAA", "MMM", "ZZZ"]


def test_each_name_has_one_spell_that_never_ends_and_is_looked_up_on_the_last_day():
    spells = name_list_constituents(UNSORTED).spells_between(FIRST, END)
    assert sorted(spells) == ["AAA", "MMM", "ZZZ"]
    for symbol, found in spells.items():
        assert [(s.symbol, s.start, s.end) for s in found] == [(symbol, ALWAYS, None)]
    assert lookup_days(spells, END) == {"AAA": END, "MMM": END, "ZZZ": END}


def test_the_first_day_of_a_list_fits_a_column_of_nanosecond_timestamps():
    """Why ``ALWAYS`` is a plain early date and not the earliest there is: pandas' usual
    column of timestamps holds no day before 1677, and a reader may make one."""
    column = pd.Series([ALWAYS]).astype("datetime64[ns]")
    assert column.iloc[0] == pd.Timestamp(ALWAYS)


def test_no_list_carries_the_name_of_the_bundled_index():
    """A daily history finds its last build by this name."""
    assert load_sp500_constituents().index_name not in NAME_LISTS
