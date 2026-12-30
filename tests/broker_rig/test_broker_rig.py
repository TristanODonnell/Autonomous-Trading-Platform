"""The rig end to end, fast: a clean broker stays clean, the soak findings stay fixed,
and each must-have finding turns the rig red when its bug is put back."""

from __future__ import annotations

from contextlib import ExitStack
from types import SimpleNamespace
from unittest import mock

import httpx
import pytest

import autonomous_trading_platform.scheduler.cycles.run_trading_cycle as trading_cycle
import autonomous_trading_platform.scheduler.jobs.portfolio_evaluation as portfolio_evaluation
from autonomous_trading_platform.execution.clients.alpaca_broker_client import AlpacaBrokerClient
from autonomous_trading_platform.execution.services.broker_runtime_sync_service import (
    BrokerRuntimeSyncService,
)
from autonomous_trading_platform.execution.services.order_runtime_state_service import (
    OrderRuntimeStateService,
)
from autonomous_trading_platform.scheduler.broker_rig.runner import (
    MIXES,
    RigRunConfig,
    parse_fault_mix,
    run_rig,
    session_tick_times,
)
from autonomous_trading_platform.scheduler.broker_rig.scenarios import (
    NOT_MODELLED,
    SCENARIOS,
    finding_07_shadow_mode,
    finding_10_dev_dump_ledger,
    finding_18_stale_drawdown_peak,
    finding_24_resync_covers_sleeves,
)
from autonomous_trading_platform.scheduler.broker_rig.world import (
    RigNetworkError,
    RigWorld,
    WorldConfig,
)

FIXED = sorted(name for name, scenario in SCENARIOS.items() if scenario.open_defect is None)
OPEN = sorted(name for name, scenario in SCENARIOS.items() if scenario.open_defect is not None)


# ----------------------------------------------------------------------
# The runner
# ----------------------------------------------------------------------


def test_a_broker_that_behaves_leaves_the_books_equal_and_nothing_to_report() -> None:
    report = run_rig(RigRunConfig(seed=0, sessions=2, ticks_per_session=6))

    assert report.sessions == 2 and report.ticks == 12
    assert report.orders > 0, "the sessions must actually trade"
    assert report.breaks == [], report.format()
    assert max(world.max_cash_gap for world in report.worlds) == 0


def test_a_rig_world_cannot_reach_a_network() -> None:
    """Belt and braces for "never call the real broker": a real Alpaca client built
    while a world is open cannot send anything."""
    settings = SimpleNamespace(
        alpaca_base_url="https://paper-api.alpaca.markets",
        broker_api_key="ci-paper-key",
        broker_api_secret="ci-paper-secret",
    )
    with RigWorld(WorldConfig(seed=1)) as world:
        real_client = AlpacaBrokerClient(settings)  # type: ignore[arg-type]
        try:
            with pytest.raises(RigNetworkError, match=r"paper-api\.alpaca\.markets"):
                real_client.get_account()
        finally:
            real_client.close()
        assert world.client.get_account()["cash"] == "100000.00"  # the scripted one works


def test_a_world_runs_on_its_own_database_and_leaves_the_process_as_it_found_it() -> None:
    """The rig must never write to the database the process was configured with."""
    import os

    import autonomous_trading_platform.db as platform_db

    engine_before = platform_db._engine
    environment_before = dict(os.environ)
    transport_before = httpx.HTTPTransport.handle_request

    with RigWorld(WorldConfig(seed=1)) as world:
        assert platform_db._engine is world.engine is not engine_before
        assert world.engine is not None
        assert str(world.engine.url) == "sqlite://"  # private, in memory
        assert os.environ["NO_LIVE_TRADING"] == "true"

    assert platform_db._engine is engine_before
    assert dict(os.environ) == environment_before
    assert httpx.HTTPTransport.handle_request is transport_before


def test_a_seed_replays_exactly() -> None:
    config = RigRunConfig(
        seed=3, sessions=2, ticks_per_session=6, faults=MIXES["soak"], fault_text="soak"
    )

    def fingerprint() -> tuple:
        report = run_rig(config)
        return (
            report.ticks,
            report.orders,
            sorted(report.faults.items()),
            [(b.session, b.tick, b.code, b.subject, b.detail) for b in report.breaks],
        )

    assert fingerprint() == fingerprint()


def test_fault_mix_text() -> None:
    mix = parse_fault_mix("fills,process_death=0.5,reject=0.2,calendar=weekday_only")
    assert mix.broker.partial_fill == MIXES["fills"].broker.partial_fill
    assert (mix.process_death, mix.broker.reject, mix.calendar) == (0.5, 0.2, "weekday_only")
    with pytest.raises(ValueError, match="unknown fault"):
        parse_fault_mix("no_such_fault=1")


