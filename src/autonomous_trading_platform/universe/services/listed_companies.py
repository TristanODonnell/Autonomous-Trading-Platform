"""The companies that filed a report with the SEC, read by ticker: the wider bench's names.

A list of companies by date has to hold the ones that died (direction board, P5). The
data plan serves a dead company's bars to whoever knows its ticker, and does not name
it. The SEC does: each quarter it publishes the list of the reports filed with it (its
"financial statement data sets"), and a row names the company, its number (CIK), its
size class, its industry, the form, the day it was filed and the data file that came
with the report. A company names that file by its ticker, by custom
(``aet-20171231.xml``).

What is read here, and nothing more:

- **A report** is an annual or a quarterly one: forms 10-K, 10-Q, 20-F and 40-F, the
  transition reports 10-KT and 10-QT, and the amendments of each. A registration (S-1) is
  not: the company may not be listed yet.
- **A ticker** is the letters a data file's name starts with, one to six of them, before
  a dash or an underscore. It is a custom and not a rule. What comes out is a name to ask
  bars for, and the bars decide: the wider daily history keeps a name only when bars come
  back for it as of a day it filed.
- **A row of the list** is a ticker and a company: the first and the last day the company
  filed a report under that ticker, how many, and the company's name, industry and size
  class as its last such report gave them. A company that changes its ticker has a row
  for each; a ticker that passes to another company has a row for each.
- **The company's own days.** A filing agent may name a data file by a job number, and
  more of them do each year, so the reports under a ticker can stop while the company
  goes on filing. A row therefore also holds the first and the last day its company filed
  any report, whatever the data file was named.
- **Nothing from the holdout.** A report filed on the day given as ``before`` or later is
  left out and counted.

Pure functions: text in, a table and counts out. No request, no file, no clock.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from datetime import date
from typing import Any

import pandas as pd

# The forms that count as a report, an amendment ("10-K/A") being read as its form.
REPORT_FORMS = frozenset({"10-K", "10-KT", "10-Q", "10-QT", "20-F", "40-F"})
# The table's columns, in its order.
COLUMNS = [
    "symbol",
    "cik",
    "first_filed",
    "last_filed",
    "filings",
    "company_first_filed",
    "company_last_filed",
    "name",
    "sic",
    "size_class",
]
# Tickers named in a report's list of examples, at most.
NAMED_AT_MOST = 60

_QUARTER = re.compile(r"^(20\d{2})q([1-4])$")
_TICKER = re.compile(r"^([A-Za-z]{1,6})[-_]")
_PLAIN = re.compile(r"^[A-Z]{1,6}$")
# The columns of the SEC's list that are read: the filing's own number, the company's
# number, name and industry, its size class, the form, the day filed, the data file.
_FIELDS = ("adsh", "cik", "name", "sic", "afs", "form", "filed", "instance")
_NOT_GIVEN = "not given"


def _quarter_number(quarter: str) -> int:
    found = _QUARTER.match(str(quarter or ""))
    if found is None:
        raise ValueError(f"a quarter is written like 2018q1, got {quarter!r}")
    return int(found.group(1)) * 4 + int(found.group(2)) - 1


def quarters_between(first: str, last: str) -> list[str]:
    """Every quarter from ``first`` to ``last``, both included, oldest first."""
    start, end = _quarter_number(first), _quarter_number(last)
    if end < start:
        raise ValueError(f"the last quarter ({last}) is before the first ({first})")
    return [f"{number // 4}q{number % 4 + 1}" for number in range(start, end + 1)]


def quarter_first_day(quarter: str) -> date:
    number = _quarter_number(quarter)
    return date(number // 4, 3 * (number % 4) + 1, 1)


def ticker_of(instance: object) -> str | None:
    """The ticker a data file is named by, in capitals; None when its name does not start
    with one to six letters and a dash or an underscore."""
    found = _TICKER.match(str(instance or "").strip())
    return found.group(1).upper() if found else None


def is_report(form: object) -> bool:
    """An annual or quarterly report, or an amendment of one."""
    return str(form or "").split("/")[0].strip().upper() in REPORT_FORMS


def _plain(values: Iterable[object]) -> pd.Series:
    """A column that keeps what it is given: a missing value stays ``None`` and a day
    stays a day, where the library would turn them into its own kinds."""
    return pd.Series(list(values), dtype=object)


def read_quarter(text: str) -> pd.DataFrame:
    """One quarter's list as the SEC publishes it: a row a filing, with the columns read,
    the day it was filed as a date, the ticker its data file is named by (or none) and
    whether it is a report.

    Raises ValueError when the text is not the list it was: not a table, a row with more
    or fewer fields than the header, or a column that is read is not in it.
    """
    # Fields are parted by tabs and by nothing else: a quotation mark is a part of a
    # name. Split by hand, so a row that does not fit the header is refused, not guessed at.
    lines = [line.rstrip("\r") for line in text.split("\n")]
    header = lines[0].split("\t")
    rows = [line.split("\t") for line in lines[1:] if line]
    if len(header) < 2 or any(len(row) != len(header) for row in rows):
        raise ValueError("the quarter's list is not a table of filings")
    missing = [name for name in _FIELDS if name not in header]
    if missing:
        raise ValueError(f"the quarter's list lacks column(s) {missing}")
    frame = pd.DataFrame(rows, columns=header, dtype=object)[list(_FIELDS)].copy()
    frame["filed"] = pd.to_datetime(frame["filed"], format="%Y%m%d", errors="coerce")
    frame["cik"] = pd.to_numeric(frame["cik"], errors="coerce")
    # A row without a day or a company number cannot be placed: not read.
    frame = frame.dropna(subset=["filed", "cik"]).reset_index(drop=True)
    frame["filed"] = _plain(frame["filed"].dt.date)
    frame["cik"] = frame["cik"].astype("int64")
    frame["symbol"] = _plain(ticker_of(value) for value in frame["instance"])
    # Typed here: with no row, a column of no values would not be read as true or false.
    frame["report"] = pd.Series([is_report(value) for value in frame["form"]], dtype=bool)
    return frame


def _empty() -> pd.DataFrame:
    return pd.DataFrame({name: pd.Series(dtype="object") for name in COLUMNS})


def _rows(filings: pd.DataFrame, reports: pd.DataFrame) -> pd.DataFrame:
    """One row a ticker and a company, from the kept reports; ``reports`` are every
    report of the same days, named by a ticker or not, for each company's own days."""
    if filings.empty:
        return _empty()
    # A filing is one row whatever quarter's list repeats it. Within a ticker and a
    # company the last row is the last report filed (the filing's number breaks a tie).
    ordered = filings.drop_duplicates("adsh").sort_values(
        ["symbol", "cik", "filed", "adsh"], ignore_index=True
    )
    grouped = ordered.groupby(["symbol", "cik"], sort=True)
    table = grouped.agg(
        first_filed=("filed", "min"),
        last_filed=("filed", "max"),
        filings=("adsh", "count"),
        name=("name", "last"),
        sic=("sic", "last"),
        size_class=("afs", "last"),
    ).reset_index()
    for column in ("sic", "size_class"):
        table[column] = _plain(str(value).strip() or None for value in table[column])
    table["name"] = _plain(str(value).strip() for value in table["name"])
    table["filings"] = table["filings"].astype("int64")
    days = reports.drop_duplicates("adsh").groupby("cik")["filed"].agg(["min", "max"])
    first, last = days["min"].to_dict(), days["max"].to_dict()
    table["company_first_filed"] = _plain(first[cik] for cik in table["cik"])
    table["company_last_filed"] = _plain(last[cik] for cik in table["cik"])
    return table[COLUMNS]


