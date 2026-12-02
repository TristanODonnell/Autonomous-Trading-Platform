"""The ideas the event test is declared for: each a card, fixed before anything is read.

A card is data, not code: the idea in a sentence, where it was published, why it should
hold, the rule that turns dates into holdings, and how its result is counted. Its hash
is over every field, so a card changed after its result was seen has another hash.

- **Measured only** (``MEASURED_ONLY``): what a run could see is worked out (``--reach``:
  no edge and no p-value read out), and a run is refused. An idea is declared to be run
  once the user has confirmed its card and the rule its result is read by.
- **Confirmed** (``CONFIRMED``): the hash of the card as the user confirmed it. An idea
  is run on that card alone (``why_not_run``): a card changed afterwards has another
  hash, and is refused until it is confirmed again, as another look.

**The dividend month** (direction board, idea 2; the user's choice 2026-12-01, "The
published rule"). A stock is held "on" for the calendar month a dividend is predicted
in from its own past payments, and is compared with the other dividend payers that
month. Not chosen: the days before the predicted date (a variant of our own, with more
to choose), and both together.

The card was checked against the paper itself (read in full, 2026-12-01) and confirmed
by the user that day, before any result of the idea was read:

- **The lags** ("Keep 3, 6, 9, 12 for all"). The paper sets them by how often a company
  pays, and uses 3, 6, 9 and 12 months for "a dividend of unknown frequency" (p. 644).
  The dividend dates here carry no such code, so every one of them is that case.
- **The level** ("Keep 10%"): one cell, a tenth of passes allowed to be luck.
- **Kept as they were, said to the user with the reason.** At least 20 names a basket
  (it decides nothing on the index: the smallest basket held had 83). A payer's twelve
  months end two back, where the paper's end one back: the month before is not over
  when the baskets are decided. Monthly payers, REITs and members incorporated abroad
  are held, where the paper leaves them out: the test is of the index as it is.
- **The rule its result is read by** ("Pass + both halves"): ``reading.py``.

What a run could see was worked out for this card (2026-12-01, the hash below): an
edge of 0.156% a month is found four times in five.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any

from .gap import MIN_BASKET
from .predicted_month import LAGS, PAYER_MONTHS


@dataclass(frozen=True)
class Idea:
    name: str
    # The idea in a sentence, and the direction it is declared in.
    said: str
    published: str
    # Why it should hold: an idea with no reason is a pattern.
    reason: str
    # A dividend is predicted in a month the name paid this many months before.
    lags: tuple[int, ...]
    # A payer: a payment in one of this many months, the last of them two back.
    payer_months: int
    # A day is counted when each basket holds at least this many names with a move.
    min_basket: int
    # The return a holding is measured on (the screen's kinds).
    returns: str = "residual"
    # How its result is counted: the cells of one run, and the share of passes that
    # may be luck.
    cells: int = 1
    q: float = 0.10
    # Draws of luck and their seed.
    flips: int = 10_000
    seed: int = 20261201

    def content_hash(self) -> str:
        body = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(body.encode("utf-8")).hexdigest()

    def describe(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "lags": list(self.lags),
            "hash": self.content_hash(),
            "measured_only": self.name in MEASURED_ONLY,
            # The card the user confirmed, and not one changed since.
            "confirmed": CONFIRMED.get(self.name) == self.content_hash(),
        }


DIVIDEND_MONTH = Idea(
    name="dividend_month",
    said=(
        "In a calendar month a dividend is predicted for it, a stock earns more than the "
        "other dividend payers do that month."
    ),
    published=(
        "Hartzmark and Solomon, The dividend month premium, Journal of Financial "
        "Economics 109 (2013)"
    ),
    reason="Buyers who want the income push the price up before the payment.",
    lags=LAGS,
    payer_months=PAYER_MONTHS,
    min_basket=MIN_BASKET,
)

IDEAS: dict[str, Idea] = {DIVIDEND_MONTH.name: DIVIDEND_MONTH}

# Ideas whose reach is worked out and whose run is refused (module docstring). None
# now: the dividend month's card and reading rule were confirmed on 2026-12-01.
MEASURED_ONLY: frozenset[str] = frozenset()

# The hash of each card as the user confirmed it (module docstring). The dividend
# month's is the card its reach was worked out for on 2026-12-01.
CONFIRMED: dict[str, str] = {
    DIVIDEND_MONTH.name: "5570627e393906dfabbbc4ebd6eadcf818e70caab3722d621d34cfeb1be523ac",
}


def why_not_run(idea: Idea) -> str | None:
    """Why ``idea`` may not be run; None when it may: the card the user confirmed."""
    if idea.name in MEASURED_ONLY:
        return f"idea {idea.name} is declared to be measured, not yet to be run"
    confirmed = CONFIRMED.get(idea.name)
    if confirmed is None:
        return f"idea {idea.name} has no confirmed card: it is not run"
    if confirmed != idea.content_hash():
        return (
            f"idea {idea.name} is not the card that was confirmed "
            f"({idea.content_hash()[:12]}, confirmed {confirmed[:12]}): it is not run"
        )
    return None


def idea_named(name: str) -> Idea:
    try:
        return IDEAS[name]
    except KeyError:
        known = ", ".join(sorted(IDEAS))
        raise ValueError(f"no idea is named {name!r} (there is: {known})") from None


def render_idea(described: dict[str, Any]) -> str:
    """An idea's card (``Idea.describe``) as lines to read."""
    lags = ", ".join(str(lag) for lag in described["lags"])
    lines = [
        f"Idea {described['name']}",
        f"  {described['said']}",
        f"  Published: {described['published']}",
        f"  Why it should hold: {described['reason']}",
        f"  A dividend is predicted in a month the name paid {lags} months before.",
        f"  A payer: a payment in one of {described['payer_months']} months, the last of "
        "them two back.",
        f"  Measured on the {described['returns']} return; a day is counted with at least "
        f"{described['min_basket']} names in each basket.",
        f"  Counted as {described['cells']} cell(s), {described['q']:.0%} of passes allowed "
        f"to be luck; {described['flips']} draws of luck, seed {described['seed']}.",
        f"  hash {described['hash']}",
    ]
    if described["measured_only"]:
        lines.append("  Declared to be measured, not yet to be run.")
    elif described["confirmed"]:
        lines.append("  Confirmed by the user: declared to be run once, on this card.")
    else:
        lines.append("  Not the card that was confirmed: not to be run.")
    return "\n".join(lines)
