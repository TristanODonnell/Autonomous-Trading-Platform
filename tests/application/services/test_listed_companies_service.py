"""ListedCompaniesService: the companies that filed a report with the SEC, read by ticker
from its quarterly lists of filings into one versioned dataset. The SEC is stood in for:
no request leaves a test."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from autonomous_trading_platform.application.services import listed_companies_service as module
from autonomous_trading_platform.application.services.listed_companies_loader import (
    ListedCompaniesLoadError,
    load_listed_companies,
)
from autonomous_trading_platform.application.services.listed_companies_service import (
    ListedCompaniesService,
    listed_companies_content_hash,
    listed_companies_table,
)
from autonomous_trading_platform.application.services.worker_state_reset_service import (
    BUILT_RESEARCH_LIFECYCLES,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.listed_companies import (
    LISTED_COMPANIES_LIFECYCLE,
    LISTED_COMPANIES_SOURCE,
)
from autonomous_trading_platform.ingestion.filings.clients.edgar_client import EdgarRefused
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.storage.parquet.repositories.parquet_listed_companies_repository import (
    ParquetListedCompaniesRepository,
)
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.universe.services.index_constituents_service import (
    parse_membership_csv,
)
from autonomous_trading_platform.universe.services.listed_companies import COLUMNS

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
FIRST, LAST = "2018q1", "2018q2"
HEADER = "\t".join(["adsh", "cik", "name", "sic", "countryba", "afs", "form", "filed", "instance"])

MEMBERSHIP = [
    "ticker,start_date,end_date",
    "AAA,2000-01-03,",
    "BBB,2000-01-03,",
    "CCC,2000-01-03,",  # files nothing: the list does not name it
    "BRK.B,2000-01-03,",  # a share-class ticker: no data file is named by it
]
INDEX = parse_membership_csv(MEMBERSHIP, index_name="test500")


def _row(
    adsh: str,
    cik: int,
    name: str,
    form: str,
    filed: str,
    instance: str,
    *,
    sic: str = "2834",
    afs: str = "1-LAF",
) -> str:
    return "\t".join([adsh, str(cik), name, sic, "US", afs, form, filed, instance])


def _list(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


def _texts() -> dict[str, str]:
    return {
        "2018q1": _list(
            _row("a-1", 1, "AAA CO", "10-K", "20180223", "aaa-2017.xml"),
            _row("a-2", 2, "BBB CO", "10-K", "20180301", "bbb-2017.xml", afs="5-SML"),
            # Not a report, and a report whose data file a filing agent named.
            _row("a-3", 3, "NOT LISTED YET CO", "S-1", "20180305", "nly-s1.xml"),
            _row("a-4", 4, "AGENT NAMED CO", "10-K", "20180306", "d44_10k.xml"),
        ),
        "2018q2": _list(
            _row("a-5", 1, "AAA CO", "10-Q", "20180503", "aaa-2018.xml"),
            # A second company that names its files by BBB: a subsidiary that files too.
            _row("a-6", 5, "BBB FINANCE CO", "10-Q", "20180510", "bbb-2018.xml", afs=""),
        ),
    }


class _Sec:
    """Stands in for the SEC's files: keeps what it was asked, and can refuse a quarter."""

    def __init__(self, texts: dict[str, str] | None = None, *, refuses: str | None = None) -> None:
        self.texts = _texts() if texts is None else texts
        self.refuses = refuses
        self.requests = 0
        self.asked: list[str] = []
        self.closed = False

    def quarter_filings(self, quarter: str) -> str:
        self.asked.append(quarter)
        self.requests += 1
        if quarter == self.refuses:
            raise EdgarRefused(f"the SEC refused quarter {quarter}")
        return self.texts[quarter]

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


def _build(
    session: Session,
    base_path: Path,
    sec: _Sec | None = None,
    *,
    first: str = FIRST,
    last: str = LAST,
    **options: Any,
):
    return ListedCompaniesService(
        session, base_path=base_path, source=sec or _Sec(), constituents=INDEX
    ).build(first_quarter=first, last_quarter=last, now_utc=NOW, **options)


def _row_of(session: Session, version_id: str) -> DatasetVersions:
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(version_id)
    assert row is not None
    return row


def _files(base_path: Path) -> list[Path]:
    root = ParquetListedCompaniesRepository(base_path=base_path).version_root("any").parent
    return sorted(root.rglob("*.parquet"))


# --------------------------------------------------------------------- what is asked for


