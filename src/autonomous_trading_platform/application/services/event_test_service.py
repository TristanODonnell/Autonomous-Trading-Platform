"""Loads what the event test reads, works out what a run of an idea could see
(``atp research event-test --idea dividend_month --reach``) and runs the idea once
(``--run``; ``research/event_test/``).

The prices are a long daily history and the index members on each date, read as the
signal screen's stage 2 reads them (``history_screen_service.py``): the adjusted close,
the exchange's sessions, the members by day, the named failures written off, and not
the names whose bars the provider has wrong. The dates are a table built from that same
history, of the kind the idea's card names: a dividend dates table (``atp datasets
build-dividend-dates``) or an earnings dates table (``build-earnings-dates``). A table
read from another history, or from this one before it changed, is refused, and so is a
table of the other kind.

**What is left out, and for how long.** A name on the list of wrong bars
(``history.LEFT_OUT``) is not held while anything read for a holding could touch a
listed bar:

- the holding's own return: from the longest month before the bar (a holding entered
  that far before it is still open on it);
- the sensitivity to the market, fitted on a year of moves;
- the name's dates. A dividend date read off a wrong bar is not the member's own, and a
  prediction reads dates up to ``months_read`` months back: the name stays out for that
  many of the longest months after the bar, where that is longer than the year. An
  earnings date is not read off a bar; the same span is kept, the wider of the two.

**The reach reads out nothing of the idea's result.** ``run_event_reach`` works out the
luck of the gap and what a run could see by it; the idea's edge is not computed
(``gap.gap_luck``).

**The run is the idea's one reading.** ``run_event_idea`` works out the edge, its
p-value, the two halves and the cost, and reads them by the rule the user adopted
before it (``reading.py``). It runs the confirmed card at the card's own settings and
nothing else; with ``placebo`` it is a rehearsal on the same bars that reads no result
of the idea (``month_run.py``).

**The holdout is not read.** A history that reaches ``HOLDOUT_START`` stops the run, and
so does a dates table holding a date there.

**An idea that leaves an index's members out** (``Idea.index_members_out``) is laid out
on a bench alone, with the bench's index names loaded (``bench_loader.index_names``).
Those names are taken out of who is a member, before anything else is read off the
members: they are not held, and their moves are not in the market's move.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.bench_loader import (
    BenchLoadError,
    load_bench,
    load_index_names,
)
from autonomous_trading_platform.application.services.daily_history_loader import DailyHistory
from autonomous_trading_platform.application.services.dividend_dates_loader import (
    DividendDates,
    load_dividend_dates,
)
from autonomous_trading_platform.application.services.earnings_dates_loader import (
    EarningsDates,
    load_earnings_dates,
)
from autonomous_trading_platform.application.services.history_screen_service import (
    HistoryScreenSource,
    history_names,
    history_screen_source,
    refuse_the_holdout,
)
from autonomous_trading_platform.research.event_test.earnings_month import expected_months
from autonomous_trading_platform.research.event_test.gap import (
    Returns,
    why_not_held,
    written_off,
)
from autonomous_trading_platform.research.event_test.ideas import (
    DIVIDENDS,
    EARNINGS,
    Idea,
    why_not_run,
)
from autonomous_trading_platform.research.event_test.month_reach import run_month_reach
from autonomous_trading_platform.research.event_test.month_run import run_month_idea
from autonomous_trading_platform.research.event_test.predicted_month import (
    NEAREST_MONTH,
    PredictedMonths,
    predicted_months,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.research.signal_screen.bars import NameBars
from autonomous_trading_platform.research.signal_screen.history import (
    HistoryBarsError,
    LeftOut,
    LeftOutSpan,
    left_out_sessions,
    members_in_force,
)
from autonomous_trading_platform.research.signal_screen.sensitivity import (
    MIN_DAYS,
    WINDOW,
    daily_moves,
    market_moves,
    market_sensitivity,
)
from autonomous_trading_platform.universe.services.index_constituents_service import (
    IndexConstituents,
)

# The kind of return an idea is measured on here: the name's move less the market's
# move times the name's own sensitivity to it.
RESIDUAL = "residual"


# How a dates table of each kind is named, where a report or a refusal says it.
DATES_SAID = {DIVIDENDS: "dividend dates", EARNINGS: "earnings dates"}


class EventTestError(RuntimeError):
    """The test cannot be laid out on what it was pointed at; nothing is reported."""


@dataclass(frozen=True)
class EventTestSource:
    """Where an event test reads from. Built by :func:`event_test_source` from a
    database session; a test hands its own."""

    prices: HistoryScreenSource
    dates: DividendDates | EarningsDates
    # The kind of dates (``ideas.DIVIDENDS`` or ``ideas.EARNINGS``): an idea is laid
    # out on the kind its card names.
    events: str = DIVIDENDS
    # The names of the history that are an index's (``bench_loader.index_names``). None:
    # not loaded. An idea that leaves the index's members out is laid out only with it.
    of_index: frozenset[str] | None = None


def event_test_source(
    session: Session,
    *,
    daily_history: str,
    dividend_dates: str | None = None,
    earnings_dates: str | None = None,
    index_names: bool = False,
    constituents: IndexConstituents | None = None,
    base_path: str | Path | None = None,
) -> EventTestSource:
    """The prices and one dates table: ``dividend_dates`` or ``earnings_dates``. With
    ``index_names``, the history's names that are an index's too (``constituents``: the
    index's member file, the S&P 500's unless given): the history has to be a bench's."""
    if (dividend_dates is None) == (earnings_dates is None):
        raise EventTestError("an event test reads one dates table: dividend or earnings")
    prices = history_screen_source(session, daily_history=daily_history, base_path=base_path)
    of_index = (
        _index_names(session, prices.history, constituents, base_path) if index_names else None
    )
    if earnings_dates is not None:
        return EventTestSource(
            prices=prices,
            dates=load_earnings_dates(session, earnings_dates, base_path=base_path),
            events=EARNINGS,
            of_index=of_index,
        )
    assert dividend_dates is not None
    return EventTestSource(
        prices=prices,
        dates=load_dividend_dates(session, dividend_dates, base_path=base_path),
        events=DIVIDENDS,
        of_index=of_index,
    )


