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

**Whose filings, for a bench.** A bench's names are securities, and each carries its
**owners**: the companies that filed reports in files named by its letters while it
traded, each with the first and the last day of those reports. The SEC's list of today
is not asked, so a company that was bought, or renamed, keeps its dates. File letters
are a guess, though, and a security can have two owners or more (measured on the
top-1,000 bench, 2026-12-10: 268 of 2,283). Which are read (``read_windows``):

- **One owner**: its filings on the days the name has bars.
- **An owner the SEC's list of today names for the security** is its company: read on all
  the name's days. Another owner is a company the security had before, and is read only
  up to the day the named one took it over: the named one's first announcement, when it
  began to file after the name's bars begin (a new holding company). When the named
  one was filing already, no other owner is read: another company named its files by
  the same letters.
- **No owner named** (a security that no longer trades): each owner between its own
  first and last report, with ``GRACE_DAYS`` at each end. Two companies that both
  announce then are not told apart, and both are read: counted and named in the
  report. Measured: 32 names, and to read only what the two filed together loses a
  company's own dates for a rival with two.

Another owner is read between its own reports wherever it is read. A filing two owners
made together is one filing.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from autonomous_trading_platform.contracts.runtime.bench import BenchMember
from autonomous_trading_platform.contracts.runtime.earnings_dates import (
    CompanyFiling,
    CompanyFilings,
)
from autonomous_trading_platform.contracts.runtime.securities import Security, SecurityOwner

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

# The days before an owner's first report under a security's letters, and after its
# last, that still count as its own: a quarter's results are announced before the
# quarter's report is filed, and a company's first report comes a quarter after it
# begins.
GRACE_DAYS = 100

# The cases of the rule for a bench's name (module docstring, "Whose filings, for a
# bench"): the fields of an ``EarningsDatesOwners`` that count them.
ONE_OWNER = "one_owner"
NAMED_WAS_FILING = "named_was_filing"
NAMED_TOOK_OVER = "named_took_over"
NAMED_ANNOUNCES_NOTHING = "named_announces_nothing"
NONE_NAMED = "none_named"

Window = tuple[date, date]


@dataclass(frozen=True)
class OwnedName:
    """A name of a bench's history: a security, the first and the last day it has a bar
    on, and the companies that filed reports under its letters."""

    symbol: str
    first: date
    last: date
    owners: tuple[SecurityOwner, ...] = ()
    # Of the owners, the ones the SEC's list of today names for the security.
    named_today: tuple[int, ...] = ()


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


def owned_names(
    tickers: pd.DataFrame, members: Iterable[BenchMember], securities: Iterable[Security]
) -> list[OwnedName]:
    """Each name of a bench's history (``history_tickers``) with its security's owners.

    Raises ValueError when the history holds bars of a name that is no member's, or a
    member's security is not among ``securities``.
    """
    security_of = {member.name: member.security_id for member in members}
    by_id = {security.security_id: security for security in securities}
    found: list[OwnedName] = []
    for row in tickers.itertuples():
        symbol = str(row.symbol)
        if symbol not in security_of:
            raise ValueError(f"the history holds bars of {symbol!r}, no member of its bench")
        security = by_id.get(security_of[symbol])
        if security is None:
            raise ValueError(
                f"member {symbol!r} is security {security_of[symbol]}, which the bench's "
                "securities do not hold"
            )
        found.append(
            OwnedName(
                symbol=symbol,
                first=_day(row.first),
                last=_day(row.last),
                owners=tuple(security.owners),
                named_today=tuple(security.named_today),
            )
        )
    return found


