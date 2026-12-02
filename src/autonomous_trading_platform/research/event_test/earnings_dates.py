"""Results announcements of a daily history, read from the SEC's public filing lists.

The earnings month (direction board, idea 6; Lamont and Frazzini, 2007) needs the day
each company announced its results, year after year. The price provider serves no such
dates. The SEC does: a company that announces results files a form 8-K under item 2.02,
"Results of Operations and Financial Condition", and the SEC's list of a company's
filings holds each one with the time it was accepted.

- **An announcement** is a form 8-K whose items hold 2.02. Not an amended one (8-K/A),
  and nothing is paired with a quarterly report: a filing is read by what it says of
  itself on the day it came, so no later filing decides what an earlier one was.
- **The session** of an announcement is the first one the news could be traded on: the
  day it was accepted, New York time, or the next session when it was accepted at the
  close or after it, or on a day that is not a session. Measured on the index, 2016 to
  2026: 45% are accepted after the close. A session that closes early is read as one
  that closes at four; no month's turn hangs on it.
- **One row a ticker a session.** Two such filings on one session are one announcement
  (``filings`` says how many).

**Whose filings.** A daily history names a company by the ticker it had on a day it was
an index member; the SEC keeps filings by company, and its list of tickers is of today.
A ticker is given a company when that list holds it and the company had filed something
by the day the history looked the ticker up on. Where it had not, the ticker has since
passed to another company, and no date is read for it. Left out, and counted:

- a ticker the list does not hold. A company that was bought, or that has changed
  ticker since (measured 2026-12-02: 147 of 734 tickers, 11.6% of the index's
  member-days; 26 of them the old ticker of a company the list holds under a new one);
- the years a company filed under another number, before a change of its legal form.

So the names with dates are chosen with what is known today: the companies still listed
under the ticker they had. A name with no dates is in neither basket of a test.

A company the list wrongly gives a ticker to, and that was already filing then, is not
told apart. Its dates are another company's: the name is held on a schedule that is not
its own, which adds noise to both baskets and no edge to either.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from autonomous_trading_platform.contracts.runtime.earnings_dates import (
    CompanyFiling,
    CompanyFilings,
)

ANNOUNCEMENT_FORM = "8-K"
ANNOUNCEMENT_ITEM = "2.02"

NEW_YORK = ZoneInfo("America/New_York")
OPEN = time(9, 30)
CLOSE = time(16, 0)

BEFORE_THE_OPEN = "before_the_open"
IN_THE_SESSION = "in_the_session"
AFTER_THE_CLOSE = "after_the_close"

# A year's announcements are counted one by one up to here; more are one group.
MOST_COUNTED = 7

COLUMNS = ["symbol", "session", "cik", "accession", "accepted_at", "filings"]


def listed_as(symbol: str) -> str:
    """A ticker as the SEC's list spells it: a share class is set off by a hyphen
    (BRK.B is BRK-B there)."""
    return symbol.upper().replace(".", "-").replace("/", "-")


def is_announcement(filing: CompanyFiling) -> bool:
    return filing.form == ANNOUNCEMENT_FORM and ANNOUNCEMENT_ITEM in filing.items


def traded_on(accepted_at: datetime, days: np.ndarray) -> tuple[int, str]:
    """Where in ``days`` (the sessions in order, as numpy days) the first session falls
    that a filing accepted at ``accepted_at`` could be traded on, and when in the day it
    came. The place is ``len(days)`` when no session is left, and -1 for a filing from
    before the first."""
    if accepted_at.tzinfo is None:
        raise ValueError("a filing's time of acceptance carries its zone")
    local = accepted_at.astimezone(NEW_YORK)
    clock = local.time()
    when = BEFORE_THE_OPEN if clock < OPEN else IN_THE_SESSION if clock < CLOSE else AFTER_THE_CLOSE
    day = np.datetime64(local.date(), "D")
    if len(days) == 0 or day < days[0]:
        return -1, when
    place = int(np.searchsorted(days, day, side="left"))
    if place < len(days) and days[place] == day and when == AFTER_THE_CLOSE:
        place += 1
    return place, when


def history_tickers(history: pd.DataFrame) -> pd.DataFrame:
    """Each ticker of a daily history: its first and last bar and the day it was looked
    up on (the day that says which company the ticker meant)."""
    grouped = history.groupby("symbol", sort=True)
    return pd.DataFrame(
        {
            "symbol": list(grouped.groups),
            "first": grouped["session"].min().tolist(),
            "last": grouped["session"].max().tolist(),
            "asof": grouped["asof"].max().tolist(),
        }
    )


def _day(value: Any) -> date:
    return value.date() if isinstance(value, datetime | pd.Timestamp) else value


def match_companies(
    tickers: pd.DataFrame, listed: Mapping[str, int]
) -> tuple[dict[str, int], list[str]]:
    """The company the SEC's list gives each ticker, and the tickers it does not hold."""
    spelled = {str(ticker).upper(): int(cik) for ticker, cik in listed.items()}
    matched: dict[str, int] = {}
    missing: list[str] = []
    for symbol in tickers["symbol"]:
        cik = spelled.get(listed_as(str(symbol)))
        if cik is None:
            missing.append(str(symbol))
        else:
            matched[str(symbol)] = cik
    return matched, sorted(missing)


