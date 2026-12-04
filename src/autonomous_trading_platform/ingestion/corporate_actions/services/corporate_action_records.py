"""The provider's corporate-action records, read as they come (the wider bench).

A record is one event the provider files under a ticker's letters: a cash dividend, a
split, a spin-off, a merger, a change of name. The provider returns one list per kind,
and an item carries no kind of its own: the list's key is the kind.

This module is the arithmetic alone. It turns one item into one row and keeps the whole
item beside the few values read out of it, so nothing is lost for a kind nothing here
interprets. It decides nothing about whose a record is: the letters of a record are a
label, used by one company after another, and telling the companies apart is the work
of what reads these rows (research plan, "the design look of the dividend records").
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from typing import Any, NamedTuple, TypeVar

# Where a record's day is read: the first of these it holds. A dividend or a split has
# an ex-date, a merger an effective date; a change of name has only the day the
# provider processed it.
DAY_FIELDS = ("ex_date", "effective_date", "process_date")
# The ticker the event happens to. The provider names it differently by kind: a merger
# has the company bought, a spin-off the parent, a change of name the old ticker.
SYMBOL_FIELDS = ("symbol", "acquiree_symbol", "source_symbol", "old_symbol")
# The other ticker of a record that has two: the new name, the company spun off, the
# buyer.
NEW_SYMBOL_FIELDS = ("new_symbol", "acquirer_symbol")
# The kinds whose ``rate`` is dollars a share. A stock dividend's ``rate`` is shares.
CASH_KINDS = frozenset({"cash_dividends", "cash_mergers"})
CASH_FIELDS = ("cash", "rate")

_Read = TypeVar("_Read")


class RecordRow(NamedTuple):
    """One record, in the columns of the dataset and in their order."""

    kind: str
    record_id: str
    symbol: str | None
    day: date
    day_field: str
    process_date: date | None
    cash: float | None
    old_rate: float | None
    new_rate: float | None
    special: bool | None
    new_symbol: str | None
    raw: str


def months(first: date, last: date) -> list[tuple[date, date]]:
    """The calendar months from ``first`` to ``last``, the two ends cut to the window:
    the first and last day of each stretch to ask for. Empty when ``last`` is before
    ``first``."""
    found: list[tuple[date, date]] = []
    start = first
    while start <= last:
        after = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
        found.append((start, min(last, after - timedelta(days=1))))
        start = after
    return found


def read_item(kind: str, item: Mapping[str, Any]) -> RecordRow | None:
    """One item of the list ``kind`` as a row; None when it has no id or no day.

    Nothing is judged here: a cash amount of zero or less is kept as it came, and so is
    a kind the platform has no name for. The whole item is kept as JSON with its keys in
    order, so two pulls of one record give the same text.
    """
    record_id = _text(item.get("id"))
    day_field, day = _first(item, DAY_FIELDS, _day)
    if record_id is None or day is None or day_field is None:
        return None
    special = item.get("special")
    return RecordRow(
        kind=kind,
        record_id=record_id,
        symbol=_first(item, SYMBOL_FIELDS, _text)[1],
        day=day,
        day_field=day_field,
        process_date=_day(item.get("process_date")),
        cash=_first(item, CASH_FIELDS, _number)[1] if kind in CASH_KINDS else None,
        old_rate=_number(item.get("old_rate")),
        new_rate=_number(item.get("new_rate")),
        special=special if isinstance(special, bool) else None,
        new_symbol=_first(item, NEW_SYMBOL_FIELDS, _text)[1],
        raw=json.dumps(dict(item), sort_keys=True, separators=(",", ":"), default=str),
    )


def _first(
    item: Mapping[str, Any], keys: tuple[str, ...], read: Callable[[Any], _Read | None]
) -> tuple[str | None, _Read | None]:
    """The first of ``keys`` the item holds a readable value under, and that value."""
    for key in keys:
        found = read(item.get(key))
        if found is not None:
            return key, found
    return None, None


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _day(value: Any) -> date | None:
    text = _text(value)
    if text is None:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None
