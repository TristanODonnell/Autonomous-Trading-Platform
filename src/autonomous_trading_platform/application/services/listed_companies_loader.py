"""Load a list of companies by its dataset version id.

As an earnings dates table is loaded (``earnings_dates_loader.py``): whatever is built
on the list names it by version id, and the registration row and the file must agree
(the content hash stored at build is computed again from the file).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from autonomous_trading_platform.application.services.listed_companies_service import (
    listed_companies_content_hash,
)
from autonomous_trading_platform.contracts.runtime.listed_companies import (
    LISTED_COMPANIES_LIFECYCLE,
)
from autonomous_trading_platform.storage.parquet.datasets import LISTED_COMPANIES_DATASET
from autonomous_trading_platform.storage.parquet.repositories.parquet_listed_companies_repository import (
    ParquetListedCompaniesRepository,
)
from autonomous_trading_platform.storage.sor.repositories.core.dataset_versions_repository import (
    DatasetVersionsRepository,
)


class ListedCompaniesLoadError(RuntimeError):
    """The version is not a usable list of companies; nothing is returned."""


@dataclass(frozen=True)
class ListedCompanies:
    dataset_version_id: str
    content_hash: str
    # The quarters of the SEC's lists it was read from, both included ("2015q1").
    first_quarter: str
    last_quarter: str
    # One row a ticker and a company: the days it filed a report under the ticker.
    frame: pd.DataFrame


def load_listed_companies(
    session: Session, dataset_version_id: str, *, base_path: str | Path | None = None
) -> ListedCompanies:
    """The list registered as ``dataset_version_id``, checked against its file.

    Raises ListedCompaniesLoadError when the version is not registered, is not a
    validated list of companies, does not say which quarters it was read from, has no
    file under the data root, or its file does not match what was registered.
    """
    row = DatasetVersionsRepository(session).get_by_dataset_version_id(dataset_version_id)
    if row is None:
        raise ListedCompaniesLoadError(
            f"dataset version {dataset_version_id} is not registered in this database"
        )
    metadata: dict[str, Any] = row.metadata_json if isinstance(row.metadata_json, dict) else {}
    if (
        row.dataset_name != LISTED_COMPANIES_DATASET.dataset_key
        or metadata.get("dataset_lifecycle") != LISTED_COMPANIES_LIFECYCLE
    ):
        raise ListedCompaniesLoadError(
            f"dataset version {dataset_version_id} is a {row.dataset_name} version, not a "
            "list of companies"
        )
    if row.validation_status != "validated":
        raise ListedCompaniesLoadError(
            f"listed companies {dataset_version_id} is registered as "
            f"{row.validation_status!r}, not validated"
        )
    registered_hash = metadata.get("content_hash")
    first = metadata.get("first_quarter")
    last = metadata.get("last_quarter")
    if not all(isinstance(value, str) for value in (registered_hash, first, last)):
        raise ListedCompaniesLoadError(
            f"listed companies {dataset_version_id} is registered without its content hash "
            "or the quarters it was read from"
        )

    try:
        table = ParquetListedCompaniesRepository(base_path=base_path).read_table(dataset_version_id)
    except (FileNotFoundError, ValueError) as exc:
        raise ListedCompaniesLoadError(str(exc)) from exc
    found_hash = listed_companies_content_hash(table)
    if found_hash != registered_hash:
        raise ListedCompaniesLoadError(
            f"listed companies {dataset_version_id}: the file does not match its registration "
            f"(content hash {found_hash[:12]} on disk, {str(registered_hash)[:12]} registered)"
        )
    return ListedCompanies(
        dataset_version_id=dataset_version_id,
        content_hash=str(registered_hash),
        first_quarter=str(first),
        last_quarter=str(last),
        frame=table.to_pandas(),
    )
