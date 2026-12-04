"""Build the ranks of a securities version (the wider bench, step 2c).

Reads every bar of the securities as traded, lays a day's trading in dollars out as one
table of securities by sessions, and on each calendar month's first session ranks every
security by its middle day over the three calendar months before. What a rank is, and
why it reads the days it reads, is said where it is worked out
(``universe/services/security_ranks.py``).

- **Nothing is asked of anyone.** The ranks are arithmetic on bars already stored, so a
  second build of the same securities gives the same ranks: when the newest registered
  version already holds them, nothing is written (``up_to_date``).
- **Every rank is stored**, not the first few hundred. How many names a bench holds, how
  far a name may fall before it leaves, and who is counted are read off the stored
  ranks when a bench is cut; none of the three is decided here.
- **A session is a day some security has a bar on.** With every listed share in the
  table that is the exchange's own calendar, and no calendar is asked for.
- **What is read is held against the manifest** before a rank is worked out: the bars
  counted, each one of a security the manifest names, no security with two bars of one
  day. A table that fails any of these is not ranked.
- **Written whole or not at all, and read back from disk** before it is registered.
"""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.securities_loader import (
    Securities,
    SecuritiesLoadError,
    load_securities,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.contracts.runtime.security_ranks import (
    SECURITY_RANKS_LIFECYCLE,
    SECURITY_RANKS_SOURCE,
    SecurityRanksBuildResult,
    SecurityRanksReport,
)
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.runtime.services.dataset_registration_service import (
    DatasetRegistrationService,
)
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import SECURITY_RANKS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root
from autonomous_trading_platform.storage.parquet.repositories.parquet_securities_repository import (
    ParquetSecuritiesRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_security_ranks_repository import (
    ParquetSecurityRanksRepository,
)
from autonomous_trading_platform.storage.parquet.schemas import SECURITY_RANKS_SCHEMA
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.parquet.writer import write_table
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork
from autonomous_trading_platform.universe.services.security_ranks import (
    MONTHS_BEFORE,
    middles,
    rank_windows,
    ranks,
)

logger = get_logger(__name__)

Progress = Callable[[str], None]

# A column of ``dataset_versions`` that means nothing for this dataset: a rank is of a
# month's first session, not of every day.
REGISTRY_STAND_INS = ["interval"]
_EPOCH = date(1970, 1, 1)
_WHOLE_NUMBERS = ("security_id", "rank", "window_sessions", "window_bars", "window_traded_bars")


def _day(number: int) -> date:
    return date.fromordinal(_EPOCH.toordinal() + int(number))


class SecurityRanksService:
    def __init__(
        self,
        session: Session,
        *,
        base_path: str | Path | None = None,
        months_before: int = MONTHS_BEFORE,
    ) -> None:
        self._session = session
        self._base_path = Path(base_path) if base_path is not None else get_data_root()
        self._months_before = months_before
        self._securities = ParquetSecuritiesRepository(base_path=self._base_path)
        self._repository = ParquetSecurityRanksRepository(base_path=self._base_path)

    def build(
        self,
        *,
        securities: str,
        now_utc: datetime,
        plan_only: bool = False,
        progress: Progress | None = None,
    ) -> SecurityRanksBuildResult:
        """Work out the ranks of ``securities`` (a dataset version id) and, unless
        ``plan_only``, write and register them.

        Raises ValueError when the securities' files do not hold what their manifest
        says, or when what was written does not read back as it was worked out.
        """
        say = progress or (lambda message: None)
        found: dict[str, Any] = {"securities": securities, "months_before": self._months_before}
        try:
            held = load_securities(self._session, securities, base_path=self._base_path)
        except SecuritiesLoadError as exc:
            return SecurityRanksBuildResult(status="refused", errors=[str(exc)], **found)
        if held.manifest.end >= HOLDOUT_START:
            return SecurityRanksBuildResult(
                status="refused",
                errors=[
                    f"the securities end on {held.manifest.end}; nothing from {HOLDOUT_START} "
                    "on (the holdout) is ranked"
                ],
                **found,
            )

        table, report = self.work_out(held, say)
        found["report"] = report
        if not report.rank_days:
            return SecurityRanksBuildResult(
                status="refused",
                errors=[
                    f"the securities hold {report.sessions} session(s): no month's first "
                    f"session has {self._months_before} calendar month(s) of sessions before it"
                ],
                **found,
            )
        content_hash = security_ranks_content_hash(table)
        found["content_hash"] = content_hash
        if plan_only:
            return SecurityRanksBuildResult(status="planned", **found)

        already = self._already_built(held.dataset_version_id, content_hash)
        if already is not None:
            return SecurityRanksBuildResult(
                status="up_to_date", dataset_version_id=already, **found
            )
        version_id = self._write_and_register(
            table, held, content_hash=content_hash, now_utc=now_utc, report=report
        )
        logger.info(
            "security_ranks.created",
            extra={
                "dataset_version_id": version_id,
                "securities": held.dataset_version_id,
                "rank_days": report.rank_days,
                "rows": report.rows,
                "content_hash": content_hash,
            },
        )
        return SecurityRanksBuildResult(status="created", dataset_version_id=version_id, **found)

    def work_out(
        self, held: Securities, progress: Progress | None = None
    ) -> tuple[pa.Table, SecurityRanksReport]:
        """The ranks of the securities ``held``, in rank day then rank order, and their
        counts. Nothing is written."""
        say = progress or (lambda message: None)
        version = held.dataset_version_id
        manifest = held.manifest
        ids = np.array(sorted(s.security_id for s in manifest.securities), dtype=np.int32)

        read: tuple[list[np.ndarray], ...] = ([], [], [], [])
        names = self._securities.part_names(version)
        for number, name in enumerate(names, start=1):
            part = self._securities.read_part(version, name)
            closes = np.asarray(part["close"].to_numpy(zero_copy_only=False), dtype=np.float64)
            volumes = np.asarray(part["volume"].to_numpy(zero_copy_only=False), dtype=np.float64)
            read[0].append(
                np.asarray(part["security_id"].to_numpy(zero_copy_only=False), dtype=np.int32)
            )
            read[1].append(
                np.asarray(
                    part["session"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype=np.int32
                )
            )
            read[2].append(closes * volumes)
            read[3].append(volumes > 0)
            say(f"read part {number} of {len(names)}: {part.num_rows} bars")
        owner = np.concatenate(read[0]) if names else np.empty(0, dtype=np.int32)
        days = np.concatenate(read[1]) if names else np.empty(0, dtype=np.int32)
        day_dollars = np.concatenate(read[2]) if names else np.empty(0, dtype=np.float64)
        day_traded = np.concatenate(read[3]) if names else np.empty(0, dtype=bool)
        del read

        expected = sum(security.bars for security in manifest.securities)
        if len(owner) != expected:
            raise ValueError(
                f"securities {version}: the parts hold {len(owner)} bars, the manifest {expected}"
            )
        rows = np.minimum(np.searchsorted(ids, owner), max(len(ids) - 1, 0))
        if len(owner) and not (len(ids) and bool((ids[rows] == owner).all())):
            raise ValueError(f"securities {version}: a bar is of a security the manifest lacks")
        if not bool(np.isfinite(day_dollars).all()) or bool((day_dollars < 0).any()):
            raise ValueError(f"securities {version}: a bar's close times its volume is no amount")

        sessions = np.unique(days)
        columns = np.searchsorted(sessions, days)
        dollars = np.zeros((len(ids), len(sessions)), dtype=np.float64)
        has_bar = np.zeros((len(ids), len(sessions)), dtype=bool)
        traded = np.zeros((len(ids), len(sessions)), dtype=bool)
        dollars[rows, columns] = day_dollars
        has_bar[rows, columns] = True
        traded[rows, columns] = day_traded
        if int(has_bar.sum()) != len(owner):
            raise ValueError(f"securities {version}: a security holds two bars of one day")
        del owner, days, day_dollars, day_traded, rows, columns
        say(f"{expected} bars laid out: {len(ids)} securities by {len(sessions)} sessions")

        windows = rank_windows(sessions, self._months_before)
        made: tuple[list[np.ndarray], ...] = ([], [], [], [], [], [], [])
        ever = np.zeros(len(ids), dtype=bool)
        ranked_a_day: list[int] = []
        for window in windows:
            middle = middles(dollars, window)
            rank = ranks(middle)
            placed = np.flatnonzero(rank > 0)
            placed = placed[np.argsort(rank[placed], kind="stable")]
            ever[placed] = True
            ranked_a_day.append(len(placed))
            inside = slice(window.first, window.past)
            made[0].append(np.full(len(placed), window.day, dtype=np.int32))
            made[1].append(ids[placed])
            made[2].append(rank[placed])
            made[3].append(middle[placed])
            made[4].append(np.full(len(placed), window.sessions, dtype=np.int32))
            made[5].append(has_bar[placed, inside].sum(axis=1).astype(np.int32))
            made[6].append(traded[placed, inside].sum(axis=1).astype(np.int32))
        say(f"{len(windows)} rank day(s) ranked")

        table = _ranks_table(made) if windows else SECURITY_RANKS_SCHEMA.empty_table()
        report = SecurityRanksReport(
            securities=len(ids),
            bars_read=expected,
            sessions=len(sessions),
            first_session=_day(sessions[0]) if len(sessions) else None,
            last_session=_day(sessions[-1]) if len(sessions) else None,
            rank_days=len(windows),
            first_rank_day=_day(windows[0].day) if windows else None,
            last_rank_day=_day(windows[-1].day) if windows else None,
            window_sessions_fewest=min((window.sessions for window in windows), default=0),
            window_sessions_most=max((window.sessions for window in windows), default=0),
            rows=table.num_rows,
            ranked_fewest=min(ranked_a_day, default=0),
            ranked_most=max(ranked_a_day, default=0),
            securities_ever_ranked=int(ever.sum()),
            securities_never_ranked=int((~ever).sum()),
        )
        return table, report

    # ----------------------------------------------------------------- private

    def _already_built(self, securities: str, content_hash: str) -> str | None:
        """The newest registered version, when it holds these ranks of these securities."""
        row = DatasetVersionsRepository(self._session).get_latest_validated(
            dataset_name=SECURITY_RANKS_DATASET.dataset_key, price_basis=PriceBasis.RAW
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
        report: SecurityRanksReport,
    ) -> str:
        version_id = generate_dataset_version(SECURITY_RANKS_DATASET.dataset_key)
        root = dataset_version_root(self._base_path, SECURITY_RANKS_DATASET, version_id)
        write_table(table, SECURITY_RANKS_DATASET, self._base_path, version_id)
        try:
            again = self._repository.read_table(version_id)
            if again.num_rows != table.num_rows or (
                security_ranks_content_hash(again) != content_hash
            ):
                raise ValueError(
                    f"security ranks {version_id}: what was written does not read back as "
                    "it was worked out; nothing is registered"
                )
            files = [
                (path, compute_file_checksum(path))
                for path in sorted(p for p in root.rglob("*.parquet") if p.is_file())
            ]
            # The version row before any checksum row: ``checksums`` references it.
            DatasetRegistrationService(session=self._session).register(
                DatasetVersion(
                    dataset_version_id=version_id,
                    dataset_name=SECURITY_RANKS_DATASET.dataset_key,
                    created_at=now_utc,
                    source=SECURITY_RANKS_SOURCE,
                    # The ranks are of trading as traded.
                    price_basis=PriceBasis.RAW,
                    interval=BarInterval.ONE_DAY,
                    schema_version=SECURITY_RANKS_DATASET.schema_version,
                    symbol_coverage=report.securities_ever_ranked,
                    date_coverage_start=report.first_rank_day,
                    date_coverage_end=report.last_rank_day,
                    validation_status="validated",
                    checksum=staged.aggregate_checksum(files),
                    source_manifest={
                        "pipeline": SECURITY_RANKS_SOURCE,
                        "securities": held.dataset_version_id,
                    },
                    metadata_json={
                        "dataset_lifecycle": SECURITY_RANKS_LIFECYCLE,
                        "content_hash": content_hash,
                        "securities": held.dataset_version_id,
                        "securities_content_hash": held.content_hash,
                        "months_before": self._months_before,
                        "rule": {
                            "rank_day": "the first session of each calendar month",
                            "by": (
                                "the median of close times volume, as traded, over the "
                                "sessions of the calendar months before; a session with no "
                                "bar is nothing traded"
                            ),
                            "ties": "the lower security id first",
                        },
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


def _ranks_table(made: tuple[list[np.ndarray], ...]) -> pa.Table:
    """The ranks as one table of the dataset's columns, the rank days one after another.
    The file may hold the rows in another order (the writer does not keep it); the
    reader puts them back in this one."""
    day, security, rank, middle, sessions, bars, traded = (np.concatenate(held) for held in made)
    return pa.Table.from_arrays(
        [
            pa.array(day, type=pa.int32()).cast(pa.date32()),
            pa.array(security, type=pa.int32()),
            pa.array(rank, type=pa.int32()),
            pa.array(middle, type=pa.float64()),
            pa.array(sessions, type=pa.int32()),
            pa.array(bars, type=pa.int32()),
            pa.array(traded, type=pa.int32()),
        ],
        schema=SECURITY_RANKS_SCHEMA,
    )


def security_ranks_content_hash(table: pa.Table) -> str:
    """sha256 over every row in rank day then rank order. Two builds that hold the same
    ranks give the same value whatever their version ids."""
    ordered = table.sort_by([("rank_day", "ascending"), ("rank", "ascending")])
    digest = hashlib.sha256()
    digest.update(f"{ordered.num_rows}\n".encode())
    days = ordered["rank_day"].cast(pa.int32()).to_numpy(zero_copy_only=False)
    digest.update(np.asarray(days, dtype="<i4").tobytes())
    for name in _WHOLE_NUMBERS:
        # Between two columns, so a value cannot pass from the end of one to the next.
        digest.update(b"\x1f")
        values = ordered[name].to_numpy(zero_copy_only=False)
        digest.update(np.asarray(values, dtype="<i4").tobytes())
    digest.update(b"\x1f")
    middle = ordered["middle_dollars"].to_numpy(zero_copy_only=False)
    digest.update(np.asarray(middle, dtype="<f8").tobytes())
    return digest.hexdigest()
