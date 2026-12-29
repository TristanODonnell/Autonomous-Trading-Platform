"""The ledger replay against histories the platform's own trading cycle recorded.

The clean history must replay with zero differences. Each other test re-creates
one known soak finding in a copy of the recorded data and checks the replay goes
red at the right tick and names the right class. These are tests of the replay;
they say nothing about the real paper account.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from autonomous_trading_platform.application.services.ledger_replay.render import (
    render_csv,
    render_text,
)
from autonomous_trading_platform.contracts.accounting.ledger_replay import (
    DifferenceCause,
    DifferenceVerdict,
    LedgerReplayReport,
    ReplayBook,
    ReplayEventKind,
    ReplayRow,
)
from autonomous_trading_platform.contracts.common.enums import Side
from tests.application.ledger_replay.conftest import LAST_DAY, RESYNC_NIGHT, TEST_SESSIONS
from tests.utilities.ledger_replay_harness import PARITY_SYMBOLS

UNEXPLAINED = DifferenceVerdict.UNEXPLAINED
EXPLAINED = DifferenceVerdict.EXPLAINED
HAND_REPAIR = DifferenceVerdict.HAND_REPAIR


def _tick_row(report: LedgerReplayReport, at) -> ReplayRow:
    return next(r for r in report.tick_rows if r.at == at)


def _causes(row: ReplayRow, verdict: DifferenceVerdict | None = None) -> set[DifferenceCause]:
    return {i.cause for i in row.items if verdict is None or i.verdict is verdict}


def _red_ticks(report: LedgerReplayReport) -> list:
    return [r.at for r in report.tick_rows if r.verdict is UNEXPLAINED]


def _one_fill_per_run(recorded, tick) -> None:
    """Leave ``tick`` applying at most one fill per submitting run.

    A fill carried over from an earlier tick lands in a tick that also fills its
    own orders at submit (the simulated broker does that; Alpaca does not). Two
    fills of one run applied after a fill of another run is exactly the ledger
    defect of ``test_fills_of_two_runs_in_one_tick``; these scenarios are about
    something else, so the tick's own fills beyond the first are applied one
    tick later, which is also what polling a real broker would do.
    """
    own = [f for f in recorded.fills_at(tick) if f.timestamp == tick]
    for fill in own[1:]:
        recorded.make_fill_late(fill.fill_id)


def test_clean_history_has_no_differences(recorded, replay) -> None:
    report = replay(recorded)

    assert report.fills_read > 100, "the generated history barely traded"
    assert len(report.tick_rows) == 120
    assert [r.sequence for r in report.rows if r.verdict is not None] == []
    assert report.passed
    assert not report.checkpoint_gaps and len(report.checkpoints) >= 3
    assert not report.warnings
    # The hand resync of the second night is seen as such, and it moved nothing.
    resyncs = [r for r in report.rows if r.kind is ReplayEventKind.LEDGER_RESYNC and r.by_hand]
    assert {r.session_date for r in resyncs} >= {RESYNC_NIGHT}
    text = render_text(report)
    assert "RESULT: PASS" in text
    assert len(render_csv(report).splitlines()) == len(report.rows) + 1


def test_fill_applied_one_tick_late_is_explained(recorded, replay) -> None:
    tick = recorded.ticks_with_fills(TEST_SESSIONS[0])[3]
    fill = recorded.pick_fill(tick, side=Side.BUY)
    order_id = fill.broker_order_id
    _, applied = recorded.make_fill_late(fill.fill_id)

    report = replay(recorded)

    late = _tick_row(report, tick)
    assert late.verdict is EXPLAINED
    assert _causes(late) == {DifferenceCause.PENDING_FILL}
    assert {i.broker_order_id for i in late.items} == {order_id}
    assert late.cash_difference > 0 and late.position_differences
    assert _tick_row(report, applied).verdict is None
    assert report.passed
    assert [r.at for r in report.tick_rows if r.verdict is not None] == [tick]


def test_missed_fill_goes_red_at_the_next_reconciling_tick(recorded, replay) -> None:
    """Finding 21: the broker filled an order and no tick ever applied the fill."""
    day_ticks = recorded.ticks_with_fills(RESYNC_NIGHT)
    tick = day_ticks[len(day_ticks) // 2]
    fill = recorded.pick_fill(tick, side=Side.SELL)
    order_id, symbol, quantity = fill.broker_order_id, fill.symbol, Decimal(fill.quantity)
    recorded.drop_fill(fill.fill_id)

    report = replay(recorded)

    assert not report.passed
    # The tick that submitted the order: the broker filled it after the poll.
    assert _tick_row(report, tick).verdict is EXPLAINED
    red = _red_ticks(report)
    assert red[0] == recorded.tick_after(tick)
    first = _tick_row(report, red[0])
    missed = [i for i in first.items if i.cause is DifferenceCause.MISSED_FILL]
    assert {i.broker_order_id for i in missed} == {order_id}
    assert {i.book for i in missed} == set(ReplayBook)
    assert first.position_differences == {symbol: quantity}
    # Red on every tick until that night's resync, which rewrites the books.
    last_tick = recorded.history.last_tick_of(RESYNC_NIGHT)
    expected_red = [t for t in recorded.history.ticks if red[0] <= t <= last_tick]
    assert red == expected_red
    assert set(report.unexplained_by_cause) == {"missed_fill"}
    repairs = [
        i
        for r in report.rows
        if r.kind is not ReplayEventKind.TICK
        for i in r.items
        if i.cause is DifferenceCause.BOOKS_REWRITTEN
    ]
    assert {(i.book, i.symbol) for i in repairs} == {
        (ReplayBook.CASH, None),
        (ReplayBook.POSITIONS, symbol),
        (ReplayBook.SLEEVES, symbol),
    }
    assert all(i.verdict is HAND_REPAIR for i in repairs)
    assert all(r.verdict is None for r in report.tick_rows if r.session_date == LAST_DAY)
    assert "RESULT: FAIL" in render_text(report)


def test_resync_that_holds_back_a_pending_fill_is_explained(recorded, replay) -> None:
    """The fixed resync: books are written net of the fill the next tick will apply."""
    last_tick = recorded.history.last_tick_of(RESYNC_NIGHT)
    fill = recorded.pick_fill(recorded.ticks_with_fills(RESYNC_NIGHT)[-1], side=Side.BUY)
    order_id = fill.broker_order_id
    resync_at = next(at for at in recorded.history.resync_at if at > last_tick)
    recorded.make_fill_late(
        fill.fill_id,
        executed_at=last_tick + timedelta(seconds=45),
        applied_at=recorded.history.first_tick_of(LAST_DAY),
    )
    recorded.hold_back_in_resync(fill.fill_id, resync_at=resync_at)
    first_tick_next_day = recorded.history.first_tick_of(LAST_DAY)
    _one_fill_per_run(recorded, first_tick_next_day)

    report = replay(recorded)

    assert report.passed, render_text(report)
    overnight = [r for r in report.rows if last_tick <= r.at < first_tick_next_day]
    assert overnight and all(r.verdict is EXPLAINED for r in overnight)
    for row in overnight:
        assert {i.broker_order_id for i in row.items} == {order_id}
        assert _causes(row) == {DifferenceCause.PENDING_FILL}
    assert all(
        r.verdict is None
        for r in report.tick_rows
        if r.session_date == LAST_DAY and r.at > first_tick_next_day
    )
    assert all(i.broker_order_id != order_id for i in _tick_row(report, first_tick_next_day).items)


def test_resync_that_counts_a_pending_fill_twice(recorded, replay) -> None:
    """Finding 25: the resync copied the broker's book while a fill was still
    unapplied, and the next tick applied that fill on top of it."""
    last_tick = recorded.history.last_tick_of(RESYNC_NIGHT)
    first_tick_next_day = recorded.history.first_tick_of(LAST_DAY)
    fill = recorded.pick_fill(recorded.ticks_with_fills(RESYNC_NIGHT)[-1], side=Side.BUY)
    order_id, symbol, quantity = fill.broker_order_id, fill.symbol, Decimal(fill.quantity)
    notional = quantity * Decimal(fill.price)
    recorded.make_fill_late(
        fill.fill_id,
        executed_at=last_tick + timedelta(seconds=45),
        applied_at=first_tick_next_day,
    )
    _one_fill_per_run(recorded, first_tick_next_day)

    report = replay(recorded)

    assert not report.passed
    # Up to and including the resync nothing is unexplained: the books are right or
    # merely behind. The resync itself shows what it did: it moved cash by the
    # pending fill's cost although no fill had been applied.
    before = [r for r in report.rows if r.at < first_tick_next_day]
    assert all(r.verdict in (None, EXPLAINED, HAND_REPAIR) for r in before)
    rewritten = [i for r in before for i in r.items if i.cause is DifferenceCause.BOOKS_REWRITTEN]
    assert {(i.book, i.symbol) for i in rewritten} == {
        (ReplayBook.CASH, None),
        (ReplayBook.POSITIONS, symbol),
    }
    assert abs(next(i.amount for i in rewritten if i.book is ReplayBook.CASH) + notional) < Decimal(
        "0.01"
    )
    red = _red_ticks(report)
    assert red[0] == first_tick_next_day
    first = _tick_row(report, first_tick_next_day)
    assert _causes(first, UNEXPLAINED) == {DifferenceCause.RESYNC_DOUBLE_COUNT}
    double = [i for i in first.items if i.verdict is UNEXPLAINED]
    assert {i.broker_order_id for i in double} == {order_id}
    assert {i.book for i in double} == {ReplayBook.CASH, ReplayBook.POSITIONS}
    assert sum(i.amount for i in double if i.book is ReplayBook.POSITIONS) == quantity
    assert abs(sum(i.amount for i in double if i.book is ReplayBook.CASH) + notional) < Decimal(
        "0.01"
    )
    assert red == [t for t in recorded.history.ticks if t >= first_tick_next_day]
    assert set(report.unexplained_by_cause) == {"resync_double_count"}


def test_partial_fill_applied_as_full_goes_red_at_that_tick(recorded, replay) -> None:
    """Finding 23 as the brief words it: the platform booked the whole order while
    the broker had only filled part of it."""
    tick = recorded.ticks_with_fills(TEST_SESSIONS[0])[5]
    fill = recorded.pick_fill(tick, min_qty=4)
    order_id, quantity = fill.broker_order_id, Decimal(fill.quantity)
    recorded.split_into_partial_fills(fill.fill_id, first_qty=1, rest_delay=timedelta(minutes=7))

    report = replay(recorded)

    assert _red_ticks(report) == [tick]
    row = _tick_row(report, tick)
    assert _causes(row) == {DifferenceCause.OVER_APPLIED_FILL}
    assert {i.broker_order_id for i in row.items} == {order_id}
    over = next(i for i in row.items if i.book is ReplayBook.POSITIONS)
    assert abs(over.amount) == quantity - 1
    assert report.unexplained_by_cause == {"over_applied_fill": 1}


def test_fill_the_ledger_refused_goes_red_at_that_tick(recorded, replay) -> None:
    """Finding 23's footprint on Box A: a second sell filled at the broker, the fill
    row was written and the ledger could not book it (a sell through zero)."""
    tick = recorded.ticks_with_fills(LAST_DAY)[2]
    symbol = PARITY_SYMBOLS[0]
    held = recorded.ledger_quantity(symbol, at=tick)
    order_id = recorded.add_oversell(
        tick=tick, symbol=symbol, quantity=int(held) + 5, price=Decimal("101.25")
    )

    report = replay(recorded)

    red = _red_ticks(report)
    assert red == [t for t in recorded.history.ticks if t >= tick]
    row = _tick_row(report, tick)
    refused = [i for i in row.items if i.cause is DifferenceCause.FILL_NOT_BOOKED]
    assert {i.broker_order_id for i in refused} == {order_id}
    assert {i.book for i in refused} == set(ReplayBook)
    assert row.position_differences == {symbol: Decimal(int(held) + 5)}
    assert "the ledger refuses the recorded fill" in row.note
    assert set(report.unexplained_by_cause) == {"fill_not_booked"}
    assert not report.checkpoint_gaps


def test_fills_of_two_runs_in_one_tick_are_named_as_a_ledger_defect(recorded, replay) -> None:
    """Found while building this proof: when one tick applies a fill of an earlier
    run and then two fills of another run, the cash book keeps only the first.
    The recorded data here is what the platform's own ledger code writes."""
    day = TEST_SESSIONS[0]
    ticks = recorded.ticks_with_fills(day)
    tick = next(
        t
        for t in ticks
        if len(recorded.fills_at(recorded.tick_after(t))) >= 2 and recorded.fills_at(t)
    )
    applying_tick = recorded.tick_after(tick)
    lost = sum(
        (Decimal(1) if f.side == Side.SELL else Decimal(-1))
        * Decimal(f.quantity)
        * Decimal(f.price)
        for f in recorded.fills_at(applying_tick)
    )
    recorded.make_fill_late(recorded.pick_fill(tick).fill_id)

    report = replay(recorded)

    assert _tick_row(report, tick).verdict is EXPLAINED
    assert _red_ticks(report)[0] == applying_tick
    row = _tick_row(report, applying_tick)
    assert _causes(row) == {DifferenceCause.LEDGER_DROPS_FILL}
    (item,) = row.items
    assert item.book is ReplayBook.CASH
    assert abs(item.amount + lost) < Decimal("0.01")
    assert set(report.unexplained_by_cause) == {"ledger_drops_fill"}