def _whole_years(sessions: Sequence[date]) -> list[int]:
    """The calendar years the sessions have every month of."""
    months = {(day.year, day.month) for day in sessions}
    return sorted(
        year
        for year in {year for year, _ in months}
        if all((year, month) in months for month in range(1, 13))
    )


def read_earnings_dates(
    tickers: pd.DataFrame,
    listed: Mapping[str, int],
    companies: Mapping[int, CompanyFilings],
    sessions: Sequence[date],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The announcements of a history's tickers, and what was found on the way.

    ``tickers``: ``history_tickers``. ``listed``: the SEC's list, ticker to company
    number. ``companies``: the filings of every company ``match_companies`` gives a
    ticker. ``sessions``: the history's sessions, in order.

    Returns the rows (``COLUMNS``; one a ticker a session, in ticker then session order)
    and the fields of an ``EarningsDatesReport``.
    """
    days = np.array(sessions, dtype="datetime64[D]")
    if len(days) > 1 and (np.diff(days) <= np.timedelta64(0, "D")).any():
        raise ValueError("the sessions are not in order")
    matched, missing = match_companies(tickers, listed)
    looked_up = {str(row.symbol): _day(row.asof) for row in tickers.itertuples()}
    bars = {str(row.symbol): (_day(row.first), _day(row.last)) for row in tickers.itertuples()}

    later: list[str] = []
    rows: list[tuple[str, date, int, str, datetime, int]] = []
    whens: Counter[str] = Counter()
    filings = in_window = again = 0
    for symbol in sorted(matched):
        company = companies[matched[symbol]]
        if company.first_filed is None or company.first_filed > looked_up[symbol]:
            later.append(symbol)
            continue
        # The filings of each session, earliest first.
        by_session: dict[int, list[CompanyFiling]] = {}
        for filing in company.filings:
            if not is_announcement(filing):
                continue
            filings += 1
            place, when = traded_on(filing.accepted_at, days)
            if not 0 <= place < len(days):
                continue
            in_window += 1
            whens[when] += 1
            by_session.setdefault(place, []).append(filing)
        for place in sorted(by_session):
            found = sorted(by_session[place], key=lambda filing: filing.accepted_at)
            again += len(found) - 1
            rows.append(
                (
                    symbol,
                    sessions[place],
                    company.cik,
                    found[0].accession,
                    found[0].accepted_at,
                    len(found),
                )
            )

    dates = pd.DataFrame(rows, columns=COLUMNS)
    kept = sorted(set(matched) - set(later))
    years = Counter(day.year for day in dates["session"])
    names_a_year = Counter(year for _, year in {(row[0], row[1].year) for row in rows})
    a_year = Counter((row[0], row[1].year) for row in rows)
    name_years: Counter[str] = Counter()
    for symbol in kept:
        first, last = bars[symbol]
        for year in _whole_years(sessions):
            # A year the ticker has bars through, first day to last.
            if first <= date(year, 1, 7) and last >= date(year, 12, 24):
                count = a_year.get((symbol, year), 0)
                name_years[str(count) if count < MOST_COUNTED else f"{MOST_COUNTED}+"] += 1
    report = {
        "tickers": len(tickers),
        "matched": len(kept),
        "companies": len({matched[symbol] for symbol in kept}),
        "not_on_the_list": len(missing),
        "not_on_the_list_tickers": missing,
        "later_company": len(later),
        "later_company_tickers": sorted(later),
        "filings": filings,
        "filings_in_window": in_window,
        "announcements": len(dates),
        "filings_on_a_counted_session": again,
        "names_with_dates": int(dates["symbol"].nunique()),
        BEFORE_THE_OPEN: whens[BEFORE_THE_OPEN],
        IN_THE_SESSION: whens[IN_THE_SESSION],
        AFTER_THE_CLOSE: whens[AFTER_THE_CLOSE],
        "by_year": [
            {"year": year, "announcements": years[year], "names": names_a_year[year]}
            for year in sorted(years)
        ],
        "name_years": dict(sorted(name_years.items())),
    }
    return dates, report
