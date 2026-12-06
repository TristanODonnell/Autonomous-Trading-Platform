"""Build the security adjusted bars of a security dividends version (the wider bench,
step 2c, third part).

Reads three versions already stored: the security dividends, and the adjusted bars and
the securities those were sorted on (the dividends' registration names both). It lays
an adjusted close and an adjusted volume beside each security's bar as traded. The
rule is said where it is worked out (``research/event_test/adjusted_pair.py``).

- **Nothing is asked of anyone.** The rows are arithmetic on what is stored, so a
  second build of the same version gives the same rows: when the newest registered
  version already holds them, nothing is written (``up_to_date``).
- **One version names the other two.** The security dividends were sorted on one
  version of adjusted bars and one of securities, each with its content hash. A
  version registered now with other bars is refused.
- **What is read is held against its registration** before a row is written: the
  dividends, every adjusted bar and every bar as traded against their content hashes.
- **Worked out twice, a part at a time.** Once to know the rows (their content hash,
  their counts); then, when they are to be written, again a part at a time into a
  version with a plan and no seal. Every part is read back from disk and hashed
  before the version is sealed and registered. A securities part holds whole
  securities, and a part here is made of one of them and has its name.
"""

from __future__ import annotations

import hashlib
import shutil
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.adjusted_by_lookup import (
    AdjustedByLookup,
    read_adjusted_by_lookup,
)
from autonomous_trading_platform.application.services.bar_lookups_loader import (
    BarLookups,
    BarLookupsLoadError,
    load_bar_lookups,
)
from autonomous_trading_platform.application.services.securities_loader import (
    Securities,
    SecuritiesLoadError,
    load_securities,
)
from autonomous_trading_platform.application.services.securities_service import (
    securities_content_hash,
    security_digests,
)
from autonomous_trading_platform.application.services.security_dividends_service import (
    security_dividends_content_hash,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.contracts.runtime.security_adjusted_bars import (
    SECURITY_ADJUSTED_BARS_LIFECYCLE,
    SECURITY_ADJUSTED_BARS_SOURCE,
    SecurityAdjustedBarsBuildResult,
    SecurityAdjustedBarsPlan,
    SecurityAdjustedBarsReport,
)
from autonomous_trading_platform.contracts.runtime.security_dividends import (
    SECURITY_DIVIDENDS_LIFECYCLE,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.research.event_test.adjusted_pair import (
    BIG_STEP,
    PRICE_SHOWS,
    VOLUME_COMPARED_FROM,
    VOLUME_TOLERANCE,
    FalseStep,
    Pair,
    adjusted_pair,
)
from autonomous_trading_platform.research.event_test.dividend_dates import LARGEST_DIVIDEND_STEP
from autonomous_trading_platform.research.event_test.security_dividends import (
    ANOTHER_SECURITY,
    DAY_BITS,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.runtime.services.dataset_registration_service import (
    DatasetRegistrationService,
)
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import (
    SECURITY_ADJUSTED_BARS_DATASET,
    SECURITY_DIVIDENDS_DATASET,
)
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root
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
from autonomous_trading_platform.storage.parquet.schemas import SECURITY_ADJUSTED_BARS_SCHEMA
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork

logger = get_logger(__name__)

Progress = Callable[[str], None]

# A column of ``dataset_versions`` that says half of these rows: they hold a bar as
# traded and its adjusted pair, and are registered as the daily history is.
REGISTRY_STAND_INS = ["price_basis"]
# The adjustment a pull of adjusted bars asks the provider for.
ADJUSTED = "all"
RULE: dict[str, float | str] = {
    "a_false_step_is_taken_out_by": "the paying security's ratio",
    "largest_dividend_step": LARGEST_DIVIDEND_STEP,
    "big_step": BIG_STEP,
    "price_shows": PRICE_SHOWS,
    "volume_compared_from": VOLUME_COMPARED_FROM,
    "volume_tolerance": VOLUME_TOLERANCE,
    "worked_out_in": "research/event_test/adjusted_pair.py",
}
_EPOCH = date(1970, 1, 1)
# Stands for no count of trades where a digest is made: a count is never under zero.
_NO_COUNT = -1


def _day(number: int) -> date:
    return date.fromordinal(_EPOCH.toordinal() + int(number))


class _Refused(Exception):
    """The version named cannot be built from; the result says why."""


@dataclass(frozen=True)
class _Versions:
    dividends: str
    dividends_content_hash: str
    securities: Securities
    adjusted: BarLookups


@dataclass(frozen=True, eq=False)
class _Read:
    """What every part is worked out from, read once."""

    restated: AdjustedByLookup
    # Each security's steps that are another security's dividend.
    false_steps: dict[int, list[FalseStep]]
    # Every security and day the security dividends have a row for, as one number.
    dividend_days: np.ndarray
    dividend_rows: int
    # The securities' parts, by name.
    names: list[str]


class SecurityAdjustedBarsService:
    def __init__(self, session: Session, *, base_path: str | Path | None = None) -> None:
        self._session = session
        self._base_path = Path(base_path) if base_path is not None else get_data_root()
        self._dividends = ParquetSecurityDividendsRepository(base_path=self._base_path)
        self._adjusted = ParquetBarLookupsRepository(base_path=self._base_path)
        self._securities = ParquetSecuritiesRepository(base_path=self._base_path)
        self._repository = ParquetSecurityAdjustedBarsRepository(base_path=self._base_path)

    def build(
        self,
        *,
        dividends: str,
        now_utc: datetime,
        plan_only: bool = False,
        progress: Progress | None = None,
    ) -> SecurityAdjustedBarsBuildResult:
        """Lay the adjusted pair beside the bars of the securities that ``dividends`` (a
        dataset version id of security dividends) was sorted on and, unless
        ``plan_only``, write and register the rows.

        Raises ValueError when a version's files do not hold what it was registered
        with, or when what was written does not read back as it was worked out.
        """
        say = progress or (lambda message: None)
        found: dict[str, Any] = {"dividends": dividends}
        try:
            held = self._versions(dividends)
        except _Refused as exc:
            return SecurityAdjustedBarsBuildResult(status="refused", errors=[str(exc)], **found)
        found["securities"] = held.securities.dataset_version_id
        found["adjusted"] = held.adjusted.dataset_version_id

        read = self._read(held, say)
        content_hash, report = self._work_out(held, read, say)
        found["report"] = report
        found["content_hash"] = content_hash
        if plan_only:
            return SecurityAdjustedBarsBuildResult(status="planned", **found)

        already = self._already_built(held, content_hash)
        if already is not None:
            return SecurityAdjustedBarsBuildResult(
                status="up_to_date", dataset_version_id=already, **found
            )
        version_id = self._write_and_register(
            held, read, content_hash=content_hash, now_utc=now_utc, report=report, say=say
        )
        logger.info(
            "security_adjusted_bars.created",
            extra={
                "dataset_version_id": version_id,
                "dividends": held.dividends,
                "securities": held.securities.dataset_version_id,
                "adjusted": held.adjusted.dataset_version_id,
                "rows": report.rows,
                "content_hash": content_hash,
            },
        )
        return SecurityAdjustedBarsBuildResult(
            status="created", dataset_version_id=version_id, **found
        )

    # ----------------------------------------------------------------- private

    def _versions(self, dividends: str) -> _Versions:
        """The three versions, each as registered. Raises _Refused with the reason."""
        row = DatasetVersionsRepository(self._session).get_by_dataset_version_id(dividends)
        if row is None:
            raise _Refused(f"dataset version {dividends} is not registered in this database")
        metadata: dict[str, Any] = row.metadata_json if isinstance(row.metadata_json, dict) else {}
        if (
            row.dataset_name != SECURITY_DIVIDENDS_DATASET.dataset_key
            or metadata.get("dataset_lifecycle") != SECURITY_DIVIDENDS_LIFECYCLE
        ):
            raise _Refused(
                f"dataset version {dividends} is a {row.dataset_name} version, not security "
                "dividends"
            )
        if row.validation_status != "validated":
            raise _Refused(
                f"security dividends {dividends} is registered as "
                f"{row.validation_status!r}, not validated"
            )
        content_hash = metadata.get("content_hash")
        adjusted, securities = metadata.get("adjusted"), metadata.get("securities")
        if not (
            isinstance(content_hash, str)
            and isinstance(adjusted, str)
            and isinstance(securities, str)
        ):
            raise _Refused(
                f"security dividends {dividends} is registered without its content hash, "
                "its adjusted bars or its securities"
            )
        try:
            lookups = load_bar_lookups(self._session, adjusted, base_path=self._base_path)
        except BarLookupsLoadError as exc:
            raise _Refused(str(exc)) from exc
        if lookups.plan.adjustment != ADJUSTED or lookups.plan.securities != securities:
            raise _Refused(
                f"bar lookups {adjusted} are not the adjusted bars of securities {securities}"
            )
        if lookups.content_hash != metadata.get("adjusted_content_hash"):
            raise _Refused(
                f"security dividends {dividends} were sorted on bar lookups {adjusted} as "
                "they were then: the adjusted bars registered now hold other bars"
            )
        try:
            held = load_securities(self._session, securities, base_path=self._base_path)
        except SecuritiesLoadError as exc:
            raise _Refused(str(exc)) from exc
        if held.content_hash != metadata.get("securities_content_hash"):
            raise _Refused(
                f"security dividends {dividends} were sorted on securities {securities} as "
                "they were then: the securities registered now hold other bars"
            )
        if held.manifest.end >= HOLDOUT_START:
            raise _Refused(
                f"the securities end on {held.manifest.end}; nothing from "
                f"{HOLDOUT_START} on (the holdout) is read"
            )
        return _Versions(
            dividends=dividends,
            dividends_content_hash=content_hash,
            securities=held,
            adjusted=lookups,
        )

    def _read(self, held: _Versions, say: Progress) -> _Read:
        """The dividends and the adjusted bars, each held against its registration."""
        try:
            table = self._dividends.read_table(held.dividends)
        except FileNotFoundError as exc:
            raise ValueError(str(exc)) from exc
        if security_dividends_content_hash(table) != held.dividends_content_hash:
            raise ValueError(
                f"security dividends {held.dividends}: the file does not match its "
                "registration (another content hash)"
            )
        ids = np.asarray(table["security_id"].to_numpy(zero_copy_only=False), dtype=np.int64)
        days = np.asarray(
            table["session"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype=np.int64
        )
        parts = np.asarray(table["part"].to_numpy(zero_copy_only=False), dtype=np.float64)
        allowances = np.asarray(table["allowance"].to_numpy(zero_copy_only=False), dtype=np.float64)
        owners = np.asarray(
            table["owner_id"].fill_null(-1).to_numpy(zero_copy_only=False), dtype=np.int64
        )
        false = np.array(
            [verdict == ANOTHER_SECURITY for verdict in table["verdict"].to_pylist()], dtype=bool
        )
        # One row a security and day, in that order (the repository puts them so).
        keys = (ids << DAY_BITS) | days
        if len(keys) > 1 and not bool((np.diff(keys) > 0).all()):
            raise ValueError(
                f"security dividends {held.dividends}: two rows of one security and day"
            )
        false_steps: dict[int, list[FalseStep]] = {}
        for at in np.flatnonzero(false).tolist():
            wanted = (int(owners[at]) << DAY_BITS) | int(days[at])
            theirs = int(np.searchsorted(keys, wanted))
            # The owner's own step of that day: its row, unless that too is another's.
            has = theirs < len(keys) and keys[theirs] == wanted and not bool(false[theirs])
            false_steps.setdefault(int(ids[at]), []).append(
                FalseStep(
                    security=int(ids[at]),
                    day=int(days[at]),
                    part=float(parts[at]),
                    allowance=float(allowances[at]),
                    owner_part=float(parts[theirs]) if has else None,
                    owner_allowance=float(allowances[theirs]) if has else None,
                )
            )
        say(
            f"{table.num_rows} rows of security dividends read: {int(false.sum())} steps "
            f"that are another security's, in {len(false_steps)} securities"
        )
        restated = read_adjusted_by_lookup(self._adjusted, held.adjusted, say, volumes=True)
        return _Read(
            restated=restated,
            false_steps=false_steps,
            dividend_days=keys,
            dividend_rows=table.num_rows,
            names=self._securities.part_names(held.securities.dataset_version_id),
        )

    def _parts(
        self, held: _Versions, read: _Read
    ) -> Iterator[tuple[str, pa.Table, pa.Table, Pair]]:
        """Each securities part in turn: its name, its rows as stored, the rows made of
        them, and what the rule did. Nothing is written."""
        securities = held.securities.dataset_version_id
        for name in read.names:
            part = self._securities.read_part(securities, name)
            ids = np.asarray(part["security_id"].to_numpy(zero_copy_only=False), dtype=np.int64)
            sessions = np.asarray(
                part["session"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype=np.int64
            )
            asked = read.restated.lookups(part)
            steps = [
                step
                for security in np.unique(ids).tolist()
                for step in read.false_steps.get(int(security), ())
            ]
            try:
                pair = adjusted_pair(
                    ids,
                    sessions,
                    part["close"].to_numpy(zero_copy_only=False),
                    part["volume"].to_numpy(zero_copy_only=False),
                    read.restated.closes_of(asked, sessions),
                    asked,
                    false_steps=steps,
                    dividend_days=read.dividend_days,
                    asked=read.restated.close_of,
                    provider_volume=read.restated.volumes_of(asked, sessions),
                )
            except ValueError as exc:
                raise ValueError(f"securities {securities}, part {name}: {exc}") from exc
            if not bool(
                (np.isfinite(pair.adjusted_close) & (pair.adjusted_close > 0)).all()
                and np.isfinite(pair.adjusted_volume).all()
            ):
                raise ValueError(
                    f"securities {securities}, part {name}: a bar's adjusted pair is not a "
                    "price and a volume"
                )
            made = pa.Table.from_arrays(
                [
                    part["security_id"],
                    part["session"],
                    part["close"],
                    part["volume"],
                    part["trade_count"],
                    pa.array(pair.adjusted_close, type=pa.float64()),
                    pa.array(pair.adjusted_volume, type=pa.float64()),
                ],
                names=SECURITY_ADJUSTED_BARS_SCHEMA.names,
            ).cast(SECURITY_ADJUSTED_BARS_SCHEMA)
            yield name, part, made, pair

    def _work_out(
        self, held: _Versions, read: _Read, say: Progress
    ) -> tuple[str, SecurityAdjustedBarsReport]:
        """The content hash of the rows and their counts. Nothing is written.

        Raises ValueError when the securities' files do not hold what they were
        registered with, or the dividends name a step these bars do not hold."""
        securities = held.securities.dataset_version_id
        manifest = held.securities.manifest
        as_stored: dict[int, str] = {}
        digests: dict[int, str] = {}
        counts: Counter[str] = Counter()
        sets: dict[str, set[int]] = {
            name: set()
            for name in (
                "changed",
                "with_false_steps",
                "of_several_lookups",
                "with_big_steps",
                "as_traded",
            )
        }
        rows = 0
        first: int | None = None
        last: int | None = None
        for count, (name, part, made, pair) in enumerate(self._parts(held, read), start=1):
            try:
                found = security_digests(part)
            except ValueError as exc:
                raise ValueError(f"securities {securities}, part {name}: {exc}") from exc
            again = sorted(set(found) & set(as_stored))
            if again:
                raise ValueError(f"securities {securities}: security {again[0]} is in two parts")
            as_stored.update(found)
            digests.update(pair_digests(made))
            counts.update(pair.counts)
            for which, some in sets.items():
                some |= getattr(pair, which)
            rows += made.num_rows
            if made.num_rows:
                days = made["session"].cast(pa.int32()).to_numpy(zero_copy_only=False)
                first = int(days.min()) if first is None else min(first, int(days.min()))
                last = int(days.max()) if last is None else max(last, int(days.max()))
            if count % 10 == 0 or count == len(read.names):
                say(f"worked out {count} of {len(read.names)} parts: {rows} bars")
        expected = {security.security_id: security.bars for security in manifest.securities}
        if set(as_stored) != set(expected) or rows != sum(expected.values()):
            raise ValueError(
                f"securities {securities}: the parts hold {len(as_stored)} securities and "
                f"{rows} bars, the manifest {len(expected)} and {sum(expected.values())}"
            )
        if securities_content_hash(as_stored) != held.securities.content_hash:
            raise ValueError(
                f"securities {securities}: the files do not match their registration "
                "(another content hash)"
            )
        named = sum(len(steps) for steps in read.false_steps.values())
        if counts["false_steps"] != named:
            raise ValueError(
                f"security dividends {held.dividends}: {named} steps are another "
                f"security's, and {counts['false_steps']} are steps of these securities"
            )
        report = SecurityAdjustedBarsReport(
            **counts,
            securities=len(as_stored),
            dividend_rows=read.dividend_rows,
            false_step_securities=len(sets["with_false_steps"]),
            securities_of_several_lookups=len(sets["of_several_lookups"]),
            securities_with_such_a_step=sorted(sets["with_big_steps"]),
            securities_left_as_traded=sorted(sets["as_traded"]),
            securities_changed=len(sets["changed"]),
            rows=rows,
            parts=len(read.names),
            first_day=_day(first) if first is not None else None,
            last_day=_day(last) if last is not None else None,
        )
        say(
            f"{rows} rows: {report.false_steps} false steps taken out of "
            f"{report.false_step_securities} securities, {report.joins} joins, "
            f"{report.bars_changed} bars changed in {report.securities_changed} securities"
        )
        return security_adjusted_bars_content_hash(digests), report

    def _already_built(self, held: _Versions, content_hash: str) -> str | None:
        """The newest registered version, when it holds these rows of this version."""
        row = DatasetVersionsRepository(self._session).get_latest_validated(
            dataset_name=SECURITY_ADJUSTED_BARS_DATASET.dataset_key, price_basis=PriceBasis.RAW
        )
        metadata = (row.metadata_json or {}) if row is not None else {}
        if (
            metadata.get("dividends") == held.dividends
            and metadata.get("content_hash") == content_hash
        ):
            return str(row.dataset_version_id) if row is not None else None
        return None

    def _write_and_register(
        self,
        held: _Versions,
        read: _Read,
        *,
        content_hash: str,
        now_utc: datetime,
        report: SecurityAdjustedBarsReport,
        say: Progress,
    ) -> str:
        dataset = SECURITY_ADJUSTED_BARS_DATASET
        version_id = generate_dataset_version(dataset.dataset_key)
        root = dataset_version_root(self._base_path, dataset, version_id)
        securities = held.securities.dataset_version_id
        adjusted = held.adjusted.dataset_version_id
        plan = SecurityAdjustedBarsPlan(
            dividends=held.dividends,
            dividends_content_hash=held.dividends_content_hash,
            securities=securities,
            securities_content_hash=held.securities.content_hash,
            adjusted=adjusted,
            adjusted_content_hash=held.adjusted.content_hash,
            rule=RULE,
        )
        try:
            staged.write_plan(dataset, self._base_path, version_id, plan.model_dump_json(indent=2))
            names: list[str] = []
            for name, _, made, _ in self._parts(held, read):
                staged.write_part(made, dataset, self._base_path, version_id, name)
                names.append(name)
            say(f"wrote {len(names)} parts")
            # Every part from disk, as a reader will have it.
            digests: dict[int, str] = {}
            rows = 0
            for name in names:
                again = self._repository.read_part(version_id, name)
                digests.update(pair_digests(again))
                rows += again.num_rows
            if rows != report.rows or security_adjusted_bars_content_hash(digests) != content_hash:
                raise ValueError(
                    f"security adjusted bars {version_id}: what was written does not read "
                    "back as it was worked out; nothing is registered"
                )
            files = [
                (path, compute_file_checksum(path))
                for path in (self._repository.part_path(version_id, name) for name in names)
            ]
            staged.seal(dataset, self._base_path, version_id, row_count=rows, checksum=content_hash)
            # The version row before any checksum row: ``checksums`` references it.
            DatasetRegistrationService(session=self._session).register(
                DatasetVersion(
                    dataset_version_id=version_id,
                    dataset_name=dataset.dataset_key,
                    created_at=now_utc,
                    source=SECURITY_ADJUSTED_BARS_SOURCE,
                    price_basis=PriceBasis.RAW,
                    interval=BarInterval.ONE_DAY,
                    schema_version=dataset.schema_version,
                    symbol_coverage=report.securities,
                    date_coverage_start=report.first_day,
                    date_coverage_end=report.last_day,
                    validation_status="validated",
                    checksum=staged.aggregate_checksum(files),
                    source_manifest={
                        "pipeline": SECURITY_ADJUSTED_BARS_SOURCE,
                        "dividends": held.dividends,
                        "securities": securities,
                        "adjusted": adjusted,
                    },
                    metadata_json={
                        "dataset_lifecycle": SECURITY_ADJUSTED_BARS_LIFECYCLE,
                        "content_hash": content_hash,
                        "dividends": held.dividends,
                        "dividends_content_hash": held.dividends_content_hash,
                        "securities": securities,
                        "securities_content_hash": held.securities.content_hash,
                        "adjusted": adjusted,
                        "adjusted_content_hash": held.adjusted.content_hash,
                        # A reset keeps the versions a built one was made from.
                        "source_versions": [held.dividends, securities, adjusted],
                        "rule": RULE,
                        "holdout_start": HOLDOUT_START.isoformat(),
                        "rows": rows,
                        "parts": len(names),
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


# ------------------------------------------------------------------ the rows


def pair_digests(table: pa.Table) -> dict[int, str]:
    """sha256 of each security in a part: its rows in day order, every column. Raises
    ValueError when a security's rows are not together or not in day order."""
    ids = np.asarray(table["security_id"].to_numpy(zero_copy_only=False), dtype="<i4")
    if len(ids) == 0:
        return {}
    sessions = np.asarray(
        table["session"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype="<i4"
    )
    counts = np.asarray(
        table["trade_count"].fill_null(_NO_COUNT).to_numpy(zero_copy_only=False), dtype="<i8"
    )
    numbers = [
        np.asarray(table[name].to_numpy(zero_copy_only=False), dtype="<f8")
        for name in ("close", "volume", "adjusted_close", "adjusted_volume")
    ]
    new_security = ids[1:] != ids[:-1]
    if bool(np.any(~new_security & (sessions[1:] <= sessions[:-1]))):
        raise ValueError("a security's rows are not in day order")
    firsts = np.concatenate(([0], np.flatnonzero(new_security) + 1)).tolist()
    pasts = [*firsts[1:], len(ids)]
    found: dict[int, str] = {}
    for first, past in zip(firsts, pasts, strict=True):
        security_id = int(ids[first])
        if security_id in found:
            raise ValueError(f"security {security_id}'s rows are not together")
        digest = hashlib.sha256()
        digest.update(f"{past - first}\n".encode())
        for values in (sessions, counts, *numbers):
            # Between two columns, so a value cannot pass from the end of one to the next.
            digest.update(b"\x1f")
            digest.update(values[first:past].tobytes())
        found[security_id] = digest.hexdigest()
    return found


def security_adjusted_bars_content_hash(digests: dict[int, str]) -> str:
    """sha256 over every security's digest in id order. Two builds that hold the same
    rows give the same value whatever their version ids and however the securities
    were shared out between parts."""
    whole = hashlib.sha256()
    for security_id in sorted(digests):
        whole.update(f"{security_id}|{digests[security_id]}\n".encode())
    return whole.hexdigest()
