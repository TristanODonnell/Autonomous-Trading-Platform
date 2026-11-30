"""The rows the screen tests, written down before a run.

A **row** is one idea a strategy could trade on, and which way it says the price goes:

    Row(id="z20_low_2", scale="5min", direction=1,
        conditions=(Condition(reading("z_score", window=20), "<", -2.0),), ...)

reads "after a bar where the 20-bar z-score is under -2, the return is higher than on
other days". Every row is tested at every horizon of its scale.

- A **reading** is one of the 13 indicators with its settings. ``offset=-1`` is its
  value one decision earlier, as a composite's crossover rule reads it: the same bars
  less the last one.
- A **condition** compares a reading with a number, or with another reading. A row
  holds where every one of its conditions holds.
- The **direction** is declared here, so the test is one-sided: a row that turns out
  strongly wrong the other way is not a finding. The opposite idea is its own row.
- A **rank** compares the names with each other and not a reading with a number:

      Row(id="r.mom_12_1_top", ..., conditions=(),
          rank=Rank(reading("rate_of_change", lookback=231, offset=-21), "top"))

  reads "the fifth of the names that rose most from 12 months ago to 1 month ago". On
  each session the names counted that day are sorted by the reading and the row holds
  for the top, or the bottom, share of them. A row has conditions or one rank, never
  both, and a rank takes any unit: 150 dollars against another name's 150 dollars is
  never asked, only which name is higher on a reading that means the same for all of
  them (the libraries rank on unit-free readings).
- A **score** ranks the names by several ideas at once:

      Row(id="s.x_top", ..., conditions=(),
          score=Score((Idea("momentum", (reading(...), reading(...)), 1),
                       Idea("reversal", (reading(...),), -1))))

  Each reading is turned into the name's **standing** among the names counted that
  session, 0 to 1 (a count of places, so no one name's size of reading decides), and
  turned over where the idea says a high reading is followed by a lower return. An
  idea's vote is the standing of the average of its readings' standings; the score is
  the average of the votes: one equal vote an idea however many readings it has, and no
  weight is fitted. The row holds for the top, or the bottom, share by the score. A
  name without a value for any one reading has no score that session.

**Units.** A z-score of -2 means the same for every name; a moving average of 150
dollars does not. A reading in dollars or shares may be compared with 0 (its sign) or
with another reading in the same unit, and with nothing else.

**The hash.** ``Library.content_hash`` covers what is tested (ids, scales, conditions,
directions) and not the prose. A report carries it, and a test pins the hash of the
library a run is declared with, so a row changed after results were seen shows.
"""

from __future__ import annotations

import hashlib
import json
import operator
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from .indicators import INDICATORS, READS_VOLUME, IndicatorInput, indicator_column
from .panel import Panel, Scale
from .statistics import Direction

Operator = Literal[">", "<", ">=", "<="]
RankPart = Literal["top", "bottom"]

# Fewer names than this with a value on a session: they are not ranked that session.
MIN_NAMES_TO_RANK = 10

_OPERATORS: dict[str, Callable[[Any, Any], Any]] = {
    ">": operator.gt,
    "<": operator.lt,
    ">=": operator.ge,
    "<=": operator.le,
}

# What each indicator's number is measured in.
UNITS: dict[str, str] = {
    "simple_moving_average": "dollars",
    "exponential_moving_average": "dollars",
    "distance_from_moving_average": "dollars",
    "momentum": "dollars",
    "rolling_standard_deviation": "dollars",
    "average_volume": "shares",
    "z_score": "none",
    "rate_of_change": "none",
    "rsi": "none",
    "rsi_wilder": "none",
    "realized_volatility": "none",
    "volume_ratio": "none",
    "volume_spike": "none",
}

# Settings that say how many bars back a reading reaches.
_REACH = ("window", "lookback", "context_bars")


