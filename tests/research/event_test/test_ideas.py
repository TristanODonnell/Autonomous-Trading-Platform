"""An idea's card: fixed before anything is read, and hashed over every field."""

from __future__ import annotations

from dataclasses import fields, replace

import pytest

from autonomous_trading_platform.research.event_test import ideas
from autonomous_trading_platform.research.event_test.gap import MIN_BASKET
from autonomous_trading_platform.research.event_test.ideas import (
    CONFIRMED,
    DIVIDEND_MONTH,
    IDEAS,
    MEASURED_ONLY,
    idea_named,
    render_idea,
    why_not_run,
)


def test_the_dividend_month_is_declared_as_the_published_rule():
    idea = idea_named("dividend_month")
    assert idea is DIVIDEND_MONTH and {"dividend_month": idea} == IDEAS
    assert (idea.lags, idea.payer_months, idea.min_basket) == ((3, 6, 9, 12), 12, MIN_BASKET)
    # One cell, read on the return net of each name's market sensitivity.
    assert (idea.returns, idea.cells, idea.q) == ("residual", 1, 0.10)
    assert "Hartzmark and Solomon" in idea.published


def test_the_card_is_the_one_the_user_confirmed_and_is_declared_to_be_run():
    """Confirmed on 2026-12-01 with the rule its result is read by: the card what a run
    could see was worked out for, to the letter."""
    assert frozenset() == MEASURED_ONLY
    assert CONFIRMED == {
        "dividend_month": "5570627e393906dfabbbc4ebd6eadcf818e70caab3722d621d34cfeb1be523ac"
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
    }
    # Every field of the card is in the list above: a field added later has to be too.
    assert set(other) == {field.name for field in fields(DIVIDEND_MONTH)}
    for name, value in other.items():
        assert replace(DIVIDEND_MONTH, **{name: value}).content_hash() != base, name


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
    with pytest.raises(ValueError, match="no idea is named 'momentum' .there is: dividend_month."):
        idea_named("momentum")