def test_a_plan_counts_the_quarters_and_asks_nothing(db_session: Session, base_path: Path):
    sec = _Sec()
    result = _build(db_session, base_path, sec, first="2015q1", last="2026q1", plan_only=True)
    assert result.status == "planned" and result.dataset_version_id is None
    assert (result.first_quarter, result.last_quarter) == ("2015q1", "2026q1")
    assert result.quarters == 45 and result.requests == 0 and result.report is None
    assert sec.asked == [] and _files(base_path) == []


def test_each_quarter_is_asked_for_once_oldest_first(db_session: Session, base_path: Path):
    sec = _Sec()
    said: list[str] = []
    result = _build(db_session, base_path, sec, progress=said.append)
    assert result.status == "created"
    assert sec.asked == ["2018q1", "2018q2"] and result.requests == 2 and result.quarters == 2
    assert said == ["quarter 2018q1 (1 of 2)", "quarter 2018q2 (2 of 2)"]
    # A source handed in is the caller's to close.
    assert sec.closed is False


def test_with_no_source_handed_in_the_platforms_own_client_is_made_and_closed(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
):
    sec = _Sec()
    monkeypatch.setattr(module, "_edgar", lambda: sec)
    result = ListedCompaniesService(db_session, base_path=base_path, constituents=INDEX).build(
        first_quarter=FIRST, last_quarter=LAST, now_utc=NOW
    )
    assert result.status == "created" and sec.closed is True


