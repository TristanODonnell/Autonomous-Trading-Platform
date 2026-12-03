"""The companies that filed a report with the SEC, read by ticker from its quarterly lists
of filings. Pure functions: the lists here are made up, a few rows each."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from autonomous_trading_platform.universe.services.listed_companies import (
    COLUMNS,
    grade_by_year,
    is_report,
    quarter_first_day,
    quarters_between,
    read_listed_companies,
    read_quarter,
    ticker_of,
)

HOLDOUT = date(2026, 5, 18)
# The columns that are read, and one that is not, in the order the SEC writes them.
HEADER = "adsh\tcik\tname\tsic\tcountryba\tafs\tform\tfiled\tinstance"


def _row(
    adsh: str,
    cik: int | str,
    name: str,
    form: str,
    filed: str,
    instance: str,
    *,
    sic: str = "2834",
    afs: str = "1-LAF",
) -> str:
    return "\t".join([adsh, str(cik), name, sic, "US", afs, form, filed, instance])


def _list(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


def _read(quarters: dict[str, str], before: date = HOLDOUT):
    return read_listed_companies(quarters, before=before)


def _rows_of(table: pd.DataFrame) -> list[tuple]:
    return [tuple(row) for row in table.itertuples(index=False, name=None)]


# --------------------------------------------------------------------- quarters


def test_quarters_run_from_the_first_to_the_last_across_a_year_end():
    assert quarters_between("2015q3", "2016q2") == ["2015q3", "2015q4", "2016q1", "2016q2"]
    assert quarters_between("2018q1", "2018q1") == ["2018q1"]
    assert len(quarters_between("2015q1", "2026q2")) == 46


@pytest.mark.parametrize("written", ["2015Q3", "2015q5", "2015q0", "15q1", "", "2015", "1999q1"])
def test_a_quarter_written_another_way_is_refused(written: str):
    with pytest.raises(ValueError, match="a quarter is written like 2018q1"):
        quarters_between(written, "2016q1")
    with pytest.raises(ValueError, match="a quarter is written like 2018q1"):
        quarter_first_day(written)


def test_a_last_quarter_before_the_first_is_refused():
    with pytest.raises(ValueError, match=r"the last quarter \(2015q4\) is before the first"):
        quarters_between("2016q1", "2015q4")


def test_a_quarter_starts_on_the_first_day_of_its_first_month():
    assert quarter_first_day("2018q1") == date(2018, 1, 1)
    assert quarter_first_day("2026q2") == date(2026, 4, 1)
    assert quarter_first_day("2026q3") == date(2026, 7, 1)
    assert quarter_first_day("2015q4") == date(2015, 10, 1)


# --------------------------------------------------------------------- one filing


@pytest.mark.parametrize(
    ("instance", "ticker"),
    [
        ("aet-20171231.xml", "AET"),
        ("aapl-20200926_htm.xml", "AAPL"),
        ("BRK_20171231.xml", "BRK"),
        ("  f-20171231.xml ", "F"),
        ("abcdef-20171231.xml", "ABCDEF"),
        # Seven letters are not a ticker.
        ("abcdefg-20171231.xml", None),
        # What a filing agent names a file by: letters, then a number.
        ("d123456d10k_htm.xml", None),
        ("f10k2020_acme.htm", None),
        ("a1-20171231.xml", None),
        ("-20171231.xml", None),
        ("", None),
        (None, None),
    ],
)
def test_a_ticker_is_the_letters_a_data_file_is_named_by(instance: object, ticker: str | None):
    assert ticker_of(instance) == ticker


@pytest.mark.parametrize("form", ["10-K", "10-K/A", "10-Q", "10-Q/A", "10-KT", "10-QT", "20-F"])
def test_an_annual_or_quarterly_form_is_a_report_and_so_is_its_amendment(form: str):
    assert is_report(form) and is_report(form.lower()) and is_report(f" {form} ")


@pytest.mark.parametrize("form", ["S-1", "S-1/A", "8-K", "10-12G", "424B4", "", None])
def test_another_form_is_not_a_report(form: object):
    assert not is_report(form)


# --------------------------------------------------------------------- one quarter


def test_a_quarters_list_is_read_a_row_a_filing():
    frame = read_quarter(
        _list(
            _row("0001-18-000001", 1122304, "AETNA INC /PA/", "10-K", "20180223", "aet-2017.xml"),
            # Quotation marks in a name are a part of it and not the end of a field.
            _row("0001-18-000002", 77, 'ACME "HOLDINGS" INC', "S-1", "20180301", "d1_s1.xml"),
        )
    )
    assert list(frame.columns) == [
        "adsh",
        "cik",
        "name",
        "sic",
        "afs",
        "form",
        "filed",
        "instance",
        "symbol",
        "report",
    ]
    assert frame["cik"].tolist() == [1122304, 77] and str(frame["cik"].dtype) == "int64"
    assert frame["filed"].tolist() == [date(2018, 2, 23), date(2018, 3, 1)]
    assert frame["symbol"].tolist() == ["AET", None]
    assert frame["report"].tolist() == [True, False]
    assert frame["name"].tolist() == ["AETNA INC /PA/", 'ACME "HOLDINGS" INC']


def test_a_row_without_a_day_or_a_company_number_is_not_read():
    frame = read_quarter(
        _list(
            _row("a-1", 1, "ONE", "10-K", "20180223", "one-2017.xml"),
            _row("a-2", 2, "TWO", "10-K", "not a day", "two-2017.xml"),
            _row("a-3", "", "THREE", "10-K", "20180223", "thr-2017.xml"),
            _row("a-4", 4, "FOUR", "10-K", "20181340", "four-2017.xml"),
        )
    )
    assert frame["adsh"].tolist() == ["a-1"]


def test_a_text_that_is_not_the_secs_list_is_refused():
    with pytest.raises(ValueError, match="not a table of filings"):
        read_quarter("")
    # A row with a field more than the header has.
    with pytest.raises(ValueError, match="not a table of filings"):
        read_quarter(_list(_row("a-1", 1, "ONE", "10-K", "20180223", "one-2017.xml") + "\textra"))
    with pytest.raises(ValueError, match=r"lacks column\(s\) \['afs', 'instance'\]"):
        read_quarter("adsh\tcik\tname\tsic\tform\tfiled\na-1\t1\tONE\t2834\t10-K\t20180223\n")


# --------------------------------------------------------------------- the list


def test_a_row_is_a_ticker_and_a_company_with_its_first_and_last_report():
    table, report = _read(
        {
            "2018q1": _list(
                _row("a-1", 10, "AETNA INC", "10-K", "20180223", "aet-2017.xml", afs="2-ACC"),
                # Not reports: a registration, and a current report.
                _row("a-2", 10, "AETNA INC", "S-1", "20180105", "aet-s1.xml"),
                _row("a-3", 10, "AETNA INC", "8-K", "20180110", "aet-8k.xml"),
                # A report whose data file is not named by a ticker.
                _row("a-4", 20, "NO NAME CO", "10-Q", "20180212", "d55_10q.xml"),
            ),
            "2018q2": _list(
                _row(
                    "a-5",
                    10,
                    "AETNA INC /PA/",
                    "10-Q",
                    "20180503",
                    "aet-2018.xml",
                    sic="6324",
                ),
            ),
        }
    )
    assert list(table.columns) == COLUMNS
    # The name, the industry and the size class are the last report's.
    first, last = date(2018, 2, 23), date(2018, 5, 3)
    assert _rows_of(table) == [
        ("AET", 10, first, last, 2, first, last, "AETNA INC /PA/", "6324", "1-LAF")
    ]
    assert report["quarters"] == [
        {"quarter": "2018q1", "filings": 4, "reports": 2, "named": 1, "kept": 1, "companies": 1},
        {"quarter": "2018q2", "filings": 1, "reports": 1, "named": 1, "kept": 1, "companies": 1},
    ]
    assert (report["rows"], report["tickers"], report["companies"]) == (1, 1, 1)
    assert (report["first_filed"], report["last_filed"]) == (date(2018, 2, 23), date(2018, 5, 3))
    assert report["by_size_class"] == {"1-LAF": 1}


def test_quarters_are_read_oldest_first_whatever_order_they_are_given_in():
    one = _list(_row("a-1", 10, "OLD NAME", "10-K", "20180223", "abc-2017.xml"))
    two = _list(_row("a-2", 10, "NEW NAME", "10-K", "20190222", "abc-2018.xml"))
    table, report = _read({"2019q1": two, "2018q1": one})
    assert [quarter["quarter"] for quarter in report["quarters"]] == ["2018q1", "2019q1"]
    assert table["name"].tolist() == ["NEW NAME"] and table["filings"].tolist() == [2]


def test_a_filing_two_quarters_list_is_counted_once():
    same = _row("a-1", 10, "ONE CO", "10-K", "20180330", "one-2017.xml")
    table, _ = _read({"2018q1": _list(same), "2018q2": _list(same)})
    assert table["filings"].tolist() == [1]


def test_a_changed_ticker_and_a_ticker_passed_on_have_a_row_each():
    table, report = _read(
        {
            "2018q1": _list(
                _row("a-1", 5, "FIVE CO", "10-K", "20180201", "old-2017.xml"),
                _row("a-2", 6, "SIX CO", "10-K", "20180202", "zzz-2017.xml"),
            ),
            "2019q1": _list(
                _row("a-3", 5, "FIVE CO", "10-K", "20190201", "new-2018.xml"),
                _row("a-4", 7, "SEVEN CO", "10-K", "20190204", "zzz-2018.xml"),
            ),
        }
    )
    assert [(row[0], row[1]) for row in _rows_of(table)] == [
        ("NEW", 5),
        ("OLD", 5),
        ("ZZZ", 6),
        ("ZZZ", 7),
    ]
    assert (report["rows"], report["tickers"], report["companies"]) == (4, 3, 3)
    assert report["tickers_of_two_companies"] == 1
    assert report["tickers_of_two_companies_named"] == ["ZZZ"]
    assert report["companies_with_two_tickers"] == 1


def test_a_report_filed_in_the_holdout_is_left_out_and_counted():
    table, report = _read(
        {
            "2026q2": _list(
                _row("a-1", 1, "ONE CO", "10-Q", "20260515", "one-2026.xml"),
                _row("a-2", 2, "TWO CO", "10-Q", "20260518", "two-2026.xml"),
                _row("a-3", 1, "ONE CO", "10-Q/A", "20260601", "one-2026a.xml"),
                # Not a report: not counted as left out either.
                _row("a-4", 3, "THREE CO", "8-K", "20260602", "thr-8k.xml"),
            )
        }
    )
    day = date(2026, 5, 15)
    assert _rows_of(table) == [("ONE", 1, day, day, 1, day, day, "ONE CO", "2834", "1-LAF")]
    assert report["dropped_in_the_holdout"] == 2
    assert report["quarters"][0] == {
        "quarter": "2026q2",
        "filings": 4,
        "reports": 3,
        "named": 3,
        "kept": 1,
        "companies": 1,
    }
    assert max(table["last_filed"]) < HOLDOUT


def test_a_row_holds_its_companys_own_days_whatever_its_data_files_were_named():
    agent_named = "d77_10k.xml"
    table, _ = _read(
        {
            "2017q1": _list(
                _row("a-0", 10, "TEN CO", "10-K", "20170224", agent_named),
                _row("a-9", 11, "ELEVEN CO", "10-K", "20170301", "elv-2016.xml"),
            ),
            "2018q1": _list(_row("a-1", 10, "TEN CO", "10-K", "20180223", "ten-2017.xml")),
            "2019q1": _list(
                _row("a-2", 10, "TEN CO", "10-K", "20190222", agent_named),
                # Not a report: not a day of the company's.
                _row("a-3", 10, "TEN CO", "8-K", "20190301", "ten-8k.xml"),
            ),
            # In the holdout: not a day of the company's either.
            "2026q2": _list(_row("a-4", 10, "TEN CO", "10-Q", "20260520", agent_named)),
        }
    )
    rows = {row[0]: row for row in _rows_of(table)}
    # One report under the ticker, between two the filing agent named.
    assert rows["TEN"][2:7] == (
        date(2018, 2, 23),
        date(2018, 2, 23),
        1,
        date(2017, 2, 24),
        date(2019, 2, 22),
    )
    assert rows["ELV"][5:7] == (date(2017, 3, 1), date(2017, 3, 1))


def test_companies_are_counted_by_the_size_class_of_their_last_report():
    _, report = _read(
        {
            "2018q1": _list(
                _row("a-1", 5, "FIVE CO", "10-K", "20180201", "old-2017.xml", afs="5-SML"),
                _row("a-2", 6, "SIX CO", "10-K", "20180202", "six-2017.xml", afs=""),
                _row("a-3", 7, "SEVEN CO", "10-K", "20180205", "sev-2017.xml", afs="1-LAF"),
            ),
            "2019q1": _list(
                # Under another ticker by then, and larger: counted once, as it last was.
                _row("a-4", 5, "FIVE CO", "10-K", "20190201", "new-2018.xml", afs="2-ACC"),
            ),
        }
    )
    assert report["by_size_class"] == {"1-LAF": 1, "2-ACC": 1, "not given": 1}


def test_an_industry_or_a_size_class_left_blank_is_no_value():
    table, _ = _read(
        {
            "2018q1": _list(
                _row("a-1", 6, "SIX CO", "10-K", "20180202", "six-17.xml", sic="", afs=" ")
            )
        }
    )
    assert table["sic"].tolist() == [None] and table["size_class"].tolist() == [None]


def test_quarters_with_no_named_report_give_an_empty_list():
    table, report = _read({"2018q1": _list(_row("a-1", 1, "ONE", "S-1", "20180223", "one.xml"))})
    assert table.empty and list(table.columns) == COLUMNS
    assert (report["rows"], report["tickers"], report["companies"]) == (0, 0, 0)
    assert (report["first_filed"], report["last_filed"]) == (None, None)
    assert report["by_size_class"] == {} and report["tickers_of_two_companies_named"] == []
    nothing, counted = _read({})
    assert nothing.empty and counted["quarters"] == []
    # A quarter with its header and no filing under it.
    bare, of_bare = _read({"2018q1": _list()})
    assert bare.empty and list(bare.columns) == COLUMNS
    assert of_bare["quarters"] == [
        {"quarter": "2018q1", "filings": 0, "reports": 0, "named": 0, "kept": 0, "companies": 0}
    ]


def test_a_quarter_that_is_not_the_list_it_was_is_named_in_the_refusal():
    good = _list(_row("a-1", 1, "ONE", "10-K", "20180223", "one-2017.xml"))
    with pytest.raises(ValueError, match=r"^2018q2: the quarter's list lacks column"):
        _read({"2018q1": good, "2018q2": "what\tis\tthis\n1\t2\t3\n"})


# --------------------------------------------------------------------- the grade


def _table(rows: list[tuple]) -> pd.DataFrame:
    """A row is a ticker, a company and the first and last day under the ticker; the
    company's own first and last day follow where they are other days."""
    return pd.DataFrame(
        {
            "symbol": [row[0] for row in rows],
            "cik": [row[1] for row in rows],
            "first_filed": [row[2] for row in rows],
            "last_filed": [row[3] for row in rows],
            "filings": [1 for _ in rows],
            "company_first_filed": [row[4] if len(row) > 4 else row[2] for row in rows],
            "company_last_filed": [row[5] if len(row) > 4 else row[3] for row in rows],
            "name": [f"{row[0]} CO" for row in rows],
            "sic": [None for _ in rows],
            "size_class": [None for _ in rows],
        }
    )[COLUMNS]


