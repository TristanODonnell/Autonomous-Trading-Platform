"""Pull the provider's corporate-action records of a securities version's window, as one
versioned dataset (the wider bench; moved up from piece 3 by the user, 2026-12-04).

Why the records are wanted: asked for adjusted prices under a ticker, the provider
restates them for every dividend filed under those letters, whichever company held them.
A record says what was paid on which day, and a dividend's cash over a security's own
close of the day before is that security's step when the dividend is its own. So the
records tell a security's own steps from another's, and they are also where the dividend
dates of the wider bench are read (research plan, "the design look of the dividend
records").

How the records are asked for:

- **By date, with no ticker named.** A company's dividends are filed under the letters it
  had on the day, and no list here knows every ticker a company used. Asked by date,
  nothing has to be known: a heavy month is some thousands of records in a few requests,
  and the answer for a ticker is the same as when the ticker is named.
- **A month at a time, every kind of record**, from the window's first day. The window
  is the securities' own.
- **Kept by its own day, not by the month it came back in.** The provider matches a
  stretch by the day it *processed* a record, and since about 2020 it processes a
  dividend days to weeks after its ex-date. So a record comes back in a later month than
  its day's. Each is stored once, by its day (its ex-date; a merger's effective date; a
  change of name has neither and is kept by the day it was processed), and one whose day
  is outside the window is dropped and counted.
- **The end of the window is short of records unless more is asked for.** A dividend
  whose ex-date is in the window's last weeks was processed after the window's last day,
  and asking up to that day does not return it (measured: nearly every dividend of the
  last week, a quarter of those two to four weeks back). ``days_after`` asks that many
  days further. Whatever comes back with a day after the window's last is dropped before
  anything is stored and only counted. The default is none: nothing past the last day is
  asked for.
- **As it came.** The whole item is stored beside the few values read out of it. Records
  of tickers no security here ever used are stored too: whose a record is, is decided
  by what reads this dataset, not here.
- **All or nothing.** A request that is not answered is made again after a wait, a few
  times. If it is still not answered, nothing is written and the result says which
  month: the same command asks again from the start. The pull is some minutes long, so
  nothing is saved part-way.

**No record of a day in the holdout is stored.** A securities version that ends in it is
refused before any request.

The ``dataset_versions`` table requires a price basis and a bar interval. A table of
records has neither, so the row carries ``raw`` and one day as stand-ins and says so in
``metadata_json``.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import pyarrow as pa
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.securities_loader import (
    Securities,
    SecuritiesLoadError,
    load_securities,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.corporate_action_records import (
    CORPORATE_ACTION_RECORDS_LIFECYCLE,
    CORPORATE_ACTION_RECORDS_SOURCE,
    CorporateActionRecordsBuildResult,
    CorporateActionRecordsReport,
)
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.ingestion.corporate_actions.services.corporate_action_normalization_service import (
    ALPACA_LIST_KEY_TO_PROVIDER_TYPE,
)
from autonomous_trading_platform.ingestion.corporate_actions.services.corporate_action_records import (
    RecordRow,
    months,
    read_item,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.runtime.services.dataset_registration_service import (
    DatasetRegistrationService,
)
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import CORPORATE_ACTION_RECORDS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root
from autonomous_trading_platform.storage.parquet.repositories.parquet_corporate_action_records_repository import (
    ParquetCorporateActionRecordsRepository,
)
from autonomous_trading_platform.storage.parquet.schemas import CORPORATE_ACTION_RECORDS_SCHEMA
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.parquet.writer import write_table
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

logger = get_logger(__name__)

Progress = Callable[[str], None]
# One list of raw records per kind, as the provider returns them.
Records = Mapping[str, Sequence[Mapping[str, Any]]]

# The waits before a month is asked for again. After the last, the pull gives up. They
# grow so that a limit on requests a minute has passed before the last try.
WAITS_SECONDS = (5.0, 20.0, 60.0)
# Columns of ``dataset_versions`` that mean nothing for this dataset (module docstring).
REGISTRY_STAND_INS = ["price_basis", "interval"]
ASKED = (
    "every kind of record, a calendar month at a time, no ticker named; a record is kept "
    "by its day (its ex-date; else its effective date; else the day it was processed)"
)
# Rows the content hash reads at a time.
_HASH_ROWS = 20_000


class RecordsNotAnswered(RuntimeError):
    """One request was not answered. The text says why and holds nothing of the request."""


class CorporateActionRecordSource(Protocol):
    def fetch(self, *, start: date, end: date) -> Records: ...


class _ProviderRecords:
    """The provider's corporate-action records, through the platform's own client."""

    def fetch(self, *, start: date, end: date) -> Records:
        import httpx

        from autonomous_trading_platform.ingestion.corporate_actions.clients.alpaca_corporate_action_client import (
            fetch_corporate_actions,
        )

        # ``from None``: the client's error holds the request it made, and nothing of a
        # request belongs in a result or a log.
        try:
            fetched = fetch_corporate_actions(start=start.isoformat(), end=end.isoformat())
        except httpx.HTTPStatusError as exc:
            raise RecordsNotAnswered(f"status {exc.response.status_code}") from None
        except httpx.HTTPError as exc:
            raise RecordsNotAnswered(type(exc).__name__) from None
        records: Records = fetched.get("corporate_actions") or {}
        return records


class CorporateActionRecordsService:
    def __init__(
        self,
        session: Session,
        *,
        base_path: str | Path | None = None,
        days_after: int = 0,
        source: CorporateActionRecordSource | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if days_after < 0:
            raise ValueError(f"days_after is {days_after}: it counts days and cannot be negative")
        self._session = session
        self._base_path = Path(base_path) if base_path is not None else get_data_root()
        self._days_after = days_after
        self._source = source
        self._sleep = sleep
        self._repository = ParquetCorporateActionRecordsRepository(base_path=self._base_path)

    # ------------------------------------------------------------------ public

    def build(
        self,
        *,
        securities: str,
        now_utc: datetime,
        plan_only: bool = False,
        progress: Progress | None = None,
    ) -> CorporateActionRecordsBuildResult:
        """Pull the records of the window of ``securities`` (a dataset version id) and,
        unless ``plan_only``, write and register them.

        Raises ValueError when what was written does not read back as it was pulled.
        """
        say = progress or (lambda message: None)
        found: dict[str, Any] = {"securities": securities, "days_after": self._days_after}
        try:
            held = load_securities(self._session, securities, base_path=self._base_path)
        except SecuritiesLoadError as exc:
            return CorporateActionRecordsBuildResult(status="refused", errors=[str(exc)], **found)
        first, last = held.manifest.start, held.manifest.end
        through = last + timedelta(days=self._days_after)
        asked = months(first, through)
        found.update(first_day=first, last_day=last, asked_through=through, months=len(asked))
        if last >= HOLDOUT_START:
            return CorporateActionRecordsBuildResult(
                status="refused",
                errors=[
                    f"the securities end on {last}; no record of a day from {HOLDOUT_START} "
                    "on (the holdout) is stored"
                ],
                **found,
            )
        if not asked:
            return CorporateActionRecordsBuildResult(
                status="refused", errors=[f"the window {first} to {last} holds no day"], **found
            )
        if plan_only:
            return CorporateActionRecordsBuildResult(status="planned", **found)

        rows, report, errors = self._ask(asked, first, last, say)
        found["report"] = report
        if errors:
            return CorporateActionRecordsBuildResult(status="failed", errors=errors, **found)
        if not rows:
            return CorporateActionRecordsBuildResult(
                status="refused", errors=["no record came back for the window"], **found
            )
        table = records_table(rows)
        content_hash = corporate_action_records_content_hash(table)
        found["content_hash"] = content_hash

        already = self._already_built(held.dataset_version_id, content_hash)
        if already is not None:
            return CorporateActionRecordsBuildResult(
                status="up_to_date", dataset_version_id=already, **found
            )
        version_id = self._write_and_register(
            table,
            held,
            content_hash=content_hash,
            now_utc=now_utc,
            report=report,
            through=through,
        )
        logger.info(
            "corporate_action_records.created",
            extra={
                "dataset_version_id": version_id,
                "securities": held.dataset_version_id,
                "rows": report.rows,
                "content_hash": content_hash,
            },
        )
        return CorporateActionRecordsBuildResult(
            status="created", dataset_version_id=version_id, **found
        )

    # ----------------------------------------------------------------- private

    def _ask(
        self, asked: list[tuple[date, date]], first: date, last: date, say: Progress
    ) -> tuple[list[RecordRow], CorporateActionRecordsReport, list[str]]:
        """Every month's records, each stored once and by its own day. The third value
        names the month that was not answered, when one was not: the asking stops there.
        """
        source = self._source or _ProviderRecords()
        kept: dict[tuple[str, str], RecordRow] = {}
        count: Counter[str] = Counter()
        errors: list[str] = []
        for start, end in asked:
            block, reason = self._answer(source, start, end, count)
            if block is None:
                errors.append(
                    f"{start} to {end}: not answered after {len(WAITS_SECONDS) + 1} tries "
                    f"({reason}); nothing is written"
                )
                break
            count["months_asked"] += 1
            in_month = 0
            for kind, items in block.items():
                for item in items:
                    count["records_returned"] += 1
                    row = read_item(str(kind), item)
                    if row is None:
                        count["not_read"] += 1
                    elif (row.kind, row.record_id) in kept:
                        count["repeated"] += 1
                    elif row.day < first:
                        count["before_window"] += 1
                    elif row.day > last:
                        count["after_window"] += 1
                    else:
                        kept[(row.kind, row.record_id)] = row
                        count["day_before_its_ask"] += row.day < start
                        in_month += 1
            say(f"{start:%Y-%m}: {in_month} record(s) kept")

        rows = sorted(kept.values(), key=_order)
        by_kind = Counter(row.kind for row in rows)
        report = CorporateActionRecordsReport(
            months_asked=count["months_asked"],
            asks_repeated=count["asks_repeated"],
            records_returned=count["records_returned"],
            not_read=count["not_read"],
            repeated=count["repeated"],
            before_window=count["before_window"],
            after_window=count["after_window"],
            rows=len(rows),
            by_kind=dict(sorted(by_kind.items())),
            kinds_not_named=sorted(k for k in by_kind if k not in ALPACA_LIST_KEY_TO_PROVIDER_TYPE),
            day_before_its_ask=count["day_before_its_ask"],
            tickers=len({row.symbol for row in rows if row.symbol is not None}),
            first_record_day=rows[0].day if rows else None,
            last_record_day=rows[-1].day if rows else None,
        )
        return rows, report, errors

    def _answer(
        self, source: CorporateActionRecordSource, start: date, end: date, count: Counter[str]
    ) -> tuple[Records | None, str]:
        """One stretch's records, asked for again after each wait while it is not
        answered. None and the last reason when it never was."""
        reason = ""
        for wait in (*WAITS_SECONDS, None):
            try:
                return source.fetch(start=start, end=end), ""
            except RecordsNotAnswered as exc:
                reason = str(exc)
                if wait is not None:
                    count["asks_repeated"] += 1
                    self._sleep(wait)
        return None, reason

    def _already_built(self, securities: str, content_hash: str) -> str | None:
        """The newest registered version, when it holds these records for this window."""
        row = DatasetVersionsRepository(self._session).get_latest_validated(
            dataset_name=CORPORATE_ACTION_RECORDS_DATASET.dataset_key, price_basis=PriceBasis.RAW
        )
        metadata = (row.metadata_json or {}) if row is not None else {}
        if (
            metadata.get("securities") == securities
            and metadata.get("content_hash") == content_hash
        ):
            return str(row.dataset_version_id) if row is not None else None
        return None

    def _write_and_register(
        self,
        table: pa.Table,
        held: Securities,
        *,
        content_hash: str,
        now_utc: datetime,
        report: CorporateActionRecordsReport,
        through: date,
    ) -> str:
        version_id = generate_dataset_version(CORPORATE_ACTION_RECORDS_DATASET.dataset_key)
        root = dataset_version_root(self._base_path, CORPORATE_ACTION_RECORDS_DATASET, version_id)
        write_table(table, CORPORATE_ACTION_RECORDS_DATASET, self._base_path, version_id)
        try:
            again = self._repository.read_table(version_id)
            if again.num_rows != table.num_rows or (
                corporate_action_records_content_hash(again) != content_hash
            ):
                raise ValueError(
                    f"corporate action records {version_id}: what was written does not read "
                    "back as it was pulled; nothing is registered"
                )
            files = [
                (path, compute_file_checksum(path))
                for path in sorted(p for p in root.rglob("*.parquet") if p.is_file())
            ]
            # The version row before any checksum row: ``checksums`` references it.
            DatasetRegistrationService(session=self._session).register(
                DatasetVersion(
                    dataset_version_id=version_id,
                    dataset_name=CORPORATE_ACTION_RECORDS_DATASET.dataset_key,
                    created_at=now_utc,
                    source=CORPORATE_ACTION_RECORDS_SOURCE,
                    # Stand-ins: a table of records has no price basis and no interval.
                    price_basis=PriceBasis.RAW,
                    interval=BarInterval.ONE_DAY,
                    schema_version=CORPORATE_ACTION_RECORDS_DATASET.schema_version,
                    symbol_coverage=report.tickers,
                    date_coverage_start=report.first_record_day,
                    date_coverage_end=report.last_record_day,
                    validation_status="validated",
                    checksum=staged.aggregate_checksum(files),
                    source_manifest={
                        "pipeline": CORPORATE_ACTION_RECORDS_SOURCE,
                        "securities": held.dataset_version_id,
                    },
                    metadata_json={
                        "dataset_lifecycle": CORPORATE_ACTION_RECORDS_LIFECYCLE,
                        "content_hash": content_hash,
                        "securities": held.dataset_version_id,
                        "securities_content_hash": held.content_hash,
                        "first_day": held.manifest.start.isoformat(),
                        "last_day": held.manifest.end.isoformat(),
                        "days_after": self._days_after,
                        "asked_through": through.isoformat(),
                        "asked": ASKED,
                        "holdout_start": HOLDOUT_START.isoformat(),
                        "rows": table.num_rows,
                        "report": report.model_dump(mode="json"),
                        "registry_stand_ins": REGISTRY_STAND_INS,
                    },
                )
            )
            with SorUnitOfWork(self._session) as uow:
                for path, value in files:
                    uow.checksums.upsert(
                        uow.checksums.build_row(
                            dataset_version=version_id,
                            object_type="parquet_file",
                            object_path=str(path),
                            checksum_algorithm="sha256",
                            checksum_value=value,
                        )
                    )
            self._session.flush()
        except Exception:
            # Never leave an unregistered version on disk: the same command pulls again.
            shutil.rmtree(root, ignore_errors=True)
            raise
        return version_id


# ------------------------------------------------------------------ the table


def _order(row: RecordRow) -> tuple[date, str, str]:
    return row.day, row.kind, row.record_id


def records_table(rows: Sequence[RecordRow]) -> pa.Table:
    """The records as one table of the dataset's columns, in day, kind, then record id
    order. The file may hold the rows in another order (the writer does not keep it);
    the reader puts them back in this one."""
    ordered = sorted(rows, key=_order)
    return pa.table(
        {
            name: [getattr(row, name) for row in ordered]
            for name in CORPORATE_ACTION_RECORDS_SCHEMA.names
        },
        schema=CORPORATE_ACTION_RECORDS_SCHEMA,
    )


def corporate_action_records_content_hash(table: pa.Table) -> str:
    """sha256 over every row, in kind then record id order: two pulls that hold the same
    records give the same value whatever their version ids and whatever order their
    files hold the rows in. Every column is read, so a row whose values were read out of
    its item differently does not pass as the same."""
    ordered = table.select(CORPORATE_ACTION_RECORDS_SCHEMA.names).sort_by(
        [("kind", "ascending"), ("record_id", "ascending")]
    )
    digest = hashlib.sha256()
    digest.update(f"{ordered.num_rows}\n".encode())
    for batch in ordered.to_batches(max_chunksize=_HASH_ROWS):
        for row in batch.to_pylist():
            # A list, so a value cannot pass from the end of one column to the next.
            line = json.dumps(list(row.values()), separators=(",", ":"), default=str)
            digest.update(line.encode())
            digest.update(b"\x1e")
    return digest.hexdigest()
