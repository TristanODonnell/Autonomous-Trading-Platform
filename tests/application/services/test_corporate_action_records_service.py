"""The pull of the corporate-action records. Its securities are the five of the
securities tests' second world (their window: 2016-01-04 to 2019-12-31, 48 months). A
stand-in answers for the provider the way the provider does: a stretch returns the
records *processed* in it, whatever their own day. No request leaves a test, and every
value of a record is made up."""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pyarrow as pa
import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services import (
    corporate_action_records_service as module,
)
from autonomous_trading_platform.application.services.corporate_action_records_service import (
    WAITS_SECONDS,
    CorporateActionRecordsService,
    RecordsNotAnswered,
    corporate_action_records_content_hash,
    records_table,
)
from autonomous_trading_platform.application.services.worker_state_reset_service import (
    BUILT_RESEARCH_LIFECYCLES,
)
from autonomous_trading_platform.contracts.runtime.corporate_action_records import (
    CORPORATE_ACTION_RECORDS_LIFECYCLE,
    CORPORATE_ACTION_RECORDS_SOURCE,
)
from autonomous_trading_platform.ingestion.corporate_actions.clients import (
    alpaca_corporate_action_client as client,
)
from autonomous_trading_platform.ingestion.corporate_actions.services.corporate_action_records import (
    RecordRow,
    read_item,
)
from autonomous_trading_platform.storage.parquet.datasets import CORPORATE_ACTION_RECORDS_DATASET
from autonomous_trading_platform.storage.parquet.repositories.parquet_corporate_action_records_repository import (
    ParquetCorporateActionRecordsRepository,
)
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.parquet.writer import write_table
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from tests.application.services import test_securities_service as world

NOW = world.NOW
START, END = world.START, world.END


def _dividend(record_id: str, symbol: str, ex_date: str, processed: str, rate: float) -> dict:
    return {
        "id": record_id,
        "symbol": symbol,
        "ex_date": ex_date,
        "process_date": processed,
        "rate": rate,
        "special": False,
    }


def _items() -> dict[str, list[dict[str, Any]]]:
    """What the stand-in provider holds. Beside each: where the pull should leave it."""
    return {
        "cash_dividends": [
            # Processed on its ex-date, as the old records are: kept.
            _dividend("d-1", "AAA", "2019-03-14", "2019-03-14", 0.52),
            # Processed in the month after its ex-date, as the newer ones are: kept, by
            # its day.
            _dividend("d-2", "AAA", "2019-05-28", "2019-06-12", 0.52),
            # Its day is before the window's first: dropped.
            _dividend("d-3", "PPP", "2015-12-30", "2016-01-05", 0.1),
            # Its day is in the window, but it was processed after the window's last
            # day: a pull that asks no further never sees it.
            _dividend("d-4", "SSS", "2019-12-27", "2020-01-10", 0.3),
            # Its day is after the window's last: dropped whenever it comes back.
            _dividend("d-5", "QQQ", "2020-01-08", "2020-01-20", 0.2),
            # No id: not a row.
            {"symbol": "AAA", "ex_date": "2018-02-01", "process_date": "2018-02-02", "rate": 1.0},
        ],
        "reverse_splits": [
            {
                "id": "s-1",
                "symbol": "BBB",
                "ex_date": "2017-08-01",
                "process_date": "2017-08-01",
                "old_rate": 10,
                "new_rate": 1,
            }
        ],
        "name_changes": [
            {"id": "n-1", "old_symbol": "OLD", "new_symbol": "NEW", "process_date": "2019-11-06"}
        ],
        # A kind the platform's own reader of records has no name for.
        "worthless_removals": [{"id": "w-1", "symbol": "DDD", "process_date": "2018-06-04"}],
    }


class _Provider:
    """Answers a stretch with the records processed in it, and counts what it was asked.
    ``unanswered`` says how many times the stretch that starts on a day is refused first.
    """

    def __init__(
        self,
        items: dict[str, list[dict[str, Any]]] | None = None,
        unanswered: dict[date, int] | None = None,
    ) -> None:
        self.items = _items() if items is None else items
        self.unanswered = dict(unanswered or {})
        self.asked: list[tuple[date, date]] = []

    def fetch(self, *, start: date, end: date) -> dict[str, list[dict[str, Any]]]:
        self.asked.append((start, end))
        if self.unanswered.get(start, 0) > 0:
            self.unanswered[start] -= 1
            raise RecordsNotAnswered("status 429")
        return {
            kind: [
                item for item in items if start <= date.fromisoformat(item["process_date"]) <= end
            ]
            for kind, items in self.items.items()
        }


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def securities(db_session: Session, base_path: Path) -> str:
    """The second world's securities, on disk and registered: their version id."""
    lookups = world._lookups(
        db_session,
        base_path,
        sec=world._Sec(rows=world.ROWS_2019, today=world.TODAY_2019),
        answers=world._answers_2019(),
        quarters=("2019q2", "2019q4"),
    )
    built = world._build(db_session, base_path, lookups)
    assert built.status == "created" and built.dataset_version_id is not None, built.errors
    return str(built.dataset_version_id)


