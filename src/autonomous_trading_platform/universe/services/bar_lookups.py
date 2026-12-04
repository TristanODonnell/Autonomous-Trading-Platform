"""Which tickers a wider daily history asks bars for, and on which day each is looked up.

The wider bench (direction board, P5, piece 2, step 2a). Arithmetic on tables already
read: nothing here reads a file or asks a provider.

A **lookup** is a ticker and a day. The provider is asked what the ticker meant on that
day and returns that security's bars; a ticker can belong to one company then and
another now. The lookups come from three places:

- **A row of the company list**, twice: on the first and on the last day a report was
  filed under the ticker. Measured on 2026-12-03 on 300 rows: the two answers are one
  series in 197 of 199, and in 7 of those the first day holds traded bars the last day
  lacks (it follows the company through a later change of ticker; the last day finds the
  shares listed again after a bankruptcy).
- **The SEC's list of tickers of today**, for a company the list holds, on the pull's
  last day. The custom of naming a data file by the ticker has faded (two reports in
  three since 2022), so a company listed since may have no row under its ticker.
- **An index's member file**, each ticker on its last member day: what the present
  daily history asks, so the wider one holds it.

Nothing here says a lookup's bars are the company's: the bars are kept as they come and
judged afterwards (step 2b).

The pull of adjusted bars (step 2c) asks a fourth list, which is not made from these
tables: the lookups that give a securities version its bars (``securities_lookups``).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date

import pandas as pd

from autonomous_trading_platform.contracts.runtime.bar_lookups import (
    FROM_SECURITIES,
    FROM_THE_INDEX,
    FROM_THE_LIST,
    FROM_TODAY,
    BarLookup,
    BarLookupsPart,
)

# A ticker of letters only, which the SEC and the provider write the same way.
_PLAIN = re.compile(r"^[A-Z]{1,6}$")
# A share class as the SEC writes it: BRK-B, which the provider writes BRK.B. Two
# letters after the dash is a preferred share (ABR-PD), which is not asked for.
_CLASS_WITH_A_DASH = re.compile(r"^([A-Z]{1,5})-([A-Z])$")


def provider_ticker(ticker: str) -> str | None:
    """A ticker of the SEC's list as the provider writes it, or None when it is not an
    ordinary share's (a preferred share, a unit or a warrant written with a dash)."""
    text = ticker.strip().upper()
    if _PLAIN.match(text):
        return text
    found = _CLASS_WITH_A_DASH.match(text)
    if found is not None:
        return f"{found.group(1)}.{found.group(2)}"
    return None


def candidate_lookups(
    listed: pd.DataFrame,
    tickers_today: Mapping[str, int],
    index_days: Mapping[str, date],
    *,
    end: date,
) -> list[BarLookup]:
    """Every lookup of a pull that ends on ``end``, in day then ticker order.

    ``listed``: the company list (``symbol``, ``cik``, ``first_filed``, ``last_filed``).
    ``tickers_today``: the SEC's tickers of today and each one's company number.
    ``index_days``: an index's tickers, each with the day it is looked up on.
    A day after ``end`` is looked up on ``end``. Two lookups of one ticker on one day
    are one, and it keeps where both came from.
    """
    sources: dict[tuple[date, str], set[str]] = {}
    ciks: dict[tuple[date, str], set[int]] = {}

    def add(symbol: str, day: date, source: str, cik: int | None) -> None:
        key = (min(day, end), symbol)
        sources.setdefault(key, set()).add(source)
        found = ciks.setdefault(key, set())
        if cik is not None:
            found.add(cik)

    listed_companies: set[int] = set()
    for symbol, cik, first, last in zip(
        listed["symbol"], listed["cik"], listed["first_filed"], listed["last_filed"], strict=True
    ):
        listed_companies.add(int(cik))
        add(str(symbol), first, FROM_THE_LIST, int(cik))
        add(str(symbol), last, FROM_THE_LIST, int(cik))
    for ticker, cik in tickers_today.items():
        symbol = provider_ticker(str(ticker))
        # A company the list does not hold files no report: a fund, or a foreign
        # company that files other forms. It is not a company of this bench.
        if symbol is not None and int(cik) in listed_companies:
            add(symbol, end, FROM_TODAY, int(cik))
    for symbol, day in index_days.items():
        # As the member file writes it: what the present daily history asks.
        add(str(symbol), day, FROM_THE_INDEX, None)

    return [
        BarLookup(symbol=symbol, asof=day, sources=sorted(sources[day, symbol]), ciks=sorted(found))
        for (day, symbol), found in sorted(ciks.items())
    ]


def securities_lookups(given: Iterable[tuple[str, date]]) -> list[BarLookup]:
    """The lookups that give a securities version its bars, each a ticker and the day it
    was looked up on: each once, in day then ticker order. They name no company (the
    securities' manifest does)."""
    return [
        BarLookup(symbol=symbol, asof=day, sources=[FROM_SECURITIES], ciks=[])
        for day, symbol in sorted({(day, symbol) for symbol, day in given})
    ]


def plan_parts(lookups: Sequence[BarLookup], batch_size: int) -> list[BarLookupsPart]:
    """The lookups as requests: the tickers of one day together, ``batch_size`` a
    request at most (the day is the request's, so two days cannot share one). In day
    then ticker order; a part is named by its day and its place in the day."""
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")
    by_day: dict[date, list[str]] = {}
    for lookup in lookups:
        by_day.setdefault(lookup.asof, []).append(lookup.symbol)
    parts: list[BarLookupsPart] = []
    for day in sorted(by_day):
        symbols = sorted(set(by_day[day]))
        for place in range(math.ceil(len(symbols) / batch_size)):
            parts.append(
                BarLookupsPart(
                    name=f"lookups-{day.isoformat()}-{place:03d}",
                    asof=day,
                    symbols=symbols[place * batch_size : (place + 1) * batch_size],
                )
            )
    return parts


def by_source(lookups: Sequence[BarLookup]) -> dict[str, int]:
    """Lookups by where they come from; one from two places is counted in both."""
    counted = {FROM_THE_LIST: 0, FROM_TODAY: 0, FROM_THE_INDEX: 0}
    for lookup in lookups:
        for source in lookup.sources:
            counted[source] = counted.get(source, 0) + 1
    return counted
