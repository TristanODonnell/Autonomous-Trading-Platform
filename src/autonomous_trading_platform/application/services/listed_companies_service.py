"""Build the list of companies that filed a report with the SEC, as one versioned dataset.

The wider bench (direction board, P5) needs the names of companies by date, the dead
ones among them. This build asks the SEC for its list of the filings of each quarter
from a first quarter to a last one, reads the companies and their tickers out of them
(``universe/services/listed_companies.py``: annual and quarterly reports, the ticker the
data file is named by) and registers the table, so whatever is built on the list names
it by version id.

- **A quarter** is one request: an archive of some hundred megabytes, of which the list
  of filings is a few. Forty quarters are some gigabytes and some minutes.
- **The grade.** The S&P 500's members by date are known (the bundled file the daily
  history reads). The report says, year by year, how many of them the list names: the
  one place the list can be checked against an answer.
- **Nothing here says a name is tradeable.** A ticker read from a file's name is a name
  to ask bars for. The wider daily history keeps it only when bars come back.

**Nothing from the holdout is read.** A last quarter that starts in the holdout is
refused before any request, and a report filed on the holdout's first day or later is
left out of the table and counted.

**A refusal by the SEC stops the build** and nothing is written: no part of a table.

The ``dataset_versions`` table requires a price basis and a bar interval. A list of
companies has neither, so the row carries ``raw`` and one day as stand-ins and says so
in ``metadata_json``.
"""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import pandas as pd
import pyarrow as pa
from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.contracts.runtime.listed_companies import (
    LISTED_COMPANIES_LIFECYCLE,
    LISTED_COMPANIES_SOURCE,
    ListedCompaniesBuildResult,
    ListedCompaniesReport,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.runtime.services.dataset_registration_service import (
    DatasetRegistrationService,
)
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import LISTED_COMPANIES_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root
from autonomous_trading_platform.storage.parquet.schemas import LISTED_COMPANIES_SCHEMA
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.parquet.writer import write_table
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork
from autonomous_trading_platform.universe.services.index_constituents_service import (
    IndexConstituents,
    load_sp500_constituents,
)
from autonomous_trading_platform.universe.services.listed_companies import (
    COLUMNS,
    REPORT_FORMS,
    grade_by_year,
    quarter_first_day,
    quarters_between,
    read_listed_companies,
)

logger = get_logger(__name__)

# Columns of ``dataset_versions`` that mean nothing for this dataset (module docstring).
REGISTRY_STAND_INS = ["price_basis", "interval"]
# What stands for "no value" in the content hash: no text column can hold it.
_NO_VALUE = "\x00"


class QuartersSource(Protocol):
    """Where the build reads the SEC's files from. ``requests`` counts what was asked."""

    requests: int

    def quarter_filings(self, quarter: str) -> str: ...


def _edgar() -> QuartersSource:
    from autonomous_trading_platform.ingestion.filings.clients.edgar_client import EdgarClient

    return EdgarClient()


class ListedCompaniesService:
    def __init__(
        self,
        session: Session,
        *,
        base_path: str | Path | None = None,
        source: QuartersSource | None = None,
        constituents: IndexConstituents | None = None,
    ) -> None:
        self._session = session
        self._base_path = Path(base_path) if base_path is not None else get_data_root()
        self._source = source
        self._constituents = constituents

    # ------------------------------------------------------------------ public

    def build(
        self,
        *,
        first_quarter: str,
        last_quarter: str,
        now_utc: datetime,
        plan_only: bool = False,
        progress: Callable[[str], None] | None = None,
    ) -> ListedCompaniesBuildResult:
        """The companies that filed a report from ``first_quarter`` to ``last_quarter``
        (each written like ``2018q1``, both included)."""
        found: dict[str, Any] = {"first_quarter": first_quarter, "last_quarter": last_quarter}
        try:
            quarters = quarters_between(first_quarter, last_quarter)
        except ValueError as exc:
            return ListedCompaniesBuildResult(status="refused", errors=[str(exc)], **found)
        found["quarters"] = len(quarters)
        if quarter_first_day(quarters[-1]) >= HOLDOUT_START:
            return ListedCompaniesBuildResult(
                status="refused",
                errors=[
                    f"the quarter {quarters[-1]} starts on {quarter_first_day(quarters[-1])}; "
                    f"nothing from {HOLDOUT_START} on (the holdout) is read"
                ],
                **found,
            )
        if plan_only:
            return ListedCompaniesBuildResult(status="planned", **found)

        source: QuartersSource | None = self._source
        texts: dict[str, str] = {}
        try:
            # Made here and not before: a build that is refused asks nothing, and needs
            # no contact to say so.
            if source is None:
                source = _edgar()
            for at, quarter in enumerate(quarters):
                if progress is not None:
                    progress(f"quarter {quarter} ({at + 1} of {len(quarters)})")
                texts[quarter] = source.quarter_filings(quarter)
        except RuntimeError as exc:
            # The client's own errors: the SEC refused, or a file was not what it was.
            return ListedCompaniesBuildResult(status="refused", errors=[str(exc)], **found)
        finally:
            close = getattr(source, "close", None) if self._source is None else None
            if close is not None:
                close()
        found["requests"] = int(source.requests)

        try:
            frame, report_fields = read_listed_companies(texts, before=HOLDOUT_START)
        except ValueError as exc:
            return ListedCompaniesBuildResult(status="refused", errors=[str(exc)], **found)
        if frame.empty:
            return ListedCompaniesBuildResult(
                status="refused",
                errors=["no company was read: no report has a data file named by a ticker"],
                **found,
            )
        constituents = self._constituents or load_sp500_constituents()
        report_fields["graded_against"] = constituents.index_name
        report_fields["by_year"] = grade_by_year(frame, constituents.members_as_of)
        report = ListedCompaniesReport.model_validate(report_fields)
        table = listed_companies_table(frame)
        content_hash = listed_companies_content_hash(table)
        found.update(content_hash=content_hash, report=report)

        existing = self.latest_build()
        if existing is not None and existing[1] == content_hash:
            return ListedCompaniesBuildResult(
                status="up_to_date", dataset_version_id=existing[0], **found
            )

        version_id = self._write_and_register(
            table, content_hash=content_hash, now_utc=now_utc, report=report, found=found
        )
        logger.info(
            "listed_companies.created",
            extra={
                "dataset_version_id": version_id,
                "first_quarter": first_quarter,
                "last_quarter": last_quarter,
                "rows": table.num_rows,
                "content_hash": content_hash,
            },
        )
        return ListedCompaniesBuildResult(status="created", dataset_version_id=version_id, **found)

    def latest_build(self) -> tuple[str, str | None] | None:
        """The newest registered version's id and content hash, if any."""
        row = DatasetVersionsRepository(self._session).get_latest_validated(
            dataset_name=LISTED_COMPANIES_DATASET.dataset_key, price_basis=PriceBasis.RAW
        )
        if row is None:
            return None
        found = (row.metadata_json or {}).get("content_hash")
        return row.dataset_version_id, str(found) if found is not None else None

    # ----------------------------------------------------------------- private

    def _write_and_register(
        self,
        table: pa.Table,
        *,
        content_hash: str,
        now_utc: datetime,
        report: ListedCompaniesReport,
        found: dict[str, Any],
    ) -> str:
        version_id = generate_dataset_version(LISTED_COMPANIES_DATASET.dataset_key)
        root = dataset_version_root(self._base_path, LISTED_COMPANIES_DATASET, version_id)
        write_table(table, LISTED_COMPANIES_DATASET, self._base_path, version_id)
        try:
            files = [
                (path, compute_file_checksum(path))
                for path in sorted(p for p in root.rglob("*.parquet") if p.is_file())
            ]
            # The version row before any checksum row: ``checksums`` references it.
            DatasetRegistrationService(session=self._session).register(
                DatasetVersion(
                    dataset_version_id=version_id,
                    dataset_name=LISTED_COMPANIES_DATASET.dataset_key,
                    created_at=now_utc,
                    source=LISTED_COMPANIES_SOURCE,
                    price_basis=PriceBasis.RAW,
                    interval=BarInterval.ONE_DAY,
                    schema_version=LISTED_COMPANIES_DATASET.schema_version,
                    symbol_coverage=report.tickers,
                    date_coverage_start=report.first_filed,
                    date_coverage_end=report.last_filed,
                    validation_status="validated",
                    checksum=_aggregate_checksum(files),
                    source_manifest={
                        "pipeline": LISTED_COMPANIES_SOURCE,
                        "first_quarter": found["first_quarter"],
                        "last_quarter": found["last_quarter"],
                        "records": "the SEC's lists of filings, by quarter",
                    },
                    metadata_json={
                        "dataset_lifecycle": LISTED_COMPANIES_LIFECYCLE,
                        "content_hash": content_hash,
                        "first_quarter": found["first_quarter"],
                        "last_quarter": found["last_quarter"],
                        "holdout_start": HOLDOUT_START.isoformat(),
                        "rows": table.num_rows,
                        "rule": {
                            "forms": sorted(REPORT_FORMS),
                            "ticker": "the letters a data file's name starts with",
                        },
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


def _text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def listed_companies_table(frame: pd.DataFrame) -> pa.Table:
    """The list as the dataset stores it: one row per ticker and company, in ticker then
    company order."""
    ordered = frame.sort_values(["symbol", "cik"], ignore_index=True)
    return pa.table(
        {
            "symbol": ordered["symbol"].astype(str).tolist(),
            "cik": [int(value) for value in ordered["cik"]],
            "first_filed": ordered["first_filed"].tolist(),
            "last_filed": ordered["last_filed"].tolist(),
            "filings": [int(value) for value in ordered["filings"]],
            "company_first_filed": ordered["company_first_filed"].tolist(),
            "company_last_filed": ordered["company_last_filed"].tolist(),
            "name": ordered["name"].astype(str).tolist(),
            "sic": [_text_or_none(value) for value in ordered["sic"]],
            "size_class": [_text_or_none(value) for value in ordered["size_class"]],
        },
        schema=LISTED_COMPANIES_SCHEMA,
    )


def listed_companies_content_hash(table: pa.Table) -> str:
    """sha256 over every row in ticker then company order. Two builds that hold the same
    list give the same value whatever their version ids."""
    ordered = table.select(COLUMNS).sort_by([("symbol", "ascending"), ("cik", "ascending")])
    digest = hashlib.sha256()
    for name in ("symbol", "name", "sic", "size_class"):
        values = [_NO_VALUE if value is None else value for value in ordered[name].to_pylist()]
        digest.update("\n".join(values).encode("utf-8"))
        # Between two columns, so a value cannot pass from the end of one to the next.
        digest.update(b"\x1f")
    for name in ("first_filed", "last_filed", "company_first_filed", "company_last_filed"):
        days = ordered[name].cast(pa.int32()).to_numpy(zero_copy_only=False)
        digest.update(np.asarray(days, dtype="<i4").tobytes())
    for name in ("cik", "filings"):
        values = ordered[name].to_numpy(zero_copy_only=False)
        digest.update(np.asarray(values, dtype="<i8").tobytes())
    return digest.hexdigest()


def _aggregate_checksum(files: Sequence[tuple[Path, str]]) -> str:
    aggregate = hashlib.sha256()
    for path, value in files:
        aggregate.update(f"{path.name}|{value}\n".encode())
    return aggregate.hexdigest()