@dataclass(frozen=True)
class Reading:
    indicator: str
    parameters: tuple[tuple[str, float], ...] = ()
    # 0: the decision's own value. -1: the value one decision earlier, and so on.
    offset: int = 0

    def __post_init__(self) -> None:
        if self.indicator not in INDICATORS:
            raise ValueError(
                f"unknown indicator {self.indicator!r}; the screen knows {sorted(INDICATORS)}"
            )
        if list(self.parameters) != sorted(self.parameters):
            raise ValueError("parameters are given in name order (use reading())")
        if self.offset > 0:
            raise ValueError("an offset looks back: 0 or negative")

    @property
    def unit(self) -> str:
        return UNITS[self.indicator]

    @property
    def bars(self) -> int:
        """How many bars back it reaches."""
        reach = max([int(value) for key, value in self.parameters if key in _REACH], default=1)
        return reach - self.offset

    @property
    def label(self) -> str:
        settings = ", ".join(f"{key}={value:g}" for key, value in self.parameters)
        earlier = f"[{self.offset}]" if self.offset else ""
        return f"{self.indicator}({settings}){earlier}"

    def column(self, data: IndicatorInput) -> np.ndarray:
        column = indicator_column(self.indicator, data, **dict(self.parameters))
        if not self.offset:
            return column
        back = min(-self.offset, len(column))
        return np.concatenate([np.full(back, np.nan), column[: len(column) - back]])


def reading(indicator: str, *, offset: int = 0, **parameters: float) -> Reading:
    return Reading(indicator=indicator, parameters=tuple(sorted(parameters.items())), offset=offset)


@dataclass(frozen=True)
class Condition:
    left: Reading
    operator: Operator
    right: Reading | float

    def __post_init__(self) -> None:
        if self.operator not in _OPERATORS:
            raise ValueError(f"an operator is one of {sorted(_OPERATORS)}, got {self.operator!r}")
        if isinstance(self.right, Reading):
            if self.left.unit != self.right.unit:
                raise ValueError(
                    f"{self.left.label} is in {self.left.unit} and {self.right.label} in "
                    f"{self.right.unit}: they cannot be compared"
                )
        elif self.left.unit != "none" and float(self.right) != 0.0:
            raise ValueError(
                f"{self.left.label} is in {self.left.unit}, which differ from name to name: "
                "compare it with 0 or with another reading"
            )

    @property
    def readings(self) -> tuple[Reading, ...]:
        if isinstance(self.right, Reading):
            return (self.left, self.right)
        return (self.left,)

    @property
    def label(self) -> str:
        right = self.right.label if isinstance(self.right, Reading) else f"{self.right:g}"
        return f"{self.left.label} {self.operator} {right}"

    def column(self, data: IndicatorInput) -> np.ndarray:
        """1.0 where it holds, 0.0 where it does not, NaN where a reading has no value."""
        left = self.left.column(data)
        if isinstance(self.right, Reading):
            right: np.ndarray | float = self.right.column(data)
            missing = np.isnan(left) | np.isnan(right)
        else:
            right = float(self.right)
            missing = np.isnan(left)
        with np.errstate(invalid="ignore"):
            held = _OPERATORS[self.operator](left, right)
        return np.where(missing, np.nan, held.astype(float))


@dataclass(frozen=True)
class Rank:
    """The names counted on a decision's session, sorted by one reading: the row holds
    for the top or the bottom ``share`` of them."""

    reading: Reading
    part: RankPart
    share: float = 0.2

    def __post_init__(self) -> None:
        if self.part not in ("top", "bottom"):
            raise ValueError(f"a rank takes the 'top' or the 'bottom', got {self.part!r}")
        if not 0 < self.share <= 0.5:
            raise ValueError("a rank's share is above 0 and at most a half")

    @property
    def label(self) -> str:
        return f"{self.part} {self.share:.0%} of the names by {self.reading.label}"

    def grid(self, values: np.ndarray) -> np.ndarray:
        """``values``: the reading for every (session, slot, name), NaN where a name is
        not counted or the reading has no value. 1.0 where the name is in the part, 0.0
        where it is not, NaN where it has no value or too few names have one.

        The part is ``share`` of the names with a value, rounded down, and at least
        one name. Names tied with the last one in are in too, so the order the names
        are stored in never decides who is."""
        return _part_of(values, self.part, self.share)


