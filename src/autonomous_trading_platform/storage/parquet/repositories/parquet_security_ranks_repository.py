"""Read one table of security ranks back from Parquet.

A version is one file read whole, as a list of companies is
(``parquet_listed_companies_repository.py``).

The rows come back in rank day then rank order, whatever order the file holds them
in. The dataset writer lays a large table down in batches, on several threads, and
does not keep the batches' order: the first version written on the worker (653,096
rows, 2026-12-04) held three batches of 2016 to 2018 after its last rank day. Every
row was there; a reader that took a day's rows as lying together was not safe.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds

from autonomous_trading_platform.storage.parquet.datasets import SECURITY_RANKS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root

_COLUMNS = [field.name for field in SECURITY_RANKS_DATASET.schema]
# A day's ranks run 1, 2, 3 ... with none twice, so this order is one order.
_ORDER = [("rank_day", "ascending"), ("rank", "ascending")]


class ParquetSecurityRanksRepository:
    def __init__(self, *, base_path: str | Path | None = None) -> None:
        self._base_path = Path(base_path) if base_path is not None else get_data_root()

    def version_root(self, dataset_version: str) -> Path:
        return dataset_version_root(self._base_path, SECURITY_RANKS_DATASET, dataset_version)

    def read_table(self, dataset_version: str) -> pa.Table:
        """The version's rows in rank day then rank order, with the dataset's columns
        in its order.

        Raises FileNotFoundError when the version has no file under the data root, and
        ValueError when the file is not shaped as a table of ranks.
        """
        root = self.version_root(dataset_version)
        if not root.is_dir() or not any(root.rglob("*.parquet")):
            raise FileNotFoundError(
                f"security ranks version {dataset_version} has no file under {root}"
            )
        table = ds.dataset(str(root), format="parquet").to_table()
        missing = [name for name in _COLUMNS if name not in table.column_names]
        if missing:
            raise ValueError(f"security ranks version {dataset_version} lacks column(s) {missing}")
        return table.select(_COLUMNS).sort_by(_ORDER)
