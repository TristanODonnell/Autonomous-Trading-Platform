"""The adjusted pair: the rule alone, on a few made-up bars. Every price is made up.

A security's bars are given by its closes as traded and the ratios the provider
restated them with: ``{day: ratio}`` multiplies every close before ``day``, and the
restated close is rounded to the cent, as the provider's is.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from autonomous_trading_platform.research.event_test.adjusted_pair import (
    FalseStep,
    adjusted_pair,
)
from autonomous_trading_platform.research.event_test.dividend_dates import step_and_allowance
from autonomous_trading_platform.research.event_test.security_dividends import DAY_BITS

FIRST_DAY = 18_000


def _restated(closes: list[float], ratios: dict[int, float]) -> list[float]:
    """Each close times every ratio of a later day, rounded to the cent."""
    made = []
    for at, close in enumerate(closes):
        factor = 1.0
        for on, ratio in ratios.items():
            if on > at:
                factor *= ratio
        made.append(round(close * factor, 2))
    return made


def _bars(*securities: dict[str, Any]) -> dict[str, np.ndarray]:
    """The columns the rule reads, for securities numbered 1, 2, ... A security is its
    ``closes``, the ``ratios`` restated into them, and optionally ``adjusted`` (in
    place of the ratios), ``volumes`` and ``lookups``."""
    columns: dict[str, list[Any]] = {
        name: [] for name in ("security", "day", "close", "volume", "adjusted", "lookup")
    }
    for number, given in enumerate(securities, start=1):
        closes = given["closes"]
        bars = len(closes)
        columns["security"] += [number] * bars
        columns["day"] += [FIRST_DAY + at for at in range(bars)]
        columns["close"] += closes
        columns["volume"] += given.get("volumes", [1_000.0] * bars)
        columns["adjusted"] += given.get("adjusted") or _restated(closes, given.get("ratios", {}))
        columns["lookup"] += given.get("lookups", [number * 10] * bars)
    return {name: np.array(values, dtype=float) for name, values in columns.items()}


def _pair(bars: dict[str, np.ndarray], **options: Any) -> Any:
    return adjusted_pair(
        bars["security"],
        bars["day"],
        bars["close"],
        bars["volume"],
        bars["adjusted"],
        bars["lookup"],
        **options,
    )


def _step(bars: dict[str, np.ndarray], security: int, at: int, **owner: Any) -> FalseStep:
    """The step of a security's bar ``at`` as the security dividends would hold it."""
    rows = np.flatnonzero(bars["security"] == security)
    now, before = rows[at], rows[at - 1]
    part, allowance = step_and_allowance(
        bars["close"][now], bars["adjusted"][now], bars["close"][before], bars["adjusted"][before]
    )
    return FalseStep(
        security=security,
        day=FIRST_DAY + at,
        part=float(part),
        allowance=float(allowance),
        **owner,
    )


def _factor(bars: dict[str, np.ndarray], pair: Any) -> np.ndarray:
    factor: np.ndarray = pair.adjusted_close / bars["close"]
    return factor


CLOSES = [20.0, 20.4, 20.2, 20.6, 20.8, 21.0]


# ------------------------------------------------------------------ nothing wrong


def test_a_security_nothing_is_wrong_with_keeps_the_providers_closes_to_the_last_digit() -> None:
    # A dividend of its own on the fourth day: a step, and it stays.
    bars = _bars({"closes": CLOSES, "ratios": {3: 0.99}})
    pair = _pair(bars)

    assert np.array_equal(pair.adjusted_close, bars["adjusted"])
    assert np.array_equal(pair.adjusted_volume, bars["volume"])
    assert pair.changed == set() and pair.counts["bars_changed"] == 0
    assert (pair.counts["bars"], pair.counts["bars_not_read"]) == (6, 0)
    assert pair.counts["false_steps"] == pair.counts["joins"] == pair.counts["split_steps"] == 0


def test_no_bars_give_no_rows() -> None:
    pair = _pair(_bars())
    assert len(pair.adjusted_close) == len(pair.adjusted_volume) == 0
    assert pair.counts["bars"] == 0 and pair.changed == set()


# ------------------------------------------------------------------ the false steps


