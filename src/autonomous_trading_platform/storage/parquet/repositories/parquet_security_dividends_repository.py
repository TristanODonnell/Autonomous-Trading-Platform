"""Read one table of security dividends back from Parquet.

A version is one file read whole, as a table of security ranks is
(``parquet_security_ranks_repository.py``), and for the reason said there the rows
come back in one order whatever order the file holds them in: security, then day.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds

from autonomous_trading_platform.storage.parquet.datasets import SECURITY_DIVIDENDS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root

_COLUMNS = [field.name for field in SECURITY_DIVIDENDS_DATASET.schema]
# One row a security and day, so this order is one order.
_ORDER = [("security_id", "ascending"), ("session", "ascending")]


class ParquetSecurityDividendsRepository:
    def __init__(self, *, base_path: str | Path | None = None) -> None:
        self._base_path = Path(base_path) if base_path is not None else get_data_root()

    def version_root(self, dataset_version: str) -> Path:
        return dataset_version_root(self._base_path, SECURITY_DIVIDENDS_DATASET, dataset_version)

    def read_table(self, dataset_version: str) -> pa.Table:
        """The version's rows in security then day order, with the dataset's columns in
        its order.

        Raises FileNotFoundError when the version has no file under the data root, and
        ValueError when the file is not shaped as a table of security dividends.
        """
        root = self.version_root(dataset_version)
        if not root.is_dir() or not any(root.rglob("*.parquet")):
            raise FileNotFoundError(
                f"security dividends version {dataset_version} has no file under {root}"
            )
        table = ds.dataset(str(root), format="parquet").to_table()
        missing = [name for name in _COLUMNS if name not in table.column_names]
        if missing:
            raise ValueError(
                f"security dividends version {dataset_version} lacks column(s) {missing}"
            )
        return table.select(_COLUMNS).sort_by(_ORDER)
