"""Dividend ex-dates of a daily history, read from two sources that have to agree.

The event test's first use (direction board P1; idea 2, the dividend month) needs every
name's ex-dividend dates over a daily history. Two sources hold them and neither is
enough alone (research plan, "The provider's dividend records against the price steps";
decided with the user on 2026-12-01: both, and the prices lead).

- **The price step.** A daily history holds each close twice: as traded, and restated by
  the provider for splits, dividends and spin-offs. A dividend ``d`` going ex on a
  session scales every earlier restated close by ``1 - d / close before``, so the ratio
  of the two closes steps by that part of the price on the ex-date and on no other day.
  The bars were asked for by the ticker a company had on a day it was an index member
  and follow the company through a change of ticker, so its steps are all there.
- **The provider's record.** It names the ex-date and the amount. It is filed under the
  ticker of its day: a company that changed ticker has no record under its other one,
  and a ticker two companies have used carries the records of both.

**The allowance.** A restated close is rounded to the nearest cent, and that moves the
ratio a little on every session. The most it can add to a step is half a cent over each
of the two restated closes, so the allowance is set date by date: tight at a price of
$300, loose at $5. Measured on 141,685 sessions of 60 names: nothing but a dividend
passes it, where one threshold for every price made 559 false dates and lost 66 real
ones.

**What a date is read as.**

- ``confirmed``: a record, and a step of its amount on the day.
- ``price_only``: a step of a dividend's size and no record of any kind that day. In the
  sample these are the dividends of a company whose record sits under another ticker
  (about 7% of all). Kept and labelled, so a test can be read with and without them.
- ``too_small``: a record whose part of the price cannot be told from rounding; the step
  does not contradict it.
- ``disagrees``: a record, and the step is not its amount. Not a dividend of this price
  series: another company's record under the same letters, or a series the provider
  restated with another company's dividend. Kept to be looked at, never an event.

Not read as a dividend, and counted: a step on a day with a record of another kind, a
step of a tenth of the price or more with no record (a split or a spin-off), and a step
the other way. Rounding goes both ways and a dividend one way, so the count of steps the
other way is the control on the allowance: it should be next to nothing.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

CONFIRMED = "confirmed"
PRICE_ONLY = "price_only"
TOO_SMALL = "too_small"
DISAGREES = "disagrees"
VERDICTS = (CONFIRMED, PRICE_ONLY, TOO_SMALL, DISAGREES)
# The verdicts that are a dividend of the price series.
DIVIDENDS = (CONFIRMED, PRICE_ONLY, TOO_SMALL)

# A restated close is rounded to the nearest cent: it is off by half a cent at most.
HALF_CENT = 0.005
# The allowance is the most rounding can add to a step, and 2% more: the measurement the
# rule rests on allowed 2%, and nothing but a dividend passed it.
ROUNDING_SLACK = 1.02
# A step is a record's amount when it is within the allowance and this part of the amount
# (the provider's own close of the day before can differ from the feed's by a little).
AMOUNT_TOLERANCE = 0.02
# A record's part of the price is seen in a step from this many allowances up.
TELLS_FROM = 2.0
# A cash dividend takes a small part of the price. A step of this much with no record is
# a split or a spin-off.
LARGEST_DIVIDEND_STEP = 0.10
# A price-only step from here up is listed in the report: larger than a usual dividend.
LARGE_PRICE_ONLY = 0.03
# The most rows of one list in the report.
LISTED = 50

COLUMNS = [
    "symbol",
    "session",
    "verdict",
    "part",
    "allowance",
    "close_before",
    "cash",
    "records",
    "special",
]


def readable(close: Any, adjusted: Any) -> Any:
    """Whether a bar's two closes can be read: both positive numbers, and the restated
    one more than half a cent (less is not a price rounded to a cent)."""
    with np.errstate(invalid="ignore"):
        return np.isfinite(close) & np.isfinite(adjusted) & (close > 0) & (adjusted > HALF_CENT)


def step_and_allowance(
    close: Any, adjusted: Any, close_before: Any, adjusted_before: Any
) -> tuple[Any, Any]:
    """The part of the price a bar's ratio stepped by since the bar before it, and the
    most rounding can leave there. The one arithmetic of a step: a ticker's history and
    a security's bars are both read with it.

    Each restated close is within half a cent of what it was rounded from. The ratio of
    the two is furthest off when the one before was rounded up and this one down:
    (1 + h / this one) / (1 - h / the one before) - 1. At usual prices that is half a
    cent over each of the two; at a restated price under a dollar it is a little more.
    """
    factor = adjusted / close
    factor_before = adjusted_before / close_before
    part = 1.0 - factor_before / factor
    furthest = (1.0 + HALF_CENT / adjusted) / (1.0 - HALF_CENT / adjusted_before) - 1.0
    return part, ROUNDING_SLACK * furthest + 1e-9


def agrees(part: Any, allowance: Any, expected: Any) -> Any:
    """Whether a step is a record's amount: ``expected`` is the record's cash over the
    close before."""
    return np.abs(part - expected) <= allowance + AMOUNT_TOLERANCE * expected


def tells(expected: Any, allowance: Any) -> Any:
    """Whether a record's part of the price is large enough to be seen in a step."""
    return expected > TELLS_FROM * allowance


