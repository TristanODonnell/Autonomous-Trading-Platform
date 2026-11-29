"""What a daily history holds, checked before any screen is run on it.

The stage 2 screen takes the bars as they are. This is where a person sees what "as
they are" means: which members have no bars, how many of a member's days have one, which
tickers stop trading early (and whether each is valued at its last price or at nothing),
prices that stopped moving, and one-day moves large enough to be an adjustment that was
missed. Arithmetic on a frame; nothing here reads a file or a provider.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

# A member with a bar on fewer than this share of its member sessions is listed.
UNDER_COVERED_SHARE = 0.95
# Bars with trades whose close is the same for at least this many sessions running.
FLAT_RUN_SESSIONS = 5
# A one-session change of the adjusted close at or beyond this is listed.
LARGE_MOVE = 0.40
# A move of the price as traded this large that the adjusted price does not show (under
# ``ADJUSTED_AWAY_BELOW``) is a split or a spin-off the adjustment took out.
RAW_MOVE = 0.25
ADJUSTED_AWAY_BELOW = 0.10
# How far back an ending's "change" looks.
ENDING_LOOKBACK = 21
LISTED = 50


def daily_history_report(
    frame: pd.DataFrame,
    *,
    spells: Mapping[str, Sequence[tuple[date, date | None]]],
    sessions: Sequence[date],
    failures: Mapping[str, date],
    days_in_one_fetch_only: int = 0,
) -> dict[str, Any]:
    """``frame``: one row per ticker per day (symbol, session, close, volume,
    adjusted_close). ``spells``: each ticker's member spells in the window, (first day,
    the day it left or None). ``sessions``: the window's sessions in order."""
    from .history import members_in_force

    symbols = sorted(spells)
    days = np.asarray(sessions, dtype="datetime64[D]")
    member = members_in_force(spells, symbols, sessions)
    column = {symbol: index for index, symbol in enumerate(symbols)}

    data = frame[["symbol", "session", "close", "volume", "adjusted_close"]].copy()
    data["day"] = np.asarray(data["session"], dtype="datetime64[D]")
    place = np.searchsorted(days, data["day"].to_numpy())
    on_session = (place < len(days)) & (days[np.minimum(place, len(days) - 1)] == data["day"])
    data["place"] = place
    traded = data[on_session & (data["volume"] > 0) & (data["close"] > 0)].sort_values(
        ["symbol", "place"]
    )
    without_trades = data[data["volume"] <= 0]

    # Which (session, ticker) have a bar with trades.
    has_bar = np.zeros_like(member)
    known = traded["symbol"].isin(column)
    has_bar[
        traded.loc[known, "place"].to_numpy(), traded.loc[known, "symbol"].map(column).to_numpy()
    ] = True
    member_sessions = member.sum(axis=0)
    with_bar = (member & has_bar).sum(axis=0)
    per_session = (member & has_bar).sum(axis=1)

    under_covered = []
    for index, symbol in enumerate(symbols):
        if (
            member_sessions[index]
            and with_bar[index] / member_sessions[index] < UNDER_COVERED_SHARE
        ):
            under_covered.append(
                {
                    "symbol": symbol,
                    "member_sessions": int(member_sessions[index]),
                    "with_bar": int(with_bar[index]),
                    "share": round(float(with_bar[index] / member_sessions[index]), 4),
                }
            )
    under_covered.sort(key=lambda item: (item["share"], item["symbol"]))

    ends_early: list[dict[str, Any]] = []
    flat_runs: list[dict[str, Any]] = []
    large_moves: list[dict[str, Any]] = []
    adjusted_away = 0
    last_traded: dict[str, date] = {}
    for symbol, bars in traded.groupby("symbol", sort=True):
        places = bars["place"].to_numpy()
        close = bars["close"].to_numpy(dtype=float)
        adjusted = bars["adjusted_close"].to_numpy(dtype=float)
        last_day = sessions[int(places[-1])]
        last_traded[str(symbol)] = last_day

        after = len(sessions) - 1 - int(places[-1])
        if after > 0:
            before = adjusted[-1 - ENDING_LOOKBACK] if len(adjusted) > ENDING_LOOKBACK else None
            left = next(
                (end for _, end in reversed(list(spells.get(str(symbol), ()))) if end is not None),
                None,
            )
            ends_early.append(
                {
                    "symbol": symbol,
                    "last_bar": last_day,
                    "last_close": float(close[-1]),
                    "sessions_after": after,
                    "close_21_sessions_before": None if before is None else float(before),
                    "change": None
                    if before is None
                    else round(float(adjusted[-1] / before - 1), 4),
                    "left_index": left,
                    "named_failure": symbol in failures,
                }
            )

        # Runs of one close over consecutive bars with trades.
        starts = np.flatnonzero(np.append(True, close[1:] != close[:-1]))
        lengths = np.diff(np.append(starts, len(close)))
        for start, length in zip(starts, lengths, strict=True):
            if length >= FLAT_RUN_SESSIONS:
                flat_runs.append(
                    {
                        "symbol": symbol,
                        "first": sessions[int(places[start])],
                        "last": sessions[int(places[start + length - 1])],
                        "sessions": int(length),
                        "close": float(close[start]),
                    }
                )

        if len(close) > 1:
            raw_change = close[1:] / close[:-1] - 1
            adjusted_change = adjusted[1:] / adjusted[:-1] - 1
            adjusted_away += int(
                (
                    (np.abs(raw_change) >= RAW_MOVE)
                    & (np.abs(adjusted_change) < ADJUSTED_AWAY_BELOW)
                ).sum()
            )
            for index in np.flatnonzero(np.abs(adjusted_change) >= LARGE_MOVE):
                large_moves.append(
                    {
                        "symbol": symbol,
                        "session": sessions[int(places[index + 1])],
                        "raw_change": round(float(raw_change[index]), 4),
                        "adjusted_change": round(float(adjusted_change[index]), 4),
                    }
                )

    ends_early.sort(key=lambda item: (item["last_bar"], item["symbol"]))
    flat_runs.sort(key=lambda item: (-item["sessions"], item["symbol"]))
    large_moves.sort(key=lambda item: (-abs(item["adjusted_change"]), item["symbol"]))
    no_trades = (
        without_trades.groupby("symbol").size().sort_values(ascending=False).head(LISTED).items()
    )

    with_bars = set(traded["symbol"])
    total_member = int(member_sessions.sum())
    return {
        "sessions": len(sessions),
        "tickers": len(symbols),
        "tickers_with_bars": len(with_bars & set(symbols)),
        "tickers_without_bars": sorted(set(symbols) - with_bars),
        "rows": len(data),
        "rows_with_trades": len(traded),
        "rows_without_trades": len(without_trades),
        "no_trade_tickers": [{"symbol": symbol, "rows": int(rows)} for symbol, rows in no_trades],
        "days_in_one_fetch_only": days_in_one_fetch_only,
        "member_sessions": total_member,
        "member_sessions_with_bar": int(with_bar.sum()),
        "coverage": round(float(with_bar.sum() / total_member), 6) if total_member else 0.0,
        "members_with_bar_min": int(per_session.min()) if len(per_session) else 0,
        "members_with_bar_median": float(np.median(per_session)) if len(per_session) else 0.0,
        "members_with_bar_max": int(per_session.max()) if len(per_session) else 0,
        "under_covered": under_covered,
        "ends_early": ends_early,
        "flat_runs": flat_runs[:LISTED],
        "large_moves": large_moves[:LISTED],
        "moves_adjusted_away": adjusted_away,
        "failures": [
            {
                "symbol": symbol,
                "named_last_day": named,
                "last_bar_with_trades": last_traded.get(symbol),
                "agrees": last_traded.get(symbol) == named,
            }
            for symbol, named in sorted(failures.items())
            if symbol in spells
        ],
        "more_than_one_spell": sorted(s for s, found in spells.items() if len(found) > 1),
    }
