"""Build the dividend dates of a daily history, as one versioned dataset.

The event test's first use, the dividend month, needs every name's ex-dividend dates
over the daily history the screen reads (direction board P1; research plan, "The
provider's dividend records against the price steps"). Decided with the user on
2026-12-01: both sources, and the prices lead. This build reads the dates from the step
in the history's two closes, asks the provider for its dividend records of the same
tickers and window, sets the two side by side (``research/event_test/dividend_dates.py``)
and registers the table, so a test names the dates it ran on by version id.

How the records are asked for:

- **The tickers** are the daily history's, as it names them: the ticker a company had on
  a day it was an index member.
- **The window** is the history's own, first day to last. The provider matches a record
  to a window by a date of its own choosing, so what comes back is kept by its ex-date:
  a record dated outside the window is dropped and counted.
- **Every kind of record**, not dividends alone: a step on the day of a split or a
  spin-off is not a dividend, and the build has to know the day.

**Nothing from the holdout is read.** A daily history cannot reach it, and one that says
it does is refused before any request.

The ``dataset_versions`` table requires a price basis. A table of dates has none, so the
row carries ``raw`` as a stand-in and says so in ``metadata_json``, as a daily history's
row does.
"""

from __future__ import annotations

import hashlib
import math
import shutil
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import pandas as pd
import pyarrow as pa
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.daily_history_loader import (
    DailyHistoryLoadError,
    load_daily_history,
)
from autonomous_trading_platform.contracts.common.enums import (
    BarInterval,
    CorporateActionType,
    PriceBasis,
)
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.contracts.runtime.dividend_dates import (
    DIVIDEND_DATES_LIFECYCLE,
    DIVIDEND_DATES_SOURCE,
    DividendDatesBuildResult,
    DividendDatesReport,
)
from autonomous_trading_platform.ingestion.corporate_actions.services.corporate_action_normalization_service import (
    ALPACA_LIST_KEY_TO_PROVIDER_TYPE,
    CorporateActionNormalizationService,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.research.event_test.dividend_dates import (
    AMOUNT_TOLERANCE,
    COLUMNS,
    HALF_CENT,
    LARGEST_DIVIDEND_STEP,
    ROUNDING_SLACK,
    TELLS_FROM,
    read_dividend_dates,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.runtime.services.dataset_registration_service import (
    DatasetRegistrationService,
)
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import DIVIDEND_DATES_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root
from autonomous_trading_platform.storage.parquet.schemas import DIVIDEND_DATES_SCHEMA
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.parquet.writer import write_table
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

logger = get_logger(__name__)

# Tickers per request. Ten years of 60 tickers came back in one request when it was
# tried; 50 keeps a request's address short and its answer to a few pages.
BATCH_SIZE = 50
# Columns of ``dataset_versions`` that mean nothing for this dataset (module docstring).
REGISTRY_STAND_INS = ["price_basis"]

# One list of raw records per kind, as the provider returns them.
Records = Mapping[str, Sequence[Mapping[str, Any]]]


class CorporateActionRecordSource(Protocol):
    def fetch(self, symbols: list[str], *, start: date, end: date) -> Records: ...


class _ProviderRecords:
    """The provider's corporate-action records, through the platform's own client."""

    def fetch(self, symbols: list[str], *, start: date, end: date) -> Records:
        from autonomous_trading_platform.ingestion.corporate_actions.clients.alpaca_corporate_action_client import (
            fetch_corporate_actions,
        )

        fetched = fetch_corporate_actions(
            start=start.isoformat(), end=end.isoformat(), symbols=symbols
        )
        records: Records = fetched.get("corporate_actions") or {}
        return records


class DividendDatesService:
    def __init__(
        self,
        session: Session,
        *,
        base_path: str | Path | None = None,
        source: CorporateActionRecordSource | None = None,
    ) -> None:
        self._session = session
        self._base_path = Path(base_path) if base_path is not None else get_data_root()
        self._source = source

    # ------------------------------------------------------------------ public

    def build(
        self, *, daily_history: str, now_utc: datetime, plan_only: bool = False
    ) -> DividendDatesBuildResult:
        """The dividend dates of the daily history registered as ``daily_history``."""
        try:
            history = load_daily_history(self._session, daily_history, base_path=self._base_path)
        except DailyHistoryLoadError as exc:
            return DividendDatesBuildResult(
                status="refused", errors=[str(exc)], daily_history=daily_history
            )
        symbols = history.symbols
        found: dict[str, Any] = {
            "daily_history": daily_history,
            "first_day": history.first_day,
            "last_day": history.last_day,
            "tickers": len(symbols),
            "requests": math.ceil(len(symbols) / BATCH_SIZE),
        }
        if history.last_day >= HOLDOUT_START:
            return DividendDatesBuildResult(
                status="refused",
                errors=[
                    f"the daily history ends on {history.last_day}; nothing from "
                    f"{HOLDOUT_START} on (the holdout) is read"
                ],
                **found,
            )
        if not symbols:
            return DividendDatesBuildResult(
                status="refused", errors=["the daily history holds no bar"], **found
            )
        if plan_only:
            return DividendDatesBuildResult(status="planned", **found)

        source = self._source or _ProviderRecords()
        fetched = [
            source.fetch(
                symbols[at : at + BATCH_SIZE], start=history.first_day, end=history.last_day
            )
            for at in range(0, len(symbols), BATCH_SIZE)
        ]
        dividends, other_days, counts = read_records(
            fetched, first_day=history.first_day, last_day=history.last_day
        )
        dates, report_fields = read_dividend_dates(history.frame, dividends, other_days)
        if dates.empty:
            return DividendDatesBuildResult(
                status="refused",
                errors=[
                    "no dividend date was read: no record came back and no step of the "
                    "two closes passes the allowance"
                ],
                **found,
            )
        report = DividendDatesReport.model_validate({**report_fields, **counts})
        table = dividend_dates_table(dates)
        content_hash = dividend_dates_content_hash(table)
        found.update(content_hash=content_hash, report=report)

        existing = self.latest_build()
        if existing is not None and existing[1] == content_hash:
            return DividendDatesBuildResult(
                status="up_to_date", dataset_version_id=existing[0], **found
            )

        version_id = self._write_and_register(
            table,
            content_hash=content_hash,
            now_utc=now_utc,
            report=report,
            found=found,
            history_content_hash=history.content_hash,
        )
        logger.info(
            "dividend_dates.created",
            extra={
                "dataset_version_id": version_id,
                "daily_history": daily_history,
                "rows": table.num_rows,
                "content_hash": content_hash,
            },
        )
        return DividendDatesBuildResult(status="created", dataset_version_id=version_id, **found)

    def latest_build(self) -> tuple[str, str | None] | None:
        """The newest registered version's id and content hash, if any."""
        row = DatasetVersionsRepository(self._session).get_latest_validated(
            dataset_name=DIVIDEND_DATES_DATASET.dataset_key,
            price_basis=PriceBasis.RAW,
            # A bench has dividend dates too (``bench_service.py``): not this build's.
            source=DIVIDEND_DATES_SOURCE,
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
        report: DividendDatesReport,
        found: dict[str, Any],
        history_content_hash: str,
    ) -> str:
        version_id = generate_dataset_version(DIVIDEND_DATES_DATASET.dataset_key)
        root = dataset_version_root(self._base_path, DIVIDEND_DATES_DATASET, version_id)
        write_table(table, DIVIDEND_DATES_DATASET, self._base_path, version_id)
        try:
            files = [
                (path, compute_file_checksum(path))
                for path in sorted(p for p in root.rglob("*.parquet") if p.is_file())
            ]
            # The version row before any checksum row: ``checksums`` references it.
            DatasetRegistrationService(session=self._session).register(
                DatasetVersion(
                    dataset_version_id=version_id,
                    dataset_name=DIVIDEND_DATES_DATASET.dataset_key,
                    created_at=now_utc,
                    source=DIVIDEND_DATES_SOURCE,
                    price_basis=PriceBasis.RAW,
                    interval=BarInterval.ONE_DAY,
                    schema_version=DIVIDEND_DATES_DATASET.schema_version,
                    symbol_coverage=report.names_with_dates,
                    date_coverage_start=found["first_day"],
                    date_coverage_end=found["last_day"],
                    validation_status="validated",
                    checksum=_aggregate_checksum(files),
                    source_manifest={
                        "pipeline": DIVIDEND_DATES_SOURCE,
                        "daily_history": found["daily_history"],
                        "records": "the provider's corporate actions, every kind",
                    },
                    metadata_json={
                        "dataset_lifecycle": DIVIDEND_DATES_LIFECYCLE,
                        "content_hash": content_hash,
                        "daily_history": found["daily_history"],
                        "daily_history_content_hash": history_content_hash,
                        # A worker reset keeps a built dataset and the versions it names here.
                        "source_versions": [found["daily_history"]],
                        "rows": table.num_rows,
                        "rule": {
                            "half_cent": HALF_CENT,
                            "rounding_slack": ROUNDING_SLACK,
                            "amount_tolerance": AMOUNT_TOLERANCE,
                            "tells_from": TELLS_FROM,
                            "largest_dividend_step": LARGEST_DIVIDEND_STEP,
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


def read_records(
    fetched: Sequence[Records], *, first_day: date, last_day: date
) -> tuple[pd.DataFrame, set[tuple[str, date]], dict[str, int]]:
    """What the provider returned, as the date reading takes it.

    The cash dividends (symbol, session, cash, special), the (ticker, day) of every
    record of another kind, and two counts: records that could not be read (a kind the
    platform does not know, a record without its day or with an amount that is not
    positive) and records dated outside ``first_day`` to ``last_day``. A record that
    comes back twice (in two batches, or on two pages) is read once.
    """
    rows: list[tuple[str, date, float, bool]] = []
    other_days: set[tuple[str, date]] = set()
    seen: set[str] = set()
    not_read = outside = 0
    for records in fetched:
        for list_key, items in records.items():
            provider_type = ALPACA_LIST_KEY_TO_PROVIDER_TYPE.get(str(list_key))
            if provider_type is None:
                not_read += len(items)
                continue
            for item in items:
                try:
                    action = CorporateActionNormalizationService.parse_alpaca_corporate_action(
                        dict(item), provider_type
                    )
                except (ValueError, TypeError):
                    # The provider's answer is read as it comes: an item that is not a
                    # record is counted, and stops nothing.
                    not_read += 1
                    continue
                if action.action_id in seen:
                    continue
                seen.add(action.action_id)
                if not first_day <= action.effective_date <= last_day:
                    outside += 1
                    continue
                if action.action_type is not CorporateActionType.CASH_DIVIDEND:
                    other_days.add((action.symbol, action.effective_date))
                    continue
                cash = float(action.cash_amount) if action.cash_amount is not None else math.nan
                if not (math.isfinite(cash) and cash > 0):
                    not_read += 1
                    continue
                special = (action.metadata or {}).get("special") is True
                rows.append((action.symbol, action.effective_date, cash, special))
    dividends = pd.DataFrame(rows, columns=["symbol", "session", "cash", "special"])
    return dividends, other_days, {"records_not_read": not_read, "records_outside_window": outside}


def dividend_dates_table(dates: pd.DataFrame) -> pa.Table:
    """The dates as the dataset stores them: one row per ticker per date, in ticker then
    day order."""
    ordered = dates.sort_values(["symbol", "session"], ignore_index=True)
    return pa.table(
        {
            "symbol": ordered["symbol"].astype(str).tolist(),
            "session": ordered["session"].tolist(),
            "verdict": ordered["verdict"].astype(str).tolist(),
            "part": ordered["part"].astype(float).to_numpy(),
            "allowance": ordered["allowance"].astype(float).to_numpy(),
            "close_before": ordered["close_before"].astype(float).to_numpy(),
            "cash": [None if pd.isna(value) else float(value) for value in ordered["cash"]],
            "records": [int(value) for value in ordered["records"]],
            "special": [None if pd.isna(value) else bool(value) for value in ordered["special"]],
        },
        schema=DIVIDEND_DATES_SCHEMA,
    )


def dividend_dates_content_hash(table: pa.Table) -> str:
    """sha256 over every row in ticker then day order. Two builds that hold the same
    dates give the same value whatever their version ids."""
    ordered = table.select(COLUMNS).sort_by([("symbol", "ascending"), ("session", "ascending")])
    digest = hashlib.sha256()
    for name in ("symbol", "verdict"):
        digest.update("\n".join(ordered[name].to_pylist()).encode("utf-8"))
    digest.update(ordered["session"].cast(pa.int32()).to_numpy(zero_copy_only=False).tobytes())
    for name in ("part", "allowance", "close_before"):
        digest.update(
            np.asarray(ordered[name].to_numpy(zero_copy_only=False), dtype="<f8").tobytes()
        )
    # No record: no amount, and neither special nor not.
    cash = ordered["cash"].fill_null(-1.0).to_numpy(zero_copy_only=False)
    digest.update(np.asarray(cash, dtype="<f8").tobytes())
    records = ordered["records"].to_numpy(zero_copy_only=False)
    digest.update(np.asarray(records, dtype="<i8").tobytes())
    special = [-1 if value is None else int(value) for value in ordered["special"].to_pylist()]
    digest.update(np.asarray(special, dtype="<i8").tobytes())
    return digest.hexdigest()


def _aggregate_checksum(files: Sequence[tuple[Path, str]]) -> str:
    aggregate = hashlib.sha256()
    for path, value in files:
        aggregate.update(f"{path.name}|{value}\n".encode())
    return aggregate.hexdigest()