def test_ticks_follow_the_exchange_through_a_clock_change_and_a_half_day() -> None:
    from datetime import date

    from autonomous_trading_platform.runtime.clock import RealMarketCalendar

    calendar = RealMarketCalendar()
    before = session_tick_times(calendar, date(2026, 10, 30))
    after = session_tick_times(calendar, date(2026, 11, 2))
    half_day = session_tick_times(calendar, date(2026, 11, 27))

    assert (before[0].hour, before[0].minute) == (13, 30)  # 09:30 EDT
    assert (after[0].hour, after[0].minute) == (14, 30)  # 09:30 EST
    assert len(before) == len(after) == 78
    assert len(half_day) == 42 and half_day[-1].hour == 17  # last slot before 13:00 ET
    assert not calendar.is_trading_day(date(2026, 11, 26))


def test_a_calendar_that_ignores_holidays_sends_orders_into_a_closed_market() -> None:
    """Ticks laid out by a weekday-only calendar run through Thanksgiving (closed) and
    past Friday's 13:00 close: the orders reach a closed broker and the rig reports it.
    The exchange calendar the soak loop uses does not do this (previous test)."""
    config = RigRunConfig(
        seed=4,  # this seed's world starts on Wed 2026-11-25
        sessions=2,
        sessions_per_world=2,
        ticks_per_session=6,
        faults=parse_fault_mix("calendar=weekday_only"),
        fault_text="calendar=weekday_only",
    )
    report = run_rig(config)
    assert report.worlds[0].start_date.isoformat() == "2026-11-25"
    assert report.faults["queued_while_closed"] > 0
    assert "order_sent_while_market_closed" in report.by_code()


# ----------------------------------------------------------------------
# The soak findings as replay cases
# ----------------------------------------------------------------------


@pytest.mark.parametrize("name", FIXED)
def test_a_fixed_finding_stays_fixed(name: str) -> None:
    scenario = SCENARIOS[name]
    result = scenario.run()
    assert result.ticks > 0
    assert scenario.caught(result) == [], f"finding {scenario.findings} is back"


@pytest.mark.parametrize("name", OPEN)
def test_an_open_defect_is_reported_until_it_is_fixed(name: str) -> None:
    """Red today, which is the rig doing its job. Once the defect is fixed this turns
    into an xfail that says so: drop the scenario's ``open_defect`` label then, and it
    joins the fixed findings above."""
    scenario = SCENARIOS[name]
    caught = scenario.caught(scenario.run())
    if not caught:
        pytest.xfail(
            f"{name} no longer breaks: remove its open_defect label ({scenario.open_defect})"
        )
    assert caught


def test_every_finding_from_7_to_29_has_a_scenario_or_a_reason() -> None:
    covered = {
        finding.split()[0] for scenario in SCENARIOS.values() for finding in scenario.findings
    }
    assert covered | set(NOT_MODELLED) == {str(number) for number in range(7, 30)}
    assert not covered & set(NOT_MODELLED)


# ----------------------------------------------------------------------
# Putting the bugs back: the rig must go red
# ----------------------------------------------------------------------


def _red(name: str, sabotage) -> set[str]:
    scenario = SCENARIOS[name]
    caught = scenario.caught(scenario.run([sabotage]))
    return {item.code for item in caught}


def test_finding_19_put_back_exits_starved_by_entries() -> None:
    """Revert ``_order_for_submission`` to evaluation order: the members' buys take both
    slots every bar and the inherited book never gets out."""
    codes = _red(
        "finding_19_exits_before_entries",
        lambda _world: mock.patch.object(
            portfolio_evaluation, "_order_for_submission", lambda intents, _runtimes: list(intents)
        ),
    )
    assert codes == {"exit_refused_while_entry_sent", "inherited_book_not_exited"}


def _skip_reconciliation_before_evaluation(world: RigWorld):
    """Take the pre-evaluation reconciliation out: the first reconciliation call of
    each tick does nothing, the one after submission still runs."""
    real = trading_cycle.run_order_reconciliation_job
    calls: dict[int, int] = {}

    def reconcile(*args, **kwargs):
        calls[world.tick_index] = calls.get(world.tick_index, 0) + 1
        return None if calls[world.tick_index] == 1 else real(*args, **kwargs)

    return mock.patch.object(trading_cycle, "run_order_reconciliation_job", reconcile)


def _no_hold_back(_world: RigWorld):
    return mock.patch.object(
        portfolio_evaluation, "_split_by_symbols", lambda intents, _symbols: (list(intents), [])
    )


def test_finding_20_put_back_sold_shares_crossed_to_the_other_sleeve() -> None:
    """Finding 20's fix has two halves and each one alone covers the case. With both
    out, momentum's sold AAPL is crossed to mean reversion, the late fill is dropped as
    fill_not_applied, and the sleeves hold 46 shares the broker does not."""
    scenario = SCENARIOS["finding_20_fill_before_evaluation"]

    for one_half in (_skip_reconciliation_before_evaluation, _no_hold_back):
        assert scenario.caught(scenario.run([one_half])) == []

    result = scenario.run([_skip_reconciliation_before_evaluation, _no_hold_back])
    assert {item.code for item in scenario.caught(result)} == {
        "sleeves_differ_from_broker",
        "fill_received_but_not_booked",
    }


