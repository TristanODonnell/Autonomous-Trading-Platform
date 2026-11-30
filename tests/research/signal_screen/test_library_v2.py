"""Rows that rank the names against each other, and library v2."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from autonomous_trading_platform.research.signal_screen.indicators import IndicatorInput
from autonomous_trading_platform.research.signal_screen.libraries import (
    LIBRARIES,
    RUNS_ON,
    V1,
    V2,
    library_named,
)
from autonomous_trading_platform.research.signal_screen.library import (
    MIN_NAMES_TO_RANK,
    UNITS,
    Condition,
    Library,
    Rank,
    Row,
    reading,
)

CHANGE = reading("rate_of_change", lookback=5)


def _grid(*sessions: list[float]) -> np.ndarray:
    """One slot a session: (sessions, 1, names)."""
    return np.array(sessions, dtype=float)[:, None, :]


def _ranked(part: str = "top", *, share: float = 0.2, row_id: str = "r.x", direction=1) -> Row:
    return Row(
        id=row_id,
        family="f",
        scale="daily",
        conditions=(),
        direction=direction,
        reads="an idea",
        rank=Rank(CHANGE, part, share),  # type: ignore[arg-type]
    )


class _Panel:
    """What ``Row.grid`` asks of a panel: every name's input, and its columns laid
    side by side (one slot a session, every decision counted)."""

    def __init__(self, closes: np.ndarray) -> None:
        self.decisions = [
            SimpleNamespace(indicator_input=IndicatorInput.without_splits(closes[:, name]))
            for name in range(closes.shape[1])
        ]

    def grid(self, columns) -> np.ndarray:
        return np.stack(columns, axis=-1)[:, None, :]


# --------------------------------------------------------------------- a rank


def test_a_rank_holds_for_the_top_or_the_bottom_share_of_the_names():
    values = _grid([3.0, 9.0, 0.0, 7.0, 1.0, 8.0, 2.0, 6.0, 4.0, 5.0])
    top = Rank(CHANGE, "top").grid(values)
    bottom = Rank(CHANGE, "bottom").grid(values)
    # A fifth of ten names is two: the 9 and the 8, the 0 and the 1.
    assert top[0, 0].tolist() == [0, 1, 0, 0, 0, 1, 0, 0, 0, 0]
    assert bottom[0, 0].tolist() == [0, 0, 1, 0, 1, 0, 0, 0, 0, 0]
    third = Rank(CHANGE, "top", share=0.3).grid(values)
    assert third[0, 0].tolist() == [0, 1, 0, 1, 0, 1, 0, 0, 0, 0]


def test_each_session_is_ranked_on_its_own():
    rising = list(range(10))
    falling = rising[::-1]
    held = Rank(CHANGE, "top").grid(_grid(rising, falling))
    assert held[0, 0].tolist() == [0] * 8 + [1, 1]
    assert held[1, 0].tolist() == [1, 1] + [0] * 8


def test_a_name_without_a_value_is_not_ranked_and_does_not_count_toward_the_share():
    values = _grid([np.nan, 5.0, 4.0, 3.0, 2.0, 1.0, 0.0, 9.0, 8.0, 7.0, 6.0, np.nan, 10.0, 11.0])
    held = Rank(CHANGE, "top").grid(values)
    # Twelve names have a value: a fifth, rounded down, is two (the 11 and the 10).
    assert np.isnan(held[0, 0, [0, 11]]).all()
    assert np.nansum(held) == 2 and held[0, 0, 12] == held[0, 0, 13] == 1
    # An infinite reading is no value either.
    values[0, 0, 13] = np.inf
    held = Rank(CHANGE, "top").grid(values)
    assert np.isnan(held[0, 0, 13]) and held[0, 0, 12] == held[0, 0, 7] == 1


def test_too_few_names_with_a_value_are_not_ranked():
    assert MIN_NAMES_TO_RANK == 10
    enough = _grid(list(range(MIN_NAMES_TO_RANK)))
    short = enough.copy()
    short[0, 0, 0] = np.nan
    assert np.isfinite(Rank(CHANGE, "top").grid(enough)).all()
    assert np.isnan(Rank(CHANGE, "top").grid(short)).all()
    assert np.isnan(Rank(CHANGE, "bottom").grid(np.full((2, 1, 12), np.nan))).all()


def test_names_tied_with_the_last_one_in_are_in_so_stored_order_never_decides():
    values = _grid([9.0, 8.0, 8.0, 8.0, 1.0, 2.0, 3.0, 1.0, 1.0, 4.0])
    top = Rank(CHANGE, "top").grid(values)
    bottom = Rank(CHANGE, "bottom").grid(values)
    # Two places at the top, and three names tie for the second: all three are in.
    assert top[0, 0].tolist() == [1, 1, 1, 1, 0, 0, 0, 0, 0, 0]
    # Two places at the bottom and three names at 1.
    assert bottom[0, 0].tolist() == [0, 0, 0, 0, 1, 0, 0, 1, 1, 0]
    order = np.random.default_rng(3).permutation(values.shape[-1])
    assert (Rank(CHANGE, "top").grid(values[..., order]) == top[..., order]).all()


def test_the_share_is_rounded_down_and_is_at_least_one_name():
    fourteen = _grid(list(range(14)))
    assert Rank(CHANGE, "top").grid(fourteen).sum() == 2  # 2.8 names
    fifteen = _grid(list(range(15)))
    assert Rank(CHANGE, "top").grid(fifteen).sum() == 3  # 0.2 x 15 is 3, not 2.9999
    assert Rank(CHANGE, "top", share=0.01).grid(fifteen).sum() == 1


def test_a_rank_is_refused_with_another_part_or_a_share_that_is_not_a_minority():
    with pytest.raises(ValueError, match="'top' or the 'bottom'"):
        Rank(CHANGE, "middle")  # type: ignore[arg-type]
    for share in (0.0, -0.1, 0.51):
        with pytest.raises(ValueError, match="at most a half"):
            Rank(CHANGE, "top", share=share)
    assert Rank(CHANGE, "bottom", share=0.5).label == (
        "bottom 50% of the names by rate_of_change(lookback=5)"
    )


# --------------------------------------------------------------------- a row that ranks


def test_a_row_that_ranks_describes_itself_and_reaches_as_far_as_its_reading():
    slow = Rank(reading("rate_of_change", lookback=231, offset=-21), "top")
    row = Row(id="r.m", family="f", scale="daily", conditions=(), direction=1, reads="i", rank=slow)
    assert row.readings == (slow.reading,) and row.bars == 252
    assert row.label == "top 20% of the names by rate_of_change(lookback=231)[-21]"
    assert row.describe() == {
        "id": "r.m",
        "family": "f",
        "scale": "daily",
        "condition": row.label,
        "predicts": "higher",
        "reads": "i",
        "ranks": True,
    }
    assert row.tested() == {
        "id": "r.m",
        "scale": "daily",
        "direction": 1,
        "rank": {
            "reading": {
                "indicator": "rate_of_change",
                "parameters": {"lookback": 231.0},
                "offset": -21,
            },
            "part": "top",
            "share": 0.2,
        },
    }


def test_a_row_has_conditions_or_a_rank_and_not_both():
    held = Condition(CHANGE, ">", 0.0)
    with pytest.raises(ValueError, match="or one rank in their place"):
        Row(
            id="r",
            family="f",
            scale="daily",
            conditions=(held,),
            direction=1,
            reads="i",
            rank=Rank(CHANGE, "top"),
        )
    with pytest.raises(ValueError, match="or one rank in their place"):
        Row(id="r", family="f", scale="daily", conditions=(), direction=1, reads="i")
    # A row with conditions says nothing of ranks, as before they existed.
    plain = Row(id="r", family="f", scale="daily", conditions=(held,), direction=1, reads="i")
    assert "ranks" not in plain.describe() and "rank" not in plain.tested()


def test_a_row_that_ranks_has_a_grid_and_no_column_of_one_name():
    rng = np.random.default_rng(11)
    closes = 100 + rng.normal(0, 1, (40, 12)).cumsum(axis=0)
    panel = _Panel(closes)
    row = _ranked("top")
    with pytest.raises(ValueError, match="ranks the names against each other"):
        row.column(panel.decisions[0].indicator_input)

    held = row.grid(panel)  # type: ignore[arg-type]
    assert held.shape == (40, 1, 12)
    # No name has a 5-day change in the first five sessions; from then on two of twelve
    # are in the top fifth each session, and they are the two that rose most.
    assert np.isnan(held[:5]).all()
    assert (np.nansum(held[5:], axis=-1) == 2).all()
    change = closes[5:] / closes[:-5] - 1
    best = np.argsort(change, axis=1)[:, -2:]
    assert (np.take_along_axis(held[5:, 0, :], best, axis=1) == 1).all()

    # A row with conditions is laid on the same panel name by name.
    up = Row(
        id="c",
        family="f",
        scale="daily",
        conditions=(Condition(CHANGE, ">", 0.0),),
        direction=1,
        reads="i",
    )
    assert (up.grid(panel)[5:, 0, :] == (change > 0)).all()  # type: ignore[arg-type]


def test_the_hash_covers_what_a_rank_sorts_by_which_part_and_how_much():
    def hashed(row: Row) -> str:
        return Library(name="l", rows=(row,)).content_hash()

    base = hashed(_ranked("top"))
    assert hashed(_ranked("top")) == base
    assert hashed(_ranked("bottom")) != base
    assert hashed(_ranked("top", share=0.1)) != base
    assert hashed(_ranked("top", direction=-1)) != base
    other = Row(
        id="r.x",
        family="other",
        scale="daily",
        conditions=(),
        direction=1,
        reads="other words",
        rank=Rank(reading("rate_of_change", lookback=6), "top"),
    )
    assert hashed(other) != base
    same_test = Row(
        id="r.x",
        family="other",
        scale="daily",
        conditions=(),
        direction=1,
        reads="other words",
        rank=Rank(CHANGE, "top"),
    )
    assert hashed(same_test) == base  # the prose is not hashed


# --------------------------------------------------------------------- v2


def test_v2_is_the_library_the_user_approved():
    """The list of ideas was approved as drafted by the user on 2026-11-27, before any
    daily bar was pulled (research plan, "Signal screen, stage 2", decision 4), and the
    coded rows were shown with this hash before it was pinned. A row changed, added or
    taken out fails here: a variation is a new library beside this one."""
    assert V2.content_hash() == "f9097c0d19305bed34b6607ad3ece0d2f61da018159cdbd3c3e9f737858c23b6"
    assert len(V2.rows) == 52


def test_v2_part_one_is_v1s_daily_rows_as_they_were():
    daily = V1.on_scale("daily")
    assert len(daily) == 40
    assert [row.tested() for row in V2.rows[:40]] == [row.tested() for row in daily]
    assert [row.describe() for row in V2.rows[:40]] == [row.describe() for row in daily]
    # Approving v2 moved nothing in v1.
    assert V1.content_hash() == "efede93d515ab23c0a09516d4ef36302a5a85b65f57fe5ff370bdccd7df46924"


def test_v2_part_two_is_six_sorts_each_asked_for_the_top_and_the_bottom_fifth():
    ranked = V2.rows[40:]
    assert len(ranked) == 12 and all(row.rank is not None for row in ranked)
    assert all(row.scale == "daily" and not row.conditions for row in ranked)
    assert all(row.rank.share == 0.2 for row in ranked)  # type: ignore[union-attr]
    predicted = {row.id: row.predicts for row in ranked}
    assert predicted == {
        "r.mom_12_1_top": "higher",
        "r.mom_12_1_bottom": "lower",
        "r.mom_6_1_top": "higher",
        "r.mom_6_1_bottom": "lower",
        "r.rev_1w_top": "lower",
        "r.rev_1w_bottom": "higher",
        "r.rev_1m_top": "lower",
        "r.rev_1m_bottom": "higher",
        "r.vol_60_top": "lower",
        "r.vol_60_bottom": "higher",
        "r.stretch_20_top": "lower",
        "r.stretch_20_bottom": "higher",
    }
    for top, bottom in zip(ranked[0::2], ranked[1::2], strict=True):
        assert top.id.removesuffix("_top") == bottom.id.removesuffix("_bottom")
        assert (top.rank.part, bottom.rank.part) == ("top", "bottom")  # type: ignore[union-attr]
        assert top.rank.reading == bottom.rank.reading  # type: ignore[union-attr]
        assert top.direction == -bottom.direction
    # Six of the twelve are something a platform that only buys can act on.
    assert sum(1 for row in ranked if row.direction == 1) == 6


def test_v2_sorts_on_readings_that_mean_the_same_for_every_name():
    sorted_by = {row.id: row.rank.reading for row in V2.rows[40:]}  # type: ignore[union-attr]
    assert all(UNITS[value.indicator] == "none" for value in sorted_by.values())
    # 12 months ago to 1 month ago: the change over 231 sessions, read 21 sessions back.
    year = sorted_by["r.mom_12_1_top"]
    assert (year.indicator, dict(year.parameters), year.offset) == (
        "rate_of_change",
        {"lookback": 231},
        -21,
    )
    half = sorted_by["r.mom_6_1_top"]
    assert (dict(half.parameters), half.offset) == ({"lookback": 105}, -21)
    assert max(row.bars for row in V2.rows) == 252
    assert dict(sorted_by["r.rev_1w_top"].parameters) == {"lookback": 5}
    assert dict(sorted_by["r.rev_1m_top"].parameters) == {"lookback": 21}
    assert sorted_by["r.vol_60_top"].label == "realized_volatility(window=60)"
    assert sorted_by["r.stretch_20_top"].label == "z_score(window=20)"
    # Volume is not sorted on: the feed's share of it differs from name to name.
    assert not any("volume" in value.indicator for value in sorted_by.values())


def test_each_library_is_declared_for_one_kind_of_data():
    # v3 came later (test_library_v3.py); these two are as they were.
    assert {name: LIBRARIES[name] for name in ("v1", "v2")} == {"v1": V1, "v2": V2}
    assert library_named("v2") is V2
    assert {name: RUNS_ON[name] for name in ("v1", "v2")} == {"v1": "window", "v2": "daily_history"}
    assert V2.on_scale("5min") == () and len(V2.on_scale("daily")) == 52


# --------------------------------------------------------------------- rows that read volume


def test_the_rows_of_v2_that_read_volume_are_known_and_the_hash_does_not_move():
    """A row that reads volume is bound to the feed it was screened on (IEX carries
    about 4% of the volume SIP does), so its finding waits on another feed's bars
    (``reading_history.py``; decided by the user on 2026-11-29). The fact is read off
    the row's readings; it is not part of what is tested, so not of the hash."""
    assert {row.id for row in V2.rows if row.reads_volume} == {
        "d.vol20_above_avg_up",
        "d.vol20_strong_up",
        "d.vol_spike_up",
        "d.vol_rising_up",
        "d.vol20_strong_down",
        "d.vol_spike_down",
        "d.vol_rising_down",
        # Two conditions, one of them on volume.
        "d.z20_low_15_on_volume",
        "d.roc10_up_on_volume",
    }
    # Volatility is not volume, and no row that ranks names sorts by volume.
    assert not any(row.reads_volume for row in V2.rows if row.family.startswith("volatility"))
    assert not any(row.reads_volume for row in V2.rows if row.rank is not None)
    for row in V2.rows:
        assert "reads_volume" not in row.tested() and "reads_volume" not in row.describe()
    assert V2.content_hash() == "f9097c0d19305bed34b6607ad3ece0d2f61da018159cdbd3c3e9f737858c23b6"