def _index_names(
    session: Session,
    history: DailyHistory,
    constituents: IndexConstituents | None,
    base_path: str | Path | None,
) -> frozenset[str]:
    try:
        bench = load_bench(session, history, base_path=base_path)
        if bench is None:
            raise EventTestError(
                f"daily history {history.dataset_version_id} is not a bench's: which of its "
                "names are an index's is not known"
            )
        return load_index_names(session, bench, constituents=constituents, base_path=base_path)
    except BenchLoadError as exc:
        raise EventTestError(str(exc)) from exc


@dataclass(frozen=True)
class _Laid:
    """A daily history and its dates, laid out as a month idea reads them."""

    sessions: list[date]
    names: list[NameBars]
    found: PredictedMonths
    returns: Returns
    # ``[session, name]``: an index member that session, left out or not.
    members: np.ndarray
    left_out: list[LeftOutSpan]
    # Sessions a name is out before a listed bar and after it.
    out_before: int
    out_after: int
    without_bars: list[str]
    bars_not_read: int
    # The members left out as an index's, by name; None when the idea leaves none out.
    index_out: list[str] | None = None


def _lay_out(
    source: EventTestSource,
    *,
    idea: Idea,
    progress: Callable[[str], None] | None,
    failures: Mapping[str, date],
    left_out: Sequence[LeftOut],
) -> _Laid:
    history, dates = source.prices.history, source.dates
    if idea.returns != RESIDUAL:
        raise EventTestError(
            f"idea {idea.name} is declared on the {idea.returns!r} return; the event test "
            f"measures the {RESIDUAL!r} one"
        )
    if idea.events not in DATES_SAID or source.events not in DATES_SAID:
        raise EventTestError(f"idea {idea.name} reads {idea.events!r} dates; there are none")
    if idea.events != source.events:
        raise EventTestError(
            f"idea {idea.name} reads {DATES_SAID[idea.events]}; it was pointed at "
            f"{DATES_SAID[source.events]}"
        )
    if idea.events == DIVIDENDS and (idea.exactly is not None or idea.not_month_before):
        # The dividend rule has neither: a card that sets one would say what is not done.
        raise EventTestError(
            f"idea {idea.name} sets an exact count or the month before; the dividend "
            "rule reads neither"
        )
    said = DATES_SAID[source.events]
    refuse_the_holdout(history)
    if (dates.daily_history, dates.daily_history_content_hash) != (
        history.dataset_version_id,
        history.content_hash,
    ):
        raise EventTestError(
            f"{said} {dates.dataset_version_id} were read from daily history "
            f"{dates.daily_history} ({dates.daily_history_content_hash[:12]}), not from "
            f"{history.dataset_version_id} ({history.content_hash[:12]})"
        )
    if len(dates.frame) and max(dates.frame["session"]) >= HOLDOUT_START:
        raise EventTestError(
            f"{said} {dates.dataset_version_id} hold a date on "
            f"{max(dates.frame['session'])}; nothing from {HOLDOUT_START} on may be read"
        )

    sessions = list(source.prices.sessions_between(history.first_day, history.last_day))
    if not sessions:
        raise EventTestError(f"daily history {history.dataset_version_id} spans no session")
    names, without_bars, bars_not_read = history_names(
        history, sessions, failures=failures, progress=progress
    )
    symbols = [name.symbol for name in names]
    if idea.events == EARNINGS:
        found = expected_months(
            dates.frame,
            symbols,
            sessions,
            lags=idea.lags,
            months=idea.payer_months,
            exactly=idea.exactly,
            not_month_before=idea.not_month_before,
        )
    else:
        found = predicted_months(
            dates.frame, symbols, sessions, lags=idea.lags, payer_months=idea.payer_months
        )

    spells = source.prices.spells
    index_out: list[str] | None = None
    if idea.index_members_out:
        if source.of_index is None:
            raise EventTestError(
                f"idea {idea.name} leaves the index's members out; which names of daily "
                f"history {history.dataset_version_id} they are was not loaded"
            )
        # Out of who is a member: of who can be entered, and of the market's move.
        index_out = sorted(name for name in spells if name in source.of_index)
        spells = {name: stays for name, stays in spells.items() if name not in source.of_index}
    members = members_in_force(spells, symbols, sessions)
    longest_month = int(np.bincount(found.session_month).max())
    # The furthest whole month a prediction reads (``predicted_month.py``, and the same
    # in ``earnings_month.py``).
    months_read = max(max(idea.lags), NEAREST_MONTH + idea.payer_months - 1)
    out_after = max(WINDOW, months_read * longest_month)
    try:
        benched, spans = left_out_sessions(
            left_out,
            names,
            sessions,
            longest_hold=longest_month,
            # No reading here counts a name's own bars back: the sensitivity and the
            # dates are both read by the session.
            reach_bars=0,
            reach_sessions=out_after,
        )
    except HistoryBarsError as exc:
        raise EventTestError(str(exc)) from exc
    # One table says who is counted: who can be entered, and whose moves make the
    # market's move of a day.
    in_force = members & ~benched

    if progress is not None:
        progress("each name's sensitivity to the market")
    # The market and each sensitivity are read from the moves as they traded. A named
    # failure's loss is in its holder's return, and not in the market's move.
    plain = daily_moves(names, len(sessions))
    returns = Returns(
        moves=written_off(plain, [name.worthless_after for name in names]),
        market=market_moves(plain, in_force),
        sensitivity=market_sensitivity(plain, in_force),
        in_force=in_force,
        has_bar=np.column_stack([name.session_last_bar >= 0 for name in names]),
    )
    # Members the history holds no row of at all, beside the tickers with no bar read.
    never_seen = set(source.prices.spells) - set(symbols) - set(without_bars)
    return _Laid(
        sessions=sessions,
        names=names,
        found=found,
        returns=returns,
        members=members,
        left_out=spans,
        out_before=longest_month,
        out_after=out_after + 1,
        without_bars=without_bars + sorted(never_seen),
        bars_not_read=bars_not_read,
        index_out=index_out,
    )


