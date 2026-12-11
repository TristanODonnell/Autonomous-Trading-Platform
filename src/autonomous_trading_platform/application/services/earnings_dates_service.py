"""Build the earnings dates of a daily history, as one versioned dataset.

The earnings month (direction board, idea 6) needs every name's results announcements
over the daily history the event test reads. This build asks the SEC for its list of
current tickers and for the filing list of each company the history's tickers are,
reads the announcements out of them (``research/event_test/earnings_dates.py``: a form
8-K under item 2.02, on the first session it could be traded) and registers the table,
so a test names the dates it ran on by version id.

- **The tickers** are the daily history's, as it names them. A ticker the SEC's list
  does not hold, or gives to a company that had filed nothing when the history looked
  the ticker up, gets no dates: counted and named in the report.
- **A bench's history** names securities, and each carries the companies that filed
  reports under its letters (its owners, in the securities the bench was cut from).
  The SEC's list of tickers is not asked for: each owner's filing list is, and the
  reader's rule says which owner is read on which of a name's days. The build tells a
  bench's history by its manifest; nothing is chosen by the caller.
- **The window** is the history's own. A filing first traded outside its sessions is
  dropped.
- **The sessions** are the days the history holds a bar on: with hundreds of names, a
  day the exchange was open.

**Nothing from the holdout is read.** A daily history cannot reach it, and one that says
it does is refused before any request.

**A refusal by the SEC stops the build** and nothing is written: no part of a table.

The ``dataset_versions`` table requires a price basis. A table of dates has none, so the
row carries ``raw`` as a stand-in and says so in ``metadata_json``, as a dividend dates
table's row does.
"""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import pandas as pd
import pyarrow as pa
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.bench_loader import (
    BenchLoadError,
    load_bench,
)
from autonomous_trading_platform.application.services.daily_history_loader import (
    DailyHistory,
    DailyHistoryLoadError,
    load_daily_history,
)
from autonomous_trading_platform.application.services.securities_loader import (
    SecuritiesLoadError,
    load_securities,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.contracts.runtime.earnings_dates import (
    EARNINGS_DATES_LIFECYCLE,
    EARNINGS_DATES_SOURCE,
    CompanyFilings,
    EarningsDatesBuildResult,
    EarningsDatesReport,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.research.event_test.earnings_dates import (
    ANNOUNCEMENT_FORM,
    ANNOUNCEMENT_ITEM,
    COLUMNS,
    GRACE_DAYS,
    OwnedName,
    history_tickers,
    match_companies,
    owned_names,
    read_earnings_dates,
    read_owned_earnings_dates,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.runtime.services.dataset_registration_service import (
    DatasetRegistrationService,
)
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import EARNINGS_DATES_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root
from autonomous_trading_platform.storage.parquet.schemas import EARNINGS_DATES_SCHEMA
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.parquet.writer import write_table
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

logger = get_logger(__name__)

# Columns of ``dataset_versions`` that mean nothing for this dataset (module docstring).
REGISTRY_STAND_INS = ["price_basis"]
# Companies between two words on how far the asking is.
SAID_EVERY = 100
# ``metadata_json.companies_from`` of the row: where the names' companies came from.
FROM_THE_LIST = "the SEC's list of current tickers"
FROM_THE_OWNERS = "the owners of the bench's securities"


class _Refused(Exception):
    """The history's bench cannot be used; the message says why."""


class FilingsSource(Protocol):
    """Where the build reads the SEC's files from. ``requests`` counts what was asked."""

    requests: int

    def companies(self) -> Mapping[str, int]: ...

    def filings(self, cik: int, *, since: date, forms: Sequence[str]) -> CompanyFilings: ...


def _edgar() -> FilingsSource:
    from autonomous_trading_platform.ingestion.filings.clients.edgar_client import EdgarClient

    return EdgarClient()


class EarningsDatesService:
    def __init__(
        self,
        session: Session,
        *,
        base_path: str | Path | None = None,
        source: FilingsSource | None = None,
    ) -> None:
        self._session = session
        self._base_path = Path(base_path) if base_path is not None else get_data_root()
        self._source = source

    # ------------------------------------------------------------------ public

    def build(
        self,
        *,
        daily_history: str,
        now_utc: datetime,
        plan_only: bool = False,
        progress: Callable[[str], None] | None = None,
    ) -> EarningsDatesBuildResult:
        """The earnings dates of the daily history registered as ``daily_history``."""
        try:
            history = load_daily_history(self._session, daily_history, base_path=self._base_path)
        except DailyHistoryLoadError as exc:
            return EarningsDatesBuildResult(
                status="refused", errors=[str(exc)], daily_history=daily_history
            )
        tickers = history_tickers(history.frame)
        found: dict[str, Any] = {
            "daily_history": daily_history,
            "first_day": history.first_day,
            "last_day": history.last_day,
            "tickers": len(tickers),
        }
        if history.last_day >= HOLDOUT_START:
            return EarningsDatesBuildResult(
                status="refused",
                errors=[
                    f"the daily history ends on {history.last_day}; nothing from "
                    f"{HOLDOUT_START} on (the holdout) is read"
                ],
                **found,
            )
        if tickers.empty:
            return EarningsDatesBuildResult(
                status="refused", errors=["the daily history holds no bar"], **found
            )
        # A bench's names with their owners; None for a history that is not a bench's.
        try:
            names, securities = self._owned_names(history, tickers)
        except _Refused as exc:
            return EarningsDatesBuildResult(status="refused", errors=[str(exc)], **found)
        if names is not None:
            found["companies_to_ask"] = len({owner.cik for name in names for owner in name.owners})
        if plan_only:
            return EarningsDatesBuildResult(status="planned", **found)

        sessions = sorted(set(history.frame["session"]))
        source: FilingsSource | None = self._source
        listed: dict[str, int] = {}
        try:
            # Made here and not before: a build that is refused asks nothing, and needs
            # no contact to say so.
            if source is None:
                source = _edgar()
            if names is None:
                listed = dict(source.companies())
                matched, _ = match_companies(tickers, listed)
                wanted = sorted(set(matched.values()))
            else:
                wanted = sorted({owner.cik for name in names for owner in name.owners})
            companies: dict[int, CompanyFilings] = {}
            for at, cik in enumerate(wanted):
                if progress is not None and at % SAID_EVERY == 0:
                    progress(f"company {at} of {len(wanted)}")
                companies[cik] = source.filings(
                    cik, since=history.first_day, forms=(ANNOUNCEMENT_FORM,)
                )
        except RuntimeError as exc:
            # The client's own errors: the SEC refused, or a file was not what it was.
            return EarningsDatesBuildResult(status="refused", errors=[str(exc)], **found)
        finally:
            close = getattr(source, "close", None) if self._source is None else None
            if close is not None:
                close()
        found["requests"] = int(source.requests)

        if names is None:
            dates, report_fields = read_earnings_dates(tickers, listed, companies, sessions)
        else:
            dates, report_fields = read_owned_earnings_dates(names, companies, sessions)
        if dates.empty:
            return EarningsDatesBuildResult(
                status="refused",
                errors=["no announcement was read: no ticker has a filing of the kind"],
                **found,
            )
        report = EarningsDatesReport.model_validate(report_fields)
        table = earnings_dates_table(dates)
        content_hash = earnings_dates_content_hash(table)
        found.update(content_hash=content_hash, report=report)

        existing = self.latest_build(daily_history)
        if existing is not None and existing[1] == content_hash:
            return EarningsDatesBuildResult(
                status="up_to_date", dataset_version_id=existing[0], **found
            )

        version_id = self._write_and_register(
            table,
            content_hash=content_hash,
            now_utc=now_utc,
            report=report,
            found=found,
            history_content_hash=history.content_hash,
            securities=securities,
        )
        logger.info(
            "earnings_dates.created",
            extra={
                "dataset_version_id": version_id,
                "daily_history": daily_history,
                "rows": table.num_rows,
                "content_hash": content_hash,
            },
        )
        return EarningsDatesBuildResult(status="created", dataset_version_id=version_id, **found)

    def latest_build(self, daily_history: str | None = None) -> tuple[str, str | None] | None:
        """The newest registered version's id and content hash, if any. With
        ``daily_history``: the newest laid on that history. A table is paired with one
        history, and two histories (the 500's, a bench's) each have their own."""
        rows = DatasetVersionsRepository(self._session).list_validated_by_source(
            dataset_name=EARNINGS_DATES_DATASET.dataset_key,
            price_basis=PriceBasis.RAW,
            source=EARNINGS_DATES_SOURCE,
        )
        for row in rows:
            metadata = row.metadata_json or {}
            if daily_history is None or metadata.get("daily_history") == daily_history:
                found = metadata.get("content_hash")
                return row.dataset_version_id, str(found) if found is not None else None
        return None

    # ----------------------------------------------------------------- private

    def _owned_names(
        self, history: DailyHistory, tickers: pd.DataFrame
    ) -> tuple[list[OwnedName] | None, str | None]:
        """The names of a bench's history with their owners, and the securities they
        were read from; ``(None, None)`` for a history that is not a bench's."""
        try:
            bench = load_bench(self._session, history, base_path=self._base_path)
        except BenchLoadError as exc:
            raise _Refused(str(exc)) from exc
        if bench is None:
            return None, None
        manifest = bench.manifest
        try:
            securities = load_securities(
                self._session, manifest.securities, base_path=self._base_path
            )
        except SecuritiesLoadError as exc:
            raise _Refused(str(exc)) from exc
        if securities.content_hash != manifest.securities_content_hash:
            raise _Refused(
                f"securities {manifest.securities} are not the ones the bench was cut from "
                f"(content hash {securities.content_hash[:12]}, the bench's "
                f"{manifest.securities_content_hash[:12]})"
            )
        try:
            names = owned_names(tickers, manifest.members, securities.manifest.securities)
        except ValueError as exc:
            raise _Refused(str(exc)) from exc
        return names, manifest.securities

    def _write_and_register(
        self,
        table: pa.Table,
        *,
        content_hash: str,
        now_utc: datetime,
        report: EarningsDatesReport,
        found: dict[str, Any],
        history_content_hash: str,
        securities: str | None,
    ) -> str:
        # A bench's table is read off its securities' owners: the row names them, and a
        # worker reset that keeps the table keeps them.
        of_a_bench = securities is not None
        rule: dict[str, Any] = {"form": ANNOUNCEMENT_FORM, "item": ANNOUNCEMENT_ITEM}
        if of_a_bench:
            rule["grace_days"] = GRACE_DAYS
        version_id = generate_dataset_version(EARNINGS_DATES_DATASET.dataset_key)
        root = dataset_version_root(self._base_path, EARNINGS_DATES_DATASET, version_id)
        write_table(table, EARNINGS_DATES_DATASET, self._base_path, version_id)
        try:
            files = [
                (path, compute_file_checksum(path))
                for path in sorted(p for p in root.rglob("*.parquet") if p.is_file())
            ]
            # The version row before any checksum row: ``checksums`` references it.
            DatasetRegistrationService(session=self._session).register(
                DatasetVersion(
                    dataset_version_id=version_id,
                    dataset_name=EARNINGS_DATES_DATASET.dataset_key,
                    created_at=now_utc,
                    source=EARNINGS_DATES_SOURCE,
                    price_basis=PriceBasis.RAW,
                    interval=BarInterval.ONE_DAY,
                    schema_version=EARNINGS_DATES_DATASET.schema_version,
                    symbol_coverage=report.names_with_dates,
                    date_coverage_start=found["first_day"],
                    date_coverage_end=found["last_day"],
                    validation_status="validated",
                    checksum=_aggregate_checksum(files),
                    source_manifest={
                        "pipeline": EARNINGS_DATES_SOURCE,
                        "daily_history": found["daily_history"],
                        "records": "the SEC's filing lists, by company",
                        **({"securities": securities} if of_a_bench else {}),
                    },
                    metadata_json={
                        "dataset_lifecycle": EARNINGS_DATES_LIFECYCLE,
                        "content_hash": content_hash,
                        "daily_history": found["daily_history"],
                        "daily_history_content_hash": history_content_hash,
                        # A worker reset keeps a built dataset and the versions it names here.
                        "source_versions": [
                            found["daily_history"],
                            *([securities] if securities is not None else []),
                        ],
                        "rows": table.num_rows,
                        "rule": rule,
                        "companies_from": FROM_THE_OWNERS if of_a_bench else FROM_THE_LIST,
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
            # Never leave an unregistered version on disk.
            shutil.rmtree(root, ignore_errors=True)
            raise
        return version_id


def earnings_dates_table(dates: pd.DataFrame) -> pa.Table:
    """The dates as the dataset stores them: one row per ticker per session, in ticker
    then session order."""
    ordered = dates.sort_values(["symbol", "session"], ignore_index=True)
    return pa.table(
        {
            "symbol": ordered["symbol"].astype(str).tolist(),
            "session": ordered["session"].tolist(),
            "cik": [int(value) for value in ordered["cik"]],
            "accession": ordered["accession"].astype(str).tolist(),
            "accepted_at": list(ordered["accepted_at"]),
            "filings": [int(value) for value in ordered["filings"]],
        },
        schema=EARNINGS_DATES_SCHEMA,
    )


def earnings_dates_content_hash(table: pa.Table) -> str:
    """sha256 over every row in ticker then session order. Two builds that hold the same
    dates give the same value whatever their version ids."""
    ordered = table.select(COLUMNS).sort_by([("symbol", "ascending"), ("session", "ascending")])
    digest = hashlib.sha256()
    for name in ("symbol", "accession"):
        digest.update("\n".join(ordered[name].to_pylist()).encode("utf-8"))
    digest.update(ordered["session"].cast(pa.int32()).to_numpy(zero_copy_only=False).tobytes())
    # When each was accepted, as microseconds since 1970 in UTC.
    accepted = ordered["accepted_at"].cast(pa.int64()).to_numpy(zero_copy_only=False)
    digest.update(np.asarray(accepted, dtype="<i8").tobytes())
    for name in ("cik", "filings"):
        values = ordered[name].to_numpy(zero_copy_only=False)
        digest.update(np.asarray(values, dtype="<i8").tobytes())
    return digest.hexdigest()


def _aggregate_checksum(files: Sequence[tuple[Path, str]]) -> str:
    aggregate = hashlib.sha256()
    for path, value in files:
        aggregate.update(f"{path.name}|{value}\n".encode())
    return aggregate.hexdigest()
