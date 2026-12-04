"""The pull of adjusted bars (``BarLookupsService.build_adjusted``) and the loader of
the securities it asks for. The securities are the five of the securities tests' second
world, built here from the same stand-ins; the provider is stood in for and answers an
adjusted request with every close halved, so a stored close says which kind was asked.
No request leaves a test."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services import (
    bar_lookups_service as lookups_module,
)
from autonomous_trading_platform.application.services.bar_lookups_loader import load_bar_lookups
from autonomous_trading_platform.application.services.bar_lookups_service import (
    BarLookupsService,
)
from autonomous_trading_platform.application.services.securities_loader import (
    SecuritiesLoadError,
    load_securities,
)
from autonomous_trading_platform.contracts.runtime.bar_lookups import (
    FROM_SECURITIES,
    BarLookupsPlan,
)
from autonomous_trading_platform.contracts.runtime.securities import SecuritiesManifest
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.datasets import SECURITIES_DATASET
from autonomous_trading_platform.storage.parquet.repositories.parquet_bar_lookups_repository import (
    ParquetBarLookupsRepository,
)
from autonomous_trading_platform.storage.parquet.repositories.parquet_securities_repository import (
    ParquetSecuritiesRepository,
)
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)
from tests.application.services import test_securities_service as world

NOW = world.NOW
Bar = tuple[datetime, float, float, int | None]


class _Provider:
    """Stands in for the bar provider. Asked for adjusted bars it halves every close.
    It keeps what it was asked, and fails a request that holds one of ``fails``."""

    def __init__(self, *, fails: set[str] | None = None) -> None:
        self.answers = world._answers_2019()
        self.fails = fails or set()
        self.asked: list[tuple[tuple[str, ...], str | None, str | None]] = []
        self.windows: set[tuple[datetime, datetime]] = set()

    def fetch_bars(
        self,
        symbols: list[str],
        *,
        start: datetime,
        end: datetime,
        adjustment: str | None = None,
        asof: str | None = None,
    ) -> dict[str, list[Bar]]:
        self.asked.append((tuple(symbols), asof, adjustment))
        self.windows.add((start, end))
        if self.fails & set(symbols):
            raise ConnectionError("the provider did not answer")
        assert asof is not None
        day = date.fromisoformat(asof)
        factor = 0.5 if adjustment == "all" else 1.0
        return {
            symbol: [
                (stamp, close * factor, volume, count)
                for stamp, close, volume, count in self.answers[symbol, day]
            ]
            for symbol in symbols
            if (symbol, day) in self.answers
        }


@pytest.fixture
def base_path(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def made(db_session: Session, base_path: Path) -> tuple[str, SecuritiesManifest, str]:
    """The second world's securities, on disk and registered: their version, their
    manifest, and the bar lookups (as traded) they are made of."""
    lookups = world._lookups(
        db_session,
        base_path,
        sec=world._Sec(rows=world.ROWS_2019, today=world.TODAY_2019),
        answers=world._answers_2019(),
        quarters=("2019q2", "2019q4"),
    )
    built = world._build(db_session, base_path, lookups)
    assert built.status == "created" and built.dataset_version_id is not None, built.errors
    return built.dataset_version_id, world._manifest(base_path, built.dataset_version_id), lookups


def _given(manifest: SecuritiesManifest) -> set[tuple[str, date]]:
    """The lookups that give the securities their bars."""
    return {
        (piece.symbol, piece.asof) for security in manifest.securities for piece in security.pieces
    }


def _service(
    session: Session, base_path: Path, provider: _Provider | None = None, **options: Any
) -> BarLookupsService:
    options.setdefault("feed", "sip")
    return BarLookupsService(
        session,
        base_path=base_path,
        source=provider or _Provider(),
        pause_seconds=0,
        **options,
    )


def _adjusted(
    session: Session,
    base_path: Path,
    securities: str,
    provider: _Provider | None = None,
    *,
    plan_only: bool = False,
    **options: Any,
):
    return _service(session, base_path, provider, **options).build_adjusted(
        securities=securities, now_utc=NOW, plan_only=plan_only
    )


def _row_of(session: Session, version_id: str) -> DatasetVersions:
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(version_id)
    assert row is not None
    return row


# ------------------------------------------------------------------ the asking


def test_a_plan_counts_the_lookups_the_securities_are_made_of_and_asks_nothing(
    db_session: Session, base_path: Path, made
) -> None:
    securities, manifest, _ = made
    provider = _Provider()

    result = _adjusted(db_session, base_path, securities, provider, plan_only=True)

    assert result.status == "planned" and result.dataset_version_id is None
    assert (result.securities, result.adjustment, result.feed) == (securities, "all", "sip")
    # The window, the company list and the index are the securities' own.
    assert (result.start, result.end) == (manifest.start, manifest.end)
    assert result.listed_companies == manifest.listed_companies
    assert result.index_name == manifest.index_name
    given = _given(manifest)
    assert result.lookups == len(given) and result.lookups >= len(manifest.securities)
    assert result.parts == len({day for _, day in given})
    assert provider.asked == []


def test_the_lookups_asked_are_the_ones_that_give_the_securities_their_bars_adjusted(
    db_session: Session, base_path: Path, made
) -> None:
    securities, manifest, _ = made
    provider = _Provider()

    result = _adjusted(db_session, base_path, securities, provider)

    assert result.status == "created", result.errors
    asked = {
        (symbol, date.fromisoformat(day or ""))
        for symbols, day, _ in provider.asked
        for symbol in symbols
    }
    assert asked == _given(manifest)
    # A lookup of the pull that gives no security a bar is not asked again.
    assert asked < set(provider.answers)
    assert {adjustment for _, _, adjustment in provider.asked} == {"all"}
    assert provider.windows == {
        (
            datetime.combine(manifest.start, time.min, tzinfo=UTC),
            datetime.combine(manifest.end, time.max, tzinfo=UTC),
        )
    }


def test_the_parts_hold_the_adjusted_answers(db_session: Session, base_path: Path, made) -> None:
    securities, manifest, _ = made
    result = _adjusted(db_session, base_path, securities)
    assert result.dataset_version_id is not None and result.report is not None

    repository = ParquetBarLookupsRepository(base_path=base_path)
    rows: list[dict[str, Any]] = []
    for name in repository.part_names(result.dataset_version_id):
        rows.extend(repository.read_part(result.dataset_version_id, name).to_pylist())
    answers = world._answers_2019()
    symbol, day = sorted(_given(manifest))[0]
    mine = [row for row in rows if (row["symbol"], row["asof"]) == (symbol, day)]

    assert [row["close"] for row in mine] == [
        close * 0.5 for _, close, _, _ in answers[symbol, day]
    ]
    assert [row["volume"] for row in mine] == [volume for _, _, volume, _ in answers[symbol, day]]
    assert result.report.bars == len(rows)
    assert result.report.by_source[FROM_SECURITIES] == len(_given(manifest))
    assert result.report.lookups_with_bars == len(_given(manifest))


def test_the_version_says_it_holds_adjusted_prices_and_of_which_securities(
    db_session: Session, base_path: Path, made
) -> None:
    securities, manifest, _ = made
    held = load_securities(db_session, securities, base_path=base_path)

    result = _adjusted(db_session, base_path, securities)

    assert result.dataset_version_id is not None
    row = _row_of(db_session, result.dataset_version_id)
    assert row.dataset_name == "bar_lookups" and row.price_basis == "adjusted"
    assert (row.date_coverage_start, row.date_coverage_end) == (manifest.start, manifest.end)
    assert row.source_manifest["adjustment"] == "all"
    assert row.source_manifest["securities"] == securities
    metadata = row.metadata_json
    assert (metadata["adjustment"], metadata["feed"]) == ("all", "sip")
    assert metadata["securities"] == securities
    assert metadata["securities_content_hash"] == held.content_hash
    assert metadata["tickers_of_today"] == 0

    # The loader of bar lookups reads it, and its plan says the same.
    plan = load_bar_lookups(db_session, result.dataset_version_id, base_path=base_path).plan
    assert (plan.adjustment, plan.securities) == ("all", securities)
    assert plan.securities_content_hash == held.content_hash
    assert plan.listed_companies == manifest.listed_companies
    assert {tuple(lookup.sources) for lookup in plan.lookups} == {(FROM_SECURITIES,)}
    assert all(lookup.ciks == [] for lookup in plan.lookups)


# ------------------------------------------------------------------ what is refused


def test_another_feed_than_the_securities_bars_came_from_is_refused(
    db_session: Session, base_path: Path, made
) -> None:
    securities, _, _ = made
    provider = _Provider()

    result = _adjusted(db_session, base_path, securities, provider, feed="iex")

    assert result.status == "refused" and result.dataset_version_id is None
    assert "made of bars of feed sip" in result.errors[0] and "asks feed iex" in result.errors[0]
    assert provider.asked == []


def test_what_is_not_a_registered_securities_version_is_refused(
    db_session: Session, base_path: Path, made
) -> None:
    _, _, lookups = made
    provider = _Provider()

    unknown = _adjusted(db_session, base_path, "securities_none", provider)
    other = _adjusted(db_session, base_path, lookups, provider)

    assert unknown.status == "refused" and "is not registered" in unknown.errors[0]
    assert other.status == "refused" and "not securities" in other.errors[0]
    assert provider.asked == []


def test_securities_whose_window_reaches_the_holdout_are_refused(
    db_session: Session, base_path: Path, made, monkeypatch: pytest.MonkeyPatch
) -> None:
    securities, manifest, _ = made
    monkeypatch.setattr(lookups_module, "HOLDOUT_START", manifest.end)
    provider = _Provider()

    result = _adjusted(db_session, base_path, securities, provider)

    assert result.status == "refused" and "the holdout" in result.errors[0]
    assert provider.asked == []


def test_securities_are_not_made_of_adjusted_bars(
    db_session: Session, base_path: Path, made
) -> None:
    securities, _, _ = made
    adjusted = _adjusted(db_session, base_path, securities)
    assert adjusted.dataset_version_id is not None

    result = world._build(db_session, base_path, adjusted.dataset_version_id)

    assert result.status == "refused" and result.dataset_version_id is None
    assert "restated prices" in result.errors[0] and "as traded" in result.errors[0]


# ------------------------------------------------------------------ a build that stops


def test_a_build_that_stopped_goes_on_and_a_pull_as_traded_does_not_take_its_parts(
    db_session: Session, base_path: Path, made
) -> None:
    securities, manifest, _ = made
    symbol, _ = sorted(_given(manifest))[0]
    missing = len({day for name, day in _given(manifest) if name == symbol})

    stopped = _adjusted(db_session, base_path, securities, _Provider(fails={symbol}))

    assert stopped.status == "incomplete" and stopped.parts_missing == missing
    assert stopped.dataset_version_id is not None

    # A pull of bars as traded with the same list, window, feed and index is another
    # build: it finds nothing of its own to go on from.
    plain = BarLookupsService(
        db_session,
        base_path=base_path,
        source=_Provider(),
        feed="sip",
        tickers=world._Sec(rows=world.ROWS_2019, today=world.TODAY_2019),
        constituents=world.INDEX,
        pause_seconds=0,
    ).build(
        listed_companies=manifest.listed_companies,
        start=manifest.start,
        end=manifest.end,
        now_utc=NOW,
        plan_only=True,
    )
    assert plain.status == "planned" and plain.resumed is False
    assert plain.dataset_version_id is None and plain.adjustment == "raw"

    provider = _Provider()
    again = _adjusted(db_session, base_path, securities, provider)

    assert again.status == "created" and again.resumed is True
    assert again.dataset_version_id == stopped.dataset_version_id
    assert len(provider.asked) == missing
    assert again.parts_on_disk == again.parts - missing


def test_a_plan_written_before_there_were_adjusted_pulls_is_one_of_bars_as_traded(
    db_session: Session, base_path: Path, made
) -> None:
    _, _, lookups = made
    text = ParquetBarLookupsRepository(base_path=base_path).read_plan(lookups)
    old = {
        key: value
        for key, value in json.loads(text).items()
        if key not in ("adjustment", "securities", "securities_content_hash")
    }

    plan = BarLookupsPlan.model_validate(old)

    assert (plan.adjustment, plan.securities, plan.securities_content_hash) == ("raw", None, None)


# ------------------------------------------------------------------ the loader


def test_the_loader_returns_the_manifest_and_the_registered_hash(
    db_session: Session, base_path: Path, made
) -> None:
    securities, manifest, lookups = made

    held = load_securities(db_session, securities, base_path=base_path)

    assert held.dataset_version_id == securities and len(held.content_hash) == 64
    assert held.content_hash == _row_of(db_session, securities).metadata_json["content_hash"]
    assert held.manifest == manifest and held.manifest.bar_lookups == lookups


def test_the_loader_refuses_what_is_not_whole_registered_securities(
    db_session: Session, base_path: Path, made
) -> None:
    securities, _, lookups = made
    with pytest.raises(SecuritiesLoadError, match="is not registered"):
        load_securities(db_session, "securities_none", base_path=base_path)
    with pytest.raises(SecuritiesLoadError, match="not securities"):
        load_securities(db_session, lookups, base_path=base_path)

    staged.unseal(SECURITIES_DATASET, base_path, securities)
    with pytest.raises(SecuritiesLoadError, match="is not whole on disk"):
        load_securities(db_session, securities, base_path=base_path)

    manifest = ParquetSecuritiesRepository(base_path=base_path).version_root(securities) / (
        staged.PLAN_FILE
    )
    kept = manifest.read_text(encoding="utf-8")
    manifest.write_text(kept + " ", encoding="utf-8")
    with pytest.raises(SecuritiesLoadError, match="not the one it was registered with"):
        load_securities(db_session, securities, base_path=base_path)

    manifest.unlink()
    with pytest.raises(SecuritiesLoadError, match="has no manifest"):
        load_securities(db_session, securities, base_path=base_path)


def test_the_loader_refuses_a_version_registered_without_its_fingerprints(
    db_session: Session, base_path: Path, made
) -> None:
    securities, _, _ = made
    row = _row_of(db_session, securities)
    kept = dict(row.metadata_json)

    row.metadata_json = {key: value for key, value in kept.items() if key != "manifest_sha256"}
    db_session.flush()
    with pytest.raises(SecuritiesLoadError, match="without its content hash"):
        load_securities(db_session, securities, base_path=base_path)

    row.metadata_json = kept
    row.validation_status = "pending"
    db_session.flush()
    with pytest.raises(SecuritiesLoadError, match="not validated"):
        load_securities(db_session, securities, base_path=base_path)
