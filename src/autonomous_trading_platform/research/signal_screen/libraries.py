"""The libraries a screen can be run with, by name.

A library is fixed once it is approved: its hash is pinned by a test
(``tests/research/signal_screen/test_library.py``), and a change of mind is a new
library beside it, not an edit. v1 was approved by the user on 2026-11-27, before any
run.

**v1** asks one question of the indicators the platform has today: after a bar where
one of them says something, is the return different from other days, at any horizon?
Its rows are the conditions the strategy generator trades on
(``research/strategy_generation/composite_generation.py``: the same indicators,
windows and thresholds) and the plain families beside them (RSI levels, volume and
volatility against their own average), each on 5-minute bars and on daily closes.

How the rows are chosen:

- **As traded.** Thresholds are the generator's (z-score at 1.5 and 2, volume ratio at
  1.0 and 1.2, the sign of a rate of change). A crossover is the event its rule fires
  on: at or below one bar earlier, above now. Exponential averages are handed the bar
  count a composite hands them (the slow window plus one), and Wilder's RSI its own.
- **Both sides are separate rows.** "Low z-score, then higher" and "high z-score, then
  lower" are two ideas; either can hold without the other. A "lower" row is a reason
  to be out, not a short: the platform does not sell short.
- **No direction of its own, both ways.** Volume and volatility say nothing about up
  or down by themselves, so each is asked both questions.
- **Left out, with the reason.** ``momentum``: the same sign as the rate of change over
  the same bars, so the row would be a copy. ``z_score > 0``: the same as the price
  above its average. ``rolling_standard_deviation``: in dollars, so one threshold means
  different things for a 20 dollar and a 900 dollar name (the generator's filter,
  "under 5.0", is that); its unit-free forms are the z-score and realized volatility.
  "SMA against EMA at the same window": handed the same bars the two are the same
  number, so the condition never holds.

**v2** is stage 2 (list approved by the user on 2026-11-27, before any daily bar was
pulled). v1 on the 24-month dataset read "not enough data" at every horizon of a
session or longer: 371 sessions of about 20 names. v2 asks on a long daily history of
every index member, and adds the question v1 could not ask with 20 names.

- **Part 1: v1's 40 daily rows, unchanged** (the same ids, conditions and directions),
  so the two results can be laid side by side.
- **Part 2: 12 rows that rank the names.** Six ways to sort the index members on a day,
  each asked for the top and for the bottom fifth, against the average member:

  | Sorted by | Top fifth | Bottom fifth |
  |---|---|---|
  | Return from 12 months ago to 1 month ago | higher | lower |
  | Return from 6 months ago to 1 month ago | higher | lower |
  | Return over the last 5 sessions | lower | higher |
  | Return over the last 21 sessions | lower | higher |
  | Realized volatility over 60 sessions | lower | higher |
  | z-score against the 20-session average | lower | higher |

  Momentum leaves the last month out, as it is usually stated: that month tends to
  reverse, and the reversal rows ask about it on its own. A month is 21 sessions, a year
  252: "12 months ago to 1 month ago" is the rate of change over 231 sessions, read 21
  sessions back.
- **Left out, with the reason.** Sorting by volume: the feed's volume is a few percent
  of the market's, and how large that share is differs from name to name.

What a ranking row can and cannot show here: its edge is the group's return against what
the *same names* earn on sessions far from the one they were picked on. A sort that
changes its members over months (momentum, reversal, stretch) is tested well by that. A
sort that keeps the same members for years (the calmest fifth is much the same names
throughout) is not: "these names did well" and "calm names do well" cannot be told
apart on one stretch of history, and the test reads it as no edge.

**v3** is one row (shape and ingredients chosen by the user on 2026-11-29, before the
row was read on any return). v2 on ten years of daily bars read "could not tell", and
the reach worked out after it says why: a rule is found only if its edge a year is
about as large as its own yearly wobble, which one simple rule seldom is. v3 asks
whether v2's ranking ideas say more together than each did alone.

- **One score, tested once a horizon.** The top fifth of the names by a score of four
  ideas, on the residual return alone (``RETURNS``): 4 cells where v2 had 416.
- **Every ranking idea of v2, none picked.** Each of v2's sorts had been seen alone on
  this history when v3 was written, so choosing among them would be choosing on v2's
  results. The ideas are v2's four headings with the readings and the directions v2
  declared before it ran, read from the same table (``_RANK_SORTS``): momentum (two
  readings), reversal (two), volatility (one), stretch (one). One equal vote an idea;
  no weight is fitted.
- **What it cannot show**, as for v2's ranking rows: the calmest names are much the
  same names throughout, so the volatility vote mostly steadies who is in the top
  fifth, and little of it can show as an edge.
- **Measured before it is run**: what a run could see was worked out from luck's draws
  first, with no result of the row read out, while the library could be measured and
  not run (``MEASURED_ONLY``). Found four times in five at 6.4, 5.5, 4.9 and 4.2% a
  year at 1, 5, 10 and 21 sessions, against a bar of 5.0.
- **Declared 2026-11-30**: the row as it is here, its hash confirmed by the user, and
  the rule its result is read by (``reading_score.py``, ``READ_AGAINST_REACH``): a
  horizon with no finding says what the run could have seen there, by the numbers
  above. From then it may be run, once.
"""

