"""The build of the security dividends. Its securities are the five of the securities
tests' second world. A stand-in provider restates each lookup's bars the way the
provider does: with every dividend filed under the tickers it ties to the lookup, each
at its *payer's* ratio. The records are stored by the records' own pull, from a
stand-in. No request leaves a test, and every price and amount is made up.

The world's dividends:

- **KKK** passed from company 10 (security 1, to August) to company 11 (security 2,
  from September). Four dividends are company 10's and three company 11's. Security
  2's bars, looked up under KKK, start in July: its restated closes carry three of
  company 10's dividends.
- **PPP** was company 12's in June (security 3, one dividend) and company 13's from
  October (security 4, three). One dividend does not pay for a change of owner.
- Company 14 (security 5) traded as **RRR** to the end of July and as **SSS** after,
  and was looked up under SSS alone. Two dividends are filed under RRR, three under
  SSS, and a change of name from RRR to SSS is on record.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services import (
    security_dividends_service as module,
)
from autonomous_trading_platform.application.services.bar_lookups_service import (
    BarLookupsService,
)
from autonomous_trading_platform.application.services.security_dividends_service import (
    SecurityDividendsService,
    security_dividends_content_hash,
)
from autonomous_trading_platform.application.services.worker_state_reset_service import (
    BUILT_RESEARCH_LIFECYCLES,
)
from autonomous_trading_platform.contracts.runtime.security_dividends import (
    SECURITY_DIVIDENDS_LIFECYCLE,
    SECURITY_DIVIDENDS_SOURCE,
    SecurityDividendsReport,
)
from autonomous_trading_platform.research.event_test.security_dividends import (
    ANOTHER_SECURITY,
    CHANGE,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.storage.parquet.datasets import SECURITY_DIVIDENDS_DATASET
from autonomous_trading_platform.storage.parquet.repositories.parquet_security_dividends_repository import (
    ParquetSecurityDividendsRepository,
)
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from tests.application.services import test_corporate_action_records_service as records_world
from tests.application.services import test_securities_service as world

NOW = world.NOW
END = world.END
Lookup = tuple[str, date]

TEN: Lookup = ("KKK", date(2019, 12, 10))
ELEVEN: Lookup = ("KKK", date(2019, 9, 16))
TWELVE: Lookup = ("PPP", date(2019, 6, 20))
THIRTEEN: Lookup = ("PPP", END)
FOURTEEN: Lookup = ("SSS", END)

# A record's id, the ticker it is filed under, its ex-date, its cash, and the lookup
# that holds its payer's bars.
DIVIDENDS: list[tuple[str, str, date, float, Lookup]] = [
    ("k-1", "KKK", date(2019, 6, 14), 0.40, TEN),
    ("k-2", "KKK", date(2019, 7, 12), 0.40, TEN),
    ("k-3", "KKK", date(2019, 8, 9), 0.40, TEN),
    ("k-4", "KKK", date(2019, 8, 23), 0.40, TEN),
    ("k-5", "KKK", date(2019, 9, 20), 0.10, ELEVEN),
    ("k-6", "KKK", date(2019, 10, 18), 0.10, ELEVEN),
    ("k-7", "KKK", date(2019, 11, 15), 0.10, ELEVEN),
    ("p-1", "PPP", date(2019, 6, 14), 0.20, TWELVE),
    ("p-2", "PPP", date(2019, 10, 18), 0.60, THIRTEEN),
    ("p-3", "PPP", date(2019, 11, 15), 0.60, THIRTEEN),
    ("p-4", "PPP", date(2019, 12, 13), 0.60, THIRTEEN),
    ("r-1", "RRR", date(2019, 6, 14), 0.30, FOURTEEN),
    ("r-2", "RRR", date(2019, 7, 12), 0.30, FOURTEEN),
    ("s-1", "SSS", date(2019, 9, 13), 0.30, FOURTEEN),
    ("s-2", "SSS", date(2019, 10, 11), 0.30, FOURTEEN),
    # A cent a share at forty dollars: too small to tell from rounding.
    ("s-3", "SSS", date(2019, 10, 25), 0.01, FOURTEEN),
    ("s-4", "SSS", date(2019, 11, 8), 0.30, FOURTEEN),
]
# The tickers whose records the provider restates a lookup's bars with. It follows
# company 14 through its change of ticker.
UNDER: dict[Lookup, tuple[str, ...]] = {
    TEN: ("KKK",),
    ELEVEN: ("KKK",),
    TWELVE: ("PPP",),
    THIRTEEN: ("PPP",),
    FOURTEEN: ("SSS", "RRR"),
}
STOCK_DIVIDEND, SPLIT, LONE = date(2019, 8, 16), date(2019, 12, 20), date(2019, 11, 1)
# What else the provider restated a lookup with: a stock dividend of a twentieth, a
# split of two for one, and a step of a hundredth nothing is on record for.
ALSO: dict[Lookup, dict[date, float]] = {
    FOURTEEN: {STOCK_DIVIDEND: 1.0 - 1.0 / 1.05},
    THIRTEEN: {SPLIT: 0.5, LONE: 0.01},
}


def _items() -> dict[str, list[dict[str, Any]]]:
    return {
        "cash_dividends": [
            {
                "id": record_id,
                "symbol": symbol,
                "ex_date": ex_date.isoformat(),
                "process_date": ex_date.isoformat(),
                "rate": cash,
                "special": False,
            }
            for record_id, symbol, ex_date, cash, _ in DIVIDENDS
        ],
        "stock_dividends": [
            {
                "id": "t-1",
                "symbol": "SSS",
                "ex_date": STOCK_DIVIDEND.isoformat(),
                "process_date": STOCK_DIVIDEND.isoformat(),
                "rate": 0.05,
            }
        ],
        "forward_splits": [
            {
                "id": "f-1",
                "symbol": "PPP",
                "ex_date": SPLIT.isoformat(),
                "process_date": SPLIT.isoformat(),
                "old_rate": 1,
                "new_rate": 2,
            }
        ],
        "name_changes": [
            {"id": "n-1", "old_symbol": "RRR", "new_symbol": "SSS", "process_date": "2019-08-01"}
        ],
    }


class _Provider:
    """Stands in for the bar provider. Asked for adjusted bars it restates an answer
    with the dividends filed under the lookup's tickers, each at the part of its
    *payer's* close before, and rounds to the cent."""

    def __init__(self) -> None:
        self.answers = world._answers_2019()

    def _close_before(self, lookup: Lookup, on: date) -> float:
        return [close for stamp, close, _, _ in self.answers[lookup] if stamp.date() < on][-1]

    def _carried(self, lookup: Lookup) -> dict[date, float]:
        carried = dict(ALSO.get(lookup, {}))
        for _, symbol, ex_date, cash, payer in DIVIDENDS:
            if symbol in UNDER[lookup]:
                carried[ex_date] = cash / self._close_before(payer, ex_date)
        return carried

    def fetch_bars(
        self,
        symbols: list[str],
        *,
        start: Any,
        end: Any,
        adjustment: str | None = None,
        asof: str | None = None,
    ) -> dict[str, list[Any]]:
        assert asof is not None
        day = date.fromisoformat(asof)
        found: dict[str, list[Any]] = {}
        for symbol in symbols:
            if (symbol, day) not in self.answers:
                continue
            carried = self._carried((symbol, day)) if adjustment == "all" else {}
            bars = []
            for stamp, close, volume, count in self.answers[symbol, day]:
                factor = 1.0
                for ex_date, ratio in carried.items():
                    if ex_date > stamp.date():
                        factor *= 1.0 - ratio
                bars.append((stamp, round(close * factor, 2), volume, count))
            found[symbol] = bars
        return found


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def made(db_session: Session, base_path: Path) -> tuple[str, str, str]:
    """The world on disk and registered: its securities, its records, and its
    adjusted bars."""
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
        db_session, base_path, securities, records_world._Provider(_items())
    )
    assert pulled.status == "created" and pulled.dataset_version_id is not None, pulled.errors
    adjusted = BarLookupsService(
        db_session, base_path=base_path, source=_Provider(), feed="sip", pause_seconds=0
    ).build_adjusted(securities=securities, now_utc=NOW)
    assert adjusted.status == "created" and adjusted.dataset_version_id is not None
    return securities, pulled.dataset_version_id, adjusted.dataset_version_id


