"""Fixed lists of names: a membership that never changes.

A daily history takes its names from an index's membership, day by day
(``index_constituents_service.py``). Some work is declared on a short list fixed in
advance and not on an index: Lane 1's rule is the one published for five funds, with a
sixth that holds what is out (strategy roadmap, section 3a; decided with the user on
2026-12-14). A list is handed to the builders as a membership in which every name is a
member on every day, so nothing downstream needs a second path.

A list says which names, and nothing about what each one is for: the rule that reads a
list names the roles (which fund is the cash, for one).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .index_constituents_service import IndexConstituents, MembershipSpell

# A list's names are members from before any bar there is. A plain early date and not
# ``date.min``: a column of nanosecond timestamps, pandas' usual kind, holds no day
# before 1677, so the earliest date there is would break the first reader that makes one.
ALWAYS = date(1900, 1, 1)


@dataclass(frozen=True)
class NameList:
    """A named, fixed list of tickers, with a line that says what it is."""

    name: str
    symbols: tuple[str, ...]
    said: str

    def __post_init__(self) -> None:
        if not self.name or not self.said:
            raise ValueError("a list has a name and a line that says what it is")
        if not self.symbols:
            raise ValueError(f"list {self.name!r} has no names")
        for symbol in self.symbols:
            if not symbol or symbol != symbol.strip().upper():
                raise ValueError(f"list {self.name!r}: {symbol!r} is not a ticker in capitals")
        if len(set(self.symbols)) != len(self.symbols):
            raise ValueError(f"list {self.name!r} names a ticker twice")


# Lane 1's six (strategy roadmap, section 3a): the paper's five asset classes as funds,
# and the fund the slice that is out is held in.
FABER_FUNDS = NameList(
    name="faber_funds",
    symbols=("SPY", "EFA", "IEF", "DBC", "VNQ", "BIL"),
    said=(
        "Faber's five asset classes as funds (US large stocks, developed markets outside "
        "the US, US Treasuries of 7 to 10 years, commodities, US property trusts) and the "
        "Treasury-bill fund that holds what is out"
    ),
)

NAME_LISTS: dict[str, NameList] = {found.name: found for found in (FABER_FUNDS,)}


def name_list(name: str) -> NameList:
    """The list called ``name``; a name no list has is an error that says which exist."""
    try:
        return NAME_LISTS[name]
    except KeyError:
        known = ", ".join(sorted(NAME_LISTS))
        raise ValueError(f"no list of names is called {name!r}; the lists are: {known}") from None


def name_list_constituents(names: NameList) -> IndexConstituents:
    """The list as a membership, under the list's own name: every name a member on every
    day."""
    return IndexConstituents(
        index_name=names.name,
        spells=[MembershipSpell(symbol=symbol, start=ALWAYS, end=None) for symbol in names.symbols],
    )
