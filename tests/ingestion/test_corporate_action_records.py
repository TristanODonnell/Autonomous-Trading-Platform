"""The provider's corporate-action records read as they come: the months a window is
asked in, and one item turned into one row. The items are shaped as the provider's are
(field names seen on the worker, 2026-12-04); every value is made up."""

from __future__ import annotations

import json
from datetime import date

import pytest

from autonomous_trading_platform.ingestion.corporate_actions.services import (
    corporate_action_normalization_service as parser,
)
from autonomous_trading_platform.ingestion.corporate_actions.services.corporate_action_records import (
    CASH_FIELDS,
    DAY_FIELDS,
    NEW_SYMBOL_FIELDS,
    SYMBOL_FIELDS,
    RecordRow,
    months,
    read_item,
)
from autonomous_trading_platform.storage.parquet.schemas import CORPORATE_ACTION_RECORDS_SCHEMA

DIVIDEND = {
    "id": "d-1",
    "symbol": "AAA",
    "ex_date": "2019-03-14",
    "process_date": "2019-03-29",
    "payable_date": "2019-03-29",
    "rate": 0.52,
    "special": False,
    "foreign": False,
}


# ------------------------------------------------------------------ the months


def test_a_window_is_asked_a_calendar_month_at_a_time_its_two_ends_cut() -> None:
    assert months(date(2016, 1, 4), date(2016, 3, 15)) == [
        (date(2016, 1, 4), date(2016, 1, 31)),
        (date(2016, 2, 1), date(2016, 2, 29)),
        (date(2016, 3, 1), date(2016, 3, 15)),
    ]


def test_the_months_run_over_a_year_end_and_leave_no_day_out() -> None:
    asked = months(date(2018, 11, 20), date(2019, 2, 3))

    assert asked[1] == (date(2018, 12, 1), date(2018, 12, 31))
    assert asked[2] == (date(2019, 1, 1), date(2019, 1, 31))
    days = [start.toordinal() + n for start, end in asked for n in range((end - start).days + 1)]
    assert days == list(range(date(2018, 11, 20).toordinal(), date(2019, 2, 3).toordinal() + 1))


def test_one_day_is_one_stretch_and_a_window_that_ends_before_it_starts_is_none() -> None:
    assert months(date(2019, 5, 31), date(2019, 5, 31)) == [(date(2019, 5, 31), date(2019, 5, 31))]
    assert months(date(2019, 6, 1), date(2019, 5, 31)) == []


# ------------------------------------------------------------------ one item, one row


def test_a_cash_dividend_is_kept_by_its_ex_date_with_its_cash() -> None:
    row = read_item("cash_dividends", DIVIDEND)

    assert row is not None
    assert (row.kind, row.record_id, row.symbol) == ("cash_dividends", "d-1", "AAA")
    assert (row.day, row.day_field) == (date(2019, 3, 14), "ex_date")
    assert row.process_date == date(2019, 3, 29)
    assert (row.cash, row.special) == (0.52, False)
    assert (row.old_rate, row.new_rate, row.new_symbol) == (None, None, None)


def test_a_split_holds_its_two_rates_and_no_cash() -> None:
    row = read_item(
        "reverse_splits",
        {
            "id": "s-1",
            "symbol": "BBB",
            "ex_date": "2019-03-04",
            "process_date": "2019-03-04",
            "old_rate": 10,
            "new_rate": 1,
        },
    )

    assert row is not None
    assert (row.old_rate, row.new_rate, row.cash, row.special) == (10.0, 1.0, None, None)


def test_a_change_of_name_is_under_its_old_ticker_on_the_day_it_was_processed() -> None:
    row = read_item(
        "name_changes",
        {"id": "n-1", "old_symbol": "OLD", "new_symbol": "NEW", "process_date": "2019-11-06"},
    )

    assert row is not None
    assert (row.symbol, row.new_symbol) == ("OLD", "NEW")
    assert (row.day, row.day_field) == (date(2019, 11, 6), "process_date")