def test_an_indicator_reads_volume_exactly_when_changing_only_the_volume_changes_it():
    """``READS_VOLUME`` is a list kept by hand; this keeps it true. Every indicator is
    computed twice on the same closes, with two different volumes."""
    from autonomous_trading_platform.research.signal_screen.indicators import (
        INDICATORS,
        READS_VOLUME,
    )

    rng = np.random.default_rng(3)
    closes = 100 * np.cumprod(1 + rng.normal(0, 0.01, 400))
    # Volumes that spike, so a reading with a threshold on volume has something to see.
    one = IndicatorInput.without_splits(closes, rng.lognormal(10, 1.0, 400))
    other = IndicatorInput.without_splits(closes, rng.lognormal(10, 1.0, 400))
    # A reading of each indicator with real settings: from the libraries, or made here
    # where no row uses the indicator.
    readings = {r.indicator: r for row in (*V1.rows, *V2.rows) for r in row.readings}
    readings.setdefault("momentum", reading("momentum", lookback=3))
    readings.setdefault(
        "rolling_standard_deviation", reading("rolling_standard_deviation", window=5)
    )
    # A new indicator has to be placed: it reads volume or it does not.
    assert set(readings) == set(INDICATORS)
    assert set(INDICATORS) >= READS_VOLUME
    for name, made in readings.items():
        moved = not np.array_equal(made.column(one), made.column(other), equal_nan=True)
        assert moved == (name in READS_VOLUME), name