def _build(
    session: Session, base_path: Path, securities: str, provider: Any = None, **options: Any
):
    plan_only = options.pop("plan_only", False)
    waits: list[float] = options.pop("waits", [])
    return CorporateActionRecordsService(
        session,
        base_path=base_path,
        source=_Provider() if provider is None else provider,
        sleep=waits.append,
        **options,
    ).build(securities=securities, now_utc=NOW, plan_only=plan_only)


def _registered(session: Session) -> list[DatasetVersions]:
    rows = session.query(DatasetVersions).filter(
        DatasetVersions.dataset_name == CORPORATE_ACTION_RECORDS_DATASET.dataset_key
    )
    return list(rows)


def _stored(base_path: Path, version_id: str) -> list[dict[str, Any]]:
    table = ParquetCorporateActionRecordsRepository(base_path=base_path).read_table(version_id)
    rows: list[dict[str, Any]] = table.to_pylist()
    return rows


def _nothing_on_disk(base_path: Path) -> bool:
    root = base_path / "corporate_action_records"
    return not root.exists() or not any(root.rglob("*.parquet"))


# ------------------------------------------------------------------ what a pull stores


def test_every_record_of_the_window_is_stored_once_by_its_own_day(
    db_session: Session, base_path: Path, securities: str
) -> None:
    provider = _Provider()

    result = _build(db_session, base_path, securities, provider)

    assert result.status == "created" and result.dataset_version_id is not None, result.errors
    rows = _stored(base_path, result.dataset_version_id)
    assert [(row["day"], row["kind"], row["record_id"]) for row in rows] == [
        (date(2017, 8, 1), "reverse_splits", "s-1"),
        (date(2018, 6, 4), "worthless_removals", "w-1"),
        (date(2019, 3, 14), "cash_dividends", "d-1"),
        (date(2019, 5, 28), "cash_dividends", "d-2"),
        (date(2019, 11, 6), "name_changes", "n-1"),
    ]
    # Every month of the window was asked for once, and none after its last day.
    assert len(provider.asked) == 48
    assert provider.asked[0] == (START, date(2016, 1, 31))
    assert provider.asked[-1] == (date(2019, 12, 1), END)


def test_a_stored_row_holds_the_values_read_and_the_whole_item(
    db_session: Session, base_path: Path, securities: str
) -> None:
    result = _build(db_session, base_path, securities)

    rows = {row["record_id"]: row for row in _stored(base_path, result.dataset_version_id)}
    late = rows["d-2"]
    assert (late["symbol"], late["cash"], late["special"]) == ("AAA", 0.52, False)
    assert (late["day_field"], late["process_date"]) == ("ex_date", date(2019, 6, 12))
    assert json.loads(late["raw"]) == _items()["cash_dividends"][1]
    assert (rows["s-1"]["old_rate"], rows["s-1"]["new_rate"], rows["s-1"]["cash"]) == (10, 1, None)
    assert (rows["n-1"]["symbol"], rows["n-1"]["new_symbol"]) == ("OLD", "NEW")
    assert rows["n-1"]["day_field"] == "process_date"
    assert json.loads(rows["w-1"]["raw"]) == _items()["worthless_removals"][0]


def test_the_report_counts_what_came_back_and_what_was_left_out(
    db_session: Session, base_path: Path, securities: str
) -> None:
    result = _build(db_session, base_path, securities)

    report = result.report
    assert report is not None
    assert (report.months_asked, report.asks_repeated) == (48, 0)
    # d-4 and d-5 were processed after the window's last day and never came back.
    assert report.records_returned == 7
    assert (report.not_read, report.repeated) == (1, 0)
    assert (report.before_window, report.after_window) == (1, 0)
    assert report.rows == 5
    assert report.by_kind == {
        "cash_dividends": 2,
        "name_changes": 1,
        "reverse_splits": 1,
        "worthless_removals": 1,
    }
    assert report.kinds_not_named == ["worthless_removals"]
    # d-2: its day is in May, and June's stretch returned it.
    assert report.day_before_its_ask == 1
    assert report.tickers == 4
    assert (report.first_record_day, report.last_record_day) == (
        date(2017, 8, 1),
        date(2019, 11, 6),
    )
    assert (result.first_day, result.last_day, result.months) == (START, END, 48)
    assert (result.days_after, result.asked_through) == (0, END)