def test_a_merger_is_under_the_company_bought_on_its_effective_date() -> None:
    row = read_item(
        "cash_mergers",
        {
            "id": "m-1",
            "acquiree_symbol": "GONE",
            "acquirer_symbol": "BUYER",
            "effective_date": "2019-07-01",
            "process_date": "2019-07-03",
            "rate": 31,
        },
    )

    assert row is not None
    assert (row.symbol, row.new_symbol, row.cash) == ("GONE", "BUYER", 31.0)
    assert (row.day, row.day_field) == (date(2019, 7, 1), "effective_date")


def test_a_spin_off_is_under_its_parent() -> None:
    row = read_item(
        "spin_offs",
        {
            "id": "o-1",
            "source_symbol": "PARENT",
            "new_symbol": "CHILD",
            "ex_date": "2019-06-03",
            "process_date": "2019-06-03",
            "source_rate": 1,
            "new_rate": 0.25,
        },
    )

    assert row is not None
    assert (row.symbol, row.new_symbol) == ("PARENT", "CHILD")
    assert (row.old_rate, row.new_rate, row.cash) == (None, 0.25, None)


def test_a_stock_dividends_rate_is_shares_not_cash() -> None:
    row = read_item(
        "stock_dividends",
        {"id": "k-1", "symbol": "CCC", "ex_date": "2019-03-05", "rate": 0.05},
    )

    assert row is not None and row.cash is None
    assert json.loads(row.raw)["rate"] == 0.05


def test_a_kind_with_no_name_here_is_kept_as_it_came() -> None:
    item = {"id": "w-1", "symbol": "DDD", "process_date": "2026-05-04", "something_new": [1, 2]}

    row = read_item("worthless_removals", item)

    assert row is not None and row.kind == "worthless_removals"
    assert json.loads(row.raw) == item


@pytest.mark.parametrize(
    "item",
    [
        {"symbol": "AAA", "ex_date": "2019-03-14", "rate": 0.5},
        {"id": " ", "symbol": "AAA", "ex_date": "2019-03-14"},
        {"id": "d-2", "symbol": "AAA", "rate": 0.5},
        {"id": "d-3", "symbol": "AAA", "ex_date": "the fourteenth"},
    ],
)
def test_an_item_with_no_id_or_no_day_is_not_a_row(item: dict) -> None:
    assert read_item("cash_dividends", item) is None


def test_what_cannot_be_read_as_a_number_or_a_yes_is_left_empty_and_stays_in_the_item() -> None:
    row = read_item("cash_dividends", {**DIVIDEND, "rate": "n/a", "special": "yes"})

    assert row is not None and (row.cash, row.special) == (None, None)
    assert json.loads(row.raw)["rate"] == "n/a"


def test_the_whole_item_is_kept_as_one_text_whatever_order_its_fields_came_in() -> None:
    row = read_item("cash_dividends", DIVIDEND)
    turned = read_item("cash_dividends", dict(reversed(list(DIVIDEND.items()))))

    assert row is not None and turned is not None
    assert json.loads(row.raw) == DIVIDEND
    assert row.raw == turned.raw and row == turned


# ------------------------------------------------------------------ held against the rest


def test_a_row_has_the_datasets_columns_in_its_order() -> None:
    assert list(RecordRow._fields) == CORPORATE_ACTION_RECORDS_SCHEMA.names


def test_a_record_is_read_from_the_fields_the_platforms_own_parser_reads() -> None:
    # Two readers of one provider's records: where a ticker, a day and a cash amount are
    # found must not drift apart.
    assert SYMBOL_FIELDS == parser._SYMBOL_FIELDS
    assert NEW_SYMBOL_FIELDS == parser._NEW_SYMBOL_FIELDS
    assert DAY_FIELDS == parser._EFFECTIVE_DATE_FIELDS
    assert CASH_FIELDS == parser._CASH_FIELDS
