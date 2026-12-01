"""Rows that rank the names by a score of several ideas, and library v3."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from autonomous_trading_platform.research.signal_screen.indicators import IndicatorInput
from autonomous_trading_platform.research.signal_screen.libraries import (
    LIBRARIES,
    MEASURED_ONLY,
    RANKED,
    READ_AGAINST_REACH,
    RETURNS,
    RUNS_ON,
    V1,
    V2,
    V3,
    library_named,
)
from autonomous_trading_platform.research.signal_screen.library import (
    MIN_NAMES_TO_RANK,
    Condition,
    Idea,
    Library,
    Rank,
    Row,
    Score,
    reading,
    standing,
)

CHANGE = reading("rate_of_change", lookback=5)
MONTH = reading("rate_of_change", lookback=21)
STRETCH = reading("z_score", window=20)


def _grid(*sessions: list[float]) -> np.ndarray:
    """One slot a session: (sessions, 1, names)."""
    return np.array(sessions, dtype=float)[:, None, :]


def _scored(score: Score, *, row_id: str = "s.x", direction=1) -> Row:
    return Row(
        id=row_id,
        family="f",
        scale="daily",
        conditions=(),
        direction=direction,
        reads="an idea",
        score=score,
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


# --------------------------------------------------------------------- a standing


def test_a_standing_is_a_names_place_among_the_names_with_a_value():
    stood = standing(_grid([3.0, 1.0, 2.0, np.nan, 5.0]))
    # Four names have a value: the places 1 to 4, less a half, over 4.
    assert stood[0, 0, [1, 2, 0, 4]] == pytest.approx([0.125, 0.375, 0.625, 0.875])
    assert np.isnan(stood[0, 0, 3])
    # One name alone stands in the middle; no name with a value, no standing.
    assert standing(_grid([np.nan, 7.0]))[0, 0, 1] == 0.5
    assert np.isnan(standing(_grid([np.nan, np.nan]))).all()


def test_each_session_is_stood_on_its_own():
    stood = standing(_grid([1.0, 2.0, 3.0], [30.0, 20.0, 10.0]))
    assert stood[0, 0] == pytest.approx([1 / 6, 3 / 6, 5 / 6])
    assert stood[1, 0] == pytest.approx([5 / 6, 3 / 6, 1 / 6])


def test_names_with_the_same_value_share_a_standing_so_stored_order_never_decides():
    values = [1.0, 2.0, 2.0, 3.0, np.nan, 2.0]
    stood = standing(_grid(values))[0, 0]
    # Five names with a value; the three 2s hold places 2, 3 and 4: place 3 each.
    assert stood[[0, 3]] == pytest.approx([0.1, 0.9])
    assert stood[[1, 2, 5]] == pytest.approx([0.5, 0.5, 0.5])
    order = np.random.default_rng(3).permutation(len(values))
    moved = standing(_grid(list(np.array(values)[order])))[0, 0]
    np.testing.assert_allclose(moved, stood[order])


def test_turning_the_order_over_turns_a_standing_over():
    values = _grid([4.0, -1.0, 2.5, 2.5, np.nan, 9.0, 0.0])
    np.testing.assert_allclose(standing(-values), 1.0 - standing(values))
    # And the standings of a session average a half, ties or not.
    assert np.nanmean(standing(values)) == pytest.approx(0.5)


# --------------------------------------------------------------------- an idea, a score

# Ten names, by their place on two readings (0 the smallest).
X = [9.0, 4.0, 8.0, 7.0, 6.0, 5.0, 3.0, 2.0, 1.0, 0.0]
Y = [0.0, 9.0, 6.0, 1.0, 2.0, 3.0, 4.0, 5.0, 7.0, 8.0]


def test_an_idea_votes_high_where_it_predicts_a_higher_return():
    up = Idea("m", (CHANGE,), 1)
    down = Idea("r", (CHANGE,), -1)
    values = _grid(X)
    np.testing.assert_allclose(up.vote([values]), standing(values))
    np.testing.assert_allclose(down.vote([values]), 1.0 - standing(values))
    # Two readings that disagree: the averages of the standings are bunched (0.75, 0.70,
    # 0.50, five names at 0.45, two at 0.40), and the vote is that average stood again,
    # spread from end to end like any one reading's. Name 2, high on both, stands highest.
    both = Idea("m", (CHANGE, MONTH), 1).vote([_grid(X), _grid(Y)])[0, 0]
    assert both == pytest.approx([0.75, 0.85, 0.95, 0.45, 0.45, 0.45, 0.10, 0.10, 0.45, 0.45])
    # A name without one of the readings has no vote.
    holed = _grid(Y)
    holed[0, 0, 4] = np.nan
    assert np.isnan(Idea("m", (CHANGE, MONTH), 1).vote([_grid(X), holed])[0, 0, 4])
    with pytest.raises(ValueError, match="is handed each of its readings"):
        up.vote([values, values])


def test_a_score_holds_for_the_top_or_the_bottom_share_by_the_average_vote():
    places = _grid([float(place) for place in range(10)])
    agree = Score((Idea("a", (CHANGE,), 1), Idea("b", (MONTH,), -1)))
    # The second idea reads the first one's values turned over and points the other
    # way: the two votes are the same, and the top fifth is the two highest names.
    held = agree.grid([[places], [-places]])[0, 0]
    assert list(held) == [0, 0, 0, 0, 0, 0, 0, 0, 1, 1]
    bottom = Score(agree.ideas, "bottom").grid([[places], [-places]])[0, 0]
    assert list(bottom) == [1, 1, 0, 0, 0, 0, 0, 0, 0, 0]
    # Two names alike on every reading score alike: tied with the last one in, both are in.
    tied = _grid([0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 7.0, 9.0])
    assert list(agree.grid([[tied], [-tied]])[0, 0]) == [0, 0, 0, 0, 0, 0, 0, 1, 1, 1]
    # One idea alone, pointing down: the two lowest names are its top.
    alone = Score((Idea("b", (MONTH,), -1),)).grid([[places]])[0, 0]
    assert list(alone) == [1, 1, 0, 0, 0, 0, 0, 0, 0, 0]
    with pytest.raises(ValueError, match="handed the readings of each of its ideas"):
        agree.grid([[places]])


def test_an_idea_has_one_vote_however_many_readings_it_has():
    # Standings on X: name 0 stands 0.95, name 1 0.45, name 2 0.85. On Y: 0.05, 0.95, 0.65.
    two_readings = Idea("m", (CHANGE, MONTH), 1)
    one_reading = Idea("s", (STRETCH,), 1)
    held = Score((two_readings, one_reading)).grid([[_grid(X), _grid(X)], [_grid(Y)]])[0, 0]
    # One vote an idea: name 2 scores 0.75 and name 1 0.70; name 0, top on X and bottom
    # on Y, scores 0.50. Counted a reading a vote, X would weigh twice and name 0 (0.65)
    # would be in ahead of name 1 (0.62).
    assert list(np.flatnonzero(held)) == [1, 2]


def test_a_name_without_a_value_for_one_reading_has_no_score():
    with_hole = _grid(Y + [5.5])
    with_hole[0, 0, 10] = np.nan
    score = Score((Idea("a", (CHANGE,), 1), Idea("b", (MONTH,), 1)))
    held = score.grid([[_grid(X + [9.5])], [with_hole]])[0, 0]
    # Eleven names, ten with a score: the eleventh is neither in nor out, and the top
    # fifth is two of the ten.
    assert np.isnan(held[10]) and np.nansum(held) == 2
    # Fewer names with a score than are ranked: no one is in or out that session.
    few = MIN_NAMES_TO_RANK - 1
    short = score.grid([[_grid(X[:few])], [_grid(Y[:few])]])
    assert np.isnan(short).all()


def test_an_idea_and_a_score_are_refused_when_they_say_nothing():
    with pytest.raises(ValueError, match="a name and at least one reading"):
        Idea("", (CHANGE,), 1)
    with pytest.raises(ValueError, match="a name and at least one reading"):
        Idea("m", (), 1)
    with pytest.raises(ValueError, match="direction is 1"):
        Idea("m", (CHANGE,), 0)  # type: ignore[arg-type]
    # A reading in dollars means something else for every name: it is not blended.
    with pytest.raises(ValueError, match="mean the same for every name"):
        Idea("m", (reading("simple_moving_average", window=20),), 1)
    one = Idea("m", (CHANGE,), 1)
    with pytest.raises(ValueError, match="at least one idea"):
        Score(())
    with pytest.raises(ValueError, match="named once each"):
        Score((one, Idea("m", (MONTH,), -1)))
    with pytest.raises(ValueError, match="'top' or the 'bottom'"):
        Score((one,), "middle")  # type: ignore[arg-type]
    for share in (0.0, 0.6):
        with pytest.raises(ValueError, match="at most a half"):
            Score((one,), "top", share)


# --------------------------------------------------------------------- a row with a score

TWO_IDEAS = Score((Idea("momentum", (MONTH,), 1), Idea("reversal", (CHANGE, STRETCH), -1)))


def test_a_row_with_a_score_describes_itself_and_reaches_as_far_as_its_slowest_reading():
    row = _scored(TWO_IDEAS)
    assert row.readings == (MONTH, CHANGE, STRETCH) and row.bars == 21
    assert not row.reads_volume
    assert row.label == (
        "top 20% of the names by a score of momentum (high: rate_of_change(lookback=21)); "
        "reversal (low: rate_of_change(lookback=5), z_score(window=20))"
    )
    described = row.describe()
    # It ranks the names against each other, and the reading rule is told so.
    assert described["ranks"] is True and described["condition"] == row.label
    assert described["ideas"] == [
        {
            "name": "momentum",
            "high_reading_predicts": "higher",
            "readings": ["rate_of_change(lookback=21)"],
        },
        {
            "name": "reversal",
            "high_reading_predicts": "lower",
            "readings": ["rate_of_change(lookback=5)", "z_score(window=20)"],
        },
    ]
    volume = Score((Idea("v", (reading("volume_ratio", window=20),), 1),))
    assert _scored(volume).reads_volume


def test_a_row_has_conditions_or_a_rank_or_a_score_and_only_one():
    held = Condition(CHANGE, ">", 0.0)
    for more in ({"conditions": (held,)}, {"rank": Rank(CHANGE, "top")}):
        with pytest.raises(ValueError, match="or one score"):
            Row(
                **{  # type: ignore[arg-type]
                    "id": "s",
                    "family": "f",
                    "scale": "daily",
                    "conditions": (),
                    "direction": 1,
                    "reads": "i",
                    "score": TWO_IDEAS,
                    **more,
                }
            )
    # Rows of the other two kinds say nothing of scores, as before they existed.
    plain = Row(id="c", family="f", scale="daily", conditions=(held,), direction=1, reads="i")
    ranked = Row(
        id="r",
        family="f",
        scale="daily",
        conditions=(),
        direction=1,
        reads="i",
        rank=Rank(CHANGE, "top"),
    )
    for row in (plain, ranked):
        assert "score" not in row.tested() and "ideas" not in row.describe()


def test_a_row_with_a_score_has_a_grid_and_no_column_of_one_name():
    rng = np.random.default_rng(11)
    closes = 100 + rng.normal(0, 1, (60, 12)).cumsum(axis=0)
    panel = _Panel(closes)
    row = _scored(TWO_IDEAS)
    with pytest.raises(ValueError, match="ranks the names against each other"):
        row.column(panel.decisions[0].indicator_input)

    held = row.grid(panel)  # type: ignore[arg-type]
    assert held.shape == (60, 1, 12)
    # No name has a 21-day change in the first 21 sessions; from then on two of twelve
    # are in the top fifth each session (more only where scores tie).
    assert np.isnan(held[:21]).all()
    assert (np.nansum(held[21:], axis=-1) >= 2).all()
    assert np.nansum(held[21:], axis=-1).mean() < 2.5
    # It is the score of the same readings, laid across the names by the panel.
    values = [
        [panel.grid([value.column(made.indicator_input) for made in panel.decisions])]
        for value in (MONTH, CHANGE, STRETCH)
    ]
    expected = TWO_IDEAS.grid([values[0], [values[1][0], values[2][0]]])
    np.testing.assert_array_equal(held, expected)


def test_a_score_reads_nothing_after_the_decisions_session():
    rng = np.random.default_rng(5)
    closes = 100 + rng.normal(0, 1, (80, 12)).cumsum(axis=0)
    row = _scored(TWO_IDEAS)
    before = row.grid(_Panel(closes))  # type: ignore[arg-type]
    later = closes.copy()
    later[60:] *= rng.uniform(0.5, 1.5, (20, 12))
    after = row.grid(_Panel(later))  # type: ignore[arg-type]
    # Sessions 0 to 59 are decided on closes 0 to 59: what came after changes nothing.
    np.testing.assert_array_equal(after[:60], before[:60])
    assert not np.array_equal(after[60:], before[60:], equal_nan=True)


def test_the_hash_covers_which_readings_stand_under_which_idea_and_which_way():
    def hashed(score: Score, **more) -> str:
        return Library(name="x", rows=(_scored(score, **more),)).content_hash()

    momentum, reversal = TWO_IDEAS.ideas
    base = hashed(TWO_IDEAS)
    # What an idea is called is prose.
    renamed = Score((Idea("winners", momentum.readings, 1), reversal))
    assert hashed(renamed) == base
    changed = {
        "a direction": Score((Idea("momentum", (MONTH,), -1), reversal)),
        "a reading": Score((Idea("momentum", (CHANGE,), 1), reversal)),
        "a reading moved to the other idea": Score(
            (Idea("momentum", (MONTH, STRETCH), 1), Idea("reversal", (CHANGE,), -1))
        ),
        "an idea left out": Score((momentum,)),
        "the part": Score(TWO_IDEAS.ideas, "bottom"),
        "the share": Score(TWO_IDEAS.ideas, "top", 0.1),
    }
    hashes = {what: hashed(score) for what, score in changed.items()}
    assert base not in hashes.values() and len(set(hashes.values())) == len(hashes)
    assert hashed(TWO_IDEAS, direction=-1) != base and hashed(TWO_IDEAS, row_id="s.y") != base
    assert _scored(TWO_IDEAS).tested() == {
        "id": "s.x",
        "scale": "daily",
        "direction": 1,
        "score": {
            "ideas": [
                {
                    "direction": 1,
                    "readings": [
                        {
                            "indicator": "rate_of_change",
                            "parameters": {"lookback": 21.0},
                            "offset": 0,
                        }
                    ],
                },
                {
                    "direction": -1,
                    "readings": [
                        {
                            "indicator": "rate_of_change",
                            "parameters": {"lookback": 5.0},
                            "offset": 0,
                        },
                        {"indicator": "z_score", "parameters": {"window": 20.0}, "offset": 0},
                    ],
                },
            ],
            "part": "top",
            "share": 0.2,
        },
    }


# --------------------------------------------------------------------- library v3


def test_v3_is_one_row_the_top_fifth_by_a_score_and_its_hash_is_pinned():
    assert [row.id for row in V3.rows] == ["s.v2_ideas_top"]
    row = V3.rows[0]
    assert row.scale == "daily" and row.direction == 1 and row.predicts == "higher"
    assert row.score is not None and (row.score.part, row.score.share) == ("top", 0.2)
    assert V3.content_hash() == "8375e615c9353479ad4821dc4127b446f551939291cc2babed94007771bfd3ab"


def test_v3s_ideas_are_every_ranking_idea_of_v2_as_v2_declared_it():
    # Read from v2's own rows: under each heading, what its top fifths are sorted by and
    # which way each is predicted to go.
    declared: dict[str, tuple[list, int]] = {}
    for row in V2.rows:
        if row.rank is not None and row.rank.part == "top":
            readings, direction = declared.setdefault(
                row.family.removesuffix(RANKED), ([], row.direction)
            )
            assert direction == row.direction  # the sorts under one heading point one way
            readings.append(row.rank.reading)
    assert list(declared) == ["momentum", "reversal", "volatility", "stretch"]
    assert sum(len(readings) for readings, _ in declared.values()) == 6  # none left out

    score = V3.rows[0].score
    assert score is not None
    assert [(idea.name, list(idea.readings), idea.direction) for idea in score.ideas] == [
        (name, readings, direction) for name, (readings, direction) in declared.items()
    ]
    # Winners and the names that came down, the calm and the stretched-low, score high.
    assert [idea.direction for idea in score.ideas] == [1, -1, -1, -1]
    # Reaches back a year, as v2 does: the same sessions are observed.
    assert V3.rows[0].bars == max(row.bars for row in V2.rows) == 252
    assert not V3.rows[0].reads_volume
    assert all(value.unit == "none" for value in V3.rows[0].readings)


def test_v3_is_declared_for_the_daily_history_on_the_residual_return_and_read_against_its_reach():
    assert LIBRARIES == {"v1": V1, "v2": V2, "v3": V3} and library_named("v3") is V3
    assert RUNS_ON["v3"] == "daily_history"
    assert V3.on_scale("5min") == () and len(V3.on_scale("daily")) == 1
    assert RETURNS == {"v3": ("residual",)}
    # Measured before it was run, and held from running until it was declared
    # (2026-11-30): its rule reads a horizon with no finding against the run's reach.
    assert frozenset() == MEASURED_ONLY
    assert {"v3"} == READ_AGAINST_REACH


def test_the_libraries_approved_before_scores_existed_have_not_moved():
    assert V2.content_hash() == "f9097c0d19305bed34b6607ad3ece0d2f61da018159cdbd3c3e9f737858c23b6"
    assert len(V1.rows) == 80 and len(V2.rows) == 52
    assert all(row.score is None for row in (*V1.rows, *V2.rows))