def test_a_false_step_of_the_owners_size_is_taken_out_and_the_day_is_level() -> None:
    # The second security carries the first's dividend of the fourth day, at the
    # first's ratio.
    bars = _bars(
        {"closes": [40.0, 40.2, 40.4, 40.0, 40.2, 40.6], "ratios": {3: 0.99}},
        {"closes": CLOSES, "ratios": {3: 0.99}},
    )
    theirs = _step(bars, 1, 3)
    false = _step(bars, 2, 3, owner_part=theirs.part, owner_allowance=theirs.allowance)
    pair = _pair(bars, false_steps=[false])

    factor = _factor(bars, pair)
    mine = bars["security"] == 2
    # The day is level to the last digit: the return over it is the return as traded.
    assert factor[mine][2] == pytest.approx(factor[mine][3], rel=1e-15)
    assert pair.adjusted_close[mine][3] / pair.adjusted_close[mine][2] == pytest.approx(
        20.6 / 20.2, rel=1e-14
    )
    # Every earlier bar is multiplied by one number; the later ones are the provider's.
    times = pair.adjusted_close[mine] / bars["adjusted"][mine]
    assert times[:3] == pytest.approx([times[0]] * 3, rel=1e-15) and times[0] > 1.009
    assert np.array_equal(pair.adjusted_close[mine][3:], bars["adjusted"][mine][3:])
    # The owner keeps its own dividend.
    assert np.array_equal(pair.adjusted_close[~mine], bars["adjusted"][~mine])
    assert pair.changed == pair.with_false_steps == {2}
    assert (pair.counts["false_steps"], pair.counts["false_steps_level"]) == (1, 1)
    assert pair.counts["false_steps_leaving_a_step"] == 0 and pair.counts["bars_changed"] == 3


def test_a_dividend_of_its_own_on_the_same_day_stays() -> None:
    # The step holds the owner's 1% and 2% of the security's own.
    bars = _bars(
        {"closes": [40.0, 40.2, 40.4, 40.0, 40.2, 40.6], "ratios": {3: 0.99}},
        {"closes": CLOSES, "ratios": {3: 0.99 * 0.98}},
    )
    theirs = _step(bars, 1, 3)
    false = _step(bars, 2, 3, owner_part=theirs.part, owner_allowance=theirs.allowance)
    assert false.part > theirs.part + false.allowance + theirs.allowance
    pair = _pair(bars, false_steps=[false])

    factor = _factor(bars, pair)[bars["security"] == 2]
    # What is left of the step is the security's own 2%, to what rounding allows.
    assert 1.0 - factor[2] / factor[3] == pytest.approx(
        0.02, abs=false.allowance + theirs.allowance
    )
    assert factor[2] / factor[3] == pytest.approx((1.0 - false.part) / (1.0 - theirs.part))
    assert (pair.counts["false_steps_level"], pair.counts["false_steps_leaving_a_step"]) == (0, 1)


@pytest.mark.parametrize("owner", [{}, {"owner_part": 0.05, "owner_allowance": 0.0005}])
def test_no_more_is_taken_out_than_the_step_that_is_there(owner: dict[str, float]) -> None:
    # The owner has no row that day, or its step is the larger: the security's own
    # step is what goes, and the day is level.
    bars = _bars({"closes": CLOSES, "ratios": {3: 0.99}})
    pair = _pair(bars, false_steps=[_step(bars, 1, 3, **owner)])

    factor = _factor(bars, pair)
    assert factor[2] == pytest.approx(factor[3], rel=1e-15)
    assert (pair.counts["false_steps_level"], pair.counts["false_steps_leaving_a_step"]) == (1, 0)


def test_two_false_steps_are_each_taken_out_of_every_earlier_bar() -> None:
    bars = _bars({"closes": CLOSES, "ratios": {2: 0.99, 4: 0.98, 5: 0.97}})
    pair = _pair(bars, false_steps=[_step(bars, 1, 4), _step(bars, 1, 2)])

    factor = _factor(bars, pair)
    # Each day is level to the last digit; the bars further back keep the cent each
    # of the provider's closes was rounded to. The last day's step is the security's
    # own and stays.
    assert factor[1] == pytest.approx(factor[2], rel=1e-14)
    assert factor[3] == pytest.approx(factor[4], rel=1e-14)
    assert factor[:5] == pytest.approx([factor[4]] * 5, rel=5e-4)
    assert factor[4] / factor[5] == pytest.approx(0.97, abs=1e-3)
    assert pair.counts["false_steps"] == 2 and pair.counts["bars_changed"] == 4