def _guard_that_never_asks_the_broker(_world: RigWorld):
    """The drawdown guard as it was before Finding 21's fix: it measured the ledger.
    (Taking only the broker read away no longer does it: a broker account that cannot
    be read now skips the cycle instead of falling back to the ledger.)"""
    stack = ExitStack()
    stack.enter_context(
        mock.patch.object(trading_cycle, "fetch_broker_equity", lambda _client: None)
    )
    stack.enter_context(
        mock.patch.object(trading_cycle, "broker_reports_equity", lambda _client: False)
    )
    return stack


def test_finding_21_put_back_ladder_reads_the_drifted_ledger() -> None:
    """Make the drawdown guard measure the ledger again: it takes the ledger's $121k and
    records a peak the $97k account never had."""
    codes = _red("finding_21_ladder_reads_broker_equity", _guard_that_never_asks_the_broker)
    assert codes == {"drawdown_peak_above_any_real_equity"}


def test_a_failed_account_read_skips_the_tick_and_leaves_the_peak_alone() -> None:
    """Rig defect 8: one failed account read used to hand the guard the ledger's equity.
    Now that tick is skipped (no order, no new peak) and the next one trades."""
    scenario = SCENARIOS["open_equity_read_failure_moves_the_peak"]
    result = scenario.run()
    assert scenario.caught(result) == []
    assert "tick_failed" not in result.codes()


def test_finding_23_put_back_second_sell_leaves_the_account_short() -> None:
    """Stop holding back intents on symbols with an open order: the 2-share sell goes
    out again and the broker ends up short 2 TLT, as on 2026-11-04."""
    scenario = SCENARIOS["finding_23_partial_fill_across_tick"]
    result = scenario.run([_no_hold_back])
    assert {item.code for item in scenario.caught(result)} == {
        "order_stacked_on_own_open_order",
        "short_at_broker",
    }
    assert result.notes["tlt_at_broker"] == "-2"
    # The knock-on the paper account showed: the second fill could not be booked.
    assert "fill_received_but_not_booked" in result.codes()


def test_finding_25_put_back_resync_double_counts_the_open_fill() -> None:
    """Make the resync blind to fills still open in our table: the next tick books the
    fill on top of the copied broker book (AAPL twice, cash short by the fill)."""
    codes = _red(
        "finding_25_resync_with_open_fill",
        lambda _world: mock.patch.object(
            BrokerRuntimeSyncService, "pending_fills", lambda _self: ()
        ),
    )
    assert codes == {"cash_ledger_differs_from_broker", "position_ledger_differs_from_broker"}


def test_finding_07_with_shadow_mode_on_nothing_reaches_the_broker_and_the_rig_says_so() -> None:
    result = finding_07_shadow_mode(shadow=True)
    assert result.notes["orders_at_broker"] == 0
    assert "intent_without_outcome" in result.codes()


def test_finding_10_without_the_resync_the_books_are_red_from_the_first_tick() -> None:
    result = finding_10_dev_dump_ledger(resync=False)
    first_tick = {item.code for item in result.breaks if item.tick == 0}
    assert "cash_ledger_differs_from_broker" in first_tick


def test_finding_18_without_the_peak_reset_the_stale_peak_is_flagged() -> None:
    result = finding_18_stale_drawdown_peak(reset_peak=False)
    assert "drawdown_peak_above_any_real_equity" in result.codes()


def test_finding_24_an_account_only_resync_leaves_the_sleeves_off() -> None:
    result = finding_24_resync_covers_sleeves(sleeves=False)
    assert "sleeves_differ_from_broker" in result.codes()


# ----------------------------------------------------------------------
# An order whose state at the broker is unknown
# ----------------------------------------------------------------------


def test_an_order_whose_submit_and_lookup_failed_is_kept_unconfirmed_then_adopted() -> None:
    scenario = SCENARIOS["unknown_order_state_found_next_tick"]
    result = scenario.run()

    assert scenario.caught(result) == []
    # One order at the broker: the same decision at the next bar did not send another.
    assert result.notes["orders_at_broker"] == 1
    assert result.notes["spy_at_broker"] == "150"


def test_an_unconfirmed_order_the_broker_never_took_is_closed_and_the_symbol_trades_again() -> None:
    scenario = SCENARIOS["unknown_order_state_never_landed"]
    result = scenario.run()

    assert scenario.caught(result) == []
    assert result.notes["orders_at_broker"] == 1  # the later decision, sent as a new order


def test_shares_of_an_unconfirmed_order_are_not_adopted_as_orphans() -> None:
    """If an unconfirmed order cannot be resolved (here: the resolution is switched
    off), its symbol stays held back and its filled shares are not adopted into the
    unattributed sleeve, which would sell them at the next bar."""
    scenario = SCENARIOS["unknown_order_state_found_next_tick"]
    result = scenario.run(
        [
            lambda _world: mock.patch.object(
                OrderRuntimeStateService, "list_unconfirmed_submissions", lambda _self, uow: []
            )
        ]
    )

    assert result.notes["orders_at_broker"] == 1, "no second buy and no orphan sell"
    assert "sleeves_differ_from_broker" in result.codes()  # the fill is still to be found
    assert not result.codes() & {
        "live_order_recorded_as_rejected",
        "order_stacked_on_own_open_order",
        "order_sent_again_after_broker_had_it",
    }