def test_a_record_that_comes_back_twice_is_stored_once(
    db_session: Session, base_path: Path, securities: str
) -> None:
    class _Same:
        def fetch(self, *, start: date, end: date) -> dict[str, list[dict[str, Any]]]:
            return {"cash_dividends": [_dividend("d-1", "AAA", "2019-03-14", "2019-03-14", 0.5)]}

    result = _build(db_session, base_path, securities, _Same())

    assert result.status == "created" and result.report is not None
    assert (result.report.rows, result.report.records_returned) == (1, 48)
    assert result.report.repeated == 47


# ------------------------------------------------------------------ the window's end


def test_asking_days_past_the_last_day_brings_back_what_was_processed_late(
    db_session: Session, base_path: Path, securities: str
) -> None:
    provider = _Provider()

    result = _build(db_session, base_path, securities, provider, days_after=30)

    assert result.status == "created" and result.report is not None
    assert (result.days_after, result.asked_through, result.months) == (30, date(2020, 1, 30), 49)
    assert provider.asked[-1] == (date(2020, 1, 1), date(2020, 1, 30))
    rows = _stored(base_path, result.dataset_version_id)
    # d-4 (its day in the window, processed after it) is stored; d-5 (its day after the
    # window) came back too and was dropped.
    assert [row["record_id"] for row in rows if row["day"] > date(2019, 12, 1)] == ["d-4"]
    assert max(row["day"] for row in rows) <= END
    assert (result.report.rows, result.report.after_window) == (6, 1)