def _build(session: Session, base_path: Path, made: tuple[str, str, str], **options: Any):
    plan_only = options.pop("plan_only", False)
    progress = options.pop("progress", None)
    return SecurityDividendsService(session, base_path=base_path, **options).build(
        records=made[1], adjusted=made[2], now_utc=NOW, plan_only=plan_only, progress=progress
    )


def _stored(base_path: Path, version_id: str) -> list[dict[str, Any]]:
    table = ParquetSecurityDividendsRepository(base_path=base_path).read_table(version_id)
    rows: list[dict[str, Any]] = table.to_pylist()
    return rows


def _registered(session: Session) -> list[DatasetVersions]:
    rows = session.query(DatasetVersions).filter(
        DatasetVersions.dataset_name == SECURITY_DIVIDENDS_DATASET.dataset_key
    )
    return list(rows)


def _nothing_on_disk(base_path: Path) -> bool:
    root = base_path / "security_dividends"
    return not root.exists() or not any(root.rglob("*.parquet"))


def _row_of(session: Session, version_id: str) -> DatasetVersions:
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(version_id)
    assert row is not None
    return row


def _day(month: int, day: int) -> date:
    return date(2019, month, day)


# ------------------------------------------------------------------ what a build stores


def test_each_security_gets_its_own_dividends_and_the_carried_ones_are_named(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    result = _build(db_session, base_path, made)
    assert result.status == "created" and result.dataset_version_id is not None, result.errors
    rows = _stored(base_path, result.dataset_version_id)

    said = [
        (r["security_id"], r["session"], r["verdict"], r["symbol"], r["by_stretch"], r["owner_id"])
        for r in rows
    ]
    assert said == [
        # Company 10's four dividends, under the letters it had.
        *[
            (1, _day(*on), "confirmed", "KKK", True, None)
            for on in ((6, 14), (7, 12), (8, 9), (8, 23))
        ],
        # Three of them sit in security 2's restated closes: company 10's, not its own.
        *[(2, _day(*on), ANOTHER_SECURITY, "KKK", False, 1) for on in ((7, 12), (8, 9), (8, 23))],
        *[(2, _day(*on), "confirmed", "KKK", True, None) for on in ((9, 20), (10, 18), (11, 15))],
        # One dividend does not pay for a change of owner: it is read by the letters
        # security 3 was looked up under, where no security owns the day.
        (3, _day(6, 14), "confirmed", "PPP", False, None),
        (4, _day(10, 18), "confirmed", "PPP", True, None),
        (4, LONE, "price_only", None, False, None),
        (4, _day(11, 15), "confirmed", "PPP", True, None),
        (4, _day(12, 13), "confirmed", "PPP", True, None),
        # Company 14's first two, under the letters it had before: a change of name
        # from them to its own is on record.
        (5, _day(6, 14), "confirmed", "RRR", True, None),
        (5, _day(7, 12), "confirmed", "RRR", True, None),
        (5, _day(9, 13), "confirmed", "SSS", True, None),
        (5, _day(10, 11), "confirmed", "SSS", True, None),
        (5, _day(10, 25), "too_small", "SSS", True, None),
        (5, _day(11, 8), "confirmed", "SSS", True, None),
    ]
    cash = {(r["security_id"], r["session"]): r["cash"] for r in rows}
    assert cash[1, _day(6, 14)] == 0.40 and cash[2, _day(7, 12)] == 0.40
    assert cash[4, LONE] is None and cash[5, _day(10, 25)] == 0.01
    carried = next(r for r in rows if r["verdict"] == ANOTHER_SECURITY)
    payer = next(r for r in rows if (r["security_id"], r["session"]) == (1, _day(7, 12)))
    # The carried step is the payer's ratio, not the cash over security 2's own close.
    assert carried["part"] == pytest.approx(
        payer["part"], abs=carried["allowance"] + payer["allowance"]
    )
    assert carried["cash"] / carried["close_before"] > 3 * carried["part"]
    assert all(r["records"] == (0 if r["verdict"] == "price_only" else 1) for r in rows)
    assert [r["special"] for r in rows if r["verdict"] == "price_only"] == [None]


def test_the_report_counts_what_was_read_and_what_every_step_is(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    said: list[str] = []
    result = _build(db_session, base_path, made, plan_only=True, progress=said.append)
    report = result.report
    assert result.status == "planned" and report is not None

    assert (report.securities, report.bars) == (5, 413)
    assert (report.bars_without_adjusted, report.bars_not_read) == (0, 0)
    # A security's first bar has no bar before it.
    assert report.step_rows == 413 - 5
    assert (report.records, report.cash_dividends, report.cash_dividends_not_read) == (20, 17, 0)
    assert (report.ticker_days, report.tickers) == (17, 4)
    assert (report.splits, report.name_changes) == (2, 1)
    assert (report.pairs_looked_up, report.pairs_of_other_letters) == (5, 1)
    assert (report.stretches, report.stretches_looked_up) == (5, 4)
    assert (report.stretches_on_record, report.stretches_by_fits_alone) == (1, 0)
    assert (report.left_out_inside_a_stronger, report.left_out_for_few_fits) == (0, 0)
    assert (report.tickers_with_one_owner, report.tickers_with_two_owners) == (3, 1)
    # Every ticker-day but company 12's one.
    assert (report.ticker_days_owned, report.owned_without_a_bar) == (16, 0)
    assert (report.rows, report.confirmed, report.too_small) == (21, 16, 1)
    assert (report.disagrees, report.price_only, report.another_security) == (0, 1, 3)
    assert report.by_stretch == {"confirmed": 15, "too_small": 1, "disagrees": 0}
    assert (report.securities_with_rows, report.securities_with_dividends) == (5, 5)
    assert (report.false_step_securities, report.false_steps_of_the_owners_size) == (1, 3)
    assert [(found.security_id, found.steps) for found in report.most_false_steps] == [(2, 3)]
    read_as = dict(report.steps_read_as)
    # A cent a share may or may not show past rounding.
    assert read_as.pop("stretch_too_small", 0) in (0, 1)
    assert read_as == {
        "another_security": 3,
        "looked_up_confirmed": 1,
        "price_only": 1,
        # The stock dividend under SSS and the split under PPP, each by its record.
        "split_on_record": 2,
        "stretch_confirmed": 15,
    }
    assert [(year.year, year.confirmed, year.another_security) for year in report.by_year] == [
        (2019, 16, 3)
    ]
    assert (report.first_day, report.last_day) == (_day(6, 14), _day(12, 13))
    assert any("ticker-days" in line for line in said) and any("rows" in line for line in said)
    # A plan writes nothing and registers nothing.
    assert _nothing_on_disk(base_path) and _registered(db_session) == []
    assert result.dataset_version_id is None and result.content_hash is not None


def test_every_count_the_rule_reports_is_a_field_of_the_report() -> None:
    from autonomous_trading_platform.research.event_test.security_dividends import (
        read_security_dividends,
        security_steps,
        sort_records,
        ticker_days,
    )

    steps = security_steps([], [], [], [], [])
    days = ticker_days([], [], [], [])
    _, counts = read_security_dividends(steps, days, sort_records(steps, days, []))
    assert set(counts) <= set(SecurityDividendsReport.model_fields)


# ------------------------------------------------------------------ the registration


def test_the_version_is_registered_with_what_it_was_made_of(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    securities, records, adjusted = made
    result = _build(db_session, base_path, made)
    assert result.status == "created" and result.dataset_version_id is not None
    assert (result.records, result.adjusted, result.securities) == (records, adjusted, securities)
    assert result.change == CHANGE

    row = _row_of(db_session, result.dataset_version_id)
    metadata = row.metadata_json
    assert row.source == SECURITY_DIVIDENDS_SOURCE and row.validation_status == "validated"
    assert row.schema_version == SECURITY_DIVIDENDS_DATASET.schema_version
    assert (row.date_coverage_start, row.date_coverage_end) == (_day(6, 14), _day(12, 13))
    assert row.symbol_coverage == 5
    assert metadata["dataset_lifecycle"] == SECURITY_DIVIDENDS_LIFECYCLE
    assert SECURITY_DIVIDENDS_LIFECYCLE in BUILT_RESEARCH_LIFECYCLES
    assert metadata["content_hash"] == result.content_hash
    assert (metadata["securities"], metadata["records"], metadata["adjusted"]) == made
    # A reset keeps what a built version was made from.
    assert sorted(metadata["source_versions"]) == sorted(made)
    assert metadata["rule"]["change"] == CHANGE and metadata["rows"] == 21
    assert metadata["report"]["another_security"] == 3
    assert metadata["holdout_start"] == HOLDOUT_START.isoformat()
    assert metadata["registry_stand_ins"] == ["price_basis"]

    table = ParquetSecurityDividendsRepository(base_path=base_path).read_table(
        result.dataset_version_id
    )
    assert security_dividends_content_hash(table) == result.content_hash
    # The hash is of the rows, not of the order a file holds them in.
    assert security_dividends_content_hash(table.take([5, 0, 20, *range(1, 5), *range(6, 20)])) == (
        result.content_hash
    )
    assert security_dividends_content_hash(table.slice(1)) != result.content_hash


def test_a_second_build_of_the_same_versions_writes_nothing(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    first = _build(db_session, base_path, made)
    second = _build(db_session, base_path, made)

    assert (first.status, second.status) == ("created", "up_to_date")
    assert second.dataset_version_id == first.dataset_version_id
    assert second.content_hash == first.content_hash
    assert len(_registered(db_session)) == 1


def test_another_price_of_a_change_is_another_version(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    """At four ticker-days a change, company 11's three dividends do not pay for the
    change of KKK's owner: the letters stay company 10's and its days go unsorted."""
    first = _build(db_session, base_path, made)
    dear = _build(db_session, base_path, made, change=4.0)

    assert dear.status == "created" and dear.dataset_version_id != first.dataset_version_id
    assert dear.report is not None and dear.change == 4.0
    assert (dear.report.stretches, dear.report.tickers_with_two_owners) == (4, 0)
    rows = _stored(base_path, str(dear.dataset_version_id))
    late = [r for r in rows if r["security_id"] == 2 and r["session"] >= _day(9, 1)]
    assert [(r["verdict"], r["by_stretch"]) for r in late] == [("confirmed", False)] * 3


# ------------------------------------------------------------------ what is refused


def test_records_that_are_not_registered_records_are_refused(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    securities, records, adjusted = made
    service = SecurityDividendsService(db_session, base_path=base_path)

    unknown = service.build(records="corporate_action_records_x", adjusted=adjusted, now_utc=NOW)
    assert unknown.status == "refused" and "not registered" in unknown.errors[0]
    other = service.build(records=securities, adjusted=adjusted, now_utc=NOW)
    assert other.status == "refused" and "not corporate action records" in other.errors[0]

    row = _row_of(db_session, records)
    row.validation_status = "quarantined"
    db_session.flush()
    held = service.build(records=records, adjusted=adjusted, now_utc=NOW)
    assert held.status == "refused" and "not validated" in held.errors[0]
    assert _nothing_on_disk(base_path) and _registered(db_session) == []


def test_bars_that_are_not_the_adjusted_bars_of_a_securities_version_are_refused(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    securities, records, _ = made
    service = SecurityDividendsService(db_session, base_path=base_path)

    unknown = service.build(records=records, adjusted="bar_lookups_x", now_utc=NOW)
    assert unknown.status == "refused" and "not registered" in unknown.errors[0]
    # The lookups the securities were made of: bars as traded.
    traded = next(
        str(row.dataset_version_id)
        for row in db_session.query(DatasetVersions)
        if row.dataset_name == "bar_lookups"
        and (row.metadata_json or {}).get("adjustment") != "all"
    )
    refused = service.build(records=records, adjusted=traded, now_utc=NOW)
    assert refused.status == "refused" and "bars as traded" in refused.errors[0]
    assert refused.securities is None


def test_records_pulled_for_other_securities_are_refused(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    row = _row_of(db_session, made[1])
    row.metadata_json = {**row.metadata_json, "securities": "securities_other"}
    db_session.flush()

    result = _build(db_session, base_path, made)
    assert result.status == "refused"
    assert "securities_other" in result.errors[0] and made[0] in result.errors[0]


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


def test_records_that_are_not_the_ones_registered_are_not_sorted(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    row = _row_of(db_session, made[1])
    row.metadata_json = {**row.metadata_json, "content_hash": "0" * 64}
    db_session.flush()

    with pytest.raises(ValueError, match="does not match its registration"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path) and _registered(db_session) == []


def test_adjusted_bars_that_are_not_the_ones_registered_are_not_sorted(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    row = _row_of(db_session, made[2])
    row.metadata_json = {**row.metadata_json, "content_hash": "0" * 64}
    db_session.flush()

    with pytest.raises(ValueError, match="bar lookups .* do not match their registration"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path)


def test_a_build_that_does_not_read_back_leaves_nothing(
    db_session: Session,
    base_path: Path,
    made: tuple[str, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hashes = iter(["a" * 64, "b" * 64])
    monkeypatch.setattr(module, "security_dividends_content_hash", lambda table: next(hashes))

    with pytest.raises(ValueError, match="does not read back"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path) and _registered(db_session) == []


def test_the_content_hash_reads_every_column(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    import pyarrow as pa

    result = _build(db_session, base_path, made)
    assert result.dataset_version_id is not None
    table = ParquetSecurityDividendsRepository(base_path=base_path).read_table(
        result.dataset_version_id
    )
    # The first row is security 1's first dividend; each column of it is changed alone.
    other: dict[str, Any] = {
        "security_id": 9,
        "session": date(2019, 1, 2),
        "verdict": "disagrees",
        "symbol": "ZZZ",
        "by_stretch": False,
        "owner_id": 4,
        "part": 0.5,
        "allowance": 0.5,
        "close_before": 1.0,
        "cash": None,
        "records": 7,
        "special": True,
    }
    assert set(other) == set(table.schema.names)
    for name, value in other.items():
        column = table[name].to_pylist()
        assert column[0] != value
        column[0] = value
        place = table.schema.get_field_index(name)
        changed = table.set_column(
            place, table.schema.field(name), pa.array(column, type=table.schema.field(name).type)
        )
        assert security_dividends_content_hash(changed) != result.content_hash, name


def _rewrite_first_part(base_path: Path, securities: str, change: Any) -> None:
    """Writes the securities' first part again, changed. The manifest stays as it was."""
    import pyarrow.parquet as pq

    from autonomous_trading_platform.storage.parquet.repositories.parquet_securities_repository import (
        ParquetSecuritiesRepository,
    )

    repository = ParquetSecuritiesRepository(base_path=base_path)
    name = repository.part_names(securities)[0]
    table = repository.read_part(securities, name)
    pq.write_table(change(table), repository.part_path(securities, name))


def test_bars_stored_in_another_order_give_the_same_rows(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    first = _build(db_session, base_path, made, plan_only=True)
    _rewrite_first_part(
        base_path, made[0], lambda table: table.take(list(reversed(range(table.num_rows))))
    )
    again = _build(db_session, base_path, made, plan_only=True)

    assert first.report is not None and again.report is not None
    assert again.content_hash == first.content_hash
    assert again.report.rows == first.report.rows == 21


def test_parts_that_do_not_hold_the_manifests_bars_are_not_sorted(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    import pyarrow as pa

    _rewrite_first_part(base_path, made[0], lambda table: table.slice(1))
    with pytest.raises(ValueError, match="the parts hold 412 bars, the manifest 413"):
        _build(db_session, base_path, made)

    # The bar back, and another one twice: more than the manifest counts.
    world_rows = world._rows(base_path, made[0])
    assert len(world_rows) == 412
    _rewrite_first_part(
        base_path, made[0], lambda table: pa.concat_tables([table, table.slice(0, 2)])
    )
    with pytest.raises(ValueError, match="more bars than the manifest"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path) and _registered(db_session) == []


def test_a_security_with_two_bars_of_one_day_is_not_sorted(
    db_session: Session, base_path: Path, made: tuple[str, str, str]
) -> None:
    import pyarrow as pa

    # One bar left out and another there twice: the count is the manifest's.
    _rewrite_first_part(
        base_path, made[0], lambda table: pa.concat_tables([table.slice(1), table.slice(1, 1)])
    )
    with pytest.raises(ValueError, match="one bar a security and day"):
        _build(db_session, base_path, made)
    assert _nothing_on_disk(base_path)
