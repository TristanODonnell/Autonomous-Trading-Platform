"""The broker activity file: one JSON object per line, as the broker returned it.

Field names are the ones Alpaca's account-activities endpoint returns (checked against
alpaca-py 0.43.2, ``alpaca.trading.models.TradeActivity`` / ``NonTradeActivity``):

trade (``activity_type`` = ``FILL``)::

    {"id": "20261103145652123::9f1c...", "activity_type": "FILL",
     "transaction_time": "2026-11-03T20:56:52.123Z", "type": "fill",
     "price": "331.52", "qty": "3", "side": "buy", "symbol": "AAPL",
     "leaves_qty": "0", "order_id": "<broker order id>", "cum_qty": "3",
     "order_status": "filled"}

non-trade (dividend, fee, interest, journal, ...)::

    {"id": "20261103000000000::5b2e...", "activity_type": "DIV", "date": "2026-11-03",
     "net_amount": "12.40", "symbol": "DIA", "qty": "48", "per_share_amount": "0.2583",
     "description": ""}

Nothing here opens a file or a socket; the CLI does the reading.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from autonomous_trading_platform.contracts.accounting.ledger_replay import (
    FILL_ACTIVITY_TYPE,
    BrokerActivity,
)
from autonomous_trading_platform.contracts.common.enums import Side

_NEW_YORK = ZoneInfo("America/New_York")
# Non-trade activities the broker cancelled never moved the account.
_CANCELED_STATUS = "canceled"
_REQUIRED_FILL_FIELDS = ("transaction_time", "order_id", "symbol", "side", "qty", "price")


class ActivityFormatError(ValueError):
    """A line of the activity file is not a broker activity the replay can read."""


@dataclass(frozen=True)
class ActivityReadResult:
    activities: tuple[BrokerActivity, ...]
    after_cutoff_ignored: int
    canceled_ignored: int
    duplicates_ignored: int


def parse_activity(raw: dict[str, Any]) -> BrokerActivity | None:
    """One raw activity object -> contract. None for a cancelled non-trade activity."""
    activity_id = raw.get("id")
    activity_type = raw.get("activity_type")
    if not activity_id or not activity_type:
        raise ActivityFormatError(f"activity without id / activity_type: {raw!r}")
    activity_type = str(activity_type).upper()

    if activity_type == FILL_ACTIVITY_TYPE:
        missing = [name for name in _REQUIRED_FILL_FIELDS if raw.get(name) in (None, "")]
        if missing:
            raise ActivityFormatError(f"FILL activity {activity_id} is missing {missing}")
        return BrokerActivity(
            id=str(activity_id),
            activity_type=activity_type,
            effective_at=_parse_timestamp(raw["transaction_time"]),
            order_id=str(raw["order_id"]),
            symbol=str(raw["symbol"]).upper(),
            side=_parse_side(str(raw["side"])),
            qty=_decimal(raw["qty"], "qty", activity_id),
            price=_decimal(raw["price"], "price", activity_id),
            cum_qty=_optional_decimal(raw.get("cum_qty"), "cum_qty", activity_id),
            leaves_qty=_optional_decimal(raw.get("leaves_qty"), "leaves_qty", activity_id),
            fill_type=str(raw["type"]) if raw.get("type") else None,
            order_status=str(raw["order_status"]) if raw.get("order_status") else None,
        )

    if str(raw.get("status") or "").lower() == _CANCELED_STATUS:
        return None
    raw_date = raw.get("date")
    if not raw_date:
        raise ActivityFormatError(f"{activity_type} activity {activity_id} has no date")
    activity_date = date.fromisoformat(str(raw_date)[:10])
    return BrokerActivity(
        id=str(activity_id),
        activity_type=activity_type,
        effective_at=datetime.combine(activity_date, time.min, tzinfo=_NEW_YORK).astimezone(UTC),
        symbol=str(raw["symbol"]).upper() if raw.get("symbol") else None,
        qty=_optional_decimal(raw.get("qty"), "qty", activity_id),
        price=_optional_decimal(raw.get("price"), "price", activity_id),
        activity_date=activity_date,
        net_amount=_optional_decimal(raw.get("net_amount"), "net_amount", activity_id)
        or Decimal("0"),
        description=str(raw["description"]) if raw.get("description") else None,
    )


def read_activity_lines(lines: Iterable[str], *, before: datetime) -> ActivityReadResult:
    """Parse the file's lines; activities at or after ``before`` are not kept.

    A line after the cut-off is dropped as soon as its time is known; its contents
    never reach the replay. Blank lines are skipped. A repeated activity id (two
    overlapping exports appended to one file) is kept once.
    """
    kept: dict[str, BrokerActivity] = {}
    after_cutoff = canceled = duplicates = 0
    for number, line in enumerate(lines, start=1):
        text = line.strip()
        if not text:
            continue
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ActivityFormatError(f"line {number}: not JSON ({exc.msg})") from exc
        if not isinstance(raw, dict):
            raise ActivityFormatError(f"line {number}: expected one JSON object per line")
        try:
            activity = parse_activity(raw)
        except ActivityFormatError as exc:
            raise ActivityFormatError(f"line {number}: {exc}") from exc
        if activity is None:
            canceled += 1
            continue
        if activity.effective_at >= before:
            after_cutoff += 1
            continue
        if activity.id in kept:
            duplicates += 1
            continue
        kept[activity.id] = activity
    ordered = sorted(kept.values(), key=lambda a: (a.effective_at, a.id))
    return ActivityReadResult(
        activities=tuple(ordered),
        after_cutoff_ignored=after_cutoff,
        canceled_ignored=canceled,
        duplicates_ignored=duplicates,
    )


def activity_lines(raw_activities: Iterable[dict[str, Any]]) -> Iterator[str]:
    """Raw broker activity objects -> file lines (compact JSON, keys as received)."""
    for raw in raw_activities:
        yield json.dumps(raw, separators=(",", ":"), sort_keys=True, default=str)


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _parse_side(value: str) -> Side:
    normalized = value.lower()
    if normalized == "buy":
        return Side.BUY
    if normalized in {"sell", "sell_short"}:
        return Side.SELL
    raise ActivityFormatError(f"unsupported side {value!r}")


def _decimal(value: Any, name: str, activity_id: Any) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ActivityFormatError(f"activity {activity_id}: {name}={value!r}") from exc


def _optional_decimal(value: Any, name: str, activity_id: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    return _decimal(value, name, activity_id)
