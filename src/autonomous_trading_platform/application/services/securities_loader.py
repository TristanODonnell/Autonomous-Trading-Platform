"""Read a registered securities version: its manifest, checked against its registration.

What is built on the securities reads them through here (the wider bench, step 2c): the
pull of adjusted bars asks the lookups the manifest names. The bars themselves are read
a part at a time through the repository; nothing here reads them.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from autonomous_trading_platform.contracts.runtime.securities import (
    SECURITIES_LIFECYCLE,
    SecuritiesManifest,
)
from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.datasets import SECURITIES_DATASET
from autonomous_trading_platform.storage.parquet.paths import get_data_root
from autonomous_trading_platform.storage.parquet.repositories.parquet_securities_repository import (
    ParquetSecuritiesRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)


class SecuritiesLoadError(ValueError):
    """The version is not a usable securities version; nothing is returned."""


@dataclass(frozen=True)
class Securities:
    dataset_version_id: str
    # Of every security's bars (``securities_content_hash``), as registered.
    content_hash: str
    manifest: SecuritiesManifest


def load_securities(
    session: Session, dataset_version_id: str, *, base_path: str | Path | None = None
) -> Securities:
    """The securities registered as ``dataset_version_id``.

    Raises SecuritiesLoadError when the version is not registered, is not validated
    securities, is not whole on disk, or its manifest is not the one it was registered
    with.
    """
    base = Path(base_path) if base_path is not None else get_data_root()
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(dataset_version_id)
    if row is None:
        raise SecuritiesLoadError(
            f"dataset version {dataset_version_id} is not registered in this database"
        )
    metadata: dict[str, Any] = row.metadata_json if isinstance(row.metadata_json, dict) else {}
    if (
        row.dataset_name != SECURITIES_DATASET.dataset_key
        or metadata.get("dataset_lifecycle") != SECURITIES_LIFECYCLE
    ):
        raise SecuritiesLoadError(
            f"dataset version {dataset_version_id} is a {row.dataset_name} version, not securities"
        )
    if row.validation_status != "validated":
        raise SecuritiesLoadError(
            f"securities {dataset_version_id} is registered as {row.validation_status!r}, "
            "not validated"
        )
    content_hash = metadata.get("content_hash")
    manifest_sha = metadata.get("manifest_sha256")
    if not isinstance(content_hash, str) or not isinstance(manifest_sha, str):
        raise SecuritiesLoadError(
            f"securities {dataset_version_id} is registered without its content hash or its "
            "manifest's fingerprint"
        )

    try:
        text = ParquetSecuritiesRepository(base_path=base).read_manifest(dataset_version_id)
    except FileNotFoundError as exc:
        raise SecuritiesLoadError(str(exc)) from exc
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != manifest_sha:
        raise SecuritiesLoadError(
            f"securities {dataset_version_id}: the manifest on disk is not the one it was "
            "registered with"
        )
    try:
        manifest = SecuritiesManifest.model_validate_json(text)
    except ValidationError as exc:
        raise SecuritiesLoadError(
            f"securities {dataset_version_id}: its manifest cannot be read "
            f"({exc.error_count()} error(s))"
        ) from exc
    if not staged.is_sealed(SECURITIES_DATASET, base, dataset_version_id):
        raise SecuritiesLoadError(f"securities {dataset_version_id} is not whole on disk")
    return Securities(
        dataset_version_id=dataset_version_id, content_hash=content_hash, manifest=manifest
    )