def test_no_record_of_a_day_in_the_holdout_is_stored_however_far_is_asked(
    db_session: Session, base_path: Path, securities: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The holdout starts the day after the window ends: the days asked past the end are
    # all in it.
    holdout = END + timedelta(days=1)
    monkeypatch.setattr(module, "HOLDOUT_START", holdout)

    result = _build(db_session, base_path, securities, days_after=30)

    assert result.status == "created", result.errors
    rows = _stored(base_path, result.dataset_version_id)
    assert all(row["day"] < holdout for row in rows)
    assert _registered(db_session)[0].metadata_json["holdout_start"] == holdout.isoformat()


def test_securities_that_reach_the_holdout_are_refused_before_anything_is_asked(
    db_session: Session, base_path: Path, securities: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "HOLDOUT_START", END)
    provider = _Provider()

    result = _build(db_session, base_path, securities, provider)

    assert result.status == "refused" and "the holdout" in result.errors[0]
    assert provider.asked == [] and _registered(db_session) == []


def test_a_count_of_days_below_zero_is_not_a_count(db_session: Session, base_path: Path) -> None:
    with pytest.raises(ValueError, match="cannot be negative"):
        CorporateActionRecordsService(db_session, base_path=base_path, days_after=-1)


# ------------------------------------------------------------------ plan, again, refused


def test_a_plan_counts_the_months_and_asks_nothing(
    db_session: Session, base_path: Path, securities: str
) -> None:
    provider = _Provider()

    result = _build(db_session, base_path, securities, provider, plan_only=True)

    assert result.status == "planned" and result.dataset_version_id is None
    assert (result.first_day, result.last_day, result.months) == (START, END, 48)
    assert result.report is None and result.content_hash is None
    assert provider.asked == [] and _registered(db_session) == []
    assert _nothing_on_disk(base_path)


def test_a_second_pull_of_the_same_records_writes_nothing(
    db_session: Session, base_path: Path, securities: str
) -> None:
    first = _build(db_session, base_path, securities)

    second = _build(db_session, base_path, securities)

    assert second.status == "up_to_date"
    assert second.dataset_version_id == first.dataset_version_id
    assert second.content_hash == first.content_hash
    assert len(_registered(db_session)) == 1


def test_a_record_the_provider_amended_makes_a_new_version(
    db_session: Session, base_path: Path, securities: str
) -> None:
    first = _build(db_session, base_path, securities)
    amended = _items()
    amended["cash_dividends"][0]["rate"] = 0.53

    second = _build(db_session, base_path, securities, _Provider(amended))

    assert second.status == "created"
    assert second.dataset_version_id != first.dataset_version_id
    assert second.content_hash != first.content_hash
    assert len(_registered(db_session)) == 2


def test_what_is_not_a_registered_securities_version_is_refused(
    db_session: Session, base_path: Path
) -> None:
    provider = _Provider()

    result = _build(db_session, base_path, "securities_never_built", provider)

    assert result.status == "refused" and result.errors
    assert provider.asked == []


def test_a_window_no_record_came_back_for_is_not_a_version(
    db_session: Session, base_path: Path, securities: str
) -> None:
    result = _build(db_session, base_path, securities, _Provider(items={}))

    assert result.status == "refused" and "no record came back" in result.errors[0]
    assert _registered(db_session) == [] and _nothing_on_disk(base_path)


# ------------------------------------------------------------------ a request not answered


def test_a_request_not_answered_is_made_again_after_a_wait(
    db_session: Session, base_path: Path, securities: str
) -> None:
    march = date(2016, 3, 1)
    provider = _Provider(unanswered={march: 2})
    waits: list[float] = []

    result = _build(db_session, base_path, securities, provider, waits=waits)

    assert result.status == "created" and result.report is not None
    assert waits == list(WAITS_SECONDS[:2])
    assert (result.report.asks_repeated, result.report.months_asked) == (2, 48)
    assert [start for start, _ in provider.asked].count(march) == 3
    assert result.report.rows == 5


def test_a_month_never_answered_stops_the_pull_and_nothing_is_written(
    db_session: Session, base_path: Path, securities: str
) -> None:
    march = date(2016, 3, 1)
    provider = _Provider(unanswered={march: 99})
    waits: list[float] = []

    result = _build(db_session, base_path, securities, provider, waits=waits)

    assert result.status == "failed" and result.dataset_version_id is None
    assert "2016-03-01 to 2016-03-31: not answered after 4 tries (status 429)" in result.errors[0]
    assert waits == list(WAITS_SECONDS)
    # January and February were answered; nothing after March was asked for.
    assert result.report is not None and result.report.months_asked == 2
    assert max(start for start, _ in provider.asked) == march
    assert _registered(db_session) == [] and _nothing_on_disk(base_path)


# ------------------------------------------------------------------ the registry


def test_the_version_is_registered_with_what_it_is_made_of(
    db_session: Session, base_path: Path, securities: str
) -> None:
    result = _build(db_session, base_path, securities, days_after=30)

    (row,) = _registered(db_session)
    assert row.dataset_version_id == result.dataset_version_id
    assert (row.source, row.validation_status) == (CORPORATE_ACTION_RECORDS_SOURCE, "validated")
    assert row.schema_version == CORPORATE_ACTION_RECORDS_DATASET.schema_version
    assert (row.date_coverage_start, row.date_coverage_end) == (
        date(2017, 8, 1),
        date(2019, 12, 27),
    )
    assert row.symbol_coverage == 5
    metadata = row.metadata_json
    assert metadata["dataset_lifecycle"] == CORPORATE_ACTION_RECORDS_LIFECYCLE
    assert metadata["securities"] == securities
    assert metadata["content_hash"] == result.content_hash
    assert (metadata["first_day"], metadata["last_day"]) == ("2016-01-04", "2019-12-31")
    assert (metadata["days_after"], metadata["asked_through"]) == (30, "2020-01-30")
    assert metadata["rows"] == 6 and metadata["report"]["after_window"] == 1
    assert metadata["registry_stand_ins"] == ["price_basis", "interval"]
    # A worker reset keeps the version: hundreds of requests, and a record can be amended.
    assert CORPORATE_ACTION_RECORDS_LIFECYCLE in BUILT_RESEARCH_LIFECYCLES


def test_what_does_not_read_back_as_pulled_is_not_registered(
    db_session: Session, base_path: Path, securities: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = ParquetCorporateActionRecordsRepository.read_table

    def one_row_short(self: ParquetCorporateActionRecordsRepository, version: str) -> pa.Table:
        return read(self, version).slice(1)

    monkeypatch.setattr(ParquetCorporateActionRecordsRepository, "read_table", one_row_short)

    with pytest.raises(ValueError, match="does not read back"):
        _build(db_session, base_path, securities)

    assert _registered(db_session) == [] and _nothing_on_disk(base_path)


# ------------------------------------------------------------------ the table and its order


def _rows(count: int) -> list[RecordRow]:
    """``count`` made-up dividends, a few a day, under a few hundred tickers."""
    first = date(2016, 1, 4)
    rows = []
    for at in range(count):
        day = first + timedelta(days=at // 60)
        row = read_item(
            "cash_dividends",
            _dividend(f"id-{at:07d}", f"T{at % 300}", day.isoformat(), day.isoformat(), 0.25),
        )
        assert row is not None
        rows.append(row)
    return rows


def test_the_content_hash_is_of_the_records_whatever_order_the_rows_are_in() -> None:
    rows = _rows(50)
    turned = list(reversed(rows))
    table = records_table(rows)

    assert corporate_action_records_content_hash(table) == corporate_action_records_content_hash(
        pa.Table.from_pylist([row._asdict() for row in turned], schema=table.schema)
    )
    for changed in (
        rows[7]._replace(cash=0.26),
        rows[7]._replace(symbol=None),
        rows[7]._replace(raw=rows[7].raw.replace("0.25", "0.26")),
        rows[7]._replace(day=rows[7].day + timedelta(days=1)),
    ):
        other = records_table([*rows[:7], changed, *rows[8:]])
        assert corporate_action_records_content_hash(other) != (
            corporate_action_records_content_hash(table)
        )
    assert corporate_action_records_content_hash(records_table(rows[:-1])) != (
        corporate_action_records_content_hash(table)
    )


def test_a_file_whose_rows_lie_out_of_order_reads_back_in_day_order(base_path: Path) -> None:
    rows = _rows(40)
    shuffled = list(rows)
    random.Random(7).shuffle(shuffled)
    table = records_table(rows)
    out_of_order = pa.Table.from_pylist([row._asdict() for row in shuffled], schema=table.schema)
    version = generate_dataset_version(CORPORATE_ACTION_RECORDS_DATASET.dataset_key)
    write_table(out_of_order, CORPORATE_ACTION_RECORDS_DATASET, base_path, version)

    read = ParquetCorporateActionRecordsRepository(base_path=base_path).read_table(version)

    assert read.equals(table)


def test_records_of_a_real_size_read_back_in_the_order_pulled(base_path: Path) -> None:
    # The writer lays a table of this size down in several batches, and on several
    # threads not always in their order: found on the security ranks, 2026-12-04.
    table = records_table(_rows(150_000))
    version = generate_dataset_version(CORPORATE_ACTION_RECORDS_DATASET.dataset_key)
    write_table(table, CORPORATE_ACTION_RECORDS_DATASET, base_path, version)

    read = ParquetCorporateActionRecordsRepository(base_path=base_path).read_table(version)

    assert read.equals(table)
    assert corporate_action_records_content_hash(read) == (
        corporate_action_records_content_hash(table)
    )


def test_a_version_with_no_file_is_not_read(base_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="has no file"):
        ParquetCorporateActionRecordsRepository(base_path=base_path).read_table("never_written")


# ------------------------------------------------------------------ the provider's own client


def test_the_provider_is_asked_by_date_alone_through_the_platforms_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def fetch(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        return {"corporate_actions": {"cash_dividends": [{"id": "d-1"}]}, "next_page_token": None}

    monkeypatch.setattr(client, "fetch_corporate_actions", fetch)

    answer = module._ProviderRecords().fetch(start=date(2019, 3, 1), end=date(2019, 3, 31))

    # No ticker and no kind is named: every record of the stretch.
    assert calls == [{"start": "2019-03-01", "end": "2019-03-31"}]
    assert answer == {"cash_dividends": [{"id": "d-1"}]}


@pytest.mark.parametrize(
    ("raised", "said"),
    [
        (
            httpx.HTTPStatusError(
                "429 for url https://provider.example/v1/x?start=2019-03-01",
                request=httpx.Request("GET", "https://provider.example/v1/x"),
                response=httpx.Response(429),
            ),
            "status 429",
        ),
        (httpx.ConnectTimeout("timed out reaching https://provider.example"), "ConnectTimeout"),
    ],
)
def test_a_request_that_fails_says_why_and_nothing_of_the_request(
    monkeypatch: pytest.MonkeyPatch, raised: Exception, said: str
) -> None:
    def fetch(**kwargs: Any) -> dict[str, Any]:
        raise raised

    monkeypatch.setattr(client, "fetch_corporate_actions", fetch)

    with pytest.raises(RecordsNotAnswered) as caught:
        module._ProviderRecords().fetch(start=date(2019, 3, 1), end=date(2019, 3, 31))

    assert str(caught.value) == said
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
