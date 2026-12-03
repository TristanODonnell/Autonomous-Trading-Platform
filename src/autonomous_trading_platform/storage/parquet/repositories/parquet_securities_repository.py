"""Read one securities version back from Parquet: its manifest, and its bars a part at a
time (a version is tens of millions of rows; nothing here reads it whole)."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from autonomous_trading_platform.storage.parquet import staged
from autonomous_trading_platform.storage.parquet.datasets import SECURITIES_DATASET
from autonomous_trading_platform.storage.parquet.paths import dataset_version_root, get_data_root

_COLUMNS = [field.name for field in SECURITIES_DATASET.schema]


class ParquetSecuritiesRepository:
    def __init__(self, *, base_path: str | Path | None = None) -> None:
        self._base_path = Path(base_path) if base_path is not None else get_data_root()

    def version_root(self, dataset_version: str) -> Path:
        return dataset_version_root(self._base_path, SECURITIES_DATASET, dataset_version)

    def part_names(self, dataset_version: str) -> list[str]:
        return staged.part_names(SECURITIES_DATASET, self._base_path, dataset_version)

    def part_path(self, dataset_version: str, name: str) -> Path:
        return staged.part_path(SECURITIES_DATASET, self._base_path, dataset_version, name)

    def read_manifest(self, dataset_version: str) -> str:
        """The manifest's text. Raises FileNotFoundError when the version has none."""
        text = staged.read_plan(SECURITIES_DATASET, self._base_path, dataset_version)
        if text is None:
            raise FileNotFoundError(
                f"securities version {dataset_version} has no manifest under "
                f"{self.version_root(dataset_version)}"
            )
        return text

    def read_part(self, dataset_version: str, name: str) -> pa.Table:
        """One part's rows, with the dataset's columns in its order.

        Raises FileNotFoundError when the part is not on disk, and ValueError when the
        file is not shaped as securities.
        """
        path = self.part_path(dataset_version, name)
        if not path.is_file():
            raise FileNotFoundError(
                f"securities version {dataset_version} has no part {name} under {path.parent}"
            )
        # The file alone: ``pq.read_table`` reads a path as a dataset and adds a
        # ``dataset_version`` column it takes from the folder's name.
        with pq.ParquetFile(path) as file:
            table = file.read()
        missing = [column for column in _COLUMNS if column not in table.column_names]
        if missing:
            raise ValueError(
                f"securities version {dataset_version}, part {name}, lacks column(s) {missing}"
            )
        return table.select(_COLUMNS)
