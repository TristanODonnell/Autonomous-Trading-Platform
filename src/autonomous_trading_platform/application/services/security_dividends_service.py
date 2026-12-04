"""Build the security dividends of a securities version (the wider bench, step 2c).

Reads three versions already stored: the corporate-action records, the adjusted bars
pulled for a securities version, and those securities (their bars as traded). It sorts
every cash-dividend record to the security that paid it and reads each security's days
from the sorting. The rule, and what each verdict means, are said where they are
worked out (``research/event_test/security_dividends.py``).

- **Nothing is asked of anyone.** The rows are arithmetic on what is stored, so a
  second build of the same versions gives the same rows: when the newest registered
  version already holds them, nothing is written (``up_to_date``).
- **The three versions have to be of one securities version.** The adjusted bars name
  the securities they were pulled for; the records name the securities whose window
  they were asked over. Another pairing is refused.
- **What is read is held against its registration** before anything is sorted: the
  records against their content hash, every adjusted bar against the lookups' content
  hash, the bars as traded against the manifest's counts. A version that fails is not
  sorted.
- **A security's bar meets its adjusted bar by its own lookup**: the same ticker, the
  same day asked, the same session. A bar with no adjusted bar there is not read, and
  is counted.
- **Written whole or not at all, and read back from disk** before it is registered.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.bar_lookups_loader import (
    BarLookups,
    BarLookupsLoadError,
    load_bar_lookups,
)
from autonomous_trading_platform.application.services.bar_lookups_service import (
    Digests,
    bar_lookups_content_hash,
    part_digests,
)
from autonomous_trading_platform.application.services.corporate_action_records_service import (
    corporate_action_records_content_hash,
)
from autonomous_trading_platform.application.services.securities_loader import (
    Securities,
    SecuritiesLoadError,
    load_securities,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.corporate_action_records import (
    CORPORATE_ACTION_RECORDS_LIFECYCLE,
)
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.contracts.runtime.security_dividends import (
    SECURITY_DIVIDENDS_LIFECYCLE,
    SECURITY_DIVIDENDS_SOURCE,
    SecurityDividendsBuildResult,
    SecurityDividendsReport,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.research.event_test.security_dividends import (
    CHANGE,
    DAY_BITS,
    DIVIDENDS,
    FEWEST_FITS,
    MOST_SHARED,
    TICK_BITS,
    VERDICTS,
    Steps,
    read_security_dividends,
    security_steps,
    sort_records,
    ticker_days,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.runtime.services.dataset_registration_service import (
    DatasetRegistrationService,
)
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import (
    CORPORATE_ACTION_RECORDS_DATASET,
    SECURITY_DIVIDENDS_DATASET,
)
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root
from autonomous_trading_platform.storage.parquet.repositories.parquet_bar_lookups_repository import (
    ParquetBarLookupsRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_corporate_action_records_repository import (
    ParquetCorporateActionRecordsRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_securities_repository import (
    ParquetSecuritiesRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_security_dividends_repository import (
    ParquetSecurityDividendsRepository,
)
from autonomous_trading_platform.storage.parquet.schemas import SECURITY_DIVIDENDS_SCHEMA
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.parquet.writer import write_table
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

logger = get_logger(__name__)

Progress = Callable[[str], None]

# A column of ``dataset_versions`` that means nothing for this dataset: a row is read
# from a bar's two closes, as traded and restated, and is of neither basis.
REGISTRY_STAND_INS = ["price_basis"]
# The provider's own names for the lists its records come in.
CASH_DIVIDENDS = "cash_dividends"
SPLITS = ("forward_splits", "reverse_splits")
STOCK_DIVIDENDS = "stock_dividends"
NAME_CHANGES = "name_changes"
# The adjustment a pull of adjusted bars asks the provider for.
ADJUSTED = "all"
_EPOCH = date(1970, 1, 1)
_S32, _S16 = np.uint64(32), np.uint64(16)
_NO_TICKER = np.uint64(2**31 - 1)


def _day(number: int) -> date:
    return date.fromordinal(_EPOCH.toordinal() + int(number))


class _Refused(Exception):
    """The versions named cannot be sorted; the result says why."""


@dataclass(frozen=True)
class _Versions:
    securities: Securities
    adjusted: BarLookups
    records: str
    records_content_hash: str


class SecurityDividendsService:
    def __init__(
        self,
        session: Session,
        *,
        base_path: str | Path | None = None,
        change: float = CHANGE,
    ) -> None:
        self._session = session
        self._base_path = Path(base_path) if base_path is not None else get_data_root()
        self._change = change
        self._records = ParquetCorporateActionRecordsRepository(base_path=self._base_path)
        self._adjusted = ParquetBarLookupsRepository(base_path=self._base_path)
        self._securities = ParquetSecuritiesRepository(base_path=self._base_path)
        self._repository = ParquetSecurityDividendsRepository(base_path=self._base_path)

    def build(
        self,
        *,
        records: str,
        adjusted: str,
        now_utc: datetime,
        plan_only: bool = False,
        progress: Progress | None = None,
    ) -> SecurityDividendsBuildResult:
        """Sort the dividend records of ``records`` to the securities whose adjusted bars
        are ``adjusted`` (dataset version ids) and, unless ``plan_only``, write and
        register the rows.

        Raises ValueError when a version's files do not hold what it was registered
        with, or when what was written does not read back as it was worked out.
        """
        say = progress or (lambda message: None)
        found: dict[str, Any] = {"records": records, "adjusted": adjusted, "change": self._change}
        try:
            held = self._versions(records, adjusted)
        except _Refused as exc:
            return SecurityDividendsBuildResult(status="refused", errors=[str(exc)], **found)
        found["securities"] = held.securities.dataset_version_id

        table, report = self.work_out(held, say)
        found["report"] = report
        content_hash = security_dividends_content_hash(table)
        found["content_hash"] = content_hash
        if plan_only:
            return SecurityDividendsBuildResult(status="planned", **found)

        already = self._already_built(held, content_hash)
        if already is not None:
            return SecurityDividendsBuildResult(
                status="up_to_date", dataset_version_id=already, **found
            )
        version_id = self._write_and_register(
            table, held, content_hash=content_hash, now_utc=now_utc, report=report
        )
        logger.info(
            "security_dividends.created",
            extra={
                "dataset_version_id": version_id,
                "securities": held.securities.dataset_version_id,
                "records": held.records,
                "adjusted": held.adjusted.dataset_version_id,
                "rows": report.rows,
                "content_hash": content_hash,
            },
        )
        return SecurityDividendsBuildResult(
            status="created", dataset_version_id=version_id, **found
        )

    def work_out(
        self, held: _Versions, progress: Progress | None = None
    ) -> tuple[pa.Table, SecurityDividendsReport]:
        """The rows of the versions ``held``, in security then day order, and their
        counts. Nothing is written."""
        say = progress or (lambda message: None)
        manifest = held.securities.manifest
        last_day = (manifest.end - _EPOCH).days

        # ------------------------------------------------------------ the records
        try:
            table = self._records.read_table(held.records)
        except FileNotFoundError as exc:
            raise ValueError(str(exc)) from exc
        if corporate_action_records_content_hash(table) != held.records_content_hash:
            raise ValueError(
                f"corporate action records {held.records}: the file does not match its "
                "registration (another content hash)"
            )
        frame = table.select(
            ["kind", "symbol", "cash", "old_rate", "new_rate", "special", "new_symbol"]
        ).to_pandas()
        frame["day"] = np.asarray(
            table["day"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype=np.int64
        )
        stock = (
            table.filter(pc.equal(table["kind"], STOCK_DIVIDENDS))
            .select(["symbol", "day", "raw"])
            .to_pylist()
        )
        records_read = table.num_rows
        del table
        if len(frame) and int(frame["day"].max()) > last_day:
            raise ValueError(
                f"corporate action records {held.records}: a record is of a day after "
                f"{manifest.end}, the securities' last"
            )
        named = frame["symbol"].notna()
        changes = frame[(frame["kind"] == NAME_CHANGES) & named & frame["new_symbol"].notna()]
        letters = sorted(
            set(frame.loc[named, "symbol"])
            | set(changes["new_symbol"])
            | {piece.symbol for security in manifest.securities for piece in security.pieces}
        )
        if len(letters) > 1 << TICK_BITS:
            raise ValueError(f"{len(letters)} tickers are more than can be numbered")
        number = {name: at for at, name in enumerate(letters)}
        cash_dividends = int((frame["kind"] == CASH_DIVIDENDS).sum())
        frame = frame[named].copy()
        frame["tick"] = frame["symbol"].map(number).astype(np.int64)

        cash_rows = frame[frame["kind"] == CASH_DIVIDENDS]
        paid = cash_rows[cash_rows["cash"].notna() & (cash_rows["cash"] > 0)]
        days = ticker_days(
            paid["tick"].to_numpy(np.int64),
            paid["day"].to_numpy(np.int64),
            paid["cash"].to_numpy(np.float64),
            np.array([value is True or value == 1 for value in paid["special"]], dtype=bool),
        )
        splits: list[tuple[int, int, float]] = []
        ratios = frame[
            frame["kind"].isin(SPLITS) & frame["old_rate"].notna() & frame["new_rate"].notna()
        ]
        for tick, on, old_rate, new_rate in zip(
            ratios["tick"], ratios["day"], ratios["old_rate"], ratios["new_rate"], strict=True
        ):
            if old_rate > 0 and new_rate > 0:
                splits.append((int(tick), int(on), float(old_rate) / float(new_rate)))
        for item in stock:
            # A stock dividend's own field, read from the item as it came: so many new
            # shares a share held.
            try:
                rate = float(json.loads(item["raw"]).get("rate"))
            except (TypeError, ValueError):
                continue
            if rate > 0 and item["symbol"] in number:
                on = (item["day"] - _EPOCH).days
                splits.append((number[item["symbol"]], on, 1.0 / (1.0 + rate)))
        others = frame[frame["kind"] != CASH_DIVIDENDS]
        other_days = set(zip(others["tick"].tolist(), others["day"].tolist(), strict=True))
        renames = {
            (number[old], number[new])
            for old, new in zip(changes["symbol"], changes["new_symbol"], strict=True)
        }
        cash_not_read = cash_dividends - len(paid)
        del frame, cash_rows, paid, ratios, others, changes, stock
        say(
            f"{records_read} records read: {len(days.tick)} ticker-days of cash dividends "
            f"under {len(np.unique(days.tick))} tickers"
        )

        # ------------------------------------------------------------ the bars
        steps, without_adjusted = self._steps(held, say)
        looked_up = [
            (security.security_id, number[piece.symbol])
            for security in manifest.securities
            for piece in security.pieces
        ]

        # ------------------------------------------------------------ the sorting
        sorting = sort_records(steps, days, looked_up, renames, change=self._change)
        say(
            f"{sorting.counts['stretches']} stretches over "
            f"{sorting.counts['ticker_days_owned']} of {len(days.tick)} ticker-days"
        )
        columns, counts = read_security_dividends(
            steps, days, sorting, splits=splits, other_days=other_days
        )
        rows = len(columns["verdict"])
        made = pa.Table.from_arrays(
            [
                pa.array(columns["security_id"], type=pa.int32()),
                pa.array(columns["day"], type=pa.int32()).cast(pa.date32()),
                pa.array(columns["verdict"], type=pa.string()),
                pa.array(
                    [letters[tick] if tick >= 0 else None for tick in columns["tick"]],
                    type=pa.string(),
                ),
                pa.array(columns["by_stretch"], type=pa.bool_()),
                pa.array(
                    [owner if owner >= 0 else None for owner in columns["owner_id"]],
                    type=pa.int32(),
                ),
                pa.array(columns["part"], type=pa.float64()),
                pa.array(columns["allowance"], type=pa.float64()),
                pa.array(columns["close_before"], type=pa.float64()),
                pa.array(columns["cash"], type=pa.float64()),
                pa.array(columns["records"], type=pa.int32()),
                pa.array(columns["special"], type=pa.bool_()),
            ],
            schema=SECURITY_DIVIDENDS_SCHEMA,
        )
        report = SecurityDividendsReport(
            **counts,
            securities=len(manifest.securities),
            bars_without_adjusted=without_adjusted,
            records=records_read,
            cash_dividends=cash_dividends,
            cash_dividends_not_read=cash_not_read,
            splits=len(splits),
            name_changes=len(renames),
            first_day=_day(min(columns["day"])) if rows else None,
            last_day=_day(max(columns["day"])) if rows else None,
        )
        say(f"{rows} rows: " + ", ".join(f"{name} {counts[name]}" for name in VERDICTS))
        return made, report

    # ----------------------------------------------------------------- private

    def _versions(self, records: str, adjusted: str) -> _Versions:
        """The three versions, each as registered. Raises _Refused with the reason."""
        try:
            lookups = load_bar_lookups(self._session, adjusted, base_path=self._base_path)
        except BarLookupsLoadError as exc:
            raise _Refused(str(exc)) from exc
        plan = lookups.plan
        if plan.adjustment != ADJUSTED or plan.securities is None:
            raise _Refused(
                f"bar lookups {adjusted} hold bars as traded, not the adjusted bars of a "
                "securities version"
            )
        try:
            securities = load_securities(self._session, plan.securities, base_path=self._base_path)
        except SecuritiesLoadError as exc:
            raise _Refused(str(exc)) from exc
        if securities.content_hash != plan.securities_content_hash:
            raise _Refused(
                f"bar lookups {adjusted} were pulled for securities {plan.securities} as they "
                "were then: the securities registered now hold other bars"
            )
        if securities.manifest.end >= HOLDOUT_START:
            raise _Refused(
                f"the securities end on {securities.manifest.end}; nothing from "
                f"{HOLDOUT_START} on (the holdout) is sorted"
            )

        row = DatasetVersionsRepository(self._session).get_by_dataset_version_id(records)
        if row is None:
            raise _Refused(f"dataset version {records} is not registered in this database")
        metadata: dict[str, Any] = row.metadata_json if isinstance(row.metadata_json, dict) else {}
        if (
            row.dataset_name != CORPORATE_ACTION_RECORDS_DATASET.dataset_key
            or metadata.get("dataset_lifecycle") != CORPORATE_ACTION_RECORDS_LIFECYCLE
        ):
            raise _Refused(
                f"dataset version {records} is a {row.dataset_name} version, not corporate "
                "action records"
            )
        if row.validation_status != "validated":
            raise _Refused(
                f"corporate action records {records} is registered as "
                f"{row.validation_status!r}, not validated"
            )
        content_hash = metadata.get("content_hash")
        if not isinstance(content_hash, str):
            raise _Refused(
                f"corporate action records {records} is registered without its content hash"
            )
        if metadata.get("securities") != securities.dataset_version_id:
            raise _Refused(
                f"corporate action records {records} were pulled for securities "
                f"{metadata.get('securities')}, the adjusted bars {adjusted} for "
                f"{securities.dataset_version_id}"
            )
        return _Versions(
            securities=securities,
            adjusted=lookups,
            records=records,
            records_content_hash=content_hash,
        )

    def _steps(self, held: _Versions, say: Progress) -> tuple[Steps, int]:
        """Every security's step rows, and how many of its bars have no adjusted bar.

        The adjusted bars are read whole first (a close by its lookup and session),
        then the bars as traded a part at a time, each meeting its adjusted close."""
        version = held.adjusted.dataset_version_id
        plan = held.adjusted.plan
        symbol_ids: dict[str, int] = {}
        keys_held: list[np.ndarray] = []
        closes_held: list[np.ndarray] = []
        digests: Digests = {}
        for count, part in enumerate(plan.parts, start=1):
            read = self._adjusted.read_part(version, part.name)
            digests.update(part_digests(read, part).digests)
            if read.num_rows:
                encoded = read["symbol"].combine_chunks().dictionary_encode()
                codes = np.asarray(encoded.indices.to_numpy(zero_copy_only=False))
                ids = np.array(
                    [
                        symbol_ids.setdefault(symbol, len(symbol_ids))
                        for symbol in encoded.dictionary.to_pylist()
                    ],
                    dtype=np.uint64,
                )
                asof = np.asarray(
                    read["asof"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype=np.uint64
                )
                sessions = np.asarray(
                    read["session"].cast(pa.int32()).to_numpy(zero_copy_only=False),
                    dtype=np.uint64,
                )
                keys_held.append((ids[codes] << _S32) | (asof << _S16) | sessions)
                closes_held.append(
                    np.asarray(read["close"].to_numpy(zero_copy_only=False), dtype=np.float64)
                )
            if count % 500 == 0 or count == len(plan.parts):
                say(f"read {count} of {len(plan.parts)} parts of adjusted bars")
        if bar_lookups_content_hash(digests) != held.adjusted.content_hash:
            raise ValueError(
                f"bar lookups {version}: the files do not match their registration "
                "(another content hash)"
            )
        keys = np.concatenate(keys_held) if keys_held else np.empty(0, dtype=np.uint64)
        order = np.argsort(keys, kind="stable")
        keys = keys[order]
        restated = (np.concatenate(closes_held) if closes_held else np.empty(0))[order]
        del keys_held, closes_held, order

        securities = held.securities.dataset_version_id
        manifest = held.securities.manifest
        # One array a column, the manifest's size, filled a part at a time: some
        # fourteen million bars on the worker are not held twice.
        expected = sum(security.bars for security in manifest.securities)
        owner, day, lookup = (np.empty(expected, dtype=np.int64) for _ in range(3))
        close, adjusted = (np.empty(expected, dtype=np.float64) for _ in range(2))
        filled = 0
        names = self._securities.part_names(securities)
        for count, name in enumerate(names, start=1):
            part_table = self._securities.read_part(securities, name)
            encoded = part_table["symbol"].combine_chunks().dictionary_encode()
            codes = np.asarray(encoded.indices.to_numpy(zero_copy_only=False))
            ids = np.array(
                [
                    np.uint64(symbol_ids[symbol]) if symbol in symbol_ids else _NO_TICKER
                    for symbol in encoded.dictionary.to_pylist()
                ],
                dtype=np.uint64,
            )
            symbol = ids[codes] if len(codes) else np.empty(0, dtype=np.uint64)
            asof = np.asarray(
                part_table["asof"].cast(pa.int32()).to_numpy(zero_copy_only=False),
                dtype=np.uint64,
            )
            sessions = np.asarray(
                part_table["session"].cast(pa.int32()).to_numpy(zero_copy_only=False),
                dtype=np.int64,
            )
            key = (symbol << _S32) | (asof << _S16) | sessions.astype(np.uint64)
            at = np.minimum(np.searchsorted(keys, key), max(len(keys) - 1, 0))
            met = keys[at] == key if len(keys) else np.zeros(len(key), dtype=bool)
            some = slice(filled, filled + part_table.num_rows)
            filled += part_table.num_rows
            if filled > expected:
                raise ValueError(
                    f"securities {securities}: the parts hold more bars than the manifest's "
                    f"{expected}"
                )
            owner[some] = part_table["security_id"].to_numpy(zero_copy_only=False)
            day[some] = sessions
            close[some] = part_table["close"].to_numpy(zero_copy_only=False)
            adjusted[some] = np.where(met, restated[at] if len(keys) else np.nan, np.nan)
            lookup[some] = (symbol.astype(np.int64) << 16) | asof.astype(np.int64)
            if count % 10 == 0 or count == len(names):
                say(f"read {count} of {len(names)} parts of the securities: {filled} bars")
        del keys, restated
        if filled != expected:
            raise ValueError(
                f"securities {securities}: the parts hold {filled} bars, the manifest {expected}"
            )
        ids_held = np.array(sorted(s.security_id for s in manifest.securities), dtype=np.int64)
        places = np.minimum(np.searchsorted(ids_held, owner), max(len(ids_held) - 1, 0))
        if len(owner) and not (len(ids_held) and bool((ids_held[places] == owner).all())):
            raise ValueError(f"securities {securities}: a bar is of a security the manifest lacks")
        del places
        whole = (owner << DAY_BITS) | day
        if len(whole) > 1 and not bool((whole[1:] > whole[:-1]).all()):
            # Not in security then day order as stored: put so, a column at a time.
            order = np.argsort(whole, kind="stable")
            for values in (owner, day, close, adjusted, lookup):
                values[:] = values[order]
            del order
        del whole
        try:
            steps = security_steps(owner, day, close, adjusted, lookup)
        except ValueError as exc:
            raise ValueError(f"securities {securities}: {exc}") from exc
        without = int(np.isnan(adjusted).sum())
        say(
            f"{steps.bars} bars of {len(ids_held)} securities: {without} with no adjusted "
            f"bar, {steps.not_read} not read, {len(steps.part)} step rows"
        )
        return steps, without

    def _already_built(self, held: _Versions, content_hash: str) -> str | None:
        """The newest registered version, when it holds these rows of these versions."""
        row = DatasetVersionsRepository(self._session).get_latest_validated(
            dataset_name=SECURITY_DIVIDENDS_DATASET.dataset_key, price_basis=PriceBasis.RAW
        )
        metadata = (row.metadata_json or {}) if row is not None else {}
        if (
            metadata.get("records") == held.records
            and metadata.get("adjusted") == held.adjusted.dataset_version_id
            and metadata.get("content_hash") == content_hash
        ):
            return str(row.dataset_version_id) if row is not None else None
        return None

    def _write_and_register(
        self,
        table: pa.Table,
        held: _Versions,
        *,
        content_hash: str,
        now_utc: datetime,
        report: SecurityDividendsReport,
    ) -> str:
        version_id = generate_dataset_version(SECURITY_DIVIDENDS_DATASET.dataset_key)
        root = dataset_version_root(self._base_path, SECURITY_DIVIDENDS_DATASET, version_id)
        write_table(table, SECURITY_DIVIDENDS_DATASET, self._base_path, version_id)
        try:
            again = self._repository.read_table(version_id)
            if again.num_rows != table.num_rows or (
                security_dividends_content_hash(again) != content_hash
            ):
                raise ValueError(
                    f"security dividends {version_id}: what was written does not read back "
                    "as it was worked out; nothing is registered"
                )
            files = [
                (path, compute_file_checksum(path))
                for path in sorted(p for p in root.rglob("*.parquet") if p.is_file())
            ]
            securities = held.securities.dataset_version_id
            # The version row before any checksum row: ``checksums`` references it.
            DatasetRegistrationService(session=self._session).register(
                DatasetVersion(
                    dataset_version_id=version_id,
                    dataset_name=SECURITY_DIVIDENDS_DATASET.dataset_key,
                    created_at=now_utc,
                    source=SECURITY_DIVIDENDS_SOURCE,
                    price_basis=PriceBasis.RAW,
                    interval=BarInterval.ONE_DAY,
                    schema_version=SECURITY_DIVIDENDS_DATASET.schema_version,
                    symbol_coverage=report.securities_with_dividends,
                    date_coverage_start=report.first_day,
                    date_coverage_end=report.last_day,
                    validation_status="validated",
                    checksum=staged.aggregate_checksum(files),
                    source_manifest={
                        "pipeline": SECURITY_DIVIDENDS_SOURCE,
                        "securities": securities,
                        "records": held.records,
                        "adjusted": held.adjusted.dataset_version_id,
                    },
                    metadata_json={
                        "dataset_lifecycle": SECURITY_DIVIDENDS_LIFECYCLE,
                        "content_hash": content_hash,
                        "securities": securities,
                        "securities_content_hash": held.securities.content_hash,
                        "records": held.records,
                        "records_content_hash": held.records_content_hash,
                        "adjusted": held.adjusted.dataset_version_id,
                        "adjusted_content_hash": held.adjusted.content_hash,
                        # A reset keeps the versions a built one was made from.
                        "source_versions": [
                            securities,
                            held.records,
                            held.adjusted.dataset_version_id,
                        ],
                        "rule": {
                            "change": self._change,
                            "fewest_fits_under_other_letters": FEWEST_FITS,
                            "most_fit_days_shared": MOST_SHARED,
                            "test": "research/event_test/dividend_dates.py",
                        },
                        "dividends": list(DIVIDENDS),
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
            # Never leave an unregistered version on disk. Nothing was asked of anyone
            # to make it: the same command makes it again.
            shutil.rmtree(root, ignore_errors=True)
            raise
        return version_id


# ------------------------------------------------------------------ the table


def security_dividends_content_hash(table: pa.Table) -> str:
    """sha256 over every row in security then day order. Two builds that hold the same
    rows give the same value whatever their version ids."""
    ordered = table.select(SECURITY_DIVIDENDS_SCHEMA.names).sort_by(
        [("security_id", "ascending"), ("session", "ascending")]
    )
    digest = hashlib.sha256()
    digest.update(f"{ordered.num_rows}\n".encode())

    def take(values: Any, kind: str) -> None:
        # Between two columns, so a value cannot pass from the end of one to the next.
        digest.update(b"\x1f")
        digest.update(np.asarray(values, dtype=kind).tobytes())

    take(ordered["security_id"].to_numpy(zero_copy_only=False), "<i4")
    take(ordered["session"].cast(pa.int32()).to_numpy(zero_copy_only=False), "<i4")
    take(ordered["owner_id"].fill_null(-1).to_numpy(zero_copy_only=False), "<i4")
    take(ordered["records"].to_numpy(zero_copy_only=False), "<i4")
    for name in ("part", "allowance", "close_before"):
        take(ordered[name].to_numpy(zero_copy_only=False), "<f8")
    # Nothing where there is no amount: a made-up amount could not pass for none.
    take(ordered["cash"].is_null().to_numpy(zero_copy_only=False), "u1")
    take(ordered["cash"].fill_null(0.0).to_numpy(zero_copy_only=False), "<f8")
    take(ordered["by_stretch"].to_numpy(zero_copy_only=False), "u1")
    special = ordered["special"].to_pylist()
    take([2 if value is None else int(value) for value in special], "u1")
    for name in ("verdict", "symbol"):
        digest.update(b"\x1f")
        for value in ordered[name].to_pylist():
            digest.update(b"\x00" if value is None else value.encode())
            digest.update(b"\x1e")
    return digest.hexdigest()