def _source_facts(
    source: EventTestSource, laid: _Laid, failures: Mapping[str, date]
) -> dict[str, Any]:
    """What was read, for the report of what a run could see."""
    history, dates, sessions = source.prices.history, source.dates, laid.sessions
    facts: dict[str, Any] = {
        "daily_history": {
            "dataset_version": history.dataset_version_id,
            "content_hash": history.content_hash,
            "feed": history.feed,
            "traded_feed": source.prices.traded_feed,
            "index": history.index_name,
        },
        # ``dividend_dates`` or ``earnings_dates``: the table the idea's dates are read
        # from. A name and a calendar month it went ex-dividend in, or announced in, as
        # the idea reads it.
        ("earnings_dates" if source.events == EARNINGS else "dividend_dates"): {
            "dataset_version": dates.dataset_version_id,
            "content_hash": dates.content_hash,
            "rows": len(dates.frame),
            ("name_months_announced" if source.events == EARNINGS else "name_months_paid"): int(
                laid.found.paid.sum()
            ),
        },
        "first_session": sessions[0].isoformat(),
        "last_session": sessions[-1].isoformat(),
        "sessions": len(sessions),
        "holdout_start": HOLDOUT_START.isoformat(),
        "names": len(laid.names),
        "names_without_bars": sorted(laid.without_bars),
        # Bars on days that are not sessions, with no trades, or with no price.
        "bars_not_read": int(laid.bars_not_read),
        "entry": "the last close before the month, decided a session earlier",
        "sensitivity": {"window_sessions": WINDOW, "fewest_days": MIN_DAYS},
        # A holding still open after one of these days loses everything the session after.
        "failures": {
            name.symbol: failures[name.symbol].isoformat()
            for name in laid.names
            if name.worthless_after is not None
        },
        # Of the names counted (payers, regular announcers) that are members on a month's
        # entry, summed over the months.
        "holdings": why_not_held(laid.found, laid.returns, laid.members),
        "left_out": {
            "sessions_before": laid.out_before,
            "sessions_after": laid.out_after,
            "entries": [
                {
                    "symbol": span.entry.symbol,
                    "first": span.entry.first.isoformat() if span.entry.first else None,
                    "last": span.entry.last.isoformat() if span.entry.last else None,
                    "why": span.entry.why,
                    # None: the history holds no bar of the ticker, or does not reach it.
                    "not_counted_from": (
                        None
                        if span.first_session is None
                        else sessions[span.first_session].isoformat()
                    ),
                    "not_counted_to": (
                        None
                        if span.last_session is None
                        else sessions[span.last_session].isoformat()
                    ),
                }
                for span in laid.left_out
            ],
        },
    }
    if laid.index_out is not None:
        # Said only for an idea that leaves them out: how many members, which (the hash
        # of their names in order, one a line), and how many are left to be counted.
        facts["index_members_out"] = {
            "names": len(laid.index_out),
            "sha256": hashlib.sha256("\n".join(laid.index_out).encode("utf-8")).hexdigest(),
            "members_left": len(source.prices.spells) - len(laid.index_out),
        }
    return facts


