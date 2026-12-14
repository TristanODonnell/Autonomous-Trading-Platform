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

**The earnings month** (direction board, idea 6; the user's go-ahead 2026-12-02). A
stock is held "on" for the calendar month its results are expected in, from its own
announcements a year before, and is compared with the other regular announcers that
month. The rule is the paper's "previous year" method (Lamont and Frazzini 2007, read in
full 2026-12-02; ``earnings_month.py``), with what differs here said on the card's page
in the research plan: every stock at the same weight where the paper weights by size,
the twelve months of a regular announcer ending two back, and the month before read as
far as the decision sees it.

What a run could see was worked out for this card first (2026-12-02, the hash below): an
edge of 4.42% a year, 1.75 bp a session, is found four times in five, which is 59% of
the size the paper gives for the largest tenth of companies. The card was confirmed by
the user that day with that in hand, before any result of the idea was read ("Confirm,
go"):

- **At least 20 names a basket, kept.** Few companies announce in June, September and
  December, so an eighth of the held sessions are not counted (268 of 2,316). A lower
  floor is another card, with its own reach.
- **The level, kept at 10%**, as the dividend month's. This is the second idea run on the
  event test: two looks at 10% each make it 19% that one passes by luck alone.
- **Read by the dividend month's rule** ("Pass + both halves"): ``reading.py``.

**The dividend month off the index** (direction board, P5, piece 4; the user's choice
2026-12-11, "Build the top 3,000"). The dividend month's rule to the letter, on a bench,
with every name left out that is the S&P 500's: a name whose security the index's member
days own, or that traded under an index ticker's letters while that ticker was in the
index (``bench_loader.index_names``). The dividend month's one run read the 500's names;
it read none of these. A name left out is not held, and its moves are not in the
market's move: the market here is the names counted. The card was measured first, on
the stored bench of the top 3,000 (found four times in five at 2.51% a year), and then
confirmed by the user with that in hand (2026-12-13, "Confirm, run after merge").
Its one run (2026-12-13): no finding.

**The earnings month off the index** (direction board, P5, piece 4; the user's choice
2026-12-14, after the dividend month off the index read no finding). The earnings
month's rule to the letter, on the bench of the top 3,000 with its own earnings dates,
the index's names left out as the dividend month off the index leaves them. The earnings
month's one run read the 500's names; it read none of these. Declared measured only:
what a run could see is worked out first, and the user confirms the card with that in
hand before any run. Measured 2026-12-14 on the top 3,000 with its own earnings dates
(found four times in five only at 6.36% a year, 86% of the paper's size); the user
chose not to run it, so it stays measured only and no look is spent.

**A card grows, and an old card keeps its hash.** The fields the earnings month needed
(``events``, ``exactly``, ``not_month_before``) came after the dividend month's card was
confirmed, and ``index_members_out`` after the earnings month's. A field added later is
hashed only on a card that sets it to something other than its default, so a confirmed
card has the hash it was confirmed under.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from typing import Any

from . import earnings_month
from .gap import MIN_BASKET
from .predicted_month import LAGS, PAYER_MONTHS

# The dates an idea's rule reads: the dividend dates table, or the earnings dates table.
DIVIDENDS = "dividends"
EARNINGS = "earnings"
# The fields added after the first card was confirmed, and the value each has on a card
# that does not use it (module docstring).
_ADDED_LATER: dict[str, Any] = {
    "events": DIVIDENDS,
    "exactly": None,
    "not_month_before": False,
    "index_members_out": False,
}


@dataclass(frozen=True)
class Idea:
    name: str
    # The idea in a sentence, and the direction it is declared in.
    said: str
    published: str
    # Why it should hold: an idea with no reason is a pattern.
    reason: str
    # An event is predicted in a month the name had one this many months before.
    lags: tuple[int, ...]
    # A name is counted (a payer, a regular announcer) by its events in this many
    # months, the last of them two back.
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
    # The dates the rule reads (``DIVIDENDS`` or ``EARNINGS``).
    events: str = DIVIDENDS
    # A name is counted with exactly this many events in its months; None: with one or
    # more.
    exactly: int | None = None
    # An event of the month before that the decision can see takes the prediction away.
    not_month_before: bool = False
    # The names of the history that are an index's are not counted: not held, and not in
    # the market's move. Only a bench says which they are (``bench_loader.index_names``).
    index_members_out: bool = False

    def content_hash(self) -> str:
        card = asdict(self)
        for name, unused in _ADDED_LATER.items():
            if card[name] == unused:
                del card[name]
        body = json.dumps(card, sort_keys=True, separators=(",", ":"))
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

EARNINGS_MONTH = Idea(
    name="earnings_month",
    said=(
        "In a calendar month its results are expected in, a stock earns more than the "
        "other regular announcers do that month."
    ),
    published=(
        "Lamont and Frazzini, The earnings announcement premium and trading volume, NBER "
        "Working Paper 13090 (2007)"
    ),
    reason=(
        "An announcement draws attention: small investors buy what catches their eye, "
        "and the price is pushed up around it."
    ),
    lags=earnings_month.LAGS,
    payer_months=earnings_month.MONTHS,
    min_basket=MIN_BASKET,
    events=EARNINGS,
    exactly=earnings_month.EXACTLY,
    not_month_before=True,
)

# The dividend month's card to the letter but for who is counted (module docstring).
DIVIDEND_MONTH_OFF_INDEX = replace(
    DIVIDEND_MONTH,
    name="dividend_month_off_index",
    said=(
        "In a calendar month a dividend is predicted for it, a stock that was never in "
        "the S&P 500 earns more than the other such dividend payers do that month."
    ),
    index_members_out=True,
)

# The earnings month's card to the letter but for who is counted (module docstring).
EARNINGS_MONTH_OFF_INDEX = replace(
    EARNINGS_MONTH,
    name="earnings_month_off_index",
    said=(
        "In a calendar month its results are expected in, a stock that was never in the "
        "S&P 500 earns more than the other such regular announcers do that month."
    ),
    index_members_out=True,
)

IDEAS: dict[str, Idea] = {
    DIVIDEND_MONTH.name: DIVIDEND_MONTH,
    EARNINGS_MONTH.name: EARNINGS_MONTH,
    DIVIDEND_MONTH_OFF_INDEX.name: DIVIDEND_MONTH_OFF_INDEX,
    EARNINGS_MONTH_OFF_INDEX.name: EARNINGS_MONTH_OFF_INDEX,
}

# Ideas whose reach is worked out and whose run is refused (module docstring). The
# dividend month's card and reading rule were confirmed on 2026-12-01, the earnings
# month's card on 2026-12-02, the card of the dividend month off the index on
# 2026-12-13. The earnings month off the index is measured first (2026-12-14).
MEASURED_ONLY: frozenset[str] = frozenset({EARNINGS_MONTH_OFF_INDEX.name})

# The hash of each card as the user confirmed it (module docstring): the card its reach
# was worked out for, the dividend month's on 2026-12-01, the earnings month's on
# 2026-12-02, the dividend month off the index's on 2026-12-13.
CONFIRMED: dict[str, str] = {
    DIVIDEND_MONTH.name: "5570627e393906dfabbbc4ebd6eadcf818e70caab3722d621d34cfeb1be523ac",
    EARNINGS_MONTH.name: "fe43123ced6ae5b394a320c8ac979b1d2d58446dffe97ca62bb947c266af16e5",
    DIVIDEND_MONTH_OFF_INDEX.name: (
        "54c38df1a7d740c3916d9a035595bf3802fb0ddb3bd7c7384de9bd0826a48863"
    ),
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


@dataclass(frozen=True)
class Words:
    """How a report names the two sides of an idea."""

    # What a name on the "on" side has: "a dividend predicted".
    predicted: str
    # The names it is compared with: "the other payers".
    others: str
    # One of the names counted: "payer".
    one: str


WORDS: dict[str, Words] = {
    DIVIDENDS: Words(predicted="a dividend predicted", others="the other payers", one="payer"),
    EARNINGS: Words(
        predicted="results expected",
        others="the other regular announcers",
        one="regular announcer",
    ),
}


def words_of(described: Mapping[str, Any]) -> Words:
    """The words for a card as ``Idea.describe`` gives it."""
    return WORDS[described.get("events", DIVIDENDS)]


def _rule_lines(described: Mapping[str, Any]) -> list[str]:
    lags = ", ".join(str(lag) for lag in described["lags"])
    months = described["payer_months"]
    if described.get("events", DIVIDENDS) == DIVIDENDS:
        return [
            f"  A dividend is predicted in a month the name paid {lags} months before.",
            f"  A payer: a payment in one of {months} months, the last of them two back.",
        ]
    unless = (
        ", unless it has announced again in the month before, as far as the decision sees"
        if described.get("not_month_before")
        else ""
    )
    exactly = described.get("exactly")
    counted = "one announcement or more" if exactly is None else f"exactly {exactly} announcements"
    return [
        f"  Results are expected in a month the company announced {lags} months before{unless}.",
        f"  A regular announcer: {counted} in {months} months, the last of them two back.",
    ]


def render_idea(described: Mapping[str, Any]) -> str:
    """An idea's card (``Idea.describe``) as lines to read."""
    lines = [
        f"Idea {described['name']}",
        f"  {described['said']}",
        f"  Published: {described['published']}",
        f"  Why it should hold: {described['reason']}",
        *_rule_lines(described),
        *(
            [
                "  A name that is the index's is not counted (its security the index's "
                "member days own, or it traded under an index ticker's letters while that "
                "ticker was in the index): it is not held, and its moves are not in the "
                "market's move."
            ]
            if described.get("index_members_out")
            else []
        ),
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