def read_listed_companies(
    quarters: Mapping[str, str], *, before: date
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The list of companies by ticker from the quarters' lists, and what was counted.

    ``quarters``: the SEC's list of a quarter's filings, as text, by quarter ("2018q1").
    ``before``: the holdout's first day; a report filed that day or later is left out.

    Returns the table (``COLUMNS``, in ticker then company order) and the fields of a
    ``ListedCompaniesReport`` except the grade against an index (``grade_by_year``).
    Raises ValueError when a quarter's text is not the list it was.
    """
    counted: list[dict[str, Any]] = []
    kept_frames: list[pd.DataFrame] = []
    report_frames: list[pd.DataFrame] = []
    dropped = 0
    for quarter in sorted(quarters, key=_quarter_number):
        try:
            frame = read_quarter(quarters[quarter])
        except ValueError as exc:
            raise ValueError(f"{quarter}: {exc}") from None
        reports = frame.loc[frame["report"]]
        named = reports.loc[reports["symbol"].notna()]
        in_time = reports.loc[[day < before for day in reports["filed"]]]
        kept = in_time.loc[in_time["symbol"].notna()]
        dropped += len(named) - len(kept)
        counted.append(
            {
                "quarter": quarter,
                "filings": len(frame),
                "reports": len(reports),
                "named": len(named),
                "kept": len(kept),
                "companies": int(kept["cik"].nunique()),
            }
        )
        kept_frames.append(kept)
        report_frames.append(in_time[["adsh", "cik", "filed"]])
    filings = pd.concat(kept_frames, ignore_index=True) if kept_frames else pd.DataFrame()
    reports = pd.concat(report_frames, ignore_index=True) if report_frames else pd.DataFrame()
    table = _rows(filings, reports)

    per_ticker = table.groupby("symbol")["cik"].nunique() if len(table) else pd.Series(dtype=int)
    per_company = table.groupby("cik")["symbol"].nunique() if len(table) else pd.Series(dtype=int)
    shared = sorted(per_ticker[per_ticker > 1].index)
    # A company's size class is that of its last report, whichever ticker it was under.
    last_rows = (
        table.sort_values(["cik", "last_filed", "symbol"]).groupby("cik").tail(1)
        if len(table)
        else table
    )
    sizes = last_rows["size_class"].fillna(_NOT_GIVEN).value_counts()
    report = {
        "quarters": counted,
        "rows": len(table),
        "tickers": int(table["symbol"].nunique()),
        "companies": int(table["cik"].nunique()),
        "first_filed": min(table["first_filed"]) if len(table) else None,
        "last_filed": max(table["last_filed"]) if len(table) else None,
        "tickers_of_two_companies": len(shared),
        "tickers_of_two_companies_named": shared[:NAMED_AT_MOST],
        "companies_with_two_tickers": int((per_company > 1).sum()),
        "by_size_class": {str(key): int(value) for key, value in sorted(sizes.items())},
        "dropped_in_the_holdout": int(dropped),
    }
    return table, report


def grade_by_year(
    table: pd.DataFrame, members_as_of: Callable[[date], Iterable[str]]
) -> list[dict[str, Any]]:
    """How many of an index's members the list names, year by year.

    For each calendar year the list reaches: the members on the middle day of the year
    (moved inside the list's own days), those with a plain ticker, and how many of them
    the list names. A member is **named** when the list holds its ticker in a row whose
    company's days, from its first report to its last, reach into that year; it is named
    **in the year** when the reports under the ticker themselves do. A member with a
    share-class ticker (BRK.B) cannot be named by a data file and is not counted either
    way.
    """
    if table.empty:
        return []
    first, last = min(table["first_filed"]), max(table["last_filed"])
    own: dict[str, list[tuple[date, date]]] = {}
    company: dict[str, list[tuple[date, date]]] = {}
    for symbol, start, end, company_start, company_end in zip(
        table["symbol"],
        table["first_filed"],
        table["last_filed"],
        table["company_first_filed"],
        table["company_last_filed"],
        strict=True,
    ):
        own.setdefault(str(symbol), []).append((start, end))
        company.setdefault(str(symbol), []).append((company_start, company_end))
    graded = []
    for year in range(first.year, last.year + 1):
        day = min(max(date(year, 6, 30), first), last)
        members = sorted({str(t) for t in members_as_of(day) if _PLAIN.match(str(t))})
        missing = [t for t in members if not _reaches(company.get(t, []), year)]
        graded.append(
            {
                "year": year,
                "day": day,
                "members": len(members),
                "named": len(members) - len(missing),
                "named_in_the_year": sum(1 for t in members if _reaches(own.get(t, []), year)),
                "not_named": missing[:NAMED_AT_MOST],
            }
        )
    return graded


def _reaches(spans: list[tuple[date, date]], year: int) -> bool:
    """Whether one of the spans, each a first and a last day, has a day in the year."""
    return any(start <= date(year, 12, 31) and end >= date(year, 1, 1) for start, end in spans)
