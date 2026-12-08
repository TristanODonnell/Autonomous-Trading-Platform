"""The build of the security adjusted bars. Its world is the security dividends tests':
five securities, a stand-in provider that restates each lookup's bars with every
dividend filed under its letters at the *payer's* ratio, and the dividends sorted from
them. No request leaves a test, and every price and amount is made up.

What the world holds for this build:

- **Security 2** (company 11, looked up under KKK) carries three of company 10's
  dividends in its restated closes, each the size of company 10's own step.
- **Security 4** has a split of two for one on record on 2019-12-20. The stand-in
  restates the closes and leaves the closes as traded as they were, so here it is also
  a big step the price does not show.
- **Security 5** has a stock dividend of a twentieth on 2019-08-16: a step under a
  tenth, which the volume is not restated across.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services import (
    security_adjusted_bars_service as module,
)
from autonomous_trading_platform.application.services.adjusted_by_lookup import (
    read_adjusted_by_lookup,
)
from autonomous_trading_platform.application.services.bar_lookups_loader import load_bar_lookups
from autonomous_trading_platform.application.services.bar_lookups_service import (
    BarLookupsService,
)
from autonomous_trading_platform.application.services.security_adjusted_bars_service import (
    SecurityAdjustedBarsService,
    pair_digests,
    security_adjusted_bars_content_hash,
)
from autonomous_trading_platform.application.services.security_dividends_service import (
    SecurityDividendsService,
)
from autonomous_trading_platform.application.services.worker_state_reset_service import (
    BUILT_RESEARCH_LIFECYCLES,
)
from autonomous_trading_platform.contracts.runtime.security_adjusted_bars import (
    SECURITY_ADJUSTED_BARS_LIFECYCLE,
    SECURITY_ADJUSTED_BARS_SOURCE,
    SecurityAdjustedBarsPlan,
    SecurityAdjustedBarsReport,
)
from autonomous_trading_platform.research.event_test.adjusted_pair import adjusted_pair
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.datasets import SECURITY_ADJUSTED_BARS_DATASET
from autonomous_trading_platform.storage.parquet.repositories.parquet_bar_lookups_repository import (
    ParquetBarLookupsRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_securities_repository import (
    ParquetSecuritiesRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_security_adjusted_bars_repository import (
    ParquetSecurityAdjustedBarsRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_security_dividends_repository import (
    ParquetSecurityDividendsRepository,
)
from autonomous_trading_platform.storage.sor.models.checksums import Checksums
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from tests.application.services import test_corporate_action_records_service as records_world
from tests.application.services import test_securities_service as world
from tests.application.services import test_security_dividends_service as dividends_world

NOW = world.NOW
END = world.END
# The world's bars, and each security's (``test_securities_service``).
BARS = 413
SPLIT, STOCK_DIVIDEND = dividends_world.SPLIT, dividends_world.STOCK_DIVIDEND
# Company 10's dividends that security 2's restated closes carry.
CARRIED = [date(2019, 7, 12), date(2019, 8, 9), date(2019, 8, 23)]


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def made(db_session: Session, base_path: Path) -> tuple[str, str, str]:
    """The world on disk and registered: its security dividends, and the securities
    and the adjusted bars they were sorted on."""
    lookups = world._lookups(
        db_session,
        base_path,
        sec=world._Sec(rows=world.ROWS_2019, today=world.TODAY_2019),
        answers=world._answers_2019(),
        quarters=("2019q2", "2019q4"),
    )
    built = world._build(db_session, base_path, lookups)
    assert built.status == "created" and built.dataset_version_id is not None, built.errors
    securities = built.dataset_version_id
    pulled = records_world._build(
        db_session, base_path, securities, records_world._Provider(dividends_world._items())
    )
    assert pulled.status == "created" and pulled.dataset_version_id is not None, pulled.errors
    adjusted = BarLookupsService(
        db_session,
        base_path=base_path,
        source=dividends_world._Provider(),
        feed="sip",
        pause_seconds=0,
    ).build_adjusted(securities=securities, now_utc=NOW)
    assert adjusted.status == "created" and adjusted.dataset_version_id is not None
    sorted_ = SecurityDividendsService(db_session, base_path=base_path).build(
        records=pulled.dataset_version_id, adjusted=adjusted.dataset_version_id, now_utc=NOW
    )
    assert sorted_.status == "created" and sorted_.dataset_version_id is not None
    return sorted_.dataset_version_id, securities, adjusted.dataset_version_id


def _build(session: Session, base_path: Path, made: tuple[str, str, str], **options: Any) -> Any:
    return SecurityAdjustedBarsService(session, base_path=base_path).build(
        dividends=made[0], now_utc=NOW, **options
    )


def _stored(base_path: Path, version_id: str) -> pa.Table:
    repository = ParquetSecurityAdjustedBarsRepository(base_path=base_path)
    return pa.concat_tables(
        [repository.read_part(version_id, name) for name in repository.part_names(version_id)]
    )


def _provider(session: Session, base_path: Path, made: tuple[str, str, str]) -> np.ndarray:
    """The provider's adjusted close of every bar of the securities, in their order."""
    held = read_adjusted_by_lookup(
        ParquetBarLookupsRepository(base_path=base_path),
        load_bar_lookups(session, made[2], base_path=base_path),
        lambda message: None,
    )
    securities = ParquetSecuritiesRepository(base_path=base_path)
    found = []
    for name in securities.part_names(made[1]):
        part = securities.read_part(made[1], name)
        sessions = part["session"].cast(pa.int32()).to_numpy(zero_copy_only=False)
        found.append(held.closes_of(held.lookups(part), sessions.astype(np.int64)))
    return np.concatenate(found)


