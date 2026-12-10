"""Loads what the stage 2 signal screen reads and runs it
(``atp research signal-screen --library v2 --daily-history <version>``), or works out
what it could see there without reading any result (the same command with ``--reach``;
``research/signal_screen/reach.py``).

Stage 1 (``signal_screen_service.py``) reads the 24-month 5-minute dataset and the
universe timeline. This reads a long daily history and the index members on each date,
by the rules fixed with the user on 2026-11-27 (``research/signal_screen/history.py``):

- the bars of a registered daily history, its adjusted close and volume;
- the sessions of the exchange calendar over the history's window;
- the index members on each session, from the point-in-time membership file;
- one observed window for every row: the sessions after the library's slowest reading
  has its first value. A row that could be read sooner is not, on purpose: its luck is
  then measured on the same days as its edge, whatever the market did before them;
- the two halves of the observed sessions, which a finding has to show on;
- not the names whose bars the provider has wrong, while a decision could read one of
  those bars (``history.LEFT_OUT``, added with the user on 2026-11-30). There is no
  switch for it: every run and every reach reads the history this way, and the report
  says what was left out.

A library is read on the kinds of return it is declared for (``libraries.RETURNS``) and
by the rule declared with it. Library v3 is read against what its run could see
(``reading_score.py``): the run works that out first, from its own draws of luck, and
only then reads the row's result.

**The holdout is not read.** A history whose window reaches ``HOLDOUT_START``, or that
holds a bar dated there, stops the run. Returns that would end after the history's last
day are not measured: there is no bar to measure them to.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.bench_loader import (
    BenchLoadError,
    load_bench,
)
from autonomous_trading_platform.application.services.daily_history_loader import (
    DailyHistory,
    load_daily_history,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.research.signal_screen.bars import NameBars
from autonomous_trading_platform.research.signal_screen.history import (
    FAILURES,
    HISTORY_HORIZONS,
    LEFT_OUT,
    HistoryBarsError,
    LeftOut,
    LeftOutSpan,
    build_history_bars,
    build_history_panel,
    halves,
    left_out_sessions,
    members_in_force,
)
from autonomous_trading_platform.research.signal_screen.libraries import (
    MEASURED_ONLY,
    READ_AGAINST_REACH,
    RETURNS,
    RUNS_ON,
)
from autonomous_trading_platform.research.signal_screen.library import Library
from autonomous_trading_platform.research.signal_screen.panel import Panel, Scale
from autonomous_trading_platform.research.signal_screen.reach import run_reach
from autonomous_trading_platform.research.signal_screen.reading_history import (
    read_history_into_g10,
)
from autonomous_trading_platform.research.signal_screen.reading_score import read_score_into_g10
from autonomous_trading_platform.research.signal_screen.screen import (
    RETURN_KINDS,
    ScreenSettings,
    run_screen,
)
from autonomous_trading_platform.research.signal_screen.sensitivity import (
    MIN_DAYS,
    WINDOW,
    daily_moves,
    market_sensitivity,
    sensitivity_grid,
)

Spells = Mapping[str, Sequence[tuple[date, date | None]]]


class HistoryScreenError(RuntimeError):
    """The screen cannot be run on what it was pointed at; nothing is reported."""


@dataclass(frozen=True)
class HistoryScreenSource:
    """Where a stage 2 screen reads from. Built by :func:`history_screen_source` from a
    database session; a test hands its own."""

    history: DailyHistory
    # Each ticker's member spells: (first day, the day it left or None).
    spells: Spells
    # The exchange's sessions between two days, both included.
    sessions_between: Callable[[date, date], Iterable[date]]
    # The feed the platform trades on. Where the history's bars come from another one
    # (the screen-only exception to the one-feed rule, plan decision D1), a finding on
    # a row that reads volume waits for the feed (``reading_history.py``).
    traded_feed: str | None = None
    # The ends written off and the bars not counted. The 500's are two lists made by
    # hand (``history.FAILURES`` and ``history.LEFT_OUT``); a bench brings its own, by
    # rule, in its manifest (``bench_loader.py``).
    failures: Mapping[str, date] = field(default_factory=lambda: FAILURES)
    left_out: Sequence[LeftOut] = LEFT_OUT


def _traded_feed() -> str:
    from autonomous_trading_platform.ingestion.market_data.clients.alpaca_market_data_client import (
        get_data_feed,
    )

    feed = get_data_feed()
    return str(getattr(feed, "value", feed))


def history_screen_source(
    session: Session, *, daily_history: str, base_path: str | Path | None = None
) -> HistoryScreenSource:
    from autonomous_trading_platform.runtime.clock import RealMarketCalendar
    from autonomous_trading_platform.universe.services.index_constituents_service import (
        load_sp500_constituents,
    )

    history = load_daily_history(session, daily_history, base_path=base_path)
    try:
        bench = load_bench(session, history, base_path=base_path)
    except BenchLoadError as exc:
        raise HistoryScreenError(str(exc)) from exc
    if bench is not None:
        # A bench's history: its members, its ends and its days left out are its own.
        return HistoryScreenSource(
            history=history,
            spells=bench.spells,
            sessions_between=RealMarketCalendar().trading_days,
            traded_feed=_traded_feed(),
            failures=bench.failures,
            left_out=bench.left_out,
        )
    constituents = load_sp500_constituents()
    if history.index_name != constituents.index_name:
        raise HistoryScreenError(
            f"daily history {daily_history} holds the members of {history.index_name!r}; "
            f"the membership file here is {constituents.index_name!r}"
        )
    found = constituents.spells_between(history.first_day, history.last_day)
    return HistoryScreenSource(
        history=history,
        spells={symbol: [(s.start, s.end) for s in spells] for symbol, spells in found.items()},
        sessions_between=RealMarketCalendar().trading_days,
        traded_feed=_traded_feed(),
    )


@dataclass(frozen=True)
class _Loaded:
    """A daily history laid out as the screen reads it."""

    panel: Panel
    sessions: list[date]
    # Sessions before the first one observed: the library's slowest reading.
    warmup: int
    names: list[NameBars]
    # ``[session, name]``: the name is counted that session. An index member, and not
    # left out for a bar the provider has wrong.
    in_force: np.ndarray
    # Where each entry of the list of wrong bars fell, and for each name it took
    # decisions from, how many: observed, with a bar to trade on, the name a member.
    left_out: list[LeftOutSpan]
    not_counted: dict[str, int]
    without_bars: list[str]
    bars_not_read: int
    # The two halves of the observed sessions.
    groups: dict[str, np.ndarray]


def refuse_the_holdout(history: DailyHistory) -> None:
    """Raises HistoryScreenError when the history's window reaches the holdout, or it
    holds a bar dated there: nothing from ``HOLDOUT_START`` on may be read."""
    if history.last_day >= HOLDOUT_START:
        raise HistoryScreenError(
            f"daily history {history.dataset_version_id} runs to {history.last_day}; "
            f"nothing from {HOLDOUT_START} on may be read"
        )
    frame = history.frame
    if len(frame) and max(frame["session"]) >= HOLDOUT_START:
        raise HistoryScreenError(
            f"daily history {history.dataset_version_id} holds a bar dated "
            f"{max(frame['session'])}; nothing from {HOLDOUT_START} on may be read"
        )


def history_names(
    history: DailyHistory,
    sessions: Sequence[date],
    *,
    failures: Mapping[str, date],
    progress: Callable[[str], None] | None = None,
) -> tuple[list[NameBars], list[str], int]:
    """Each ticker's bars laid on the sessions, its adjusted close and volume: the
    names with a bar, the tickers with none, and the bars not read (on a day that is
    not a session, with no trades, or with no price)."""
    names: list[NameBars] = []
    without_bars: list[str] = []
    bars_not_read = 0
    for symbol, bars in history.frame.groupby("symbol", sort=True):
        if progress is not None:
            progress(f"bars {symbol}")
        try:
            name = build_history_bars(
                symbol=str(symbol),
                days=bars["session"].tolist(),
                close=bars["adjusted_close"].to_numpy(dtype=float),
                volume=bars["adjusted_volume"].to_numpy(dtype=float),
                sessions=sessions,
                failures=failures,
            )
        except HistoryBarsError as exc:
            raise HistoryScreenError(str(exc)) from exc
        bars_not_read += name.bars_not_read
        if len(name):
            names.append(name)
        else:
            without_bars.append(str(symbol))
    if not names:
        raise HistoryScreenError("no name in the history has a bar with trades on a session")
    return names, without_bars, bars_not_read


def _load(
    source: HistoryScreenSource,
    *,
    library: Library,
    progress: Callable[[str], None] | None,
    failures: Mapping[str, date],
    left_out: Sequence[LeftOut],
) -> _Loaded:
    history = source.history
    if RUNS_ON.get(library.name) != "daily_history":
        raise HistoryScreenError(
            f"library {library.name} is not declared for a daily history "
            f"(it runs on: {RUNS_ON.get(library.name, 'nothing')})"
        )
    rows = library.on_scale("daily")
    refuse_the_holdout(history)

    sessions = list(source.sessions_between(history.first_day, history.last_day))
    # Every row is observed from the session its slowest reading first has a value on.
    warmup = max(row.bars for row in rows)
    if warmup >= len(sessions):
        raise HistoryScreenError(
            f"the history holds {len(sessions)} sessions and library {library.name}'s "
            f"slowest row reaches back {warmup}: no session is left to observe"
        )

    names, without_bars, bars_not_read = history_names(
        history, sessions, failures=failures, progress=progress
    )
    held = {name.symbol for name in names}
    without_bars += sorted(set(source.spells) - held - set(without_bars))

    members = members_in_force(source.spells, [name.symbol for name in names], sessions)
    try:
        benched, spans = left_out_sessions(
            left_out,
            names,
            sessions,
            longest_hold=max(horizon.sessions_spanned for horizon in HISTORY_HORIZONS),
            # The slowest row's look-back, and the sessions a sensitivity is fitted on.
            reach_bars=warmup,
            reach_sessions=WINDOW,
        )
    except HistoryBarsError as exc:
        raise HistoryScreenError(str(exc)) from exc
    # One table says who is counted: the decisions, the market's move of a day and of a
    # holding, and the names a rank is taken among all read it.
    in_force = members & ~benched
    panel = build_history_panel(
        names=names, sessions=sessions, first_observed=warmup, in_force=in_force
    )
    # What the list took: the decisions a panel of the members left out would count.
    taken = build_history_panel(
        names=names, sessions=sessions, first_observed=warmup, in_force=members & benched
    )
    not_counted = {
        symbol: int(counted.sum())
        for symbol, counted in zip(taken.symbols, taken.counted, strict=True)
        if counted.any()
    }
    return _Loaded(
        panel=panel,
        sessions=sessions,
        warmup=warmup,
        names=names,
        in_force=in_force,
        left_out=spans,
        not_counted=not_counted,
        without_bars=without_bars,
        bars_not_read=bars_not_read,
        groups=halves(len(sessions) - warmup),
    )


def _sensitivity(loaded: _Loaded) -> np.ndarray:
    """Each decision's sensitivity to the market, laid as the panel's grids are. The
    market's move of a day is the mean move of the names counted that day: the table
    that says whose decisions are counted says it here too."""
    slopes = market_sensitivity(daily_moves(loaded.names, len(loaded.sessions)), loaded.in_force)
    return sensitivity_grid(slopes, loaded.warmup)


def _sensitivity_facts(loaded: _Loaded, grid: np.ndarray) -> dict[str, Any]:
    """Of the decisions counted, how many have a sensitivity, and how far the names
    differ in it."""
    counted = np.isfinite(
        loaded.panel.grid([np.ones(len(made)) for made in loaded.panel.decisions])
    )
    have = grid[counted & np.isfinite(grid)]
    quarters = np.percentile(have, [5, 25, 50, 75, 95]) if len(have) else [np.nan] * 5
    return {
        "window_sessions": WINDOW,
        "fewest_days": MIN_DAYS,
        "decisions_counted": int(counted.sum()),
        "decisions_with_one": int(len(have)),
        "spread": {
            label: round(float(value), 3)
            for label, value in zip(("5%", "25%", "middle", "75%", "95%"), quarters, strict=True)
        },
    }


def _source_facts(
    source: HistoryScreenSource, loaded: _Loaded, failures: Mapping[str, date]
) -> dict[str, Any]:
    """What was read, for the report of a run or of what one could see."""
    history, panel, sessions, warmup = source.history, loaded.panel, loaded.sessions, loaded.warmup
    names, groups = loaded.names, loaded.groups
    observed = sessions[warmup:]
    # Decisions counted per session: members with a bar that day and one the day after.
    counted = np.isfinite(panel.grid([np.ones(len(made)) for made in panel.decisions])).sum(
        axis=(1, 2)
    )
    taken = sum(loaded.not_counted.values())
    return {
        "dataset_version": history.dataset_version_id,
        "content_hash": history.content_hash,
        "feed": history.feed,
        "traded_feed": source.traded_feed,
        "index": history.index_name,
        "first_bar_day": sessions[0].isoformat(),
        "warmup_sessions": warmup,
        "first_session": observed[0].isoformat(),
        "last_session": observed[-1].isoformat(),
        "sessions": len(observed),
        "pieces": {
            name: {
                "first": observed[int(np.flatnonzero(flags)[0])].isoformat(),
                "last": observed[int(np.flatnonzero(flags)[-1])].isoformat(),
                "sessions": int(flags.sum()),
            }
            for name, flags in groups.items()
            if flags.any()
        },
        "holdout_start": HOLDOUT_START.isoformat(),
        "names": len(names),
        "names_without_bars": sorted(loaded.without_bars),
        "names_counted_per_session": {
            "fewest": int(counted.min()),
            "middle": float(np.median(counted)),
            "most": int(counted.max()),
        },
        "bars_read": int(sum(len(name) for name in names)),
        # Bars on days that are not sessions, with no trades, or with no price.
        "bars_not_read": int(loaded.bars_not_read),
        "entry": "the name's close on the session after the decision's",
        # A holding still open after one of these days is valued at nothing.
        "failures": {
            name.symbol: failures[name.symbol].isoformat()
            for name in names
            if name.worthless_after is not None
        },
        # Names not counted while a decision could read a bar the provider has wrong:
        # from so many sessions before a listed bar, to the session after the name's
        # bar so many bars on or so many sessions after it, the later of the two.
        "left_out": {
            "sessions_before": max(horizon.sessions_spanned for horizon in HISTORY_HORIZONS),
            "bars_after": warmup,
            "sessions_after": WINDOW + 1,
            "decisions_not_counted": taken,
            "share_of_decisions": round(taken / max(taken + int(counted.sum()), 1), 6),
            "by_name": dict(sorted(loaded.not_counted.items())),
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
                for span in loaded.left_out
            ],
        },
    }


def run_history_screen(
    source: HistoryScreenSource,
    *,
    library: Library,
    settings: ScreenSettings | None = None,
    progress: Callable[[str], None] | None = None,
    failures: Mapping[str, date] | None = None,
    left_out: Sequence[LeftOut] | None = None,
) -> dict[str, Any]:
    """``failures`` and ``left_out``: the source's own unless given."""
    if library.name in MEASURED_ONLY:
        # Held here as well as at the command line: this is the function that reads
        # the rows' results out.
        raise ValueError(
            f"library {library.name} is declared to be measured, not yet to be run: "
            "run_history_reach works out what a run could see"
        )
    failures = source.failures if failures is None else failures
    left_out = source.left_out if left_out is None else left_out
    loaded = _load(source, library=library, progress=progress, failures=failures, left_out=left_out)
    # The kinds of return the library is declared to be read on: the screen's own two,
    # unless it names others.
    kinds = RETURNS.get(library.name, RETURN_KINDS)
    sensitivity: dict[Scale, np.ndarray] | None = None
    known: dict[str, Any] | None = None
    if "residual" in kinds:
        if progress is not None:
            progress("each name's sensitivity to the market")
        grid = _sensitivity(loaded)
        sensitivity, known = {"daily": grid}, _sensitivity_facts(loaded, grid)
    panels: dict[Scale, Panel] = {"daily": loaded.panel}
    # The rule is told which feed the bars came from and which the platform trades on.
    read: Callable[..., dict[str, Any]] = partial(
        read_history_into_g10,
        history_feed=source.history.feed,
        traded_feed=source.traded_feed,
    )
    reach_cells: int | None = None
    if library.name in READ_AGAINST_REACH:
        # What the run could see of each of its cells, before any result is read: the
        # same bars, settings and draws of luck as the run below (``reach.py``).
        reach_cells = len(library.on_scale("daily")) * len(HISTORY_HORIZONS) * len(kinds)
        could = run_reach(
            panels=panels,
            library=library,
            kinds=kinds,
            cells_tried=(reach_cells,),
            groups=loaded.groups,
            settings=settings,
            horizons={"daily": HISTORY_HORIZONS},
            sensitivity=sensitivity,
            progress=progress,
        )
        read = partial(
            read_score_into_g10,
            reach={
                (cell["row"], cell["horizon"], cell["returns"]): cell["reach"].get(
                    str(reach_cells), {}
                )
                for cell in could["cells"]
            },
            history_feed=source.history.feed,
            traded_feed=source.traded_feed,
        )
    report = run_screen(
        panels=panels,
        library=library,
        groups=loaded.groups,
        settings=settings,
        horizons={"daily": HISTORY_HORIZONS},
        progress=progress,
        read=read,
        kinds=kinds,
        sensitivity=sensitivity,
    )
    report["source"] = _source_facts(source, loaded, failures)
    if known is not None:
        report["sensitivity"] = known
    if reach_cells is not None:
        # As one of how many cells the reach beside each cell was worked out.
        report["reading"]["reach_cells"] = reach_cells
    return report