def read_windows(
    name: OwnedName,
    began: Mapping[int, date | None],
    first_announced: Mapping[int, date | None],
) -> tuple[dict[int, Window], str]:
    """The days each owner of a name is read on, both ends included, and the case of
    the rule the name is. An owner that is not read on any day is not in the answer.

    ``began``: the day of each owner's first filing of any form, None for a company
    with no filing. ``first_announced``: the first session an announcement of each owner
    is traded on among the name's days, None when it has none there.
    """
    whole = (name.first, name.last)
    if len(name.owners) == 1:
        return {name.owners[0].cik: whole}, ONE_OWNER
    grace = timedelta(days=GRACE_DAYS)
    # Each owner between its own reports, on the name's days.
    own = {
        owner.cik: (
            max(name.first, owner.first_filed - grace),
            min(name.last, owner.last_filed + grace),
        )
        for owner in name.owners
    }
    named = [owner.cik for owner in name.owners if owner.cik in set(name.named_today)]
    cut: date | None = None
    if not named:
        kind = NONE_NAMED
        read: dict[int, Window] = {}
    else:
        read = {cik: whole for cik in named}
        filed = [began.get(cik) for cik in named]
        if any(day is not None and day <= name.first for day in filed):
            # It was the security's company all along: nobody is read before it.
            kind, cut = NAMED_WAS_FILING, name.first
        else:
            first = [day for cik in named if (day := first_announced.get(cik)) is not None]
            kind = NAMED_TOOK_OVER if first else NAMED_ANNOUNCES_NOTHING
            cut = min(first) if first else None
    for cik, (start, end) in own.items():
        if cik in read:
            continue
        if cut is not None:
            end = min(end, cut - timedelta(days=1))
        if start <= end:
            read[cik] = (start, end)
    return read, kind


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
    by_year, name_years = _by_year(rows, bars, kept, sessions)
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
        "by_year": by_year,
        "name_years": name_years,
    }
    return dates, report


def _by_year(
    rows: Sequence[tuple[Any, ...]],
    bars: Mapping[str, Window],
    kept: Sequence[str],
    sessions: Sequence[date],
) -> tuple[list[dict[str, int]], dict[str, int]]:
    """The announcements and the names of each calendar year, and the kept names' whole
    years by announcements. ``rows``: a name and its session first."""
    years = Counter(row[1].year for row in rows)
    names_a_year = Counter(year for _, year in {(row[0], row[1].year) for row in rows})
    a_year = Counter((row[0], row[1].year) for row in rows)
    whole = _whole_years(sessions)
    name_years: Counter[str] = Counter()
    for symbol in kept:
        first, last = bars[symbol]
        for year in whole:
            # A year the name has bars through, first day to last.
            if first <= date(year, 1, 7) and last >= date(year, 12, 24):
                count = a_year.get((symbol, year), 0)
                name_years[str(count) if count < MOST_COUNTED else f"{MOST_COUNTED}+"] += 1
    return (
        [
            {"year": year, "announcements": years[year], "names": names_a_year[year]}
            for year in sorted(years)
        ],
        dict(sorted(name_years.items())),
    )