def price_steps(history: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Every row of a daily history that has a row of its ticker before it, with the part
    of the price its ratio stepped by, and how many rows were not read.

    ``history``: symbol, session, close (as traded), adjusted_close. ``part`` is
    ``1 - factor before / factor`` with ``factor = adjusted_close / close``: a dividend
    ``d`` gives ``d / close before``, a split of two for one a half, and a session with
    nothing gives what rounding left. ``allowance`` is the most rounding can leave.

    Not read: a row whose two closes are not both positive numbers, and the earlier of
    two rows of one ticker and day.
    """
    frame = pd.DataFrame(
        {
            "symbol": history["symbol"].astype(str).to_numpy(),
            "session": pd.to_datetime(history["session"]).to_numpy(),
            "close": history["close"].astype(float).to_numpy(),
            "adjusted_close": history["adjusted_close"].astype(float).to_numpy(),
        }
    )
    close, adjusted = frame["close"].to_numpy(), frame["adjusted_close"].to_numpy()
    read = readable(close, adjusted)
    kept = frame[read].drop_duplicates(["symbol", "session"], keep="last")
    not_read = len(frame) - len(kept)
    ordered = kept.sort_values(["symbol", "session"], ignore_index=True)
    by_name = ordered.groupby("symbol", sort=False)
    ordered["close_before"] = by_name["close"].shift(1)
    ordered["adjusted_before"] = by_name["adjusted_close"].shift(1)
    ordered["session_before"] = by_name["session"].shift(1)
    ordered["session_after"] = by_name["session"].shift(-1)
    steps = ordered[ordered["close_before"].notna()].reset_index(drop=True)
    steps["part"], steps["allowance"] = step_and_allowance(
        steps["close"], steps["adjusted_close"], steps["close_before"], steps["adjusted_before"]
    )
    return steps, not_read


def read_dividend_dates(
    history: pd.DataFrame,
    dividends: pd.DataFrame,
    other_days: Iterable[tuple[str, date]] = (),
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The dividend dates of ``history`` and a report of what was found.

    ``dividends``: the provider's cash dividends for the history's tickers, one row a
    record: symbol, session (the ex-date), cash (a share), and special when the provider
    marks it. ``other_days``: (ticker, day) of every record of another kind.

    Returns the dates (``COLUMNS``; one row per ticker per date, a ``session`` a date) and
    the report as ``DividendDatesReport`` holds it.

    Raises ValueError when a record's amount is not a positive number.
    """
    steps, not_read = price_steps(history)
    paid = _record_days(dividends)
    rows = steps.merge(paid, on=["symbol", "session"], how="left")
    others = _other_days(other_days)
    rows = rows.merge(others, on=["symbol", "session"], how="left")

    part = rows["part"].to_numpy()
    allowance = rows["allowance"].to_numpy()
    has = rows["cash"].notna().to_numpy()
    other = rows["other"].notna().to_numpy()
    expected = np.where(has, rows["cash"].to_numpy() / rows["close_before"].to_numpy(), 0.0)
    within = agrees(part, allowance, expected)
    told = tells(expected, allowance)
    split_like = (part >= LARGEST_DIVIDEND_STEP) | (
        part <= 1.0 - 1.0 / (1.0 - LARGEST_DIVIDEND_STEP)
    )
    # A step past the allowance on a day without a dividend record.
    loose = ~has & (np.abs(part) > allowance)

    verdict = np.full(len(rows), "", dtype=object)
    judged = has & ~other
    verdict[judged & within & told] = CONFIRMED
    verdict[judged & within & ~told] = TOO_SMALL
    verdict[judged & ~within] = DISAGREES
    verdict[loose & ~other & ~split_like & (part > 0)] = PRICE_ONLY
    rows["verdict"] = verdict

    found = rows[rows["verdict"] != ""].reset_index(drop=True)
    dates = pd.DataFrame(
        {
            "symbol": found["symbol"].to_numpy(),
            "session": [stamp.date() for stamp in found["session"]],
            "verdict": found["verdict"].to_numpy(),
            "part": found["part"].to_numpy(),
            "allowance": found["allowance"].to_numpy(),
            "close_before": found["close_before"].to_numpy(),
            "cash": found["cash"].to_numpy(),
            "records": found["records"].fillna(0).astype(int).to_numpy(),
            # True, False, or None on a date without a record: kept as they are, so a
            # column of nothing but True and False does not become numpy's own.
            "special": pd.Series(
                [None if pd.isna(value) else bool(value) for value in found["special"]],
                dtype=object,
            ),
        },
        columns=COLUMNS,
    )

    counts = {name: int((found["verdict"] == name).sum()) for name in VERDICTS}
    is_dividend = found["verdict"].isin(DIVIDENDS)
    price_only = found[found["verdict"] == PRICE_ONLY]
    disagrees = found[found["verdict"] == DISAGREES]
    wrong_days = set(zip(disagrees["symbol"], disagrees["session"], strict=True))
    near = sum(
        (symbol, before) in wrong_days or (symbol, after) in wrong_days
        for symbol, before, after in zip(
            price_only["symbol"],
            price_only["session_before"],
            price_only["session_after"],
            strict=True,
        )
    )
    large = price_only[price_only["part"] >= LARGE_PRICE_ONLY]
    splits = rows[loose & ~other & split_like]
    other_way = rows[loose & ~other & ~split_like & (part < 0)]
    price_only_names = _names(price_only)
    report: dict[str, Any] = {
        "names": int(history["symbol"].nunique()),
        "sessions_read": len(steps),
        "rows_not_read": not_read,
        "records": len(dividends),
        "record_days": len(paid),
        "record_days_outside": len(paid) - int(has.sum()),
        "record_days_with_another_record": int((has & other).sum()),
        **counts,
        "names_with_dates": int(found.loc[is_dividend, "symbol"].nunique()),
        "special_days": int(sum(value is True for value in dates["special"])),
        "by_year": _by_year(found),
        "disagreeing": _names(disagrees),
        "price_only_name_count": len(price_only_names),
        "price_only_names": price_only_names[:LISTED],
        "price_only_near_a_record": int(near),
        "large_price_only_count": len(large),
        "large_price_only": _steps(large),
        "other_record_steps": int((loose & other).sum()),
        "split_like_count": len(splits),
        "split_like_steps": _steps(splits),
        "other_way_count": len(other_way),
        "other_way_steps": _steps(other_way),
    }
    return dates, report


def _record_days(dividends: pd.DataFrame) -> pd.DataFrame:
    """The records as ticker-days: the amounts of one day added, special when any is."""
    columns = ["symbol", "session", "cash", "special", "records"]
    if len(dividends) == 0:
        return pd.DataFrame(
            {
                "symbol": pd.Series(dtype=str),
                "session": pd.Series(dtype="datetime64[ns]"),
                "cash": pd.Series(dtype=float),
                "special": pd.Series(dtype=object),
                "records": pd.Series(dtype=float),
            },
            columns=columns,
        )
    cash = dividends["cash"].astype(float).to_numpy()
    if not (np.isfinite(cash) & (cash > 0)).all():
        raise ValueError("a dividend's amount is a positive number")
    special = np.zeros(len(dividends), dtype=bool)
    if "special" in dividends:
        # Not given reads as not special.
        special = np.array([value is True or value == 1 for value in dividends["special"]])
    frame = pd.DataFrame(
        {
            "symbol": dividends["symbol"].astype(str).to_numpy(),
            "session": pd.to_datetime(dividends["session"]).to_numpy(),
            "cash": cash,
            "special": special,
        }
    )
    days = frame.groupby(["symbol", "session"], as_index=False).agg(
        cash=("cash", "sum"), special=("special", "any"), records=("cash", "size")
    )
    return days[columns]


def _other_days(other_days: Iterable[tuple[str, date]]) -> pd.DataFrame:
    days = sorted({(str(symbol), pd.Timestamp(day)) for symbol, day in other_days})
    return pd.DataFrame(
        {
            "symbol": pd.Series([symbol for symbol, _ in days], dtype=str),
            "session": pd.Series([day for _, day in days], dtype="datetime64[ns]"),
            "other": pd.Series([True] * len(days), dtype=object),
        }
    )


def _by_year(found: pd.DataFrame) -> list[dict[str, int]]:
    if found.empty:
        return []
    table = (
        found.groupby([found["session"].dt.year, "verdict"])
        .size()
        .unstack(fill_value=0)
        .sort_index()
    )
    return [
        {"year": int(year), **{name: int(line.get(name, 0)) for name in VERDICTS}}
        for year, line in table.iterrows()
    ]


def _names(found: pd.DataFrame) -> list[dict[str, Any]]:
    """Each ticker's dates: how many, the first and the last; the most dates first."""
    if found.empty:
        return []
    by_name = found.groupby("symbol")["session"].agg(["size", "min", "max"])
    ordered = by_name.sort_values(["size"], ascending=False, kind="stable")
    return [
        {
            "symbol": str(symbol),
            "dates": int(line["size"]),
            "first": line["min"].date(),
            "last": line["max"].date(),
        }
        for symbol, line in ordered.iterrows()
    ]


def _steps(rows: pd.DataFrame) -> list[dict[str, Any]]:
    """The largest steps of a set, in ticker and day order."""
    largest = rows.reindex(rows["part"].abs().sort_values(ascending=False, kind="stable").index)
    listed = largest.head(LISTED).sort_values(["symbol", "session"])
    return [
        {"symbol": str(symbol), "session": session.date(), "part": float(part)}
        for symbol, session, part in zip(
            listed["symbol"], listed["session"], listed["part"], strict=True
        )
    ]
