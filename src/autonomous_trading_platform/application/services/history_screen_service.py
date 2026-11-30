"""Loads what the stage 2 signal screen reads and runs it
(``atp research signal-screen --library v2 --daily-history <version>``).

Stage 1 (``signal_screen_service.py``) reads the 24-month 5-minute dataset and the
universe timeline. This reads a long daily history and the index members on each date,
by the rules fixed with the user on 2026-11-27 (``research/signal_screen/history.py``):

- the bars of a registered daily history, its adjusted close and volume;
- the sessions of the exchange calendar over the history's window;
- the index members on each session, from the point-in-time membership file;
- one observed window for every row: the sessions after the library's slowest reading
  has its first value. A row that could be read sooner is not, on purpose: its luck is
  then measured on the same days as its edge, whatever the market did before them;
- the two halves of the observed sessions, which a finding has to show on.

**The holdout is not read.** A history whose window reaches ``HOLDOUT_START``, or that
holds a bar dated there, stops the run. Returns that would end after the history's last
day are not measured: there is no bar to measure them to.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.daily_history_loader import (
    DailyHistory,
    load_daily_history,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.research.signal_screen.bars import NameBars
from autonomous_trading_platform.research.signal_screen.history import (
    FAILURES,
    HISTORY_HORIZONS,
    HistoryBarsError,
    build_history_bars,
    build_history_panel,
    halves,
    members_in_force,
)
from autonomous_trading_platform.research.signal_screen.libraries import RUNS_ON
from autonomous_trading_platform.research.signal_screen.library import Library
from autonomous_trading_platform.research.signal_screen.reading_history import (
    read_history_into_g10,
)
from autonomous_trading_platform.research.signal_screen.screen import ScreenSettings, run_screen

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


def run_history_screen(
    source: HistoryScreenSource,
    *,
    library: Library,
    settings: ScreenSettings | None = None,
    progress: Callable[[str], None] | None = None,
    failures: Mapping[str, date] = FAILURES,
) -> dict[str, Any]:
    history = source.history
    if RUNS_ON.get(library.name) != "daily_history":
        raise HistoryScreenError(
            f"library {library.name} is not declared for a daily history "
            f"(it runs on: {RUNS_ON.get(library.name, 'nothing')})"
        )
    rows = library.on_scale("daily")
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

    sessions = list(source.sessions_between(history.first_day, history.last_day))
    # Every row is observed from the session its slowest reading first has a value on.
    warmup = max(row.bars for row in rows)
    if warmup >= len(sessions):
        raise HistoryScreenError(
            f"the history holds {len(sessions)} sessions and library {library.name}'s "
            f"slowest row reaches back {warmup}: no session is left to observe"
        )

    names: list[NameBars] = []
    without_bars: list[str] = []
    bars_not_read = 0
    for symbol, bars in frame.groupby("symbol", sort=True):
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
    held = {name.symbol for name in names}
    without_bars += sorted(set(source.spells) - held - set(without_bars))

    in_force = members_in_force(source.spells, [name.symbol for name in names], sessions)
    panel = build_history_panel(
        names=names, sessions=sessions, first_observed=warmup, in_force=in_force
    )
    observed = sessions[warmup:]
    groups = halves(len(observed))

    report = run_screen(
        panels={"daily": panel},
        library=library,
        groups=groups,
        settings=settings,
        horizons={"daily": HISTORY_HORIZONS},
        progress=progress,
        # The rule is told which feed the bars came from and which the platform trades on.
        read=partial(
            read_history_into_g10, history_feed=history.feed, traded_feed=source.traded_feed
        ),
    )
    # Decisions counted per session: members with a bar that day and one the day after.
    counted = np.isfinite(panel.grid([np.ones(len(made)) for made in panel.decisions])).sum(
        axis=(1, 2)
    )
    report["source"] = {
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
        "names_without_bars": sorted(without_bars),
        "names_counted_per_session": {
            "fewest": int(counted.min()),
            "middle": float(np.median(counted)),
            "most": int(counted.max()),
        },
        "bars_read": int(sum(len(name) for name in names)),
        # Bars on days that are not sessions, with no trades, or with no price.
        "bars_not_read": int(bars_not_read),
        "entry": "the name's close on the session after the decision's",
        # A holding still open after one of these days is valued at nothing.
        "failures": {
            name.symbol: failures[name.symbol].isoformat()
            for name in names
            if name.worthless_after is not None
        },
    }
    return report