def test_without_a_contact_nothing_is_asked_and_nothing_is_built(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    service = ListedCompaniesService(db_session, base_path=base_path, constituents=INDEX)
    result = service.build(first_quarter=FIRST, last_quarter=LAST, now_utc=NOW)
    assert result.status == "refused" and "SEC_USER_AGENT is not set" in result.errors[0]
    assert _files(base_path) == []
    # A plan needs none: it asks nothing.
    planned = service.build(first_quarter=FIRST, last_quarter=LAST, now_utc=NOW, plan_only=True)
    assert planned.status == "planned"


# --------------------------------------------------------------------- a build


def test_a_build_writes_one_file_and_registers_it(db_session: Session, base_path: Path):
    result = _build(db_session, base_path)
    assert result.status == "created" and result.errors == []
    version_id = result.dataset_version_id
    assert version_id is not None and version_id.startswith("listed_companies_")
    assert len(_files(base_path)) == 1

    row = _row_of(db_session, version_id)
    assert (row.dataset_name, row.source) == ("listed_companies", LISTED_COMPANIES_SOURCE)
    assert (row.price_basis, row.interval) == (PriceBasis.RAW, BarInterval.ONE_DAY)
    assert (row.validation_status, row.symbol_coverage) == ("validated", 2)
    assert (row.date_coverage_start, row.date_coverage_end) == (
        date(2018, 2, 23),
        date(2018, 5, 10),
    )
    metadata = row.metadata_json
    assert metadata["dataset_lifecycle"] == LISTED_COMPANIES_LIFECYCLE
    assert metadata["content_hash"] == result.content_hash and metadata["rows"] == 3
    assert (metadata["first_quarter"], metadata["last_quarter"]) == (FIRST, LAST)
    assert metadata["holdout_start"] == HOLDOUT_START.isoformat()
    assert metadata["rule"]["forms"] == ["10-K", "10-KT", "10-Q", "10-QT", "20-F", "40-F"]
    assert metadata["registry_stand_ins"] == ["price_basis", "interval"]
    assert metadata["report"]["rows"] == 3 and "source_versions" not in metadata
    assert (row.source_manifest["first_quarter"], row.source_manifest["last_quarter"]) == (
        FIRST,
        LAST,
    )
    service = ListedCompaniesService(db_session, base_path=base_path)
    assert service.latest_build() == (version_id, result.content_hash)


def test_the_file_holds_a_row_a_ticker_and_a_company(db_session: Session, base_path: Path):
    result = _build(db_session, base_path)
    assert result.dataset_version_id is not None
    table = ParquetListedCompaniesRepository(base_path=base_path).read_table(
        result.dataset_version_id
    )
    assert table.column_names == COLUMNS
    assert table.to_pylist() == [
        {
            "symbol": "AAA",
            "cik": 1,
            "first_filed": date(2018, 2, 23),
            "last_filed": date(2018, 5, 3),
            "filings": 2,
            "company_first_filed": date(2018, 2, 23),
            "company_last_filed": date(2018, 5, 3),
            "name": "AAA CO",
            "sic": "2834",
            "size_class": "1-LAF",
        },
        {
            "symbol": "BBB",
            "cik": 2,
            "first_filed": date(2018, 3, 1),
            "last_filed": date(2018, 3, 1),
            "filings": 1,
            "company_first_filed": date(2018, 3, 1),
            "company_last_filed": date(2018, 3, 1),
            "name": "BBB CO",
            "sic": "2834",
            "size_class": "5-SML",
        },
        {
            "symbol": "BBB",
            "cik": 5,
            "first_filed": date(2018, 5, 10),
            "last_filed": date(2018, 5, 10),
            "filings": 1,
            "company_first_filed": date(2018, 5, 10),
            "company_last_filed": date(2018, 5, 10),
            "name": "BBB FINANCE CO",
            "sic": "2834",
            "size_class": None,
        },
    ]


def test_the_report_says_what_was_counted_and_grades_it_against_the_index(
    db_session: Session, base_path: Path
):
    report = _build(db_session, base_path).report
    assert report is not None
    assert [quarter.model_dump() for quarter in report.quarters] == [
        {"quarter": "2018q1", "filings": 4, "reports": 3, "named": 2, "kept": 2, "companies": 2},
        {"quarter": "2018q2", "filings": 2, "reports": 2, "named": 2, "kept": 2, "companies": 2},
    ]
    assert (report.rows, report.tickers, report.companies) == (3, 2, 3)
    assert (report.first_filed, report.last_filed) == (date(2018, 2, 23), date(2018, 5, 10))
    assert report.tickers_of_two_companies == 1
    assert report.tickers_of_two_companies_named == ["BBB"]
    assert report.companies_with_two_tickers == 0 and report.dropped_in_the_holdout == 0
    assert report.by_size_class == {"1-LAF": 1, "5-SML": 1, "not given": 1}
    # Three members with a plain ticker, two of them named; the day is inside the list's.
    assert report.graded_against == "test500"
    (year,) = report.by_year
    assert (year.year, year.day, year.members, year.named) == (2018, date(2018, 5, 10), 3, 2)
    assert year.named_in_the_year == 2
    assert year.not_named == ["CCC"]


def test_with_no_index_handed_in_the_list_is_graded_against_the_sp500(
    db_session: Session, base_path: Path
):
    result = ListedCompaniesService(db_session, base_path=base_path, source=_Sec()).build(
        first_quarter=FIRST, last_quarter=LAST, now_utc=NOW
    )
    assert result.report is not None and result.report.graded_against == "sp500"
    (year,) = result.report.by_year
    assert year.members > 400 and year.named < year.members


def test_the_same_list_again_writes_nothing_and_another_report_is_a_new_version(
    db_session: Session, base_path: Path
):
    first = _build(db_session, base_path)
    again = _build(db_session, base_path)
    assert again.status == "up_to_date" and again.dataset_version_id == first.dataset_version_id
    assert again.content_hash == first.content_hash and len(_files(base_path)) == 1

    more = _texts()
    more["2018q2"] += _row("a-7", 2, "BBB CO", "10-Q", "20180511", "bbb-2018q1.xml") + "\n"
    changed = _build(db_session, base_path, _Sec(more))
    assert changed.status == "created" and changed.content_hash != first.content_hash
    assert changed.dataset_version_id != first.dataset_version_id and len(_files(base_path)) == 2


def test_the_content_hash_covers_every_value_and_not_the_order():
    frame = pd.DataFrame(
        {
            "symbol": ["AAA", "BBB", "BBB"],
            "cik": [1, 2, 5],
            "first_filed": [date(2018, 2, 23), date(2018, 3, 1), date(2018, 5, 10)],
            "last_filed": [date(2018, 5, 3), date(2018, 3, 1), date(2018, 5, 10)],
            "filings": [2, 1, 1],
            "company_first_filed": [date(2017, 2, 24), date(2018, 3, 1), date(2018, 5, 10)],
            "company_last_filed": [date(2019, 2, 22), date(2018, 3, 1), date(2018, 5, 10)],
            "name": ["AAA CO", "BBB CO", "BBB FINANCE CO"],
            "sic": pd.Series(["2834", "2834", None], dtype=object),
            "size_class": pd.Series(["1-LAF", "5-SML", None], dtype=object),
        }
    )
    base = listed_companies_content_hash(listed_companies_table(frame))
    shuffled = frame.iloc[[2, 0, 1]].reset_index(drop=True)
    assert listed_companies_content_hash(listed_companies_table(shuffled)) == base
    other: dict[str, Any] = {
        "symbol": "AAB",
        "cik": 7,
        "first_filed": date(2018, 2, 22),
        "last_filed": date(2018, 5, 4),
        "filings": 3,
        "company_first_filed": date(2017, 2, 23),
        "company_last_filed": date(2019, 2, 25),
        "name": "AAA COMPANY",
        "sic": "2835",
        "size_class": "2-ACC",
    }
    assert set(other) == set(frame.columns) == set(COLUMNS)
    for column, value in other.items():
        changed = frame.copy()
        changed.at[0, column] = value
        assert listed_companies_content_hash(listed_companies_table(changed)) != base, column
    # A value taken away is a change, and so is one that moves to the row after it.
    for column in ("sic", "size_class"):
        gone = frame.copy()
        gone.at[0, column] = None
        assert listed_companies_content_hash(listed_companies_table(gone)) != base, column
    moved = frame.copy()
    moved["sic"] = pd.Series(["2834", None, "2834"], dtype=object)
    assert listed_companies_content_hash(listed_companies_table(moved)) != base


# --------------------------------------------------------------------- refusals


@pytest.mark.parametrize(
    ("first", "last", "why"),
    [
        ("2018Q1", "2018q2", "a quarter is written like 2018q1"),
        ("2018q1", "next", "a quarter is written like 2018q1"),
        ("2018q3", "2018q2", "is before the first"),
    ],
)
def test_quarters_that_cannot_be_read_are_refused_before_any_request(
    db_session: Session, base_path: Path, first: str, last: str, why: str
):
    sec = _Sec()
    result = _build(db_session, base_path, sec, first=first, last=last)
    assert result.status == "refused" and why in result.errors[0]
    assert (result.first_quarter, result.last_quarter) == (first, last)
    assert sec.asked == [] and _files(base_path) == []


def test_a_last_quarter_that_starts_in_the_holdout_is_refused_before_any_request(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # Fixed here, so the test says the same when the holdout moves.
    monkeypatch.setattr(module, "HOLDOUT_START", date(2026, 5, 18))
    for last in ("2026q3", "2027q1"):
        sec = _Sec()
        result = _build(db_session, base_path, sec, first="2026q1", last=last)
        assert result.status == "refused"
        assert "nothing from 2026-05-18 on (the holdout) is read" in result.errors[0]
        assert sec.asked == [] and _files(base_path) == []
    # A plan of them is refused the same way.
    planned = _build(db_session, base_path, first="2026q1", last="2026q3", plan_only=True)
    assert planned.status == "refused"


def test_a_quarter_the_holdout_starts_in_is_read_up_to_the_holdout(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(module, "HOLDOUT_START", date(2026, 5, 18))
    texts = {
        "2026q2": _list(
            _row("a-1", 1, "AAA CO", "10-Q", "20260515", "aaa-2026.xml"),
            _row("a-2", 2, "BBB CO", "10-Q", "20260518", "bbb-2026.xml"),
            _row("a-3", 1, "AAA CO", "10-Q/A", "20260620", "aaa-2026a.xml"),
        )
    }
    result = _build(db_session, base_path, _Sec(texts), first="2026q2", last="2026q2")
    assert result.status == "created" and result.report is not None
    assert result.report.dropped_in_the_holdout == 2 and result.report.rows == 1
    assert result.report.last_filed == date(2026, 5, 15)
    assert result.dataset_version_id is not None
    row = _row_of(db_session, result.dataset_version_id)
    assert row.date_coverage_end == date(2026, 5, 15)
    assert row.metadata_json["holdout_start"] == "2026-05-18"


def test_a_refusal_by_the_sec_stops_the_build_and_writes_nothing(
    db_session: Session, base_path: Path
):
    sec = _Sec(refuses="2018q1")
    result = _build(db_session, base_path, sec)
    assert result.status == "refused" and "the SEC refused quarter 2018q1" in result.errors[0]
    # Stopped there: the quarter after it was not asked for, and no part of a table kept.
    assert sec.asked == ["2018q1"] and _files(base_path) == []
    assert ListedCompaniesService(db_session, base_path=base_path).latest_build() is None


def test_a_quarter_whose_list_is_not_what_it_was_is_refused_and_named(
    db_session: Session, base_path: Path
):
    texts = _texts()
    texts["2018q2"] = "something\telse\n1\t2\n"
    result = _build(db_session, base_path, _Sec(texts))
    assert result.status == "refused" and result.requests == 2
    assert result.errors[0].startswith("2018q2: the quarter's list lacks column(s)")
    assert _files(base_path) == []


def test_quarters_with_no_named_report_are_refused(db_session: Session, base_path: Path):
    texts = {
        "2018q1": _list(_row("a-1", 3, "NOT LISTED YET CO", "S-1", "20180305", "nly-s1.xml")),
        "2018q2": _list(),
    }
    result = _build(db_session, base_path, _Sec(texts))
    assert result.status == "refused" and "no company was read" in result.errors[0]
    assert _files(base_path) == []


def test_a_build_that_cannot_be_registered_leaves_no_file(
    db_session: Session, base_path: Path, monkeypatch: pytest.MonkeyPatch
):
    class _Refuses:
        def __init__(self, session: Session) -> None:
            pass

        def register(self, version: Any) -> None:
            raise RuntimeError("the registry said no")

    monkeypatch.setattr(module, "DatasetRegistrationService", _Refuses)
    with pytest.raises(RuntimeError, match="the registry said no"):
        _build(db_session, base_path)
    assert _files(base_path) == []


def test_a_worker_reset_keeps_a_list_of_companies():
    """Some gigabytes are read from a public service to make one, and what is built on
    the list names it by version id."""
    assert LISTED_COMPANIES_LIFECYCLE in BUILT_RESEARCH_LIFECYCLES


# --------------------------------------------------------------------- loading


def test_a_built_list_is_loaded_with_the_quarters_it_was_read_from(
    db_session: Session, base_path: Path
):
    built = _build(db_session, base_path)
    assert built.dataset_version_id is not None
    loaded = load_listed_companies(db_session, built.dataset_version_id, base_path=base_path)
    assert loaded.dataset_version_id == built.dataset_version_id
    assert loaded.content_hash == built.content_hash
    assert (loaded.first_quarter, loaded.last_quarter) == (FIRST, LAST)
    frame = loaded.frame
    assert list(frame.columns) == COLUMNS
    assert listed_companies_content_hash(listed_companies_table(frame)) == built.content_hash
    assert frame[frame["symbol"] == "BBB"]["cik"].tolist() == [2, 5]
    assert frame[frame["symbol"] == "AAA"]["last_filed"].tolist() == [date(2018, 5, 3)]


def test_a_version_that_is_not_registered_or_not_a_list_of_companies_is_refused(
    db_session: Session, base_path: Path
):
    with pytest.raises(ListedCompaniesLoadError, match="is not registered"):
        load_listed_companies(db_session, "listed_companies_nope", base_path=base_path)
    # Another dataset's version id where the list's is asked for.
    version_id = _build(db_session, base_path).dataset_version_id
    assert version_id is not None
    row = _row_of(db_session, version_id)
    whole = dict(row.metadata_json)
    row.metadata_json = {**whole, "dataset_lifecycle": "earnings_dates"}
    flag_modified(row, "metadata_json")
    db_session.flush()
    with pytest.raises(ListedCompaniesLoadError, match=r"not a\s+list of companies"):
        load_listed_companies(db_session, version_id, base_path=base_path)


def test_a_list_not_validated_or_without_its_quarters_is_refused(
    db_session: Session, base_path: Path
):
    version_id = _build(db_session, base_path).dataset_version_id
    assert version_id is not None
    row = _row_of(db_session, version_id)
    row.validation_status = "pending"
    db_session.flush()
    with pytest.raises(ListedCompaniesLoadError, match="'pending', not validated"):
        load_listed_companies(db_session, version_id, base_path=base_path)
    row.validation_status = "validated"
    whole = dict(row.metadata_json)
    for key in ("content_hash", "first_quarter", "last_quarter"):
        row.metadata_json = {k: v for k, v in whole.items() if k != key}
        flag_modified(row, "metadata_json")
        db_session.flush()
        with pytest.raises(ListedCompaniesLoadError, match="without its content hash"):
            load_listed_companies(db_session, version_id, base_path=base_path)


def test_a_list_whose_file_was_changed_or_removed_is_refused(db_session: Session, base_path: Path):
    version_id = _build(db_session, base_path).dataset_version_id
    assert version_id is not None
    root = ParquetListedCompaniesRepository(base_path=base_path).version_root(version_id)
    (path,) = list(root.rglob("*.parquet"))
    table = pq.read_table(path)
    ciks = table["cik"].to_pylist()
    ciks[0] = 99
    index = table.schema.get_field_index("cik")
    changed = table.set_column(index, "cik", pa.array(ciks, type=table.schema[index].type))
    pq.write_table(changed, path)
    with pytest.raises(ListedCompaniesLoadError, match="does not match its registration"):
        load_listed_companies(db_session, version_id, base_path=base_path)

    pq.write_table(table.drop_columns(["cik"]), path)
    with pytest.raises(ListedCompaniesLoadError, match=r"lacks column\(s\) \['cik'\]"):
        load_listed_companies(db_session, version_id, base_path=base_path)

    path.unlink()
    with pytest.raises(ListedCompaniesLoadError, match="has no file under"):
        load_listed_companies(db_session, version_id, base_path=base_path)