def test_a_later_piece_booked_at_the_running_average_is_flagged() -> None:
    """Put the old pricing back (every piece at the order's running average): the
    second piece of a two-piece fill moves cash by the wrong amount and the rig says so."""
    from autonomous_trading_platform.execution.mappers.broker_order_mapper import (
        BrokerOrderMapper,
    )

    def running_average(_world: RigWorld):
        return mock.patch.object(
            BrokerOrderMapper,
            "_incremental_fill_price",
            lambda self, *, broker_order, **_: broker_order.avg_fill_price,
        )

    codes = _red("open_partial_fill_prices", running_average)
    assert codes == {"fill_booked_at_wrong_price", "cash_ledger_differs_from_broker"}


# ----------------------------------------------------------------------
# The kill switch and orders still working at the broker
# ----------------------------------------------------------------------


def test_the_kill_switch_sends_the_cancel_and_the_order_never_fills() -> None:
    scenario = SCENARIOS["open_kill_switch_with_an_order_working"]
    result = scenario.run()

    assert scenario.caught(result) == []
    assert result.notes["cancel_requests"] == 1
    assert result.notes["broker_statuses"] == ["canceled"]
    assert result.notes["filled_at_broker"] == "0"
    assert "tick_failed" not in result.codes()


def test_a_halt_without_broker_access_is_followed_by_a_cancel_at_the_next_tick() -> None:
    scenario = SCENARIOS["kill_switch_without_broker_access"]
    result = scenario.run()

    assert scenario.caught(result) == []
    assert result.notes["cancel_requests"] == 1, "one cancel, not one per halted tick"
    assert result.notes["broker_statuses"] == ["canceled"]
    assert result.notes["filled_at_broker"] == "0"


def test_a_halted_tick_that_does_nothing_about_open_orders_lets_the_order_fill() -> None:
    """Put the old halted tick back (skip everything): the order fills behind the halt
    and its fill is not on the books while the switch is on."""
    scenario = SCENARIOS["kill_switch_without_broker_access"]
    result = scenario.run(
        [
            lambda _world: mock.patch.object(
                trading_cycle,
                "run_kill_switch_halt_job",
                lambda **_: SimpleNamespace(to_metadata=dict),
            )
        ]
    )

    assert result.notes["cancel_requests"] == 0
    assert result.notes["filled_at_broker"] == "150"


def test_an_order_filled_before_the_halt_tick_is_booked_while_halted_not_cancelled() -> None:
    scenario = SCENARIOS["kill_switch_order_filled_before_the_halt_tick"]
    result = scenario.run()

    assert scenario.caught(result) == []
    assert result.notes["cancel_requests"] == 0, "nothing was left to cancel"
    assert result.notes["broker_statuses"] == ["filled"]
    assert not result.codes() & {"cash_ledger_differs_from_broker", "tick_failed"}


def test_a_cancel_the_broker_refuses_is_reported_and_the_real_state_is_recorded() -> None:
    """The cancel request fails (the broker is down for it). The halted tick does not
    fail, the order is not recorded as cancelled, and its fill is booked."""
    from autonomous_trading_platform.execution.clients.alpaca_broker_client import (
        AlpacaBrokerClient as Client,
    )

    def cancel_fails(_world: RigWorld):
        def refuse(_self, _order_id):
            raise ConnectionError("cancel endpoint down")

        return mock.patch.object(Client, "cancel_order", refuse)

    scenario = SCENARIOS["kill_switch_without_broker_access"]
    result = scenario.run([cancel_fails])

    assert scenario.caught(result) == []
    assert result.notes["broker_statuses"] == ["filled"]
    assert "tick_failed" not in result.codes()


def test_a_kill_switch_that_lands_mid_tick_stops_the_orders_still_to_come() -> None:
    scenario = SCENARIOS["open_kill_switch_between_orders"]
    result = scenario.run()

    assert scenario.caught(result) == []
    assert result.notes["orders_at_broker"] == 1, "the one sent before the halt"
    assert "tick_failed" not in result.codes()


def test_without_the_check_before_each_order_the_rest_of_the_tick_goes_out() -> None:
    """Put the old submission step back (controls read once, before the step)."""
    import autonomous_trading_platform.scheduler.jobs.run_order_submission_job as submission

    codes = _red(
        "open_kill_switch_between_orders",
        lambda _world: mock.patch.object(submission, "trading_halt_reason", lambda **_: None),
    )
    assert codes == {"order_sent_with_kill_switch_on"}


# ----------------------------------------------------------------------
# An order is written down before it is sent
# ----------------------------------------------------------------------


