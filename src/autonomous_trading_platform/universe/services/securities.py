"""From a provider's answers to securities: the arithmetic (wider bench, step 2b).

Nothing here reads a file. A lookup's bars come in as arrays in day order: ``days``
(whole days since 1970-01-01, as Parquet stores a date), ``closes`` and ``volumes``.

Three rules, each for one fault the design look of 2026-12-03 found:

- **The cut.** Where the provider does not know a dead ticker's history it returns
  every bar recorded under those letters. The days between two companies it fills with
  bars of no volume, or leaves with no bar at all (the look of 2026-12-03 at the whole
  pull found both). So an answer is cut where many bars running have no volume and
  where many days running hold no bar (``cut_stretches``); what lies between two cuts
  is a piece.
- **The keeping.** A data file's letters are often not the company's ticker, so a piece
  is a company's only when it traded while the company was filing reports
  (``traded_inside`` counts the traded bars in a window of days).
- **The making one.** The same shares come back under two lookups. Two pieces are one
  security when they hold the same close and the same volume on nearly every day both
  have (``agreement``). To find the pairs worth comparing without comparing all, each
  piece gives one number a month, of its first traded bar (``month_anchors``); pieces
  that share a number are compared (``group_pieces``).

A bar is compared as one number (``fingerprints``), made of its day, close and volume:
two bars are the same when all three are, and comparing numbers is fast.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

# Constants of a 64-bit mixer (splitmix64): a bar's three values become one number in
# which a change of any bit of any of them changes about half the bits.
_GOLDEN = np.uint64(0x9E3779B97F4A7C15)
_MIX_1 = np.uint64(0xBF58476D1CE4E5B9)
_MIX_2 = np.uint64(0x94D049BB133111EB)
_S30, _S27, _S31 = np.uint64(30), np.uint64(27), np.uint64(31)


def cut_stretches(
    days: np.ndarray, volumes: np.ndarray, run: int, hole: int
) -> list[tuple[int, int]]:
    """The pieces of an answer, each as (index of its first bar, index past its last).

    An answer is cut where ``run`` or more bars running have no volume (the provider's
    filler between two companies of one ticker), and where ``hole`` or more calendar
    days running hold no bar at all (the same join, left unfilled). A piece begins and
    ends on a traded bar; a shorter run and a shorter hole stay inside their piece.
    ``days`` are day numbers in rising order, one a bar."""
    if run < 1:
        raise ValueError("run must be at least 1")
    if hole < 1:
        raise ValueError("hole must be at least 1")
    count = len(volumes)
    if len(days) != count:
        raise ValueError("days and volumes must be one a bar")
    if count == 0:
        return []
    empty = np.asarray(volumes) == 0
    padded = np.concatenate(([False], empty, [False]))
    turns = np.flatnonzero(padded[1:] != padded[:-1])
    # What belongs to no piece, as (first, past the last): a long run of bars with no
    # volume, and the place between two bars a hole apart (no bar: first equals past).
    cuts = [(int(a), int(b)) for a, b in zip(turns[0::2], turns[1::2], strict=True) if b - a >= run]
    apart = np.flatnonzero(np.diff(np.asarray(days, dtype=np.int64)) > hole) + 1
    cuts.extend((int(at), int(at)) for at in apart)
    pieces: list[tuple[int, int]] = []
    at = 0
    for first, past in [*sorted(cuts), (count, count)]:
        traded = np.flatnonzero(~empty[at:first])
        if len(traded):
            pieces.append((at + int(traded[0]), at + int(traded[-1]) + 1))
        # A hole inside a run already cut moves nothing back.
        at = max(at, past)
    return pieces


def traded_inside(days: np.ndarray, volumes: np.ndarray, first: int, last: int) -> int:
    """Traded bars on the days ``first`` to ``last``, both included."""
    return int(np.count_nonzero((volumes > 0) & (days >= first) & (days <= last)))


def _mix(values: np.ndarray) -> np.ndarray:
    values = (values ^ (values >> _S30)) * _MIX_1
    values = (values ^ (values >> _S27)) * _MIX_2
    mixed: np.ndarray = values ^ (values >> _S31)
    return mixed


def fingerprints(days: np.ndarray, closes: np.ndarray, volumes: np.ndarray) -> np.ndarray:
    """One number a bar, of its day, close and volume. Two bars with the same three
    have the same number; two that differ in any have different numbers, but for a
    chance of one in 2^64 a pair."""
    day = np.asarray(days).astype(np.uint64)
    close = np.ascontiguousarray(closes, dtype="<f8").view(np.uint64)
    volume = np.ascontiguousarray(volumes, dtype="<f8").view(np.uint64)
    # Unsigned 64-bit arithmetic wraps round: that is what a mixer wants.
    with np.errstate(over="ignore"):
        mixed = _mix(day * _GOLDEN + close)
        return _mix(mixed ^ _mix(volume + _GOLDEN))


def month_anchors(days: np.ndarray, volumes: np.ndarray, prints: np.ndarray) -> np.ndarray:
    """The number of the first traded bar of each calendar month, in day order."""
    traded = np.flatnonzero(np.asarray(volumes) > 0)
    if len(traded) == 0:
        return np.empty(0, dtype=np.uint64)
    months = np.asarray(days)[traded].astype("datetime64[D]").astype("datetime64[M]")
    _, first = np.unique(months, return_index=True)
    return np.asarray(prints)[traded[first]]


def agreement(
    days_a: np.ndarray, prints_a: np.ndarray, days_b: np.ndarray, prints_b: np.ndarray
) -> tuple[int, int]:
    """The days two pieces both have, and on how many of them they hold the same bar
    (the same close and the same volume)."""
    shared = np.intersect1d(days_a, days_b, assume_unique=True).size
    same = np.intersect1d(prints_a, prints_b, assume_unique=True).size
    return int(shared), int(same)


def group_pieces(
    anchors: Sequence[np.ndarray], same: Callable[[int, int], bool]
) -> tuple[list[int], list[tuple[int, int]]]:
    """Which pieces are one security.

    ``anchors``: each piece's month anchors. ``same(a, b)``, with ``a`` below ``b``:
    whether those two pieces are one security. It is asked only of two pieces that share
    an anchor and are not yet in one group, and once a pair.

    Pieces are one group when a chain of such pairs joins them, so the groups do not
    depend on the order the pieces come in. Returns each piece's group, named by the
    lowest-numbered piece in it, and the pairs of groups in which two pieces share an
    anchor and are not one security (a block of the same bars in two securities), each
    as (lower, higher).
    """
    count = len(anchors)
    parent = list(range(count))

    def find(piece: int) -> int:
        root = piece
        while parent[root] != root:
            root = parent[root]
        while parent[piece] != root:
            parent[piece], piece = root, parent[piece]
        return root

    filled = [(number, held) for number, held in enumerate(anchors) if len(held)]
    if not filled:
        return list(range(count)), []
    values = np.concatenate([held for _, held in filled])
    owners = np.concatenate([np.full(len(held), number, dtype=np.int64) for number, held in filled])
    order = np.argsort(values, kind="stable")
    values, owners = values[order], owners[order]
    edges = np.flatnonzero(values[1:] != values[:-1]) + 1
    firsts = np.concatenate(([0], edges))
    pasts = np.concatenate((edges, [len(values)]))
    shared = np.flatnonzero(pasts - firsts >= 2)

    decided: dict[tuple[int, int], bool] = {}
    for first, past in zip(firsts[shared].tolist(), pasts[shared].tolist(), strict=True):
        # The pieces that hold this bar. The two pieces themselves are compared, not
        # the pieces their groups are named by: those may share no day at all.
        met: list[int] = []
        for piece in owners[first:past].tolist():
            for other in met:
                if find(piece) == find(other):
                    continue
                pair = (min(piece, other), max(piece, other))
                verdict = decided.get(pair)
                if verdict is None:
                    verdict = decided[pair] = same(*pair)
                if verdict:
                    # The lower number names the group, so a group's name is the same
                    # whatever order its pieces were met in.
                    low, high = sorted((find(piece), find(other)))
                    parent[high] = low
            met.append(piece)

    groups = [find(piece) for piece in range(count)]
    apart = sorted(
        {
            (min(find(a), find(b)), max(find(a), find(b)))
            for (a, b), verdict in decided.items()
            if not verdict and find(a) != find(b)
        }
    )
    return groups, apart