def _part_of(values: np.ndarray, part: RankPart, share: float) -> np.ndarray:
    """The top or the bottom ``share`` of the names by ``values``, session by session
    (what a rank and a score both end in; :meth:`Rank.grid` says how it is counted)."""
    have = np.isfinite(values)
    count = have.sum(axis=-1, keepdims=True)
    size = np.maximum(np.floor(count * share + 1e-9), 1).astype(np.int64)
    # Smallest first, the names without a value last.
    ordered = np.sort(np.where(have, values, np.inf), axis=-1)
    last = values.shape[-1] - 1
    with np.errstate(invalid="ignore"):
        if part == "bottom":
            edge = np.take_along_axis(ordered, np.clip(size - 1, 0, last), axis=-1)
            inside = values <= edge
        else:
            edge = np.take_along_axis(ordered, np.clip(count - size, 0, last), axis=-1)
            inside = values >= edge
    ranked = have & (count >= MIN_NAMES_TO_RANK)
    return np.where(ranked, inside.astype(float), np.nan)


def standing(values: np.ndarray) -> np.ndarray:
    """Where each name stands among the names with a value on the same session and
    slot: above 0 and under 1, higher for a higher value. ``values`` as a rank takes
    them: one number per (session, slot, name), NaN where there is none.

    A name's standing is its place counted from the smallest, less a half, over the
    number of names with a value: the middle name of an odd count stands at 0.5, and
    turning the order over turns a standing ``s`` into ``1 - s``. Names with the same
    value share the average of their places, so the order the names are stored in
    never decides. NaN where a name has no value."""
    have = np.isfinite(values)
    count = have.sum(axis=-1, keepdims=True)
    held = np.where(have, values, np.inf)
    # Smallest first, the names without a value last (they tie with each other only).
    order = np.argsort(held, axis=-1, kind="stable")
    ordered = np.take_along_axis(held, order, axis=-1)
    names = values.shape[-1]
    place = np.broadcast_to(np.arange(names), values.shape)
    # A run of equal values: where it starts and where it ends, at every place in it.
    starts = np.ones(values.shape, dtype=bool)
    starts[..., 1:] = ordered[..., 1:] != ordered[..., :-1]
    ends = np.ones(values.shape, dtype=bool)
    ends[..., :-1] = starts[..., 1:]
    first = np.maximum.accumulate(np.where(starts, place, 0), axis=-1)
    last = np.flip(
        np.minimum.accumulate(np.flip(np.where(ends, place, names - 1), axis=-1), axis=-1),
        axis=-1,
    )
    stood = np.empty(values.shape, dtype=float)
    # Places counted from 0: the average place from 1, less a half.
    np.put_along_axis(stood, order, (first + last) / 2.0 + 0.5, axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(have, stood / count, np.nan)


@dataclass(frozen=True)
class Idea:
    """One idea of a score: readings that say the same thing, and which way a high
    one points. 1: a high reading is followed by a higher return; -1: by a lower."""

    name: str
    readings: tuple[Reading, ...]
    direction: Direction

    def __post_init__(self) -> None:
        if not self.name or not self.readings:
            raise ValueError("an idea has a name and at least one reading")
        if self.direction not in (1, -1):
            raise ValueError("an idea's direction is 1 (higher) or -1 (lower)")
        for value in self.readings:
            if value.unit != "none":
                raise ValueError(
                    f"{value.label} is in {value.unit}, which differ from name to name: "
                    "a score blends readings that mean the same for every name"
                )

    @property
    def label(self) -> str:
        way = "high" if self.direction == 1 else "low"
        return f"{self.name} ({way}: {', '.join(r.label for r in self.readings)})"

    def vote(self, values: Sequence[np.ndarray]) -> np.ndarray:
        """``values``: each of its readings for every (session, slot, name). The name's
        standing by the idea, 0 to 1, high where the idea predicts a higher return; NaN
        where any reading has no value."""
        if len(values) != len(self.readings):
            raise ValueError(f"the idea {self.name!r} is handed each of its readings")
        stood = [standing(v) if self.direction == 1 else 1.0 - standing(v) for v in values]
        # Stood again, so every idea's votes are spread alike whatever its readings are.
        return standing(np.mean(stood, axis=0))


@dataclass(frozen=True)
class Score:
    """The names counted on a decision's session, sorted by the average vote of several
    ideas: the row holds for the top or the bottom ``share`` of them."""

    ideas: tuple[Idea, ...]
    part: RankPart = "top"
    share: float = 0.2

    def __post_init__(self) -> None:
        if not self.ideas:
            raise ValueError("a score has at least one idea")
        names = [idea.name for idea in self.ideas]
        if len(set(names)) != len(names):
            raise ValueError(f"a score's ideas are named once each, got {names}")
        if self.part not in ("top", "bottom"):
            raise ValueError(f"a score takes the 'top' or the 'bottom', got {self.part!r}")
        if not 0 < self.share <= 0.5:
            raise ValueError("a score's share is above 0 and at most a half")

    @property
    def readings(self) -> tuple[Reading, ...]:
        return tuple(value for idea in self.ideas for value in idea.readings)

    @property
    def label(self) -> str:
        ideas = "; ".join(idea.label for idea in self.ideas)
        return f"{self.part} {self.share:.0%} of the names by a score of {ideas}"

    def grid(self, values: Sequence[Sequence[np.ndarray]]) -> np.ndarray:
        """``values[i][j]``: reading ``j`` of idea ``i`` for every (session, slot,
        name). 1.0 where the name is in the part by the score, 0.0 where it is not, NaN
        where a reading of any idea has no value or too few names have a score."""
        if len(values) != len(self.ideas):
            raise ValueError("a score is handed the readings of each of its ideas")
        votes = [idea.vote(given) for idea, given in zip(self.ideas, values, strict=True)]
        return _part_of(np.mean(votes, axis=0), self.part, self.share)


@dataclass(frozen=True)
class Row:
    id: str
    # A heading the report groups rows under.
    family: str
    scale: Scale
    conditions: tuple[Condition, ...]
    # 1: the return after is predicted higher than on other days. -1: lower.
    direction: Direction
    # The idea in a sentence.
    reads: str
    # A row that ranks the names against each other: no conditions, and this.
    rank: Rank | None = None
    # A row that ranks them by several ideas at once: no conditions, no rank, and this.
    score: Score | None = None

    def __post_init__(self) -> None:
        kinds = (bool(self.conditions), self.rank is not None, self.score is not None)
        if not self.id or sum(kinds) != 1:
            raise ValueError(
                "a row has an id and at least one condition, or one rank in their place, "
                "or one score"
            )
        if self.scale not in ("5min", "daily"):
            raise ValueError(f"a scale is '5min' or 'daily', got {self.scale!r}")
        if self.direction not in (1, -1):
            raise ValueError("direction is 1 (higher) or -1 (lower)")

    @property
    def readings(self) -> tuple[Reading, ...]:
        if self.rank is not None:
            return (self.rank.reading,)
        if self.score is not None:
            return self.score.readings
        return tuple(r for condition in self.conditions for r in condition.readings)

    @property
    def bars(self) -> int:
        """How many bars back its slowest reading reaches."""
        return max(r.bars for r in self.readings)

    @property
    def label(self) -> str:
        if self.rank is not None:
            return self.rank.label
        if self.score is not None:
            return self.score.label
        return " and ".join(condition.label for condition in self.conditions)

    @property
    def predicts(self) -> str:
        return "higher" if self.direction == 1 else "lower"

    @property
    def reads_volume(self) -> bool:
        """One of its readings changes with the volume column: the row is bound to the
        feed it was screened on. Not part of what the hash covers (``tested``)."""
        return any(r.indicator in READS_VOLUME for r in self.readings)

    def column(self, data: IndicatorInput) -> np.ndarray:
        """1.0 where every condition holds, 0.0 where one does not, NaN where a
        reading has no value. One name on its own: a row that ranks has no column,
        only a grid."""
        if self.rank is not None or self.score is not None:
            raise ValueError(f"{self.id} ranks the names against each other: use grid()")
        columns = [condition.column(data) for condition in self.conditions]
        missing = np.any([np.isnan(column) for column in columns], axis=0)
        held = np.all([np.nan_to_num(column) > 0 for column in columns], axis=0)
        return np.where(missing, np.nan, held.astype(float))

    def grid(self, panel: Panel) -> np.ndarray:
        """The row on every counted decision of a panel, one number per (session, slot,
        name): 1.0 where it holds, 0.0 where it does not, NaN where there is no value.
        A rank or a score is taken among the names counted on the same session and slot."""

        def across_names(value: Reading) -> np.ndarray:
            return panel.grid([value.column(made.indicator_input) for made in panel.decisions])

        if self.score is not None:
            return self.score.grid(
                [[across_names(value) for value in idea.readings] for idea in self.score.ideas]
            )
        if self.rank is None:
            return panel.grid([self.column(made.indicator_input) for made in panel.decisions])
        return self.rank.grid(across_names(self.rank.reading))

    def tested(self) -> dict[str, Any]:
        """What the hash covers. A row without a rank is hashed as it was before ranks
        existed, and one without a score as it was before scores did, so the hash of a
        library approved then does not move. Of a score: which readings stand under
        which idea and which way each idea points, not what the ideas are called."""
        if self.score is not None:
            return {
                "id": self.id,
                "scale": self.scale,
                "direction": self.direction,
                "score": {
                    "ideas": [
                        {
                            "direction": idea.direction,
                            "readings": [_reading_json(value) for value in idea.readings],
                        }
                        for idea in self.score.ideas
                    ],
                    "part": self.score.part,
                    "share": float(self.score.share),
                },
            }
        if self.rank is not None:
            return {
                "id": self.id,
                "scale": self.scale,
                "direction": self.direction,
                "rank": {
                    "reading": _reading_json(self.rank.reading),
                    "part": self.rank.part,
                    "share": float(self.rank.share),
                },
            }
        return {
            "id": self.id,
            "scale": self.scale,
            "direction": self.direction,
            "conditions": [
                {
                    "left": _reading_json(condition.left),
                    "operator": condition.operator,
                    "right": (
                        _reading_json(condition.right)
                        if isinstance(condition.right, Reading)
                        else float(condition.right)
                    ),
                }
                for condition in self.conditions
            ],
        }

    def describe(self) -> dict[str, Any]:
        described: dict[str, Any] = {
            "id": self.id,
            "family": self.family,
            "scale": self.scale,
            "condition": self.label,
            "predicts": self.predicts,
            "reads": self.reads,
        }
        if self.rank is not None or self.score is not None:
            described["ranks"] = True
        if self.score is not None:
            described["ideas"] = [
                {
                    "name": idea.name,
                    "high_reading_predicts": "higher" if idea.direction == 1 else "lower",
                    "readings": [value.label for value in idea.readings],
                }
                for idea in self.score.ideas
            ]
        return described


def _reading_json(value: Reading) -> dict[str, Any]:
    return {
        "indicator": value.indicator,
        "parameters": {key: float(setting) for key, setting in value.parameters},
        "offset": value.offset,
    }


@dataclass(frozen=True)
class Library:
    name: str
    rows: tuple[Row, ...]

    def __post_init__(self) -> None:
        if not self.rows:
            raise ValueError("a library has at least one row")
        ids = [row.id for row in self.rows]
        repeated = sorted({i for i in ids if ids.count(i) > 1})
        if repeated:
            raise ValueError(f"row ids are used once each; repeated: {repeated}")

    def content_hash(self) -> str:
        body = json.dumps(
            {"name": self.name, "rows": [row.tested() for row in self.rows]},
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(body.encode("utf-8")).hexdigest()

    def on_scale(self, scale: Scale) -> tuple[Row, ...]:
        return tuple(row for row in self.rows if row.scale == scale)

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "hash": self.content_hash(),
            "rows": [row.describe() for row in self.rows],
        }
