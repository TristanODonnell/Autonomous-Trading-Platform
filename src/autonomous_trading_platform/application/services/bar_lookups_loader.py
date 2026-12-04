"""Load a registered bar lookups version: its plan, checked against its registration.

What reads the answers (the securities build) goes through here, as what reads a list
of companies goes through ``load_listed_companies``. The plan is small and is checked
here against the fingerprint stored at registration. The bars are tens of millions of
rows in thousands of files: they are not read here, and whoever reads them all checks
them against ``content_hash`` as it goes.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.runtime.bar_lookups import (
    BAR_LOOKUPS_LIFECYCLE,
    BarLookupsPlan,
)
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.datasets import BAR_LOOKUPS_DATASET
from autonomous_trading_platform.storage.parquet.paths import get_data_root
from autonomous_trading_platform.storage.parquet.repositories.parquet_bar_lookups_repository import (
    ParquetBarLookupsRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)


class BarLookupsLoadError(ValueError):
    """The version cannot be read as registered bar lookups."""


@dataclass(frozen=True)
class BarLookups:
    dataset_version_id: str
    # Of every lookup's bars (``bar_lookups_content_hash``), as registered.
    content_hash: str
    plan: BarLookupsPlan


def load_bar_lookups(
    session: Session, dataset_version_id: str, *, base_path: str | Path | None = None
) -> BarLookups:
    """The bar lookups registered as ``dataset_version_id``.

    Raises BarLookupsLoadError when the version is not registered, is not validated bar
    lookups, is not whole on disk, or its plan is not the one it was registered with.
    """
    base = Path(base_path) if base_path is not None else get_data_root()
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(dataset_version_id)
    if row is None:
        raise BarLookupsLoadError(
            f"dataset version {dataset_version_id} is not registered in this database"
        )
    metadata: dict[str, Any] = row.metadata_json if isinstance(row.metadata_json, dict) else {}
    if (
        row.dataset_name != BAR_LOOKUPS_DATASET.dataset_key
        or metadata.get("dataset_lifecycle") != BAR_LOOKUPS_LIFECYCLE
    ):
        raise BarLookupsLoadError(
            f"dataset version {dataset_version_id} is a {row.dataset_name} version, not bar lookups"
        )
    if row.validation_status != "validated":
        raise BarLookupsLoadError(
            f"bar lookups {dataset_version_id} is registered as {row.validation_status!r}, "
            "not validated"
        )
    content_hash = metadata.get("content_hash")
    plan_sha = metadata.get("plan_sha256")
    if not isinstance(content_hash, str) or not isinstance(plan_sha, str):
        raise BarLookupsLoadError(
            f"bar lookups {dataset_version_id} is registered without its content hash or its "
            "plan's fingerprint"
        )

    repository = ParquetBarLookupsRepository(base_path=base)
    try:
        text = repository.read_plan(dataset_version_id)
    except FileNotFoundError as exc:
        raise BarLookupsLoadError(str(exc)) from exc
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != plan_sha:
        raise BarLookupsLoadError(
            f"bar lookups {dataset_version_id}: the plan on disk is not the plan it was "
            "registered with"
        )
    try:
        plan = BarLookupsPlan.model_validate_json(text)
    except ValidationError as exc:
        raise BarLookupsLoadError(
            f"bar lookups {dataset_version_id}: its plan cannot be read ({exc.error_count()} "
            "error(s))"
        ) from exc
    if not staged.is_sealed(BAR_LOOKUPS_DATASET, base, dataset_version_id):
        raise BarLookupsLoadError(f"bar lookups {dataset_version_id} is not whole on disk")
    on_disk = set(repository.part_names(dataset_version_id))
    missing = [part.name for part in plan.parts if part.name not in on_disk]
    if missing:
        raise BarLookupsLoadError(
            f"bar lookups {dataset_version_id}: {len(missing)} of its files are not on disk "
            f"(the first: {missing[0]})"
        )
    return BarLookups(dataset_version_id=dataset_version_id, content_hash=content_hash, plan=plan)