def test_the_grade_counts_the_members_named_with_a_report_in_the_year():
    table = _table(
        [
            ("AAA", 1, date(2017, 8, 1), date(2019, 3, 1)),
            ("BBB", 2, date(2018, 2, 1), date(2018, 11, 1)),
            # The same ticker again under another company, years apart.
            ("BBB", 9, date(2012, 2, 1), date(2012, 11, 1)),
        ]
    )
    asked: list[date] = []

    def members_as_of(day: date) -> list[str]:
        asked.append(day)
        # A share-class ticker cannot name a data file: counted neither way.
        return ["BBB", "AAA", "CCC", "BRK.B"]

    graded = grade_by_year(table, members_as_of)
    by_year = {year["year"]: year for year in graded}
    assert sorted(by_year) == list(range(2012, 2020))
    assert by_year[2017] == {
        "year": 2017,
        "day": date(2017, 6, 30),
        "members": 3,
        "named": 1,
        "named_in_the_year": 1,
        "not_named": ["BBB", "CCC"],
    }
    assert (by_year[2018]["named"], by_year[2018]["not_named"]) == (2, ["CCC"])
    # Two rows of a ticker do not cover the years between them.
    assert by_year[2015]["not_named"] == ["AAA", "BBB", "CCC"]
    # The middle of the year, moved inside the list's own days at each end.
    assert by_year[2012]["day"] == date(2012, 6, 30)
    assert by_year[2019]["day"] == date(2019, 3, 1) and by_year[2019]["named"] == 1
    assert asked == [year["day"] for year in graded]