def test_an_order_the_broker_took_before_a_crash_is_found_and_its_fill_booked() -> None:
    scenario = SCENARIOS["open_process_death_after_submit"]
    result = scenario.run()

    assert scenario.caught(result) == []
    assert not result.codes() & {
        "cash_ledger_differs_from_broker",
        "position_ledger_differs_from_broker",
        "live_order_recorded_as_rejected",
    }


def test_without_the_row_written_before_the_send_the_crashed_order_is_lost() -> None:
    """Put the old order of events back (nothing on record until the broker answers)."""
    import autonomous_trading_platform.scheduler.jobs.run_order_submission_job as submission

    codes = _red(
        "open_process_death_after_submit",
        lambda _world: mock.patch.object(
            submission,
            "_record_order_about_to_be_sent",
            lambda *, order_status, **_: order_status,
        ),
    )
    assert "broker_order_unknown_to_platform" in codes


def test_an_order_written_down_and_never_sent_is_closed_and_the_symbol_trades_again() -> None:
    scenario = SCENARIOS["process_death_before_submit"]
    result = scenario.run()

    assert scenario.caught(result) == []
    assert result.notes["orders_at_broker"] == 1, "the later decision, sent as a new order"


def test_bookkeeping_that_fails_after_the_broker_accepted_does_not_book_a_rejection() -> None:
    """The broker takes the order and writing its row then fails. The order used to be
    booked REJECTED while live. Now its unanswered row stays and reconciliation adopts
    the order, so its fill is booked."""
    state = {"failed": False}
    real = OrderRuntimeStateService.record_submitted_order

    def fail_once(self, **kwargs):
        if not state["failed"]:
            state["failed"] = True
            raise RuntimeError("database hiccup while recording the accepted order")
        return real(self, **kwargs)

    from autonomous_trading_platform.scheduler.broker_rig.scenarios import _config, _Stage

    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    sabotage = [
        lambda _world: mock.patch.object(
            OrderRuntimeStateService, "record_submitted_order", fail_once
        )
    ]
    with _Stage("bookkeeping_fails_after_accept", _config(), plan=plan, sabotage=sabotage) as stage:
        for index in range(3):
            stage.tick(index)
        orders = list(stage.world.broker.orders.values())

    assert state["failed"] is True
    assert len(orders) == 1 and orders[0].status == "filled"
    later = {item.code for item in stage.result.breaks if item.tick >= 1}
    assert not later & {
        "live_order_recorded_as_rejected",
        "broker_order_unknown_to_platform",
        "cash_ledger_differs_from_broker",
        "position_ledger_differs_from_broker",
        "sleeves_differ_from_broker",
    }, stage.result.breaks


# ----------------------------------------------------------------------
# A trading freeze stops orders until the operator resets it
# ----------------------------------------------------------------------


def test_a_freeze_stops_the_next_ticks_orders() -> None:
    scenario = SCENARIOS["open_freeze_does_not_stop_orders"]
    result = scenario.run()

    assert scenario.caught(result) == []
    freeze_calls = result.notes["freeze_calls"]
    assert isinstance(freeze_calls, int) and freeze_calls >= 1
    # Tick 0 traded; the freeze came at tick 1; tick 2 had an order to send and did not.
    assert result.notes["order_posts"] == {0: 1}


def test_with_the_freeze_a_stub_again_the_next_tick_sends_orders() -> None:
    """Put the old service back: asked whether trading is frozen, it says no."""
    from autonomous_trading_platform.execution.services.trading_freeze_service import (
        TradingFreezeService,
    )

    codes = _red(
        "open_freeze_does_not_stop_orders",
        lambda _world: mock.patch.object(
            TradingFreezeService, "is_trading_frozen", lambda _self: False
        ),
    )
    assert codes == {"order_sent_after_trading_freeze"}


def test_after_the_operators_reset_the_platform_trades_again_with_the_right_books() -> None:
    scenario = SCENARIOS["freeze_reset_by_the_operator"]
    result = scenario.run()

    assert scenario.caught(result) == []
    assert result.notes["frozen_before_reset"] is True
    # Nothing at ticks 1 and 2 (frozen), an order again at tick 3 (after the reset).
    assert result.notes["order_posts"] == {0: 1, 3: 1}


def test_a_freeze_survives_a_restart_of_the_process() -> None:
    """The freeze is in the database, not in the process that set it."""
    from autonomous_trading_platform.execution.services.trading_freeze_service import (
        TradingFreezeService,
    )

    with RigWorld(WorldConfig(seed=0)) as world:
        TradingFreezeService().freeze_trading(reason="rig: mismatch", source="rig")

        # A new process: a new service object, a new session, nothing remembered.
        session = world.session()
        try:
            assert TradingFreezeService(session=session).is_trading_frozen() is True
        finally:
            session.close()

        world.clear_freeze()
        assert TradingFreezeService().is_trading_frozen() is False


# ----------------------------------------------------------------------
# A halt that lands while a failed submit is waiting to be tried again
# ----------------------------------------------------------------------