from __future__ import annotations

from .library import Condition, Idea, Library, Rank, Reading, Row, Score, reading
from .panel import Scale
from .statistics import Direction

MONTH = 21  # sessions
YEAR = 252


def _sma(window: int, offset: int = 0) -> Reading:
    return reading("simple_moving_average", window=window, offset=offset)


def _ema(window: int, *, slow: int, offset: int = 0) -> Reading:
    # A crossover composite hands every indicator its slow window plus one bar, and
    # the bar before sees one fewer.
    return reading(
        "exponential_moving_average",
        window=window,
        context_bars=slow + 1 + offset,
        offset=offset,
    )


def _crosses(fast: Reading, slow: Reading, fast_before: Reading, slow_before: Reading, up: bool):
    if up:
        return (Condition(fast, ">", slow), Condition(fast_before, "<=", slow_before))
    return (Condition(fast, "<", slow), Condition(fast_before, ">=", slow_before))


def _v1_rows(scale: Scale) -> list[Row]:
    prefix = "5m" if scale == "5min" else "d"
    bar = "bars" if scale == "5min" else "days"
    rows: list[Row] = []

    def add(name: str, family: str, direction: Direction, reads: str, *conditions: Condition):
        rows.append(
            Row(
                id=f"{prefix}.{name}",
                family=family,
                scale=scale,
                conditions=tuple(conditions),
                direction=direction,
                reads=reads,
            )
        )

    # ------------------------------------------------------------ continuation
    for lookback in (10, 20):
        change = reading("rate_of_change", lookback=lookback)
        add(
            f"roc{lookback}_up",
            "continuation",
            1,
            f"up over the last {lookback} {bar}: it keeps rising",
            Condition(change, ">", 0.0),
        )
        add(
            f"roc{lookback}_down",
            "continuation",
            -1,
            f"down over the last {lookback} {bar}: it keeps falling",
            Condition(change, "<", 0.0),
        )

    # ------------------------------------------------------------ above its average
    for window in (20, 50):
        distance = reading("distance_from_moving_average", window=window)
        add(
            f"above_sma{window}",
            "above its average",
            1,
            f"above its {window}-{bar[:-1]} average: an uptrend goes on",
            Condition(distance, ">", 0.0),
        )
        add(
            f"below_sma{window}",
            "above its average",
            -1,
            f"below its {window}-{bar[:-1]} average: a downtrend goes on",
            Condition(distance, "<", 0.0),
        )

    # ------------------------------------------------------------ reversion
    for window in (10, 20):
        z = reading("z_score", window=window)
        for level, tag in ((1.5, "15"), (2.0, "20")):
            add(
                f"z{window}_low_{tag}",
                "reversion",
                1,
                f"{level:g} deviations under its {window}-{bar[:-1]} average: it comes back up",
                Condition(z, "<", -level),
            )
            add(
                f"z{window}_high_{tag}",
                "reversion",
                -1,
                f"{level:g} deviations over its {window}-{bar[:-1]} average: it comes back down",
                Condition(z, ">", level),
            )

    # ------------------------------------------------------------ crossover
    for up in (True, False):
        way = "up" if up else "down"
        direction: Direction = 1 if up else -1
        then = "rises" if up else "falls"
        verb = "above" if up else "below"
        add(
            f"sma_10x50_{way}",
            "crossover",
            direction,
            f"the 10-{bar[:-1]} average crosses {verb} the 50: it {then}",
            *_crosses(_sma(10), _sma(50), _sma(10, -1), _sma(50, -1), up),
        )
        add(
            f"ema_10x50_{way}",
            "crossover",
            direction,
            f"the 10-{bar[:-1]} exponential average crosses {verb} the 50: it {then}",
            *_crosses(
                _ema(10, slow=50),
                _ema(50, slow=50),
                _ema(10, slow=50, offset=-1),
                _ema(50, slow=50, offset=-1),
                up,
            ),
        )
        for fast, slow in ((10, 50), (20, 100)):
            add(
                f"sma_{fast}{'over' if up else 'under'}{slow}",
                "crossover",
                direction,
                f"the {fast}-{bar[:-1]} average is {verb} the {slow}: it {then}",
                Condition(_sma(fast), ">" if up else "<", _sma(slow)),
            )

    # ------------------------------------------------------------ RSI
    plain = reading("rsi", window=14)
    wilder = reading("rsi_wilder", window=14, context_bars=29)
    for tag, value in (("rsi14", plain), ("wilder14", wilder)):
        add(
            f"{tag}_low",
            "RSI",
            1,
            "RSI at or under 30 (oversold): it rises",
            Condition(value, "<=", 30.0),
        )
        add(
            f"{tag}_high",
            "RSI",
            -1,
            "RSI at or over 70 (overbought): it falls",
            Condition(value, ">=", 70.0),
        )

    # ------------------------------------------------------------ volume
    ratio = reading("volume_ratio", window=20)
    spike = reading("volume_spike", window=20, threshold=2.0)
    rising = Condition(
        reading("average_volume", window=10), ">", reading("average_volume", window=50)
    )
    add(
        "vol20_above_avg_up",
        "volume",
        1,
        "volume above its 20-bar average (a buy in the generator)",
        Condition(ratio, ">", 1.0),
    )
    both_ways: tuple[tuple[Direction, str], ...] = ((1, "up"), (-1, "down"))
    for direction, way in both_ways:
        then = "higher" if direction == 1 else "lower"
        add(
            f"vol20_strong_{way}",
            "volume",
            direction,
            f"volume over 1.2 times its average: the return after is {then}",
            Condition(ratio, ">", 1.2),
        )
        add(
            f"vol_spike_{way}",
            "volume",
            direction,
            f"volume at twice its average or more: the return after is {then}",
            Condition(spike, ">", 0.0),
        )
        add(
            f"vol_rising_{way}",
            "volume",
            direction,
            f"the 10-{bar[:-1]} average volume is above the 50: the return after is {then}",
            rising,
        )

    # ------------------------------------------------------------ volatility
    busier = Condition(
        reading("realized_volatility", window=20), ">", reading("realized_volatility", window=100)
    )
    add(
        "rvol_high_up",
        "volatility",
        1,
        f"more volatile over 20 {bar} than over 100: the return after is higher",
        busier,
    )
    add(
        "rvol_high_down",
        "volatility",
        -1,
        f"more volatile over 20 {bar} than over 100: the return after is lower",
        busier,
    )

    # ------------------------------------------------------------ two conditions
    add(
        "z20_low_15_in_uptrend",
        "two conditions",
        1,
        "a dip in an uptrend: 1.5 deviations under the 20, above the 50 (the regime gate)",
        Condition(reading("z_score", window=20), "<", -1.5),
        Condition(reading("distance_from_moving_average", window=50), ">", 0.0),
    )
    add(
        "z20_low_15_on_volume",
        "two conditions",
        1,
        "a dip on strong volume: 1.5 deviations under the 20, volume over 1.2 times average",
        Condition(reading("z_score", window=20), "<", -1.5),
        Condition(ratio, ">", 1.2),
    )
    add(
        "roc10_up_on_volume",
        "two conditions",
        1,
        "a rise on volume: up over 10, volume above average (the volume confirmation)",
        Condition(reading("rate_of_change", lookback=10), ">", 0.0),
        Condition(ratio, ">", 1.0),
    )
    return rows