def test_a_member_is_named_while_its_company_files_whatever_its_files_are_named():
    table = _table(
        [
            # Under the ticker to early 2018; the company filed on, under other file names.
            ("AAA", 1, date(2017, 8, 1), date(2018, 3, 1), date(2016, 8, 1), date(2020, 3, 1)),
            ("ZZZ", 2, date(2021, 1, 5), date(2021, 6, 1)),
        ]
    )
    graded = {year["year"]: year for year in grade_by_year(table, lambda day: ["AAA"])}
    # The years are the list's own: from the first report under a ticker to the last.
    assert sorted(graded) == [2017, 2018, 2019, 2020, 2021]
    assert [(graded[y]["named"], graded[y]["named_in_the_year"]) for y in sorted(graded)] == [
        (1, 1),
        (1, 1),
        (1, 0),
        (1, 0),
        (0, 0),
    ]
    assert graded[2020]["not_named"] == [] and graded[2021]["not_named"] == ["AAA"]


def test_the_grade_takes_its_day_inside_a_list_that_starts_late_in_a_year():
    table = _table([("AAA", 1, date(2017, 8, 1), date(2017, 11, 1))])
    (only,) = grade_by_year(table, lambda day: ["AAA"])
    assert (only["day"], only["members"], only["named"]) == (date(2017, 8, 1), 1, 1)


def test_an_empty_list_has_no_grade():
    assert grade_by_year(_table([]), lambda day: ["AAA"]) == []