def _registered(session: Session) -> list[DatasetVersions]:
    rows = session.query(DatasetVersions).filter(
        DatasetVersions.dataset_name == SECURITY_ADJUSTED_BARS_DATASET.dataset_key
    )
    return list(rows)


def _nothing_on_disk(base_path: Path) -> bool:
    root = base_path / "security_adjusted_bars"
    return not root.exists() or not any(path.is_file() for path in root.rglob("*"))


def _row_of(session: Session, version_id: str) -> DatasetVersions:
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(version_id)
    assert row is not None
    return row


def _of(table: pa.Table, security: int) -> dict[str, np.ndarray]:
    """One security's rows as columns; ``at`` is where each is in the whole."""
    ids = table["security_id"].to_numpy(zero_copy_only=False)
    at = np.flatnonzero(ids == security)
    found = {
        name: table[name].to_numpy(zero_copy_only=False)[at]
        for name in ("close", "volume", "adjusted_close", "adjusted_volume")
    }
    found["session"] = np.array(table["session"].to_pylist(), dtype=object)[at]
    found["at"] = at
    return found


# ------------------------------------------------------------------ what a build stores


def test_each_bar_gets_its_adjusted_pair_and_the_carried_dividends_are_out(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    result = _build(db_session, base_path, made)
    assert result.status == "created" and result.dataset_version_id is not None, result.errors
    table = _stored(base_path, result.dataset_version_id)
    theirs = _provider(db_session, base_path, made)
    bars = world._rows(base_path, made[1])

    # A row for every bar of the securities, in their order, with the bar as traded.
    assert table.num_rows == len(bars) == BARS
    for name in ("security_id", "session", "close", "volume", "trade_count"):
        assert table[name].to_pylist() == [bar[name] for bar in bars], name

    # Securities 1, 3, 4 and 5: the provider's adjusted closes to the last digit.
    ids = table["security_id"].to_numpy(zero_copy_only=False)
    adjusted = table["adjusted_close"].to_numpy(zero_copy_only=False)
    assert np.array_equal(adjusted[ids != 2], theirs[ids != 2])

    # Security 2: company 10's three dividends are out of its closes.
    two = _of(table, 2)
    days = two["session"].tolist()
    for on in CARRIED:
        at = days.index(on)
        # The provider's closes step there by a hundredth; here the day's return is
        # the return as traded.
        as_traded = two["close"][at] / two["close"][at - 1]
        as_given = theirs[two["at"][at]] / theirs[two["at"][at - 1]]
        assert as_given / as_traded == pytest.approx(1.01, abs=2e-3)
        assert two["adjusted_close"][at] / two["adjusted_close"][at - 1] == pytest.approx(
            as_traded, rel=1e-12
        )
    # From the last of them on, the closes are the provider's: its own three stay.
    last = days.index(CARRIED[-1])
    assert np.array_equal(two["adjusted_close"][last:], theirs[two["at"]][last:])
    own = days.index(date(2019, 9, 20))
    assert two["adjusted_close"][own] / two["adjusted_close"][own - 1] > (
        two["close"][own] / two["close"][own - 1] + 0.005
    )
    # Before the first, every close is the provider's times one number: three
    # hundredths put back.
    first = days.index(CARRIED[0])
    times = two["adjusted_close"][:first] / theirs[two["at"]][:first]
    assert times == pytest.approx([times[0]] * first, rel=1e-12)
    assert times[0] == pytest.approx(1.0 / 0.99**3, rel=3e-3)
    assert first == 9 and last == 39


def test_the_volume_is_restated_across_the_split_alone(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    result = _build(db_session, base_path, made)
    assert result.dataset_version_id is not None
    table = _stored(base_path, result.dataset_version_id)

    # Two for one on record: twice the shares on every day before it.
    four = _of(table, 4)
    before = np.array([on < SPLIT for on in four["session"]])
    assert int(before.sum()) == 58 and int((~before).sum()) == 8
    assert np.array_equal(four["adjusted_volume"][before], 2.0 * four["volume"][before])
    assert np.array_equal(four["adjusted_volume"][~before], four["volume"][~before])
    # A stock dividend of a twentieth is under the size of a split: the volume of
    # security 5 is as traded. So is every other security's.
    ids = table["security_id"].to_numpy(zero_copy_only=False)
    assert np.array_equal(
        table["adjusted_volume"].to_numpy(zero_copy_only=False)[ids != 4],
        table["volume"].to_numpy(zero_copy_only=False)[ids != 4],
    )
    five = _of(table, 5)
    assert STOCK_DIVIDEND in five["session"].tolist()


def test_the_report_counts_what_was_read_and_what_was_done(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    said: list[str] = []
    result = _build(db_session, base_path, made, progress=said.append)
    report = result.report
    assert report is not None

    assert (report.securities, report.bars, report.rows, report.parts) == (5, BARS, BARS, 1)
    assert (report.bars_without_adjusted, report.bars_not_read) == (0, 0)
    assert (report.bars_factor_filled, report.bars_left_as_traded) == (0, 0)
    assert report.securities_left_as_traded == [] and report.dividend_rows == 21
    assert (report.false_steps, report.false_steps_level) == (3, 3)
    assert (report.false_steps_leaving_a_step, report.false_step_securities) == (0, 1)
    # Each security was given its bars by one lookup.
    assert (report.securities_of_several_lookups, report.joins) == (0, 0)
    # Security 2's bars before the last carried dividend.
    assert (report.bars_changed, report.securities_changed) == (39, 1)
    assert (report.split_steps, report.bars_volume_restated) == (1, 58)
    # The stand-in restates no volume: the 58 are the bars that differ from its count.
    assert report.traded_bars_provider_volume_zero == 0
    assert (report.volume_compared, report.volume_as_the_providers) == (BARS, BARS - 58)
    # The stand-in halves the restated closes and leaves the closes as traded.
    assert report.big_steps_no_price_shows == 1 and report.securities_with_such_a_step == [4]
    assert (report.first_day, report.last_day) == (date(2019, 6, 3), END)
    assert any("3 steps that are another security's, in 1 securities" in line for line in said)
    assert any("worked out 1 of 1 parts: 413 bars" in line for line in said)


def test_each_false_step_is_handed_over_with_its_payers_own_step_of_the_day(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    service = SecurityAdjustedBarsService(db_session, base_path=base_path)
    read = service._read(service._versions(made[0]), lambda message: None)
    rows = ParquetSecurityDividendsRepository(base_path=base_path).read_table(made[0]).to_pylist()
    of = {(row["security_id"], row["session"]): row for row in rows}

    assert sorted(read.false_steps) == [2]
    steps = read.false_steps[2]
    assert [date(1970, 1, 1) + timedelta(days=step.day) for step in steps] == CARRIED
    for step, on in zip(steps, CARRIED, strict=True):
        mine = of[2, on]
        payer = of[mine["owner_id"], on]
        assert mine["verdict"] == "another_security" and payer["verdict"] == "confirmed"
        assert (step.part, step.allowance) == (mine["part"], mine["allowance"])
        # The payer's row of that day, and not the security's own or the allowance.
        assert (step.owner_part, step.owner_allowance) == (payer["part"], payer["allowance"])
        assert payer["part"] != payer["allowance"] and payer["allowance"] != mine["allowance"]


def test_every_count_the_rule_reports_is_a_field_of_the_report() -> None:
    pair = adjusted_pair(
        [1, 1],
        [18_000, 18_001],
        [10.0, 10.1],
        [100.0, 100.0],
        [10.0, 10.1],
        [7, 7],
        provider_volume=[100.0, 100.0],
    )
    fields = set(SecurityAdjustedBarsReport.model_fields)
    assert set(pair.counts) <= fields
    # Every field is a count of the rule's or one the service adds.
    added = {
        "securities",
        "dividend_rows",
        "false_step_securities",
        "securities_of_several_lookups",
        "securities_with_such_a_step",
        "securities_left_as_traded",
        "securities_changed",
        "rows",
        "parts",
        "first_day",
        "last_day",
    }
    assert fields == set(pair.counts) | added


# ------------------------------------------------------------------ the registration


def test_the_version_is_registered_with_what_it_was_made_of(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    dividends, securities, adjusted = made
    result = _build(db_session, base_path, made)
    assert result.status == "created" and result.dataset_version_id is not None
    assert (result.dividends, result.securities, result.adjusted) == made
    version_id = result.dataset_version_id

    row = _row_of(db_session, version_id)
    metadata = row.metadata_json
    assert row.source == SECURITY_ADJUSTED_BARS_SOURCE and row.validation_status == "validated"
    assert row.schema_version == SECURITY_ADJUSTED_BARS_DATASET.schema_version
    assert (row.date_coverage_start, row.date_coverage_end) == (date(2019, 6, 3), END)
    assert row.symbol_coverage == 5
    assert metadata["dataset_lifecycle"] == SECURITY_ADJUSTED_BARS_LIFECYCLE
    assert SECURITY_ADJUSTED_BARS_LIFECYCLE in BUILT_RESEARCH_LIFECYCLES
    assert metadata["content_hash"] == result.content_hash
    assert (metadata["dividends"], metadata["securities"], metadata["adjusted"]) == made
    # A reset keeps what a built version was made from.
    assert sorted(metadata["source_versions"]) == sorted(made)
    for name in made:
        registered = _row_of(db_session, name).metadata_json["content_hash"]
        key = {dividends: "dividends", securities: "securities", adjusted: "adjusted"}[name]
        assert metadata[f"{key}_content_hash"] == registered
    assert metadata["rule"] == module.RULE and (metadata["rows"], metadata["parts"]) == (BARS, 1)
    assert metadata["report"]["false_steps"] == 3
    assert metadata["holdout_start"] == HOLDOUT_START.isoformat()
    assert metadata["registry_stand_ins"] == ["price_basis"]

    # Sealed, with its plan beside its parts, and a checksum row a part.
    repository = ParquetSecurityAdjustedBarsRepository(base_path=base_path)
    assert staged.is_sealed(SECURITY_ADJUSTED_BARS_DATASET, base_path, version_id)
    plan = SecurityAdjustedBarsPlan.model_validate_json(repository.read_plan(version_id))
    assert (plan.dividends, plan.securities, plan.adjusted) == made
    assert plan.dividends_content_hash == metadata["dividends_content_hash"]
    names = repository.part_names(version_id)
    # A part has the name of the securities part it was made of.
    assert names == ParquetSecuritiesRepository(base_path=base_path).part_names(securities)
    checksums = db_session.query(Checksums).filter(Checksums.dataset_version == version_id).all()
    assert len(checksums) == len(names) == 1

    table = _stored(base_path, version_id)
    assert security_adjusted_bars_content_hash(pair_digests(table)) == result.content_hash


def test_a_plan_writes_nothing_and_gives_the_hash_a_build_will(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    planned = _build(db_session, base_path, made, plan_only=True)

    assert planned.status == "planned" and planned.dataset_version_id is None
    assert planned.report is not None and planned.report.rows == BARS
    assert _nothing_on_disk(base_path) and _registered(db_session) == []
    built = _build(db_session, base_path, made)
    assert built.status == "created" and built.content_hash == planned.content_hash


def test_a_second_build_of_the_same_dividends_writes_nothing(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    first = _build(db_session, base_path, made)
    second = _build(db_session, base_path, made)

    assert (first.status, second.status) == ("created", "up_to_date")
    assert second.dataset_version_id == first.dataset_version_id
    assert second.content_hash == first.content_hash
    assert len(_registered(db_session)) == 1


# ------------------------------------------------------------------ what is refused


def test_a_version_that_is_not_registered_security_dividends_is_refused(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    service = SecurityAdjustedBarsService(db_session, base_path=base_path)

    unknown = service.build(dividends="security_dividends_x", now_utc=NOW)
    assert unknown.status == "refused" and "not registered" in unknown.errors[0]
    other = service.build(dividends=made[1], now_utc=NOW)
    assert other.status == "refused" and "not security dividends" in other.errors[0]
    assert other.securities is None and other.adjusted is None

    row = _row_of(db_session, made[0])
    row.validation_status = "quarantined"
    db_session.flush()
    held = service.build(dividends=made[0], now_utc=NOW)
    assert held.status == "refused" and "not validated" in held.errors[0]
    assert _nothing_on_disk(base_path) and _registered(db_session) == []


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"adjusted": None}, "registered without"),
        ({"adjusted": "bar_lookups_x"}, "not registered"),
        ({"adjusted_content_hash": "0" * 64}, "the adjusted bars registered now hold other bars"),
        ({"securities_content_hash": "0" * 64}, "the securities registered now hold other bars"),
        ({"securities": "securities_x"}, "are not the adjusted bars of securities securities_x"),
    ],
)
def test_dividends_sorted_on_other_versions_are_refused(
    db_session: Session,
    base_path: Path,
    made: tuple[str, str, str],
    change: dict[str, Any],
    said: str,
) -> None:
    row = _row_of(db_session, made[0])
    row.metadata_json = {**row.metadata_json, **change}
    db_session.flush()

    result = _build(db_session, base_path, made)
    assert result.status == "refused" and said in result.errors[0], result.errors
    assert _nothing_on_disk(base_path) and _registered(db_session) == []


def test_dividends_sorted_on_bars_as_traded_are_refused(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    # The lookups the securities were made of: bars as traded.
    traded = next(
        str(row.dataset_version_id)
        for row in db_session.query(DatasetVersions)
        if row.dataset_name == "bar_lookups"
        and (row.metadata_json or {}).get("adjustment") != "all"
    )
    row = _row_of(db_session, made[0])
    row.metadata_json = {**row.metadata_json, "adjusted": traded}
    db_session.flush()

    result = _build(db_session, base_path, made)
    assert result.status == "refused" and "are not the adjusted bars" in result.errors[0]


def test_securities_that_reach_the_holdout_are_refused(
    db_session: Session,
    base_path: Path,
    made: tuple[str, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(module, "HOLDOUT_START", END)

    result = _build(db_session, base_path, made)
    assert result.status == "refused" and "holdout" in result.errors[0]
    assert _nothing_on_disk(base_path)


# ------------------------------------------------------------------ files that changed


def _rewrite(path: Path, change: Any) -> None:
    with pq.ParquetFile(path) as file:
        table = file.read()
    pq.write_table(change(table), path)


def _with(table: pa.Table, name: str, at: int, value: Any) -> pa.Table:
    """``table`` with one value of one column changed."""
    column = table[name].to_pylist()
    assert column[at] != value
    column[at] = value
    place = table.schema.get_field_index(name)
    field = table.schema.field(name)
    return table.set_column(place, field, pa.array(column, type=field.type))


def test_dividends_that_are_not_the_ones_registered_are_not_read(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    root = ParquetSecurityDividendsRepository(base_path=base_path).version_root(made[0])
    (path,) = list(root.rglob("*.parquet"))
    _rewrite(path, lambda table: _with(table, "owner_id", 0, 3))

    with pytest.raises(ValueError, match="security dividends .* does not match its registration"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path) and _registered(db_session) == []


def test_adjusted_bars_that_are_not_the_ones_registered_are_not_read(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    row = _row_of(db_session, made[2])
    changed = {**row.metadata_json, "content_hash": "0" * 64}
    row.metadata_json = changed
    dividends = _row_of(db_session, made[0])
    dividends.metadata_json = {**dividends.metadata_json, "adjusted_content_hash": "0" * 64}
    db_session.flush()

    # The registrations agree with each other, and the files with neither.
    with pytest.raises(ValueError, match="bar lookups .* do not match their registration"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path)


def test_securities_that_are_not_the_ones_registered_are_not_read(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    repository = ParquetSecuritiesRepository(base_path=base_path)
    path = repository.part_path(made[1], repository.part_names(made[1])[0])
    # A volume: no step moves, and no count. The content hash alone can tell.
    _rewrite(path, lambda table: _with(table, "volume", 200, 101.0))

    with pytest.raises(ValueError, match="securities .* do not match their registration"):
        _build(db_session, base_path, made, plan_only=True)
    with pytest.raises(ValueError, match="securities .* do not match their registration"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path) and _registered(db_session) == []


def test_a_close_that_moved_since_the_sorting_is_not_built_on(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    repository = ParquetSecuritiesRepository(base_path=base_path)
    path = repository.part_path(made[1], repository.part_names(made[1])[0])
    # Security 2's close on the first carried dividend's day: its step is another now.
    at = 65 + 9
    _rewrite(path, lambda table: _with(table, "close", at, 11.5))

    with pytest.raises(ValueError, match="not the one the security dividends were sorted on"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path) and _registered(db_session) == []


def test_parts_that_do_not_hold_the_manifests_bars_are_not_built_on(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    repository = ParquetSecuritiesRepository(base_path=base_path)
    path = repository.part_path(made[1], repository.part_names(made[1])[0])
    # Security 5's last bar: no step named by the dividends is there.
    _rewrite(path, lambda table: table.slice(0, table.num_rows - 1))

    with pytest.raises(ValueError, match="the parts hold 5 securities and 412 bars"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path)


def test_a_build_that_does_not_read_back_leaves_nothing(
    db_session: Session,
    base_path: Path,
    made: tuple[str, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write_part = staged.write_part

    def faulty(table: pa.Table, *where: Any) -> Path:
        # One adjusted close lands on disk a cent off.
        value = table["adjusted_close"][7].as_py() + 0.01
        return write_part(_with(table, "adjusted_close", 7, value), *where)

    monkeypatch.setattr(module.staged, "write_part", faulty)

    with pytest.raises(ValueError, match="does not read back"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path) and _registered(db_session) == []
    # The same command, with nothing in its way, makes the version.
    monkeypatch.undo()
    assert _build(db_session, base_path, made).status == "created"


# ------------------------------------------------------------------ the hash, the reader


def test_the_content_hash_reads_every_column_and_not_the_parts(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    result = _build(db_session, base_path, made)
    assert result.dataset_version_id is not None
    table = _stored(base_path, result.dataset_version_id)

    other: dict[str, Any] = {
        "session": date(2019, 1, 2),
        "close": 1.0,
        "volume": 7.0,
        "trade_count": None,
        "adjusted_close": 1.0,
        "adjusted_volume": 7.0,
    }
    assert set(other) | {"security_id"} == set(table.schema.names)
    for name, value in other.items():
        changed = _with(table, name, 0, value)
        assert security_adjusted_bars_content_hash(pair_digests(changed)) != result.content_hash, (
            name
        )
    # A security's bars under another id are another security's.
    moved = table.slice(65, 110)
    renamed = moved.set_column(
        0, table.schema.field("security_id"), pa.array([9] * 110, type=pa.int32())
    )
    assert pair_digests(renamed)[9] == pair_digests(moved)[2]
    assert security_adjusted_bars_content_hash(pair_digests(renamed)) != (
        security_adjusted_bars_content_hash(pair_digests(moved))
    )
    # The securities shared out between parts another way: the same hash.
    halves = {**pair_digests(table.slice(0, 175)), **pair_digests(table.slice(175))}
    assert security_adjusted_bars_content_hash(halves) == result.content_hash

    with pytest.raises(ValueError, match="not in day order"):
        pair_digests(table.take([1, 0, *range(2, 20)]))
    with pytest.raises(ValueError, match="security 1's rows are not together"):
        pair_digests(pa.concat_tables([table.slice(0, 70), table.slice(0, 5)]))
    assert pair_digests(table.slice(0, 0)) == {}


def test_a_bar_meets_the_adjusted_bar_of_its_own_lookup(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    lookups = load_bar_lookups(db_session, made[2], base_path=base_path)
    repository = ParquetBarLookupsRepository(base_path=base_path)
    said: list[str] = []
    held = read_adjusted_by_lookup(repository, lookups, said.append, volumes=True)

    stored = pa.concat_tables(
        [repository.read_part(made[2], part.name) for part in lookups.plan.parts]
    )
    assert len(held.keys) == stored.num_rows and bool(
        (np.diff(held.keys.astype(np.int64)) > 0).all()
    )
    assert (
        said[-1]
        == f"read {len(lookups.plan.parts)} of {len(lookups.plan.parts)} parts of adjusted bars"
    )

    # Security 2's bars were asked under KKK on 2019-09-16.
    securities = ParquetSecuritiesRepository(base_path=base_path)
    part = securities.read_part(made[1], securities.part_names(made[1])[0]).slice(65, 110)
    assert set(part["symbol"].to_pylist()) == {"KKK"}
    numbers = held.lookups(part)
    assert len(set(numbers.tolist())) == 1
    sessions = part["session"].cast(pa.int32()).to_numpy(zero_copy_only=False).astype(np.int64)
    wanted = {
        row["session"]: (row["close"], row["volume"])
        for row in stored.to_pylist()
        if (row["symbol"], row["asof"]) == dividends_world.ELEVEN
    }
    closes, volumes = held.closes_of(numbers, sessions), held.volumes_of(numbers, sessions)
    assert closes.tolist() == [wanted[on][0] for on in part["session"].to_pylist()]
    assert volumes.tolist() == [wanted[on][1] for on in part["session"].to_pylist()]
    assert held.close_of(int(numbers[0]), int(sessions[3])) == closes[3]
    # A day the lookup gave no bar for, and a lookup that was never made.
    assert np.isnan(held.close_of(int(numbers[0]), int(sessions[0]) - 400))
    assert np.isnan(held.close_of(int(numbers[0]) + 1, int(sessions[3])))
    # A ticker the adjusted bars do not hold meets nothing.
    renamed = part.set_column(
        part.schema.get_field_index("symbol"), "symbol", pa.array(["ZZZ"] * 110)
    )
    assert bool(np.isnan(held.closes_of(held.lookups(renamed), sessions)).all())

    without = read_adjusted_by_lookup(repository, lookups, lambda message: None)
    assert without.volumes is None and np.array_equal(without.closes, held.closes)
    with pytest.raises(ValueError, match="the adjusted volumes were not read"):
        without.volumes_of(numbers, sessions)
