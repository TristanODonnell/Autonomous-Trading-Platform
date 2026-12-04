"""Read one table of corporate-action records back from Parquet.

A version is one file read whole, as the security ranks are
(``parquet_security_ranks_repository.py``).

The rows come back in day, kind, then record id order, whatever order the file holds
them in: the dataset writer does not keep the order of a large table (found on the
security ranks, 2026-12-04). A kind and an id name one record, so this order is one
order.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds

from autonomous_trading_platform.storage.parquet.datasets import CORPORATE_ACTION_RECORDS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root

_COLUMNS = [field.name for field in CORPORATE_ACTION_RECORDS_DATASET.schema]
_ORDER = [("day", "ascending"), ("kind", "ascending"), ("record_id", "ascending")]


class ParquetCorporateActionRecordsRepository:
    def __init__(self, base_path: str | Path | None = None) -> None:
        self.base_path = Path(base_path) if base_path is not None else get_data_root()

    def version_root(self, dataset_version: str) -> Path:
        return dataset_version_root(
            self.base_path, CORPORATE_ACTION_RECORDS_DATASET, dataset_version
        )

    def read_table(self, dataset_version: str) -> pa.Table:
        """The version's rows in day, kind, then record id order, with the dataset's
        columns in its order.

        Raises FileNotFoundError when the version has no file, ValueError when a column
        of the dataset is missing from it.
        """
        root = self.version_root(dataset_version)
        if not root.is_dir() or not any(root.rglob("*.parquet")):
            raise FileNotFoundError(
                f"corporate action records version {dataset_version} has no file under {root}"
            )
        table = ds.dataset(str(root), format="parquet").to_table()
        missing = [name for name in _COLUMNS if name not in table.column_names]
        if missing:
            raise ValueError(
                f"corporate action records version {dataset_version} lacks column(s) {missing}"
            )
        return table.select(_COLUMNS).sort_by(_ORDER)
