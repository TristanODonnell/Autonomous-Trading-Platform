"""An idea's card: fixed before anything is read, and hashed over every field."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, fields, replace

import pytest

from autonomous_trading_platform.research.event_test import ideas
from autonomous_trading_platform.research.event_test.gap import MIN_BASKET
from autonomous_trading_platform.research.event_test.ideas import (
    CONFIRMED,
    DIVIDEND_MONTH,
    DIVIDEND_MONTH_OFF_INDEX,
    EARNINGS_MONTH,
    EARNINGS_MONTH_OFF_INDEX,
    IDEAS,
    MEASURED_ONLY,
    idea_named,
    render_idea,
    why_not_run,
)


def test_the_dividend_month_is_declared_as_the_published_rule():
    idea = idea_named("dividend_month")
    assert idea is DIVIDEND_MONTH
    assert {
        "dividend_month": idea,
        "earnings_month": EARNINGS_MONTH,
        "dividend_month_off_index": DIVIDEND_MONTH_OFF_INDEX,
        "earnings_month_off_index": EARNINGS_MONTH_OFF_INDEX,
    } == IDEAS
    assert (idea.lags, idea.payer_months, idea.min_basket) == ((3, 6, 9, 12), 12, MIN_BASKET)
    # It reads the dividend dates, and uses neither of the rule's later options.
    assert (idea.events, idea.exactly, idea.not_month_before) == ("dividends", None, False)
    # And it counts every member of what it is run on.
    assert idea.index_members_out is False
    # One cell, read on the return net of each name's market sensitivity.
    assert (idea.returns, idea.cells, idea.q) == ("residual", 1, 0.10)
    assert "Hartzmark and Solomon" in idea.published


def test_the_card_is_the_one_the_user_confirmed_and_is_declared_to_be_run():
    """Confirmed on 2026-12-01 with the rule its result is read by: the card what a run
    could see was worked out for, to the letter."""
    assert frozenset({"earnings_month_off_index"}) == MEASURED_ONLY
    assert CONFIRMED == {
        "dividend_month": "5570627e393906dfabbbc4ebd6eadcf818e70caab3722d621d34cfeb1be523ac",
        "earnings_month": "fe43123ced6ae5b394a320c8ac979b1d2d58446dffe97ca62bb947c266af16e5",
        "dividend_month_off_index": (
            "54c38df1a7d740c3916d9a035595bf3802fb0ddb3bd7c7384de9bd0826a48863"
        ),
    }
    assert DIVIDEND_MONTH.content_hash() == CONFIRMED["dividend_month"]
    described = DIVIDEND_MONTH.describe()
    assert described["measured_only"] is False and described["confirmed"] is True
    assert why_not_run(DIVIDEND_MONTH) is None


def test_a_card_changed_since_or_never_confirmed_is_not_run(monkeypatch):
    changed = replace(DIVIDEND_MONTH, lags=(3, 6))
    assert changed.describe()["confirmed"] is False
    assert why_not_run(changed) == (
        f"idea dividend_month is not the card that was confirmed "
        f"({changed.content_hash()[:12]}, confirmed 5570627e3939): it is not run"
    )
    another = replace(DIVIDEND_MONTH, name="another")
    assert why_not_run(another) == "idea another has no confirmed card: it is not run"
    # Declared to be measured comes first, whatever is confirmed.
    monkeypatch.setattr(ideas, "MEASURED_ONLY", frozenset({"dividend_month"}))
    assert why_not_run(DIVIDEND_MONTH) == (
        "idea dividend_month is declared to be measured, not yet to be run"
    )
    assert DIVIDEND_MONTH.describe()["measured_only"] is True


def test_the_hash_covers_every_field_of_the_card():
    base = DIVIDEND_MONTH.content_hash()
    assert len(base) == 64 and base == replace(DIVIDEND_MONTH).content_hash()
    other = {
        "name": "another",
        "said": "something else",
        "published": "nowhere",
        "reason": "none",
        "lags": (3, 6),
        "payer_months": 6,
        "min_basket": 5,
        "returns": "excess",
        "cells": 2,
        "q": 0.05,
        "flips": 100,
        "seed": 1,
        "events": "earnings",
        "exactly": 4,
        "not_month_before": True,
        "index_members_out": True,
    }
    # Every field of the card is in the list above: a field added later has to be too.
    assert set(other) == {field.name for field in fields(DIVIDEND_MONTH)}
    for name, value in other.items():
        assert replace(DIVIDEND_MONTH, **{name: value}).content_hash() != base, name


def test_a_field_added_later_is_hashed_only_on_a_card_that_sets_it():
    """The dividend month's card was confirmed before the earnings month's fields were
    there: it has the hash of the twelve fields it had then."""
    later = {"events", "exactly", "not_month_before", "index_members_out"}
    then = {name: value for name, value in asdict(DIVIDEND_MONTH).items() if name not in later}
    assert len(then) == 12
    body = json.dumps(then, sort_keys=True, separators=(",", ":"))
    assert hashlib.sha256(body.encode("utf-8")).hexdigest() == DIVIDEND_MONTH.content_hash()
    # A card that sets them is hashed over them: each on its own moves the hash.
    base = EARNINGS_MONTH.content_hash()
    for name, value in {"events": "dividends", "exactly": None, "not_month_before": False}.items():
        assert replace(EARNINGS_MONTH, **{name: value}).content_hash() != base, name
    assert replace(EARNINGS_MONTH, exactly=5).content_hash() != base
    # The earnings month's card came before ``index_members_out``: left as it is, the
    # field is not in the hash it was confirmed under; set, it is.
    assert base == CONFIRMED["earnings_month"]
    assert replace(EARNINGS_MONTH, index_members_out=True).content_hash() != base


def test_the_dividend_month_off_the_index_is_the_same_card_but_for_who_is_counted(monkeypatch):
    idea = idea_named("dividend_month_off_index")
    assert idea is DIVIDEND_MONTH_OFF_INDEX and idea.index_members_out is True
    # The published rule to the letter: its name, its sentence and who is counted differ.
    same = replace(
        idea, name=DIVIDEND_MONTH.name, said=DIVIDEND_MONTH.said, index_members_out=False
    )
    assert same == DIVIDEND_MONTH
    assert "never in the S&P 500" in idea.said
    # Another card: another hash. Confirmed by the user on 2026-12-13 with what a run
    # could see in hand: declared to be run once, on this card.
    assert idea.content_hash() != DIVIDEND_MONTH.content_hash()
    assert idea.content_hash() == CONFIRMED[idea.name]
    assert idea.name not in MEASURED_ONLY and why_not_run(idea) is None
    described = idea.describe()
    assert described["index_members_out"] is True
    assert described["measured_only"] is False and described["confirmed"] is True
    text = render_idea(described)
    assert "  A name that is the index's is not counted (" in text
    assert "it is not held, and its moves are not in the market's move." in text
    assert "paid 3, 6, 9, 12 months before" in text
    assert text.splitlines()[-1] == (
        "  Confirmed by the user: declared to be run once, on this card."
    )
    # A card that counts every member says nothing of it.
    for other in (DIVIDEND_MONTH, EARNINGS_MONTH):
        assert other.describe()["index_members_out"] is False
        assert "the index's" not in render_idea(other.describe())
    # The card with every member counted again is not the card confirmed: not run.
    changed = replace(idea, index_members_out=False)
    assert why_not_run(changed) == (
        "idea dividend_month_off_index is not the card that was confirmed "
        f"({changed.content_hash()[:12]}, confirmed 54c38df1a7d7): it is not run"
    )
    assert changed.describe()["confirmed"] is False
    # With no card of it confirmed it is not run; declared to be measured comes first.
    monkeypatch.setattr(ideas, "CONFIRMED", {})
    assert why_not_run(idea) == "idea dividend_month_off_index has no confirmed card: it is not run"
    monkeypatch.setattr(ideas, "MEASURED_ONLY", frozenset({idea.name}))
    assert why_not_run(idea) == (
        "idea dividend_month_off_index is declared to be measured, not yet to be run"
    )


def test_the_earnings_month_off_the_index_is_the_same_card_but_for_who_is_counted():
    idea = idea_named("earnings_month_off_index")
    assert idea is EARNINGS_MONTH_OFF_INDEX and idea.index_members_out is True
    # The earnings month's rule to the letter: its name, its sentence and who is counted
    # differ.
    same = replace(
        idea, name=EARNINGS_MONTH.name, said=EARNINGS_MONTH.said, index_members_out=False
    )
    assert same == EARNINGS_MONTH
    assert "never in the S&P 500" in idea.said
    assert idea.content_hash() not in {
        EARNINGS_MONTH.content_hash(),
        DIVIDEND_MONTH_OFF_INDEX.content_hash(),
    }
    # Measured first: no card of it is confirmed, and a run is refused as measured only.
    assert idea.name in MEASURED_ONLY and idea.name not in CONFIRMED
    assert why_not_run(idea) == (
        "idea earnings_month_off_index is declared to be measured, not yet to be run"
    )
    described = idea.describe()
    assert described["measured_only"] is True and described["confirmed"] is False
    text = render_idea(described)
    assert "  A name that is the index's is not counted (" in text
    assert text.splitlines()[-1] == "  Declared to be measured, not yet to be run."


def test_the_earnings_month_is_declared_as_the_papers_rule_and_confirmed_as_measured(monkeypatch):
    idea = idea_named("earnings_month")
    assert idea is EARNINGS_MONTH and "Lamont and Frazzini" in idea.published
    # Announced a year before, exactly four in twelve months, and not if it has
    # announced again in the month before.
    assert (idea.events, idea.lags, idea.payer_months) == ("earnings", (12,), 12)
    assert (idea.exactly, idea.not_month_before, idea.min_basket) == (4, True, MIN_BASKET)
    # Counted as the dividend month was: one cell, a tenth of passes allowed to be luck.
    assert (idea.returns, idea.cells, idea.q, idea.flips) == ("residual", 1, 0.10, 10_000)

    # Confirmed on 2026-12-02 with what a run could see in hand: the card the reach was
    # worked out for on the real bars, to the letter.
    assert idea.content_hash() == CONFIRMED["earnings_month"]
    assert idea.content_hash().startswith("fe43123ced6a")
    assert "earnings_month" not in MEASURED_ONLY and why_not_run(idea) is None
    described = idea.describe()
    assert described["measured_only"] is False and described["confirmed"] is True
    text = render_idea(described)
    assert (
        "  Results are expected in a month the company announced 12 months before, unless "
        "it has announced again in the month before, as far as the decision sees."
    ) in text
    assert (
        "  A regular announcer: exactly 4 announcements in 12 months, the last of them two back."
    ) in text
    assert "dividend" not in text and "payer" not in text
    assert (
        text.splitlines()[-1] == "  Confirmed by the user: declared to be run once, on this card."
    )
    # The floor and the level were kept as they were. Another of either is another card,
    # with a reach of its own: not run until it is confirmed.
    for changed in (replace(idea, min_basket=10), replace(idea, q=0.05)):
        assert "is not the card that was confirmed" in (why_not_run(changed) or "")
    assert "has no confirmed card" in (why_not_run(replace(idea, name="another")) or "")
    # Declared to be measured comes first, as for any idea.
    monkeypatch.setattr(ideas, "MEASURED_ONLY", frozenset({"earnings_month"}))
    assert why_not_run(idea) == "idea earnings_month is declared to be measured, not yet to be run"
    assert render_idea(idea.describe()).splitlines()[-1] == (
        "  Declared to be measured, not yet to be run."
    )


def test_a_card_is_described_as_data_and_as_lines():
    described = DIVIDEND_MONTH.describe()
    assert described["hash"] == DIVIDEND_MONTH.content_hash()
    assert described["lags"] == [3, 6, 9, 12] and described["name"] == "dividend_month"
    text = render_idea(described)
    assert text.splitlines()[0] == "Idea dividend_month"
    assert "paid 3, 6, 9, 12 months before" in text
    assert f"hash {DIVIDEND_MONTH.content_hash()}" in text
    assert (
        text.splitlines()[-1] == "  Confirmed by the user: declared to be run once, on this card."
    )
    measured = render_idea({**described, "measured_only": True})
    assert measured.splitlines()[-1] == "  Declared to be measured, not yet to be run."
    changed = render_idea({**described, "confirmed": False})
    assert changed.splitlines()[-1] == "  Not the card that was confirmed: not to be run."


def test_an_idea_that_is_not_declared_is_not_found():
    with pytest.raises(
        ValueError,
        match=(
            "no idea is named 'momentum' .there is: dividend_month, "
            "dividend_month_off_index, earnings_month, earnings_month_off_index."
        ),
    ):
        idea_named("momentum")