def test_a_false_step_in_one_security_leaves_the_others_alone() -> None:
    bars = _bars(
        {"closes": CLOSES, "ratios": {3: 0.99}},
        {"closes": CLOSES, "ratios": {3: 0.99}},
        {"closes": CLOSES, "ratios": {3: 0.99}},
    )
    pair = _pair(bars, false_steps=[_step(bars, 2, 3)])

    others = bars["security"] != 2
    assert np.array_equal(pair.adjusted_close[others], bars["adjusted"][others])
    assert pair.changed == {2}


def test_a_false_step_that_is_not_a_step_of_the_bars_is_an_error() -> None:
    bars = _bars({"closes": CLOSES, "ratios": {3: 0.99}, "lookups": [10, 10, 10, 10, 11, 11]})
    real = _step(bars, 1, 3)

    with pytest.raises(ValueError, match="security 1 has no step on day"):
        _pair(bars, false_steps=[real._replace(day=FIRST_DAY + 40)])
    with pytest.raises(ValueError, match="security 9 has no step on day"):
        _pair(bars, false_steps=[real._replace(security=9)])
    # A security's first bar has no bar before it; a join is not a step either.
    with pytest.raises(ValueError, match="has no step on day"):
        _pair(bars, false_steps=[real._replace(day=FIRST_DAY)])
    with pytest.raises(ValueError, match="has no step on day"):
        _pair(bars, false_steps=[real._replace(day=FIRST_DAY + 4)])
    with pytest.raises(ValueError, match="not the one the security dividends were sorted on"):
        _pair(bars, false_steps=[real._replace(part=real.part + 0.001)])


# ------------------------------------------------------------------ two lookups


def _joined(asked: dict[tuple[int, int], float]) -> tuple[dict[str, np.ndarray], Any]:
    """Three bars of one lookup, restated to a half, then three of another as traded."""
    closes = CLOSES
    bars = _bars(
        {
            "closes": closes,
            "adjusted": [round(c * 0.5, 2) for c in closes[:3]] + closes[3:],
            "lookups": [10, 10, 10, 11, 11, 11],
        }
    )
    pair = _pair(bars, asked=lambda lookup, day: asked.get((lookup, day), float("nan")))
    return bars, pair


def test_a_join_is_rescaled_by_the_bar_before_as_the_later_lookup_gives_it() -> None:
    # The later lookup answered for the third day too, as traded.
    bars, pair = _joined({(11, FIRST_DAY + 2): 20.2})

    assert pair.adjusted_close == pytest.approx(CLOSES, rel=1e-12)
    assert pair.of_several_lookups == {1} and pair.changed == {1}
    assert (pair.counts["joins"], pair.counts["joins_by_the_later_lookup"]) == (1, 1)
    # Not a split: nothing between the two lookups is a step once they are on one footing.
    assert pair.counts["split_steps"] == 0 and pair.counts["big_steps_no_price_shows"] == 0
    assert np.array_equal(pair.adjusted_volume, bars["volume"])


def test_a_join_is_rescaled_by_its_own_bar_as_the_earlier_lookup_gives_it() -> None:
    # The earlier lookup answered for the fourth day, at its half.
    _, pair = _joined({(10, FIRST_DAY + 3): 10.3})

    assert pair.adjusted_close == pytest.approx(CLOSES, rel=1e-12)
    assert pair.counts["joins_by_the_earlier_lookup"] == 1
    assert pair.counts["joins_by_the_later_lookup"] == pair.counts["joins_level"] == 0


def test_a_join_no_day_was_answered_twice_for_is_taken_as_level() -> None:
    _, pair = _joined({})

    assert pair.adjusted_close == pytest.approx(CLOSES, rel=1e-3)
    assert pair.counts["joins_level"] == 1 and pair.counts["joins_views_differ"] == 0


def test_a_join_the_two_lookups_see_differently_goes_by_the_later_one() -> None:
    # The later lookup holds a dividend on the join's day (the bar before is 1% down
    # in it); the earlier lookup holds none.
    bars, pair = _joined({(11, FIRST_DAY + 2): 20.0, (10, FIRST_DAY + 3): 10.3})

    factor = _factor(bars, pair)
    assert factor[2] / factor[3] == pytest.approx(20.0 / 20.2, rel=1e-12)
    assert pair.counts["joins_by_the_later_lookup"] == pair.counts["joins_views_differ"] == 1