def run_event_reach(
    source: EventTestSource,
    *,
    idea: Idea,
    plants: int = 0,
    flips: int | None = None,
    seed: int | None = None,
    progress: Callable[[str], None] | None = None,
    failures: Mapping[str, date] | None = None,
    left_out: Sequence[LeftOut] | None = None,
) -> dict[str, Any]:
    """What a run of ``idea`` could see on the history and its dates; with
    ``plants``, a known drift planted on that many placebos and how often it is found.
    No edge and no p-value of the idea is in what comes back, nor worked out
    (``month_reach.py``). ``flips`` and ``seed`` other than the idea's own make it a
    rehearsal. ``failures`` and ``left_out``: the prices' own unless given."""
    if plants < 0:
        raise EventTestError("the number of placebos to plant on is not negative")
    failures = source.prices.failures if failures is None else failures
    left_out = source.prices.left_out if left_out is None else left_out
    laid = _lay_out(source, idea=idea, progress=progress, failures=failures, left_out=left_out)
    report = run_month_reach(
        laid.found,
        laid.returns,
        idea=idea,
        sessions=laid.sessions,
        placebos=plants,
        flips=flips,
        seed=seed,
        progress=progress,
    )
    report["source"] = _source_facts(source, laid, failures)
    return report


def run_event_idea(
    source: EventTestSource,
    *,
    idea: Idea,
    placebo: bool = False,
    flips: int | None = None,
    seed: int | None = None,
    progress: Callable[[str], None] | None = None,
    failures: Mapping[str, date] | None = None,
    left_out: Sequence[LeftOut] | None = None,
) -> dict[str, Any]:
    """The run of ``idea`` on the history and its dates, and its reading by
    the adopted rule (``month_run.py``).

    Without ``placebo`` it is the idea's one run, refused before anything is loaded
    unless the card is the one confirmed and ``flips`` and ``seed`` are the card's own.
    With ``placebo`` it rehearses the run on a placebo and reads no result of the idea.
    ``failures`` and ``left_out``: the prices' own unless given."""
    failures = source.prices.failures if failures is None else failures
    left_out = source.prices.left_out if left_out is None else left_out
    if not placebo:
        refused = why_not_run(idea)
        if refused is not None:
            raise EventTestError(refused)
        asked = (idea.flips if flips is None else flips, idea.seed if seed is None else seed)
        if asked != (idea.flips, idea.seed):
            raise EventTestError(
                f"idea {idea.name} is run at its card's own draws and seed; a rehearsal "
                "is a placebo"
            )
    laid = _lay_out(source, idea=idea, progress=progress, failures=failures, left_out=left_out)
    if progress is not None:
        progress("the placebo's gap and its luck" if placebo else "the gap and its luck")
    report = run_month_idea(
        laid.found,
        laid.returns,
        idea=idea,
        sessions=laid.sessions,
        placebo=placebo,
        flips=flips,
        seed=seed,
    )
    report["source"] = _source_facts(source, laid, failures)
    return report