def read_owned_earnings_dates(
    names: Sequence[OwnedName],
    companies: Mapping[int, CompanyFilings],
    sessions: Sequence[date],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The announcements of a bench's names, and what was found on the way.

    ``names``: each name of the history with its owners (``owned_names``).
    ``companies``: the filings of every owner. ``sessions``: the history's sessions, in
    order.

    Returns the rows (``COLUMNS``; one a name a session, in name then session order)
    and the fields of an ``EarningsDatesReport``, its ``owners`` among them.
    """
    days = np.array(sessions, dtype="datetime64[D]")
    if len(days) > 1 and (np.diff(days) <= np.timedelta64(0, "D")).any():
        raise ValueError("the sessions are not in order")
    ordered = sorted(names, key=lambda name: name.symbol)
    if len({name.symbol for name in ordered}) != len(ordered):
        raise ValueError("two names of the history are one")

    # Each company's announcements once, on the session each is first traded on.
    placed: dict[int, list[tuple[int, str, CompanyFiling]]] = {}
    filings = 0
    for cik in sorted({owner.cik for name in ordered for owner in name.owners}):
        placed[cik] = []
        for filing in companies[cik].filings:
            if not is_announcement(filing):
                continue
            filings += 1
            place, when = traded_on(filing.accepted_at, days)
            if 0 <= place < len(days):
                placed[cik].append((place, when, filing))

    rows: list[tuple[str, date, int, str, datetime, int]] = []
    whens: Counter[str] = Counter()
    kinds: Counter[str] = Counter()
    in_window = not_read = 0
    no_owner: list[str] = []
    not_told_apart: list[str] = []
    without_dates: list[str] = []
    for name in ordered:
        if not name.owners:
            no_owner.append(name.symbol)
            continue
        on_its_days = {
            owner.cik: [
                found
                for found in placed[owner.cik]
                if name.first <= sessions[found[0]] <= name.last
            ]
            for owner in name.owners
        }
        windows, kind = read_windows(
            name,
            began={cik: companies[cik].first_filed for cik in on_its_days},
            first_announced={
                cik: sessions[min(place for place, _, _ in found)] if found else None
                for cik, found in on_its_days.items()
            },
        )
        kinds[kind] += 1
        # A filing two owners made together is read once, as the owner's with the lower
        # number. ``bring`` counts the owners a filing of their own is read from.
        read: dict[str, tuple[int, str, int, CompanyFiling]] = {}
        seen: set[str] = set()
        bring = 0
        for cik in sorted(on_its_days):
            window = windows.get(cik)
            its_own = False
            for place, when, filing in on_its_days[cik]:
                seen.add(filing.accession)
                if window is None or not window[0] <= sessions[place] <= window[1]:
                    continue
                if filing.accession not in read:
                    read[filing.accession] = (place, when, cik, filing)
                    its_own = True
            bring += its_own
        in_window += len(read)
        not_read += len(seen - set(read))
        by_session: dict[int, list[tuple[datetime, str, int]]] = {}
        for accession, (place, when, cik, filing) in read.items():
            whens[when] += 1
            by_session.setdefault(place, []).append((filing.accepted_at, accession, cik))
        for place in sorted(by_session):
            # The filings of the session, earliest first.
            found = sorted(by_session[place])
            rows.append(
                (name.symbol, sessions[place], found[0][2], found[0][1], found[0][0], len(found))
            )
        if not read:
            without_dates.append(name.symbol)
        if kind == NONE_NAMED and bring > 1:
            not_told_apart.append(name.symbol)

    dates = pd.DataFrame(rows, columns=COLUMNS)
    kept = [name.symbol for name in ordered if name.owners]
    bars = {name.symbol: (name.first, name.last) for name in ordered}
    by_year, name_years = _by_year(rows, bars, kept, sessions)
    report = {
        "tickers": len(ordered),
        "matched": len(kept),
        "companies": len(placed),
        "not_on_the_list": len(no_owner),
        "not_on_the_list_tickers": no_owner,
        "filings": filings,
        "filings_in_window": in_window,
        "announcements": len(dates),
        "filings_on_a_counted_session": in_window - len(dates),
        "names_with_dates": int(dates["symbol"].nunique()),
        BEFORE_THE_OPEN: whens[BEFORE_THE_OPEN],
        IN_THE_SESSION: whens[IN_THE_SESSION],
        AFTER_THE_CLOSE: whens[AFTER_THE_CLOSE],
        "by_year": by_year,
        "name_years": name_years,
        "owners": {
            ONE_OWNER: kinds[ONE_OWNER],
            NAMED_WAS_FILING: kinds[NAMED_WAS_FILING],
            NAMED_TOOK_OVER: kinds[NAMED_TOOK_OVER],
            NAMED_ANNOUNCES_NOTHING: kinds[NAMED_ANNOUNCES_NOTHING],
            NONE_NAMED: kinds[NONE_NAMED],
            "not_told_apart": len(not_told_apart),
            "not_told_apart_names": not_told_apart,
            "filings_not_read": not_read,
            "without_dates": len(without_dates),
            "without_dates_names": without_dates,
            "grace_days": GRACE_DAYS,
        },
    }
    return dates, report