def test_shares_filled_before_the_broker_answered_the_submit_are_booked() -> None:
    """Replay finding 3. The answer to the submit says ``partially_filled`` 60 of 150:
    those 60 are booked by the submit step, the other 90 by reconciliation."""
    scenario = SCENARIOS["submit_answer_already_partly_filled"]
    result = scenario.run()

    assert scenario.caught(result) == []
    assert result.breaks == []
    assert result.notes["executions_at_broker"] == 2


def test_an_order_filled_in_the_submit_answer_is_booked_once() -> None:
    scenario = SCENARIOS["submit_answer_already_filled"]
    result = scenario.run()

    assert scenario.caught(result) == []
    assert result.breaks == []
    assert result.notes["executions_at_broker"] == 1


def _track_the_answers_quantity_and_book_only_a_full_fill(_world: RigWorld):
    """Put the old submit step back: the tracked order starts from the filled quantity
    in the broker's answer, and a fill is booked there only when the answer says
    FILLED."""
    from autonomous_trading_platform.contracts.common.enums import OrderStatus
    from autonomous_trading_platform.execution.mappers.broker_order_mapper import (
        BrokerOrderMapper,
        FillExtractionResult,
    )

    real_record = OrderRuntimeStateService.record_submitted_order
    real_extract = BrokerOrderMapper.extract_incremental_fill

    def record(self, **kwargs):
        kwargs["booked_filled_qty"] = kwargs["broker_order"].filled_qty
        return real_record(self, **kwargs)

    def extract(self, **kwargs):
        broker_order = kwargs["broker_order"]
        at_submit = kwargs["previous_filled_qty"] == 0 and broker_order.submitted_to_broker_at
        if at_submit and broker_order.status == OrderStatus.PARTIALLY_FILLED:
            return FillExtractionResult(fill=None, new_filled_qty=broker_order.filled_qty)
        return real_extract(self, **kwargs)

    stack = ExitStack()
    stack.enter_context(
        mock.patch.object(OrderRuntimeStateService, "record_submitted_order", record)
    )
    stack.enter_context(mock.patch.object(BrokerOrderMapper, "extract_incremental_fill", extract))
    return stack


def test_with_the_old_submit_step_a_partly_filled_answer_is_never_booked() -> None:
    codes = _red(
        "submit_answer_already_partly_filled",
        _track_the_answers_quantity_and_book_only_a_full_fill,
    )
    assert codes == {"cash_ledger_differs_from_broker", "position_ledger_differs_from_broker"}


# ----------------------------------------------------------------------
# A filled quantity reported without a price
# ----------------------------------------------------------------------


def test_a_fill_reported_without_a_price_is_booked_when_the_price_comes() -> None:
    result = SCENARIOS["fill_reported_without_a_price"].run(())

    assert result.breaks == [], [(b.code, b.subject, b.detail) for b in result.breaks]
    assert result.notes["reads_without_price"] == 1
    assert result.notes["order_posts"] == {0: 1, 1: 1}


def test_the_order_stays_open_with_nothing_booked_until_the_price_comes() -> None:
    """The broker goes on answering without a price for two ticks: the order is still
    open on the platform with zero booked after each, and the first answer with a
    price books all of it, once."""
    from decimal import Decimal

    from autonomous_trading_platform.contracts.common.enums import OrderStatus
    from autonomous_trading_platform.execution.clients.scripted_broker_client import OrderScript
    from autonomous_trading_platform.scheduler.broker_rig.scenarios import (
        _config,
        _order_posts_by_tick,
        _Stage,
    )
    from autonomous_trading_platform.storage.sor.models.audit_logs import AuditLogRow
    from autonomous_trading_platform.storage.sor.models.fills import Fill as FillRow
    from autonomous_trading_platform.storage.sor.models.tracked_orders import TrackedOrder

    def look(stage) -> tuple[list[tuple[OrderStatus, Decimal, bool]], list[Decimal]]:
        session = stage.world.session()
        try:
            orders = [
                (row.current_status, Decimal(str(row.previous_filled_qty)), bool(row.is_open))
                for row in session.query(TrackedOrder).filter(TrackedOrder.symbol == "SPY")
            ]
            fills = [
                Decimal(str(row.quantity))
                for row in session.query(FillRow).filter(FillRow.symbol == "SPY")
            ]
        finally:
            session.close()
        return orders, fills

    def audit_events(stage) -> int:
        session = stage.world.session()
        try:
            return int(
                session.query(AuditLogRow)
                .filter(AuditLogRow.event_type == "FILLED_QUANTITY_WITHOUT_PRICE")
                .count()
            )
        finally:
            session.close()

    plan = {0: {"rig_momentum": [("SPY", "buy")]}}
    with _Stage("no_price_for_two_ticks", _config(), plan=plan) as stage:
        # Tick 0 reads the order once (after the submit); tick 1 reads it twice
        # (before evaluation and after): three reads without a price.
        stage.world.broker.script_order(OrderScript(reads_without_price=3), symbol="SPY")
        seen = []
        loud = []
        for index in range(3):
            before = audit_events(stage)
            stage.tick(index)
            seen.append(look(stage))
            loud.append(min(audit_events(stage) - before, 1))
        without_price = stage.world.broker.fault_counts.get("read_without_price", 0)
        posts = _order_posts_by_tick(stage)

    assert without_price == 3
    assert loud == [1, 1, 0], "each tick that could not book says so in the audit log"
    for orders, fills in seen[:2]:
        assert orders == [(OrderStatus.SUBMITTED, Decimal("0"), True)]
        assert fills == []
    orders, fills = seen[2]
    assert orders == [(OrderStatus.FILLED, Decimal("150"), False)]
    assert fills == [Decimal("150")]
    assert posts == {0: 1}, "the open order is not sent again"
    assert stage.result.breaks == [], [(b.code, b.subject, b.detail) for b in stage.result.breaks]