# The six sorts of library v2, written down before v2 was run: the id, the heading, the
# reading sorted by, the direction predicted for the top (the bottom is predicted the
# other way), who the top and the bottom are, and the idea. v3's score is made of these
# same readings and directions, read from here, so neither can drift from the other.
RANKED = " (ranked)"
_RANK_SORTS: tuple[tuple[str, str, Reading, Direction, str, str, str], ...] = (
    (
        "mom_12_1",
        "momentum" + RANKED,
        reading("rate_of_change", lookback=YEAR - MONTH, offset=-MONTH),
        1,
        "rose most from 12 months ago to 1 month ago",
        "rose least from 12 months ago to 1 month ago",
        "winners keep winning",
    ),
    (
        "mom_6_1",
        "momentum" + RANKED,
        reading("rate_of_change", lookback=YEAR // 2 - MONTH, offset=-MONTH),
        1,
        "rose most from 6 months ago to 1 month ago",
        "rose least from 6 months ago to 1 month ago",
        "winners keep winning",
    ),
    (
        "rev_1w",
        "reversal" + RANKED,
        reading("rate_of_change", lookback=5),
        -1,
        "rose most over the last 5 days",
        "fell most over the last 5 days",
        "a short move comes back",
    ),
    (
        "rev_1m",
        "reversal" + RANKED,
        reading("rate_of_change", lookback=MONTH),
        -1,
        "rose most over the last 21 days",
        "fell most over the last 21 days",
        "a short move comes back",
    ),
    (
        "vol_60",
        "volatility" + RANKED,
        reading("realized_volatility", window=60),
        -1,
        "were most volatile over 60 days",
        "were calmest over 60 days",
        "calm names do no worse than jumpy ones",
    ),
    (
        "stretch_20",
        "stretch" + RANKED,
        reading("z_score", window=20),
        -1,
        "are furthest above their 20-day average, in deviations",
        "are furthest below their 20-day average, in deviations",
        "a stretched price comes back",
    ),
)


def _v2_rank_rows() -> list[Row]:
    """Each sort, for the top fifth and for the bottom fifth. ``top`` is the direction
    predicted for the top; the bottom is predicted the other way."""
    rows: list[Row] = []
    for name, family, sorted_by, top, top_reads, bottom_reads, idea in _RANK_SORTS:
        bottom: Direction = -1 if top == 1 else 1
        for part, direction, who in (("top", top, top_reads), ("bottom", bottom, bottom_reads)):
            then = "beat the average name" if direction == 1 else "lag the average name"
            rows.append(
                Row(
                    id=f"r.{name}_{part}",
                    family=family,
                    scale="daily",
                    conditions=(),
                    direction=direction,
                    reads=f"the fifth of the names that {who}: they {then} ({idea})",
                    rank=Rank(sorted_by, part),  # type: ignore[arg-type]
                )
            )
    return rows


def _v3_rows() -> list[Row]:
    """One row: the top fifth of the names by a score of every ranking idea of v2. The
    ideas are v2's headings, in the order v2 lists them, each holding the readings v2
    sorts by under that heading and pointing the way v2 declared for it."""
    ideas: dict[str, tuple[list[Reading], Direction]] = {}
    for _name, family, sorted_by, top, _top_reads, _bottom_reads, _idea in _RANK_SORTS:
        readings, direction = ideas.setdefault(family.removesuffix(RANKED), ([], top))
        if direction != top:
            raise ValueError(f"the sorts under {family!r} do not point one way")
        readings.append(sorted_by)
    score = Score(
        tuple(
            Idea(name, tuple(readings), direction) for name, (readings, direction) in ideas.items()
        )
    )
    return [
        Row(
            id="s.v2_ideas_top",
            family="score" + RANKED,
            scale="daily",
            conditions=(),
            direction=1,
            reads=(
                "the fifth of the names that stand highest on v2's ranking ideas taken "
                f"together ({', '.join(ideas)}; one equal vote each): they beat the "
                "average name"
            ),
            score=score,
        )
    ]


V1 = Library(name="v1", rows=tuple(_v1_rows("5min") + _v1_rows("daily")))
V2 = Library(name="v2", rows=tuple(_v1_rows("daily") + _v2_rank_rows()))
V3 = Library(name="v3", rows=tuple(_v3_rows()))

LIBRARIES: dict[str, Library] = {V1.name: V1, V2.name: V2, V3.name: V3}

# What each library is declared to be run on. ``window``: the 24-month 5-minute dataset
# and the universe timeline (stage 1). ``daily_history``: the long daily history and the
# index members on each date (stage 2). A library is not run on the other's data.
RUNS_ON: dict[str, str] = {V1.name: "window", V2.name: "daily_history", V3.name: "daily_history"}

# The kinds of return a library is declared to be read on where that is not the screen's
# own two (less the other names, and raw). v3: the residual return alone (the user,
# 2026-11-29).
RETURNS: dict[str, tuple[str, ...]] = {V3.name: ("residual",)}

# Libraries that may be measured (what a run could see, with no result of any row read
# out) and may not yet be run: the run waits for what is declared with it. None now: v3
# was held here from 2026-11-30 until it was declared.
MEASURED_ONLY: frozenset[str] = frozenset()

# Libraries whose result is read by the rule of ``reading_score.py``: a horizon with no
# finding is read against what the run could see there (its reach), which the run works
# out from its own draws of luck before any result is read.
READ_AGAINST_REACH: frozenset[str] = frozenset({V3.name})


def library_named(name: str) -> Library:
    try:
        return LIBRARIES[name]
    except KeyError:
        raise ValueError(f"no library named {name!r}; there is {sorted(LIBRARIES)}") from None
