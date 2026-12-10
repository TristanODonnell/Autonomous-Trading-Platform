"""Cut a bench from versions already stored (the wider bench, step 2d).

A bench is each month's ``top`` most traded securities among those who count. It is
written in the shape the tests already read, so that a test of the wider history is the
test of the 500 handed another history (``contracts/runtime/bench.py``):

- a **daily history**: every bar of every security that is ever a member, under a name
  of its own, with the bench's **manifest** beside the bars (the member spells, the
  ends written off, the days left out);
- its **dividend dates**, tied to that history by its id and its content hash.

- **Nothing is asked of anyone.** A bench is arithmetic on the adjusted bars of the
  securities, their ranks, their dividends and the company list. A second build of the
  same versions with the same settings finds the first and writes nothing
  (``up_to_date``).
- **What is read is held against its registration** before a member is worked out: the
  ranks, the bars and the dividends each give the content hash they were registered
  with, and all four versions are of the same securities.
- **Every bar of a member is kept**, the ones from before it came in and after it left
  among them: a test warms its readings up on them and counts none (``history.py``).
  A bar with no trades is kept too; a test does not read it and counts it so.
- **The rules read the bars a test reads.** Who is a member asks for a bar on the rank
  day (``bench_members.py``); the days left out and the ends written off are read off
  the bars with trades and a price (``bench_bars.py``).
- **Written whole or not at all, and read back from disk** before it is registered.
  The dates are written after the history they name. A build stopped between the two
  leaves a history with no dates; the same command writes the dates alone.
"""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.daily_history_service import (
    daily_history_content_hash,
)
from autonomous_trading_platform.application.services.dividend_dates_service import (
    dividend_dates_content_hash,
    dividend_dates_table,
)
from autonomous_trading_platform.application.services.listed_companies_loader import (
    ListedCompanies,
    ListedCompaniesLoadError,
    load_listed_companies,
)
from autonomous_trading_platform.application.services.securities_loader import (
    Securities,
    SecuritiesLoadError,
    load_securities,
)
from autonomous_trading_platform.application.services.security_adjusted_bars_service import (
    pair_digests,
    security_adjusted_bars_content_hash,
)
from autonomous_trading_platform.application.services.security_dividends_service import (
    security_dividends_content_hash,
)
from autonomous_trading_platform.application.services.security_ranks_service import (
    security_ranks_content_hash,
)
from autonomous_trading_platform.contracts.common.enums import BarInterval, PriceBasis
from autonomous_trading_platform.contracts.runtime.bench import (
    BENCH_SOURCE,
    BenchBuildResult,
    BenchEnd,
    BenchLeftOutDay,
    BenchManifest,
    BenchMember,
    BenchReport,
    BenchSettings,
)
from autonomous_trading_platform.contracts.runtime.daily_history import DAILY_HISTORY_LIFECYCLE
from autonomous_trading_platform.contracts.runtime.dataset_version import DatasetVersion
from autonomous_trading_platform.contracts.runtime.dividend_dates import DIVIDEND_DATES_LIFECYCLE
from autonomous_trading_platform.contracts.runtime.securities import Security
from autonomous_trading_platform.contracts.runtime.security_adjusted_bars import (
    SECURITY_ADJUSTED_BARS_LIFECYCLE,
)
from autonomous_trading_platform.contracts.runtime.security_dividends import (
    SECURITY_DIVIDENDS_LIFECYCLE,
)
from autonomous_trading_platform.contracts.runtime.security_ranks import SECURITY_RANKS_LIFECYCLE
from autonomous_trading_platform.observability.logging import get_logger
from autonomous_trading_platform.research.event_test.dividend_dates import (
    CONFIRMED,
    PRICE_ONLY,
    TOO_SMALL,
)
from autonomous_trading_platform.research.event_test.security_dividend_dates import (
    security_dividend_dates,
)
from autonomous_trading_platform.research.pipeline.holdout import HOLDOUT_START
from autonomous_trading_platform.runtime.services.dataset_registration_service import (
    DatasetRegistrationService,
)
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.compute_checksum import compute_file_checksum
from autonomous_trading_platform.storage.parquet.datasets import (
    DAILY_HISTORY_DATASET,
    DIVIDEND_DATES_DATASET,
    SECURITY_ADJUSTED_BARS_DATASET,
    SECURITY_DIVIDENDS_DATASET,
    SECURITY_RANKS_DATASET,
    ParquetDataset,
)
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root
from autonomous_trading_platform.storage.parquet.repositories.parquet_daily_history_repository import (
    ParquetDailyHistoryRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_dividend_dates_repository import (
    ParquetDividendDatesRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_security_adjusted_bars_repository import (
    ParquetSecurityAdjustedBarsRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_security_dividends_repository import (
    ParquetSecurityDividendsRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_security_ranks_repository import (
    ParquetSecurityRanksRepository,
)
from autonomous_trading_platform.storage.parquet.schemas import DAILY_HISTORY_SCHEMA
from autonomous_trading_platform.storage.parquet.versioning import generate_dataset_version
from autonomous_trading_platform.storage.parquet.writer import write_table
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from autonomous_trading_platform.storage.sor.services.unit_of_work import SorUnitOfWork
from autonomous_trading_platform.universe.services import bench_bars, bench_members

logger = get_logger(__name__)

Progress = Callable[[str], None]

# A column of ``dataset_versions`` that means nothing for either version of a bench.
REGISTRY_STAND_INS = ["price_basis"]
_EPOCH = date(1970, 1, 1)
# A security and a day as one number: no day since 1970 reaches this many.
_DAY_SPAN = 1_000_000


def _day(number: int) -> date:
    return date.fromordinal(_EPOCH.toordinal() + int(number))


def _number(day: date) -> int:
    return day.toordinal() - _EPOCH.toordinal()


def bench_settings(top: int, **given: Any) -> BenchSettings:
    """The settings of a bench of ``top`` securities: the rules' own values, with
    ``given`` in place of any of them."""
    settings: dict[str, Any] = {
        "top": top,
        "margin_percent": bench_members.MARGIN_PERCENT,
        "slack_days": bench_members.SLACK_DAYS,
        "span_days": bench_members.SPAN_DAYS,
        "yearly_at_most": bench_members.YEARLY_AT_MOST,
        "left_out_codes": list(bench_members.LEFT_OUT_CODES),
        "move": bench_bars.MOVE,
        "apart": bench_bars.APART,
        "fall": bench_bars.FALL,
        "last_bars": bench_bars.LAST_BARS,
        "end_slack_days": bench_bars.END_SLACK_DAYS,
    }
    unknown = sorted(set(given) - set(settings))
    if unknown:
        raise ValueError(f"not a setting of a bench: {', '.join(unknown)}")
    settings.update(given)
    made: BenchSettings = BenchSettings.model_validate(settings)
    return made


def bench_name(settings: BenchSettings) -> str:
    """What a bench is registered as: the history's ``index``."""
    return f"bench_top{settings.top}"


class _Refused(Exception):
    """A version named cannot be built from; the result says why."""


@dataclass(frozen=True)
class _Versions:
    adjusted_bars: str
    adjusted_bars_content_hash: str
    ranks: str
    ranks_content_hash: str
    dividends: str
    dividends_content_hash: str
    securities: Securities
    listed: ListedCompanies
    feed: str | None


@dataclass(frozen=True, eq=False)
class BenchBars:
    """What the rules read of the bars: every bar of every security, a security's bars
    together and in day order. Days are whole numbers (days since 1970-01-01)."""

    security_id: np.ndarray
    day: np.ndarray
    close: np.ndarray
    adjusted_close: np.ndarray
    adjusted_volume: np.ndarray


@dataclass(frozen=True, eq=False)
class BenchCut:
    """A bench worked out: who is in it and what a test reads beside its bars."""

    # Each security that is ever a member: its name, its spells, and its last session.
    name_of: dict[int, str]
    spells: dict[int, list[tuple[int, int | None]]]
    last_session: dict[int, int]
    # The ends written off: the security and the day of its last bar with trades.
    written_off: dict[int, int]
    # The days left out: (security, day), a security's together and in day order.
    left_out: list[tuple[int, int]]
    report: BenchReport


def cut_bench(
    *,
    securities: Sequence[Security],
    listed: pd.DataFrame,
    rank_day: np.ndarray,
    rank_security: np.ndarray,
    rank: np.ndarray,
    bars: BenchBars,
    settings: BenchSettings,
) -> BenchCut:
    """Who is in the bench of ``settings``, rank day by rank day, and what its bars say.

    ``securities``: the securities' manifest entries. ``listed``: the company list they
    were made from. The rank rows: one rank day after another, a day's rows by rising
    rank. Nothing is read from disk and nothing is written.

    Raises ValueError when the bars or the ranks are not in order, or an owner of a
    security is not in the company list.
    """
    ids_all = [security.security_id for security in securities]
    last_session = {s.security_id: _number(s.last_session) for s in securities}
    letters = [
        bench_members.last_letters(
            [(_number(piece.last_session), piece.symbol) for piece in security.pieces]
        )
        for security in securities
    ]
    name_of_all = dict(zip(ids_all, bench_members.names(ids_all, letters), strict=True))

    owner_rows = [
        (
            security.security_id,
            int(owner.cik),
            _number(owner.first_filed),
            _number(owner.last_filed),
        )
        for security in securities
        for owner in security.owners
    ]
    owner_security, owner_cik, owner_first, owner_last = (
        np.array([row[at] for row in owner_rows], dtype=np.int64) for at in range(4)
    )

    def days_of(column: str) -> np.ndarray:
        found = pd.to_datetime(listed[column]).to_numpy().astype("datetime64[D]")
        return np.asarray(found.astype(np.int64), dtype=np.int64)

    companies = bench_members.kinds_of_companies(
        listed["cik"].to_numpy(dtype=np.int64),
        days_of("first_filed"),
        days_of("last_filed"),
        listed["filings"].to_numpy(dtype=np.int64),
        listed["sic"].tolist(),
        yearly_at_most=settings.yearly_at_most,
        span_days=settings.span_days,
        left_out_codes=tuple(settings.left_out_codes),
    )

    bar_ids = np.asarray(bars.security_id, dtype=np.int64)
    bar_days = np.asarray(bars.day, dtype=np.int64)
    key = bar_ids * _DAY_SPAN + bar_days
    if len(key) > 1 and not bool((key[1:] > key[:-1]).all()):
        raise ValueError(
            "the bars are not in security then day order, or a security holds two bars of one day"
        )

    r_day = np.asarray(rank_day, dtype=np.int64)
    r_id = np.asarray(rank_security, dtype=np.int64)
    wanted = r_id * _DAY_SPAN + r_day
    at = np.minimum(np.searchsorted(key, wanted), max(len(key) - 1, 0))
    has_bar = (key[at] == wanted) if len(key) else np.zeros(len(wanted), dtype=bool)
    del wanted, at

    filing = bench_members.filing_by_the_day(
        r_day,
        r_id,
        owner_security,
        owner_first,
        owner_last,
        companies.counts(owner_cik),
        slack_days=settings.slack_days,
    )
    inside = bench_members.members(
        r_day,
        r_id,
        np.asarray(rank, dtype=np.int64),
        filing & has_bar,
        top=settings.top,
        stay=bench_members.stay_within(settings.top, settings.margin_percent),
    )
    spells = bench_members.spells(r_day, r_id, inside)
    rank_days = np.unique(r_day)
    a_day = np.bincount(np.searchsorted(rank_days, r_day[inside]), minlength=len(rank_days))

    ever = np.array(sorted(spells), dtype=np.int64)
    of_a_member = np.isin(bar_ids, ever)
    with np.errstate(invalid="ignore"):
        traded_price = np.isfinite(bars.close) & (bars.close > 0)
    read = np.flatnonzero(
        of_a_member & bench_bars.bars_read(bars.adjusted_close, bars.adjusted_volume) & traded_price
    )
    read_ids, read_days = bar_ids[read], bar_days[read]
    read_adjusted = np.asarray(bars.adjusted_close, dtype=np.float64)[read]
    moved = bench_bars.false_moves(
        read_ids,
        read_days,
        np.asarray(bars.close, dtype=np.float64)[read],
        read_adjusted,
        move=settings.move,
        apart=settings.apart,
    )
    left_out = list(zip(read_ids[moved].tolist(), read_days[moved].tolist(), strict=True))
    window_last = int(bar_days.max()) if len(bar_days) else 0
    ends = bench_bars.last_bars(read_ids, read_days, read_adjusted, back=settings.last_bars)
    written_off = bench_bars.written_off(
        ends,
        spells,
        rank_days,
        window_last=window_last,
        fall=settings.fall,
        end_slack_days=settings.end_slack_days,
    )

    member_bars = int(of_a_member.sum())
    name_of = {int(security): name_of_all[int(security)] for security in ever.tolist()}
    report = BenchReport(
        securities=len(ids_all),
        companies=len(companies.cik),
        companies_once_a_year=int(companies.once_a_year.sum()),
        companies_not_told=int((~companies.told).sum()),
        companies_with_a_code_left_out=int(companies.coded.sum()),
        rank_days=len(rank_days),
        first_rank_day=_day(rank_days[0]) if len(rank_days) else None,
        last_rank_day=_day(rank_days[-1]) if len(rank_days) else None,
        rank_rows=len(r_day),
        bars_read=len(bar_ids),
        members_ever=len(ever),
        members_a_day_fewest=int(a_day.min()) if len(a_day) else 0,
        members_a_day_most=int(a_day.max()) if len(a_day) else 0,
        members_on_the_last_rank_day=int(a_day[-1]) if len(a_day) else 0,
        spells=sum(len(found) for found in spells.values()),
        names_with_their_number=sum(
            1 for name in name_of.values() if bench_members.NAME_SEPARATOR in name
        ),
        bars=member_bars,
        bars_not_traded=member_bars - len(read),
        first_bar=_day(bar_days[of_a_member].min()) if member_bars else None,
        last_bar=_day(bar_days[of_a_member].max()) if member_bars else None,
        ends_inside_the_window=int((ends.last_day < window_last - settings.end_slack_days).sum()),
        ends_written_off=len(written_off),
        days_left_out=len(left_out),
        names_with_a_day_left_out=len({security for security, _ in left_out}),
    )
    return BenchCut(
        name_of=name_of,
        spells={int(security): spells[int(security)] for security in ever.tolist()},
        last_session={int(security): last_session[int(security)] for security in ever.tolist()},
        written_off=written_off,
        left_out=left_out,
        report=report,
    )


def bench_history_table(parts: Iterable[pa.Table], cut: BenchCut) -> pa.Table:
    """The bench's daily history: every bar of every member, under its name. ``parts``:
    the adjusted bars, a part at a time. ``asof`` is the security's last session: the
    day its name's letters are its letters."""
    order = np.array(sorted(cut.name_of), dtype=np.int64)
    members = pa.array(order, type=pa.int32())
    kept = [part.filter(pc.is_in(part["security_id"], value_set=members)) for part in parts]
    kept = [rows for rows in kept if rows.num_rows]
    if not kept:
        return DAILY_HISTORY_SCHEMA.empty_table()
    rows = pa.concat_tables(kept).combine_chunks()
    del kept
    security = np.asarray(rows["security_id"].to_numpy(zero_copy_only=False), dtype=np.int64)
    place = np.searchsorted(order, security)
    names = pa.array([cut.name_of[int(number)] for number in order.tolist()], type=pa.string())
    symbol = pa.DictionaryArray.from_arrays(pa.array(place, type=pa.int32()), names).cast(
        pa.string()
    )
    last = np.array([cut.last_session[int(number)] for number in order.tolist()], dtype=np.int32)
    asof = pa.array(last[place], type=pa.int32()).cast(pa.date32())
    return pa.Table.from_arrays(
        [
            symbol,
            rows["session"],
            rows["close"],
            rows["volume"],
            rows["trade_count"],
            rows["adjusted_close"],
            rows["adjusted_volume"],
            asof,
        ],
        schema=DAILY_HISTORY_SCHEMA,
    )


def bench_dividend_dates(dividends: pd.DataFrame, cut: BenchCut) -> tuple[pa.Table, dict[str, int]]:
    """The dividend dates of the bench's members, under their names, and their counts.
    ``dividends``: the security dividends of every security, a security then day in
    that order: a date is read with the other securities' rows beside it
    (``security_dividend_dates.py``)."""
    dates, _ = security_dividend_dates(dividends)
    kept = dates[dates["security_id"].isin(list(cut.name_of))].copy()
    kept["symbol"] = [cut.name_of[int(number)] for number in kept["security_id"].tolist()]
    verdicts = kept["verdict"].tolist()
    counts = {
        "dividend_dates": len(kept),
        "dividend_dates_confirmed": verdicts.count(CONFIRMED),
        "dividend_dates_price_only": verdicts.count(PRICE_ONLY),
        "dividend_dates_too_small": verdicts.count(TOO_SMALL),
        "names_with_dividend_dates": int(kept["symbol"].nunique()),
    }
    return dividend_dates_table(kept), counts


def bench_manifest(
    versions: dict[str, Any], settings: BenchSettings, cut: BenchCut
) -> BenchManifest:
    """What is written beside the bars. ``versions``: the versions the bench is made
    of, their content hashes and the window, by the manifest's field names."""
    name = cut.name_of
    return BenchManifest(
        name=bench_name(settings),
        settings=settings,
        members=sorted(
            (
                BenchMember(
                    name=name[security],
                    security_id=security,
                    spells=[
                        (_day(came_in), None if left is None else _day(left))
                        for came_in, left in found
                    ],
                )
                for security, found in cut.spells.items()
            ),
            key=lambda member: member.name,
        ),
        written_off=sorted(
            (
                BenchEnd(name=name[security], last_bar=_day(last))
                for security, last in cut.written_off.items()
            ),
            key=lambda end: end.name,
        ),
        left_out=sorted(
            (BenchLeftOutDay(name=name[security], day=_day(on)) for security, on in cut.left_out),
            key=lambda out: (out.name, out.day),
        ),
        **versions,
    )


class BenchService:
    def __init__(self, session: Session, *, base_path: str | Path | None = None) -> None:
        self._session = session
        self._base_path = Path(base_path) if base_path is not None else get_data_root()
        self._bars = ParquetSecurityAdjustedBarsRepository(base_path=self._base_path)
        self._ranks = ParquetSecurityRanksRepository(base_path=self._base_path)
        self._dividends = ParquetSecurityDividendsRepository(base_path=self._base_path)
        self._history = ParquetDailyHistoryRepository(base_path=self._base_path)
        self._dates = ParquetDividendDatesRepository(base_path=self._base_path)

    def build(
        self,
        *,
        adjusted_bars: str,
        ranks: str,
        settings: BenchSettings,
        now_utc: datetime,
        plan_only: bool = False,
        progress: Progress | None = None,
    ) -> BenchBuildResult:
        """Cut the bench of ``settings`` from ``adjusted_bars`` (a dataset version id of
        security adjusted bars) and ``ranks`` (one of security ranks, of the same
        securities) and, unless ``plan_only``, write and register its two versions.

        Raises ValueError when a version's files do not hold what it was registered
        with, or when what was written does not read back as it was worked out.
        """
        say = progress or (lambda message: None)
        found: dict[str, Any] = {
            "adjusted_bars": adjusted_bars,
            "ranks": ranks,
            "settings": settings,
            "name": bench_name(settings),
        }
        if settings.top < 1:
            return BenchBuildResult(
                status="refused", errors=["a bench takes in one security or more"], **found
            )
        try:
            held = self._versions(adjusted_bars, ranks)
        except _Refused as exc:
            return BenchBuildResult(status="refused", errors=[str(exc)], **found)
        found.update(
            securities=held.securities.dataset_version_id,
            dividends=held.dividends,
            listed_companies=held.listed.dataset_version_id,
        )

        history, dates, manifest, report = self.work_out(held, settings, say)
        found["report"] = report
        if not report.members_ever:
            return BenchBuildResult(
                status="refused",
                errors=["no security is a member on any rank day: there is no bench to write"],
                **found,
            )
        history_hash = daily_history_content_hash(history)
        dates_hash = dividend_dates_content_hash(dates)
        manifest_text = manifest.model_dump_json()
        manifest_sha = hashlib.sha256(manifest_text.encode("utf-8")).hexdigest()
        found.update(
            daily_history_content_hash=history_hash,
            manifest_sha256=manifest_sha,
            dividend_dates_content_hash=dates_hash,
        )
        say(f"worked out: {history.num_rows} bars of {report.members_ever} members")
        if plan_only:
            return BenchBuildResult(status="planned", **found)

        history_id = self._history_already(history_hash, manifest_sha)
        wrote = history_id is None
        if history_id is None:
            history_id = self._write_history(
                history,
                held,
                manifest=manifest,
                manifest_text=manifest_text,
                manifest_sha=manifest_sha,
                content_hash=history_hash,
                now_utc=now_utc,
                report=report,
            )
        dates_id = self._dates_already(history_id, dates_hash)
        if dates_id is None:
            wrote = True
            dates_id = self._write_dates(
                dates,
                history_id=history_id,
                history_hash=history_hash,
                content_hash=dates_hash,
                now_utc=now_utc,
                report=report,
                manifest=manifest,
            )
        found.update(daily_history=history_id, dividend_dates=dates_id)
        if not wrote:
            return BenchBuildResult(status="up_to_date", **found)
        logger.info(
            "bench.created",
            extra={
                "bench": manifest.name,
                "daily_history": history_id,
                "dividend_dates": dates_id,
                "adjusted_bars": adjusted_bars,
                "ranks": ranks,
                "members_ever": report.members_ever,
                "bars": report.bars,
                "content_hash": history_hash,
            },
        )
        return BenchBuildResult(status="created", **found)

    def work_out(
        self, held: _Versions, settings: BenchSettings, progress: Progress | None = None
    ) -> tuple[pa.Table, pa.Table, BenchManifest, BenchReport]:
        """The bench's daily history, its dividend dates, its manifest and its counts.
        Nothing is written."""
        say = progress or (lambda message: None)
        ranks = self._ranks.read_table(held.ranks)
        if security_ranks_content_hash(ranks) != held.ranks_content_hash:
            raise ValueError(
                f"security ranks {held.ranks}: the file does not hold the ranks it was "
                "registered with"
            )
        ranks = ranks.sort_by([("rank_day", "ascending"), ("rank", "ascending")])
        rank_day = np.asarray(
            ranks["rank_day"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype=np.int64
        )
        rank_security = np.asarray(
            ranks["security_id"].to_numpy(zero_copy_only=False), dtype=np.int64
        )
        rank = np.asarray(ranks["rank"].to_numpy(zero_copy_only=False), dtype=np.int64)
        del ranks
        say(f"ranks read: {len(rank_day)} rows")

        bars = self._read_bars(held, say)
        cut = cut_bench(
            securities=held.securities.manifest.securities,
            listed=held.listed.frame,
            rank_day=rank_day,
            rank_security=rank_security,
            rank=rank,
            bars=bars,
            settings=settings,
        )
        del bars, rank_day, rank_security, rank
        say(f"members worked out: {cut.report.members_ever} ever, {cut.report.spells} spells")

        history = bench_history_table(self._parts(held.adjusted_bars), cut)
        if history.num_rows != cut.report.bars:
            raise ValueError(
                f"security adjusted bars {held.adjusted_bars}: the members' bars are "
                f"{history.num_rows} read a second time, {cut.report.bars} the first"
            )
        dividends = self._dividends.read_table(held.dividends)
        if security_dividends_content_hash(dividends) != held.dividends_content_hash:
            raise ValueError(
                f"security dividends {held.dividends}: the file does not hold the rows it "
                "was registered with"
            )
        dates, counts = bench_dividend_dates(dividends.to_pandas(), cut)
        report = cut.report.model_copy(update=counts)
        manifest = bench_manifest(
            {
                "adjusted_bars": held.adjusted_bars,
                "adjusted_bars_content_hash": held.adjusted_bars_content_hash,
                "securities": held.securities.dataset_version_id,
                "securities_content_hash": held.securities.content_hash,
                "ranks": held.ranks,
                "ranks_content_hash": held.ranks_content_hash,
                "dividends": held.dividends,
                "dividends_content_hash": held.dividends_content_hash,
                "listed_companies": held.listed.dataset_version_id,
                "listed_companies_content_hash": held.listed.content_hash,
                "first_day": held.securities.manifest.start,
                "last_day": held.securities.manifest.end,
            },
            settings,
            cut,
        )
        return history, dates, manifest, report

    def versions(self, adjusted_bars: str, ranks: str) -> _Versions:
        """The versions a bench is cut from, each as registered. Raises ValueError with
        the reason when one cannot be built from."""
        try:
            return self._versions(adjusted_bars, ranks)
        except _Refused as exc:
            raise ValueError(str(exc)) from exc

    # ----------------------------------------------------------------- private

    def _registered(
        self, version: str, dataset: ParquetDataset, lifecycle: str, said: str, keys: Sequence[str]
    ) -> dict[str, Any]:
        """The registration of ``version``, a validated version of ``dataset`` that
        says each of ``keys``. Raises _Refused with the reason."""
        row = DatasetVersionsRepository(self._session).get_by_dataset_version_id(version)
        if row is None:
            raise _Refused(f"dataset version {version} is not registered in this database")
        metadata: dict[str, Any] = row.metadata_json if isinstance(row.metadata_json, dict) else {}
        if (
            row.dataset_name != dataset.dataset_key
            or metadata.get("dataset_lifecycle") != lifecycle
        ):
            raise _Refused(f"dataset version {version} is a {row.dataset_name} version, not {said}")
        if row.validation_status != "validated":
            raise _Refused(
                f"{said} {version} is registered as {row.validation_status!r}, not validated"
            )
        if not all(isinstance(metadata.get(key), str) for key in keys):
            raise _Refused(f"{said} {version} is registered without {', '.join(keys)}")
        return metadata

    def _versions(self, adjusted_bars: str, ranks: str) -> _Versions:
        pair = self._registered(
            adjusted_bars,
            SECURITY_ADJUSTED_BARS_DATASET,
            SECURITY_ADJUSTED_BARS_LIFECYCLE,
            "security adjusted bars",
            (
                "content_hash",
                "securities",
                "securities_content_hash",
                "dividends",
                "dividends_content_hash",
            ),
        )
        ranked = self._registered(
            ranks,
            SECURITY_RANKS_DATASET,
            SECURITY_RANKS_LIFECYCLE,
            "security ranks",
            ("content_hash", "securities", "securities_content_hash"),
        )
        securities = str(pair["securities"])
        if (
            ranked["securities"] != securities
            or ranked["securities_content_hash"] != pair["securities_content_hash"]
        ):
            raise _Refused(
                f"security ranks {ranks} are of securities {ranked['securities']}, the "
                f"adjusted bars {adjusted_bars} of securities {securities}: a bench is cut "
                "from ranks and bars of the same securities"
            )
        dividends = str(pair["dividends"])
        paid = self._registered(
            dividends,
            SECURITY_DIVIDENDS_DATASET,
            SECURITY_DIVIDENDS_LIFECYCLE,
            "security dividends",
            ("content_hash",),
        )
        if paid["content_hash"] != pair["dividends_content_hash"]:
            raise _Refused(
                f"security adjusted bars {adjusted_bars} were made from security dividends "
                f"{dividends} as they were then: the dividends registered now hold other rows"
            )
        try:
            held = load_securities(self._session, securities, base_path=self._base_path)
        except SecuritiesLoadError as exc:
            raise _Refused(str(exc)) from exc
        if held.content_hash != pair["securities_content_hash"]:
            raise _Refused(
                f"security adjusted bars {adjusted_bars} were made from securities "
                f"{securities} as they were then: the securities registered now hold other bars"
            )
        if held.manifest.end >= HOLDOUT_START:
            raise _Refused(
                f"the securities end on {held.manifest.end}; nothing from {HOLDOUT_START} on "
                "(the holdout) is read"
            )
        try:
            listed = load_listed_companies(
                self._session, held.manifest.listed_companies, base_path=self._base_path
            )
        except ListedCompaniesLoadError as exc:
            raise _Refused(str(exc)) from exc
        lookups = DatasetVersionsRepository(self._session).get_by_dataset_version_id(
            held.manifest.bar_lookups
        )
        lookups_said = (
            lookups.metadata_json
            if lookups is not None and isinstance(lookups.metadata_json, dict)
            else {}
        )
        feed = lookups_said.get("feed")
        return _Versions(
            adjusted_bars=adjusted_bars,
            adjusted_bars_content_hash=str(pair["content_hash"]),
            ranks=ranks,
            ranks_content_hash=str(ranked["content_hash"]),
            dividends=dividends,
            dividends_content_hash=str(paid["content_hash"]),
            securities=held,
            listed=listed,
            feed=str(feed) if feed is not None else None,
        )

    def _parts(self, version: str) -> Iterator[pa.Table]:
        for name in self._bars.part_names(version):
            yield self._bars.read_part(version, name)

    def _read_bars(self, held: _Versions, say: Progress) -> BenchBars:
        """What the rules read of every bar, held against the registration first."""
        read: tuple[list[np.ndarray], ...] = ([], [], [], [], [])
        digests: dict[int, str] = {}
        names = self._bars.part_names(held.adjusted_bars)
        for number, part in enumerate(self._parts(held.adjusted_bars), start=1):
            found = pair_digests(part)
            if digests.keys() & found.keys():
                raise ValueError(
                    f"security adjusted bars {held.adjusted_bars}: a security's rows lie "
                    "in two parts"
                )
            digests.update(found)
            read[0].append(
                np.asarray(part["security_id"].to_numpy(zero_copy_only=False), dtype=np.int32)
            )
            read[1].append(
                np.asarray(
                    part["session"].cast(pa.int32()).to_numpy(zero_copy_only=False), dtype=np.int32
                )
            )
            for at, column in enumerate(("close", "adjusted_close", "adjusted_volume"), start=2):
                read[at].append(
                    np.asarray(part[column].to_numpy(zero_copy_only=False), dtype=np.float64)
                )
            say(f"read part {number} of {len(names)}: {part.num_rows} bars")
        if security_adjusted_bars_content_hash(digests) != held.adjusted_bars_content_hash:
            raise ValueError(
                f"security adjusted bars {held.adjusted_bars}: the parts do not hold the "
                "rows they were registered with"
            )
        if not names:
            nothing = np.zeros(0)
            return BenchBars(
                security_id=np.zeros(0, dtype=np.int32),
                day=np.zeros(0, dtype=np.int32),
                close=nothing,
                adjusted_close=nothing,
                adjusted_volume=nothing,
            )
        ids, days, close, adjusted_close, adjusted_volume = (
            np.concatenate(column) for column in read
        )
        del read
        # A security's rows are in day order (``pair_digests``); the securities by number.
        order = np.argsort(ids, kind="stable")
        if not bool((order[1:] > order[:-1]).all()):
            ids, days, close = ids[order], days[order], close[order]
            adjusted_close, adjusted_volume = adjusted_close[order], adjusted_volume[order]
        return BenchBars(
            security_id=ids,
            day=days,
            close=close,
            adjusted_close=adjusted_close,
            adjusted_volume=adjusted_volume,
        )

    def _of_a_bench(self, dataset: ParquetDataset) -> list[DatasetVersions]:
        return DatasetVersionsRepository(self._session).list_validated_by_source(
            dataset_name=dataset.dataset_key, price_basis=PriceBasis.RAW, source=BENCH_SOURCE
        )

    def _history_already(self, content_hash: str, manifest_sha: str) -> str | None:
        """A registered bench's history that holds these bars and this manifest."""
        for row in self._of_a_bench(DAILY_HISTORY_DATASET):
            metadata = row.metadata_json if isinstance(row.metadata_json, dict) else {}
            if (
                metadata.get("content_hash") == content_hash
                and metadata.get("manifest_sha256") == manifest_sha
            ):
                return str(row.dataset_version_id)
        return None

    def _dates_already(self, history_id: str, content_hash: str) -> str | None:
        """The registered dividend dates of that history, when they hold these dates."""
        for row in self._of_a_bench(DIVIDEND_DATES_DATASET):
            metadata = row.metadata_json if isinstance(row.metadata_json, dict) else {}
            if (
                metadata.get("daily_history") == history_id
                and metadata.get("content_hash") == content_hash
            ):
                return str(row.dataset_version_id)
        return None

    def _register(
        self,
        dataset: ParquetDataset,
        version_id: str,
        *,
        now_utc: datetime,
        symbol_coverage: int,
        manifest: BenchManifest,
        source_manifest: dict[str, Any],
        metadata: dict[str, Any],
    ) -> None:
        root = dataset_version_root(self._base_path, dataset, version_id)
        files = [
            (path, compute_file_checksum(path))
            for path in sorted(p for p in root.rglob("*.parquet") if p.is_file())
        ]
        # The version row before any checksum row: ``checksums`` references it.
        DatasetRegistrationService(session=self._session).register(
            DatasetVersion(
                dataset_version_id=version_id,
                dataset_name=dataset.dataset_key,
                created_at=now_utc,
                source=BENCH_SOURCE,
                price_basis=PriceBasis.RAW,
                interval=BarInterval.ONE_DAY,
                schema_version=dataset.schema_version,
                symbol_coverage=symbol_coverage,
                date_coverage_start=manifest.first_day,
                date_coverage_end=manifest.last_day,
                validation_status="validated",
                checksum=staged.aggregate_checksum(files),
                source_manifest={"pipeline": BENCH_SOURCE, **source_manifest},
                metadata_json={**metadata, "registry_stand_ins": REGISTRY_STAND_INS},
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

    def _write_history(
        self,
        table: pa.Table,
        held: _Versions,
        *,
        manifest: BenchManifest,
        manifest_text: str,
        manifest_sha: str,
        content_hash: str,
        now_utc: datetime,
        report: BenchReport,
    ) -> str:
        version_id = generate_dataset_version(DAILY_HISTORY_DATASET.dataset_key)
        root = dataset_version_root(self._base_path, DAILY_HISTORY_DATASET, version_id)
        # The manifest first, in a folder that must be new; then the bars beside it.
        staged.write_plan(DAILY_HISTORY_DATASET, self._base_path, version_id, manifest_text)
        try:
            write_table(
                table, DAILY_HISTORY_DATASET, self._base_path, version_id, allow_existing=True
            )
            again = self._history.read_table(version_id)
            if again.num_rows != table.num_rows or (
                daily_history_content_hash(again) != content_hash
            ):
                raise ValueError(
                    f"bench history {version_id}: what was written does not read back as it "
                    "was worked out; nothing is registered"
                )
            if self._history.read_manifest(version_id) != manifest_text:
                raise ValueError(
                    f"bench history {version_id}: the manifest does not read back as it was "
                    "written; nothing is registered"
                )
            sources = [
                held.adjusted_bars,
                held.ranks,
                held.securities.dataset_version_id,
                held.dividends,
                held.listed.dataset_version_id,
            ]
            self._register(
                DAILY_HISTORY_DATASET,
                version_id,
                now_utc=now_utc,
                symbol_coverage=report.members_ever,
                manifest=manifest,
                source_manifest={
                    "bench": manifest.name,
                    "adjusted_bars": held.adjusted_bars,
                    "ranks": held.ranks,
                    "feed": held.feed,
                    "index": manifest.name,
                },
                metadata={
                    "dataset_lifecycle": DAILY_HISTORY_LIFECYCLE,
                    "content_hash": content_hash,
                    "feed": held.feed,
                    "index": manifest.name,
                    "bench": manifest.name,
                    "manifest_sha256": manifest_sha,
                    "settings": manifest.settings.model_dump(mode="json"),
                    "adjusted": "by the platform's rule (security adjusted bars)",
                    "adjusted_bars": held.adjusted_bars,
                    "adjusted_bars_content_hash": held.adjusted_bars_content_hash,
                    "ranks": held.ranks,
                    "ranks_content_hash": held.ranks_content_hash,
                    "securities": held.securities.dataset_version_id,
                    "securities_content_hash": held.securities.content_hash,
                    # A reset keeps the versions a built one was made from.
                    "source_versions": sources,
                    "holdout_start": HOLDOUT_START.isoformat(),
                    "rows": table.num_rows,
                    "report": report.model_dump(mode="json"),
                },
            )
        except Exception:
            # Never leave an unregistered version on disk. Nothing was asked of anyone
            # to make it: the same command makes it again.
            shutil.rmtree(root, ignore_errors=True)
            raise
        return version_id

    def _write_dates(
        self,
        table: pa.Table,
        *,
        history_id: str,
        history_hash: str,
        content_hash: str,
        now_utc: datetime,
        report: BenchReport,
        manifest: BenchManifest,
    ) -> str:
        version_id = generate_dataset_version(DIVIDEND_DATES_DATASET.dataset_key)
        root = dataset_version_root(self._base_path, DIVIDEND_DATES_DATASET, version_id)
        write_table(table, DIVIDEND_DATES_DATASET, self._base_path, version_id)
        try:
            again = self._dates.read_table(version_id)
            if again.num_rows != table.num_rows or (
                dividend_dates_content_hash(again) != content_hash
            ):
                raise ValueError(
                    f"bench dividend dates {version_id}: what was written does not read "
                    "back as it was worked out; nothing is registered"
                )
            self._register(
                DIVIDEND_DATES_DATASET,
                version_id,
                now_utc=now_utc,
                symbol_coverage=report.names_with_dividend_dates,
                manifest=manifest,
                source_manifest={
                    "bench": manifest.name,
                    "daily_history": history_id,
                    "records": "the security dividends the bench's adjusted bars were made from",
                },
                metadata={
                    "dataset_lifecycle": DIVIDEND_DATES_LIFECYCLE,
                    "content_hash": content_hash,
                    "daily_history": history_id,
                    "daily_history_content_hash": history_hash,
                    "bench": manifest.name,
                    "dividends": manifest.dividends,
                    "dividends_content_hash": manifest.dividends_content_hash,
                    # A reset keeps a built dataset and the versions it names here.
                    "source_versions": [history_id, manifest.dividends],
                    "rows": table.num_rows,
                    "report": report.model_dump(mode="json"),
                },
            )
        except Exception:
            # Never leave an unregistered version on disk.
            shutil.rmtree(root, ignore_errors=True)
            raise
        return version_id
