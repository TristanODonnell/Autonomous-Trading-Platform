"""Read one version of security adjusted bars back from Parquet: its plan, and its rows
a part at a time (a version is tens of millions of rows; nothing here reads it whole).

A part holds whole securities, in security then day order, as the securities part it
was made of does (``parquet_securities_repository.py``).
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.datasets import SECURITY_ADJUSTED_BARS_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root

_COLUMNS = [field.name for field in SECURITY_ADJUSTED_BARS_DATASET.schema]


class ParquetSecurityAdjustedBarsRepository:
    def __init__(self, *, base_path: str | Path | None = None) -> None:
        self._base_path = Path(base_path) if base_path is not None else get_data_root()

    def version_root(self, dataset_version: str) -> Path:
        return dataset_version_root(
            self._base_path, SECURITY_ADJUSTED_BARS_DATASET, dataset_version
        )

    def part_names(self, dataset_version: str) -> list[str]:
        return staged.part_names(SECURITY_ADJUSTED_BARS_DATASET, self._base_path, dataset_version)

    def part_path(self, dataset_version: str, name: str) -> Path:
        return staged.part_path(
            SECURITY_ADJUSTED_BARS_DATASET, self._base_path, dataset_version, name
        )

    def read_plan(self, dataset_version: str) -> str:
        """The plan's text. Raises FileNotFoundError when the version has none."""
        text = staged.read_plan(SECURITY_ADJUSTED_BARS_DATASET, self._base_path, dataset_version)
        if text is None:
            raise FileNotFoundError(
                f"security adjusted bars version {dataset_version} has no plan under "
                f"{self.version_root(dataset_version)}"
            )
        return text

    def read_part(self, dataset_version: str, name: str) -> pa.Table:
        """One part's rows, with the dataset's columns in its order.

        Raises FileNotFoundError when the part is not on disk, and ValueError when the
        file is not shaped as security adjusted bars.
        """
        path = self.part_path(dataset_version, name)
        if not path.is_file():
            raise FileNotFoundError(
                f"security adjusted bars version {dataset_version} has no part {name} "
                f"under {path.parent}"
            )
        # The file alone: ``pq.read_table`` reads a path as a dataset and adds a
        # ``dataset_version`` column it takes from the folder's name.
        with pq.ParquetFile(path) as file:
            table = file.read()
        missing = [column for column in _COLUMNS if column not in table.column_names]
        if missing:
            raise ValueError(
                f"security adjusted bars version {dataset_version}, part {name}, lacks "
                f"column(s) {missing}"
            )
        return table.select(_COLUMNS)
