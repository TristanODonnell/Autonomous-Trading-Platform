"""The ideas the event test is declared for: each a card, fixed before anything is read.

A card is data, not code: the idea in a sentence, where it was published, why it should
hold, the rule that turns dates into holdings, and how its result is counted. Its hash
is over every field, so a card changed after its result was seen has another hash.

- **Measured only** (``MEASURED_ONLY``): what a run could see is worked out (``--reach``:
  no edge and no p-value read out), and a run is refused. An idea is declared to be run
  once the user has confirmed its card and the rule its result is read by.

**The dividend month** (direction board, idea 2; the user's choice 2026-12-01, "The
published rule"). A stock is held "on" for the calendar month a dividend is predicted
in from its own past payments, and is compared with the other dividend payers that
month. Not chosen: the days before the predicted date (a variant of our own, with more
to choose), and both together. The lags are the rule as summaries of the paper give it:
the card is checked against the paper itself before it is confirmed.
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

# Ideas whose reach is worked out and whose run is refused (module docstring).
MEASURED_ONLY: frozenset[str] = frozenset({DIVIDEND_MONTH.name})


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
    return "\n".join(lines)