def test_two_views_that_agree_to_rounding_do_not_differ() -> None:
    _, pair = _joined({(11, FIRST_DAY + 2): 20.2, (10, FIRST_DAY + 3): 10.3})
    assert pair.counts["joins_views_differ"] == 0


# ------------------------------------------------------------------ bars not read


def test_a_bar_that_cannot_be_read_takes_the_factor_of_the_bar_before() -> None:
    adjusted = _restated(CLOSES, {4: 0.5})
    adjusted[0] = float("nan")
    adjusted[2] = 0.004
    bars = _bars({"closes": CLOSES, "adjusted": adjusted})
    pair = _pair(bars)

    factor = _factor(bars, pair)
    # The first bar has none before it: the first readable one after.
    assert factor[0] == pytest.approx(factor[1], rel=1e-15)
    assert factor[2] == pytest.approx(factor[1], rel=1e-15)
    assert np.array_equal(pair.adjusted_close[[1, 3, 4, 5]], bars["adjusted"][[1, 3, 4, 5]])
    assert (pair.counts["bars_not_read"], pair.counts["bars_without_adjusted"]) == (2, 1)
    assert (pair.counts["bars_factor_filled"], pair.counts["bars_left_as_traded"]) == (2, 0)
    assert pair.changed == set() and pair.as_traded == set()


def test_a_false_step_is_taken_out_of_the_bars_not_read_too() -> None:
    adjusted = _restated(CLOSES, {3: 0.99})
    adjusted[1] = float("nan")
    bars = _bars({"closes": CLOSES, "adjusted": adjusted})
    pair = _pair(bars, false_steps=[_step(bars, 1, 3)])

    factor = _factor(bars, pair)
    # The bar not read has the first bar's factor, and both had the step taken out.
    assert factor[1] == pytest.approx(factor[0], rel=1e-15)
    assert factor[2] == pytest.approx(factor[3], rel=1e-14)
    assert factor[:3] == pytest.approx([factor[3]] * 3, rel=5e-4)
    assert pair.counts["bars_changed"] == 2 and pair.counts["bars_factor_filled"] == 1


def test_a_security_with_no_readable_bar_is_left_as_traded() -> None:
    # Between two securities that can be read: a bar is never filled from another one.
    bars = _bars(
        {"closes": CLOSES, "ratios": {3: 0.9}},
        {"closes": CLOSES, "adjusted": [float("nan")] * 6},
        {"closes": CLOSES, "ratios": {3: 0.8}},
    )
    pair = _pair(bars)

    lone = bars["security"] == 2
    assert np.array_equal(pair.adjusted_close[lone], bars["close"][lone])
    assert pair.as_traded == {2} and pair.counts["bars_left_as_traded"] == 6
    assert pair.counts["bars_factor_filled"] == 0
    assert np.array_equal(pair.adjusted_close[~lone], bars["adjusted"][~lone])


def test_the_first_and_last_bars_are_filled_from_their_own_security() -> None:
    first = _restated(CLOSES, {})
    first[5] = float("nan")
    second = _restated(CLOSES, {3: 0.5})
    second[0] = float("nan")
    bars = _bars({"closes": CLOSES, "adjusted": first}, {"closes": CLOSES, "adjusted": second})
    pair = _pair(bars)

    factor = _factor(bars, pair)
    # The first security's last bar is level with its own bars, at one; the second's
    # first with its own, at a half.
    assert factor[5] == pytest.approx(1.0, rel=1e-12)
    assert factor[6] == pytest.approx(factor[7], rel=1e-15) and factor[6] < 0.51
    assert pair.counts["bars_factor_filled"] == 2 and pair.as_traded == set()


# ------------------------------------------------------------------ the volume


def test_the_volume_is_restated_across_a_split_and_not_across_a_dividend() -> None:
    # Two for one on the third day (the close as traded halves), 1% on the fifth.
    closes = [40.0, 40.4, 20.1, 20.3, 20.2, 20.4]
    volumes = [1_000.0, 0.0, 3_001.0, 2_000.0, 2_500.0, 2_600.0]
    bars = _bars({"closes": closes, "ratios": {2: 0.5, 4: 0.99}, "volumes": volumes})
    whole_shares = [2_000.0, 0.0, 3_001.0, 2_000.0, 2_500.0, 2_600.0]
    pair = _pair(bars, provider_volume=whole_shares)

    assert pair.adjusted_volume == pytest.approx(whole_shares, rel=1e-3)
    assert (pair.counts["split_steps"], pair.counts["bars_volume_restated"]) == (1, 2)
    # Five bars traded; all five are a hundred shares or more in the provider's count.
    assert (pair.counts["volume_compared"], pair.counts["volume_as_the_providers"]) == (5, 5)
    assert pair.counts["traded_bars_provider_volume_zero"] == 0
    # The price shows the split: nothing is counted as left in.
    assert pair.counts["big_steps_no_price_shows"] == 0 and pair.with_big_steps == set()
    assert np.array_equal(pair.adjusted_close, bars["adjusted"])