def _take_a_quantity_without_a_price_as_booked(_world: RigWorld):
    """Put the old rule back: with no price there is no fill, and the broker's quantity
    and status are stored on the order all the same."""
    from autonomous_trading_platform.execution.mappers.broker_order_mapper import (
        BrokerOrderMapper,
        FillExtractionResult,
    )

    real_extract = BrokerOrderMapper.extract_incremental_fill

    def extract(self, **kwargs):
        result = real_extract(self, **kwargs)
        if result.unpriced_qty > 0:
            return FillExtractionResult(fill=None, new_filled_qty=kwargs["broker_order"].filled_qty)
        return result

    return mock.patch.object(BrokerOrderMapper, "extract_incremental_fill", extract)


def test_with_the_old_rule_the_filled_order_is_closed_with_nothing_booked() -> None:
    codes = _red("fill_reported_without_a_price", _take_a_quantity_without_a_price_as_booked)

    assert "fill_never_booked" in codes
    assert {"cash_ledger_differs_from_broker", "position_ledger_differs_from_broker"} <= codes


# ----------------------------------------------------------------------
# A fill whose ledger update fails
# ----------------------------------------------------------------------

_LEDGER_FAULT_SCENARIOS = (
    "ledger_update_fails_once_in_reconciliation",
    "ledger_update_fails_once_at_submit",
    "ledger_update_fails_after_writing",
)


@pytest.mark.parametrize("name", _LEDGER_FAULT_SCENARIOS)
def test_a_fill_whose_ledger_update_failed_once_still_reaches_the_books(name: str) -> None:
    """Each was red before the fix: ledger cash off by +7500.00 and 0 SPY against the
    broker's 150, from the failing tick on."""
    scenario = SCENARIOS[name]
    result = scenario.run()

    ledger_faults = result.notes["ledger_faults"]
    assert isinstance(ledger_faults, list)
    assert len(ledger_faults) == 1, "the scripted failure happened"
    assert scenario.caught(result) == []
    assert result.breaks == []
    # The order planned for the next tick went out: the block lifted with the fill.
    assert result.notes["order_posts"] == {0: 1, 1: 1}


def _forget_a_fill_whose_ledger_update_failed(_world: RigWorld):
    """Put the old behaviour back: one log line, and the fill is never tried again."""
    from autonomous_trading_platform.execution.services.fill_application_service import (
        FillApplicationService,
    )
    from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

    def warn_and_move_on(_service, *, session, fill_id, exc, now_utc) -> None:
        with SorUnitOfWork(session) as uow:
            uow.unapplied_fills.claim(fill_id)

    return mock.patch.object(FillApplicationService, "_report_failure", warn_and_move_on)


@pytest.mark.parametrize("name", _LEDGER_FAULT_SCENARIOS)
def test_with_the_failed_fill_forgotten_the_books_stay_wrong(name: str) -> None:
    codes = _red(name, _forget_a_fill_whose_ledger_update_failed)
    assert codes == {
        "cash_ledger_differs_from_broker",
        "position_ledger_differs_from_broker",
        "cash_ledger_does_not_sum_its_own_fills",
        "sleeves_differ_from_broker",
    }


