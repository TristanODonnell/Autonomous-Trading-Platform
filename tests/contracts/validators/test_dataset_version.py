"""Which dataset names and schema versions a ``dataset_versions`` row may carry."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest

from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.contracts.validators.core import run_rules
from autonomous_trading_platform.contracts.validators.dataset_version import (
    DATASET_VERSION_RULES,
    SUPPORTED_SCHEMA_VERSIONS,
)
from autonomous_trading_platform.storage.parquet.datasets import (
    ADJUSTED_BARS_DATASET,
    BAR_LOOKUPS_DATASET,
    CORPORATE_ACTION_RECORDS_DATASET,
    CORPORATE_ACTIONS_DATASET,
    DIVIDEND_DATES_DATASET,
    EARNINGS_DATES_DATASET,
    LISTED_COMPANIES_DATASET,
    RAW_BARS_DATASET,
    SECURITIES_DATASET,
    SECURITY_ADJUSTED_BARS_DATASET,
    SECURITY_DIVIDENDS_DATASET,
    SECURITY_RANKS_DATASET,
    UNIVERSE_TIMELINE_DATASET,
)


def _version(**overrides: Any) -> DatasetVersion:
    data: dict[str, Any] = {
        "dataset_version_id": "dv-001",
        "dataset_name": RAW_BARS_DATASET.dataset_key,
        "created_at": datetime(2026, 11, 19, tzinfo=UTC),
        "source": "test",
        "price_basis": PriceBasis.RAW,
        "interval": BarInterval.FIVE_MIN,
        "schema_version": RAW_BARS_DATASET.schema_version,
        "symbol_coverage": 2,
        "date_coverage_start": date(2024, 11, 18),
        "date_coverage_end": date(2024, 11, 29),
        "validation_status": "validated",
        "checksum": "abc",
        "source_manifest": {"pipeline": "test"},
    }
    data.update(overrides)
    return DatasetVersion(**data)


def _codes(version: DatasetVersion) -> list[str]:
    return [violation.code for violation in run_rules(version, DATASET_VERSION_RULES).violations]


@pytest.mark.parametrize(
    "dataset",
    [RAW_BARS_DATASET, ADJUSTED_BARS_DATASET, CORPORATE_ACTIONS_DATASET, UNIVERSE_TIMELINE_DATASET],
    ids=lambda dataset: dataset.dataset_key,
)
def test_a_known_dataset_at_its_own_schema_version_is_accepted(dataset: Any) -> None:
    version = _version(dataset_name=dataset.dataset_key, schema_version=dataset.schema_version)

    assert _codes(version) == []


def test_the_universe_timeline_is_a_known_dataset() -> None:
    assert SUPPORTED_SCHEMA_VERSIONS[UNIVERSE_TIMELINE_DATASET.dataset_key] == {
        UNIVERSE_TIMELINE_DATASET.schema_version
    }


def test_the_dividend_dates_table_is_a_known_dataset_at_its_own_schema_version() -> None:
    key = DIVIDEND_DATES_DATASET.dataset_key
    assert SUPPORTED_SCHEMA_VERSIONS[key] == {DIVIDEND_DATES_DATASET.schema_version}
    known = _version(dataset_name=key, schema_version=DIVIDEND_DATES_DATASET.schema_version)
    assert _codes(known) == []
    other = _version(dataset_name=key, schema_version="9.9.9")
    assert _codes(other) == ["SCHEMA_VERSION_SUPPORTED_FOR_DATASET"]


def test_the_earnings_dates_table_is_a_known_dataset_at_its_own_schema_version() -> None:
    key = EARNINGS_DATES_DATASET.dataset_key
    assert SUPPORTED_SCHEMA_VERSIONS[key] == {EARNINGS_DATES_DATASET.schema_version}
    known = _version(dataset_name=key, schema_version=EARNINGS_DATES_DATASET.schema_version)
    assert _codes(known) == []
    other = _version(dataset_name=key, schema_version="9.9.9")
    assert _codes(other) == ["SCHEMA_VERSION_SUPPORTED_FOR_DATASET"]


def test_the_list_of_companies_is_a_known_dataset_at_its_own_schema_version() -> None:
    key = LISTED_COMPANIES_DATASET.dataset_key
    assert SUPPORTED_SCHEMA_VERSIONS[key] == {LISTED_COMPANIES_DATASET.schema_version}
    known = _version(dataset_name=key, schema_version=LISTED_COMPANIES_DATASET.schema_version)
    assert _codes(known) == []
    other = _version(dataset_name=key, schema_version="9.9.9")
    assert _codes(other) == ["SCHEMA_VERSION_SUPPORTED_FOR_DATASET"]


def test_bar_lookups_are_a_known_dataset_at_their_own_schema_version() -> None:
    key = BAR_LOOKUPS_DATASET.dataset_key
    assert SUPPORTED_SCHEMA_VERSIONS[key] == {BAR_LOOKUPS_DATASET.schema_version}
    known = _version(dataset_name=key, schema_version=BAR_LOOKUPS_DATASET.schema_version)
    assert _codes(known) == []
    other = _version(dataset_name=key, schema_version="9.9.9")
    assert _codes(other) == ["SCHEMA_VERSION_SUPPORTED_FOR_DATASET"]


def test_a_dataset_name_no_rule_knows_is_still_rejected() -> None:
    version = _version(dataset_name="something_else")

    assert _codes(version) == ["SCHEMA_VERSION_SUPPORTED_FOR_DATASET"]


def test_a_universe_timeline_at_another_schema_version_is_rejected() -> None:
    version = _version(dataset_name=UNIVERSE_TIMELINE_DATASET.dataset_key, schema_version="9.9.9")

    assert _codes(version) == ["SCHEMA_VERSION_SUPPORTED_FOR_DATASET"]


def test_securities_are_a_known_dataset_at_their_own_schema_version() -> None:
    key = SECURITIES_DATASET.dataset_key
    assert SUPPORTED_SCHEMA_VERSIONS[key] == {SECURITIES_DATASET.schema_version}
    known = _version(dataset_name=key, schema_version=SECURITIES_DATASET.schema_version)
    assert _codes(known) == []
    other = _version(dataset_name=key, schema_version="9.9.9")
    assert _codes(other) == ["SCHEMA_VERSION_SUPPORTED_FOR_DATASET"]


def test_security_ranks_are_a_known_dataset_at_their_own_schema_version() -> None:
    key = SECURITY_RANKS_DATASET.dataset_key
    assert SUPPORTED_SCHEMA_VERSIONS[key] == {SECURITY_RANKS_DATASET.schema_version}


def test_corporate_action_records_are_a_known_dataset_at_their_own_schema_version() -> None:
    key = CORPORATE_ACTION_RECORDS_DATASET.dataset_key
    assert SUPPORTED_SCHEMA_VERSIONS[key] == {CORPORATE_ACTION_RECORDS_DATASET.schema_version}
    known = _version(
        dataset_name=key, schema_version=CORPORATE_ACTION_RECORDS_DATASET.schema_version
    )
    assert _codes(known) == []
    other = _version(dataset_name=key, schema_version="9.9.9")
    assert _codes(other) == ["SCHEMA_VERSION_SUPPORTED_FOR_DATASET"]
    # Not the dataset of the actions the platform applies: another key, another folder.
    assert key != CORPORATE_ACTIONS_DATASET.dataset_key
    assert CORPORATE_ACTION_RECORDS_DATASET.root_parts != CORPORATE_ACTIONS_DATASET.root_parts


def test_security_dividends_are_a_known_dataset_at_their_own_schema_version() -> None:
    key = SECURITY_DIVIDENDS_DATASET.dataset_key
    assert SUPPORTED_SCHEMA_VERSIONS[key] == {SECURITY_DIVIDENDS_DATASET.schema_version}
    known = _version(dataset_name=key, schema_version=SECURITY_DIVIDENDS_DATASET.schema_version)
    assert _codes(known) == []
    other = _version(dataset_name=key, schema_version="9.9.9")
    assert _codes(other) == ["SCHEMA_VERSION_SUPPORTED_FOR_DATASET"]
    # Not the 500's dividend dates: another key, another folder.
    assert key != DIVIDEND_DATES_DATASET.dataset_key
    assert SECURITY_DIVIDENDS_DATASET.root_parts != DIVIDEND_DATES_DATASET.root_parts


def test_security_adjusted_bars_are_a_known_dataset_at_their_own_schema_version() -> None:
    key = SECURITY_ADJUSTED_BARS_DATASET.dataset_key
    assert SUPPORTED_SCHEMA_VERSIONS[key] == {SECURITY_ADJUSTED_BARS_DATASET.schema_version}
    known = _version(dataset_name=key, schema_version=SECURITY_ADJUSTED_BARS_DATASET.schema_version)
    assert _codes(known) == []
    other = _version(dataset_name=key, schema_version="9.9.9")
    assert _codes(other) == ["SCHEMA_VERSION_SUPPORTED_FOR_DATASET"]
    # Not the platform's adjusted bars, nor the securities they are made of: another
    # key, another folder.
    for dataset in (ADJUSTED_BARS_DATASET, SECURITIES_DATASET):
        assert key != dataset.dataset_key
        assert SECURITY_ADJUSTED_BARS_DATASET.root_parts != dataset.root_parts