def test_one_share_for_ten_makes_the_earlier_volume_a_tenth_and_never_none() -> None:
    closes = [0.5, 0.52, 5.1, 5.2]
    volumes = [4.0, 7.0, 900.0, 800.0]
    bars = _bars({"closes": closes, "ratios": {2: 10.0}, "volumes": volumes})
    # The provider's whole shares: four tenths of a share is none.
    pair = _pair(bars, provider_volume=[0.0, 1.0, 900.0, 800.0])

    assert pair.adjusted_volume == pytest.approx([0.4, 0.7, 900.0, 800.0], rel=2e-2)
    assert bool((pair.adjusted_volume > 0).all())
    assert pair.counts["traded_bars_provider_volume_zero"] == 1
    assert (pair.counts["volume_compared"], pair.counts["volume_as_the_providers"]) == (2, 2)


def test_a_large_step_on_a_dividend_day_is_not_a_split() -> None:
    # A special dividend of 12% on the fourth day, on record: the shares are as they were.
    closes = [20.0, 20.4, 20.2, 17.8, 18.0, 18.2]
    bars = _bars({"closes": closes, "ratios": {3: 0.88}})
    on_record = [(1 << DAY_BITS) | (FIRST_DAY + 3)]

    assert _pair(bars).counts["split_steps"] == 1
    paid = _pair(bars, dividend_days=on_record)
    assert paid.counts["split_steps"] == 0
    assert np.array_equal(paid.adjusted_volume, bars["volume"])


def test_a_step_rounding_alone_can_make_is_not_a_split() -> None:
    # Restated to a cent or two: a cent of rounding doubles the factor.
    closes = [3.0, 3.0, 3.0, 3.0]
    bars = _bars({"closes": closes, "adjusted": [0.01, 0.02, 0.01, 0.02]})
    pair = _pair(bars)

    assert pair.counts["split_steps"] == 0 and pair.counts["big_steps_no_price_shows"] == 0
    assert np.array_equal(pair.adjusted_volume, bars["volume"])


# ------------------------------------------------------------------ what is left in


def test_a_big_step_the_price_does_not_show_is_left_in_and_counted() -> None:
    # The factor halves on the fourth day and the close as traded moves by 2%.
    bars = _bars(
        {"closes": CLOSES, "ratios": {3: 0.5}},
        {"closes": CLOSES, "ratios": {3: 0.99}},
    )
    pair = _pair(bars)

    assert np.array_equal(pair.adjusted_close, bars["adjusted"])
    assert pair.counts["big_steps_no_price_shows"] == 1 and pair.with_big_steps == {1}
    assert pair.changed == set()


# ------------------------------------------------------------------ what is not read


def test_bars_out_of_order_or_without_a_price_are_an_error() -> None:
    bars = _bars({"closes": CLOSES, "ratios": {3: 0.99}})

    swapped = {name: values[[1, 0, 2, 3, 4, 5]] for name, values in bars.items()}
    with pytest.raises(ValueError, match="security then day order"):
        _pair(swapped)
    twice = {name: values[[0, 0, 1, 2, 3, 4]] for name, values in bars.items()}
    with pytest.raises(ValueError, match="one bar a security and day"):
        _pair(twice)
    for bad in (0.0, float("nan"), -1.0):
        priced = {**bars, "close": np.array([bad, *CLOSES[1:]])}
        with pytest.raises(ValueError, match="a bar as traded has no price"):
            _pair(priced)
    with pytest.raises(ValueError, match="a bar as traded has no volume"):
        _pair({**bars, "volume": np.array([-1.0] + [1_000.0] * 5)})
    with pytest.raises(ValueError, match="cannot be numbered"):
        _pair({**bars, "day": bars["day"] + (1 << DAY_BITS)})