def run_history_reach(
    source: HistoryScreenSource,
    *,
    library: Library,
    kinds: Sequence[str],
    cells_tried: Sequence[int],
    plants: int = 0,
    settings: ScreenSettings | None = None,
    progress: Callable[[str], None] | None = None,
    failures: Mapping[str, date] | None = None,
    left_out: Sequence[LeftOut] | None = None,
) -> dict[str, Any]:
    """What ``library`` could see on the history, on each of ``kinds`` of return, if the
    run tested each of ``cells_tried`` cells in all; with ``plants`` placebos planted
    on. No edge and no p-value of any row is in what comes back (``reach.py``). The
    same history, sessions, names and halves as :func:`run_history_screen` reads.
    ``failures`` and ``left_out``: the source's own unless given."""
    failures = source.failures if failures is None else failures
    left_out = source.left_out if left_out is None else left_out
    loaded = _load(source, library=library, progress=progress, failures=failures, left_out=left_out)
    sensitivity: dict[Scale, np.ndarray] | None = None
    known: dict[str, Any] | None = None
    if "residual" in kinds:
        if progress is not None:
            progress("each name's sensitivity to the market")
        grid = _sensitivity(loaded)
        sensitivity, known = {"daily": grid}, _sensitivity_facts(loaded, grid)
    report = run_reach(
        panels={"daily": loaded.panel},
        library=library,
        kinds=kinds,
        cells_tried=cells_tried,
        groups=loaded.groups,
        settings=settings,
        horizons={"daily": HISTORY_HORIZONS},
        sensitivity=sensitivity,
        plants=plants,
        progress=progress,
    )
    report["source"] = _source_facts(source, loaded, failures)
    report["sensitivity"] = known
    return report