def test_while_the_ledger_cannot_take_a_fill_nothing_is_sent_and_then_it_is_applied_once() -> None:
    """The ledger update fails for two whole ticks, then works again.

    Tick 0: the first order's fill comes back in the submit answer and cannot be
    applied; the second order of the tick is not sent; the tick is a failure.
    Tick 1: still failing; nothing is evaluated or sent; the tick is a failure.
    Tick 2: the ledger works; the fill is applied, once, and the tick trades.
    The checker is unchanged and is red at tick 0: the books really are short of the
    broker until the fill is applied. After that they are right and stay right.
    """
    from decimal import Decimal

    from autonomous_trading_platform.execution.clients.scripted_broker_client import (
        IN_SUBMIT_ANSWER,
        Execution,
        OrderScript,
    )
    from autonomous_trading_platform.execution.errors import FillsNotAppliedError
    from autonomous_trading_platform.scheduler.broker_rig.scenarios import (
        _config,
        _order_posts_by_tick,
        _Stage,
    )
    from autonomous_trading_platform.storage.sor.repositories.core.cash_snapshot_repository import (
        CashSnapshotRepository,
    )
    from autonomous_trading_platform.storage.sor.repositories.core.position_snapshot_repository import (
        PositionSnapshotRepository,
    )
    from autonomous_trading_platform.storage.sor.repositories.core.unapplied_fill_repository import (
        UnappliedFillRepository,
    )

    def waiting(stage) -> int:
        session = stage.world.session()
        try:
            return UnappliedFillRepository(session).count_waiting()
        finally:
            session.close()

    plan = {
        0: {"rig_momentum": [("SPY", "buy"), ("QQQ", "buy")]},
        1: {"rig_reversion": [("TLT", "buy")]},
        2: {"rig_momentum": [("MSFT", "buy")]},
    }
    with _Stage("ledger_down_for_two_ticks", _config(), plan=plan) as stage:
        # Whichever order goes first is filled in the broker's answer.
        stage.world.broker.script_order(
            OrderScript(executions=(Execution(anchor=IN_SUBMIT_ANSWER),)), times=1
        )
        stage.world.fail_ledger_updates(None)
        stage.tick(0)
        after_tick_0 = (_order_posts_by_tick(stage), waiting(stage), stage.world.outcomes[0].error)
        stage.tick(1)
        after_tick_1 = (_order_posts_by_tick(stage), waiting(stage), stage.world.outcomes[1].error)
        attempts = len(stage.world.ledger_faults)

        stage.world.stop_failing_ledger_updates()
        stage.tick(2)
        stage.tick(3)
        posts = _order_posts_by_tick(stage)
        still_waiting = waiting(stage)
        errors_later = [outcome.error for outcome in stage.world.outcomes[2:]]
        # Let every order finish, then compare the books with the broker directly.
        stage.tick(4)
        session = stage.world.session()
        try:
            cash_snapshot = CashSnapshotRepository(session).get_latest()
            position_snapshot = PositionSnapshotRepository(session).get_latest()
            assert cash_snapshot is not None and position_snapshot is not None
            ledger_cash = Decimal(str(cash_snapshot.cash))
            ledger_positions = {
                str(item.symbol): Decimal(str(item.quantity))
                for item in position_snapshot.positions
                if Decimal(str(item.quantity)) != 0
            }
        finally:
            session.close()
        broker_cash = stage.world.broker.cash
        broker_positions = dict(stage.world.broker.position_quantities())

    # Tick 0: one order out, the other blocked; one fill saved and not applied.
    assert after_tick_0[0] == {0: 1}
    assert after_tick_0[1] == 1
    assert isinstance(after_tick_0[2], FillsNotAppliedError)
    # Tick 1: nothing sent, still waiting, the tick failed before evaluating.
    assert after_tick_1[0] == {0: 1}
    assert after_tick_1[1] == 1
    assert isinstance(after_tick_1[2], FillsNotAppliedError)
    assert after_tick_1[2].stage == "before_evaluation"
    assert attempts >= 3, "it was retried, in the tick and at the next one"
    # Tick 2: applied and trading again.
    assert still_waiting == 0
    assert errors_later == [None, None]
    assert posts.get(2) == 1, "the order planned for tick 2 was sent"
    # The unchanged checker: wrong books reported while they were wrong, and no later.
    by_tick: dict[int, set[str]] = {}
    for item in stage.result.breaks:
        by_tick.setdefault(item.tick, set()).add(item.code)
    assert by_tick.get(0, set()) >= {
        "cash_ledger_differs_from_broker",
        "position_ledger_differs_from_broker",
        "tick_failed",
    }
    assert "fill_booked_twice" not in stage.result.codes()
    # Tick 2 moves cash for a fill the checker counted at tick 0, when it was saved:
    # that one kind is its per-tick bookkeeping, and the only thing it may say.
    assert by_tick.get(2, set()) <= {"cash_ledger_does_not_sum_its_own_fills"}
    assert by_tick.get(3, set()) == set() and by_tick.get(4, set()) == set()
    # What matters: the books equal the broker, so the fill went in exactly once.
    assert ledger_cash == broker_cash
    assert ledger_positions == broker_positions


def test_a_failed_submit_is_not_tried_again_after_the_kill_switch_goes_on() -> None:
    """Found by the 200-session soak (seed 40), not by a scenario written in advance."""
    scenario = SCENARIOS["kill_switch_during_a_submit_retry"]
    result = scenario.run()

    assert scenario.caught(result) == []
    # One POST (the one the broker answered 503), none after the halt, nothing at the broker.
    assert result.notes["order_posts"] == {0: 1}
    assert result.notes["orders_at_broker"] == 0


def test_without_the_check_between_tries_the_retry_goes_out_with_the_switch_on() -> None:
    """Put the old retry loop back: it never asks whether trading was halted."""
    import autonomous_trading_platform.execution.services.order_execution_service as execution

    codes = _red(
        "kill_switch_during_a_submit_retry",
        lambda _world: mock.patch.object(execution, "_halt_reason", lambda _check: None),
    )
    assert codes == {"order_sent_with_kill_switch_on"}
