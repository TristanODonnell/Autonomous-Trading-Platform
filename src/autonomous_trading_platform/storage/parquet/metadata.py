from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pyarrow as pa

from .datasets import ParquetDataset

REQUIRED_METADATA_KEYS = (
    "dataset_name",
    "schema_version",
    "dataset_version",
    "ingestion_timestamp",
    "checksum",
)


def build_feature_metadata(
    *,
    dataset: ParquetDataset,
    dataset_version: str,
    creation_timestamp: str,
    checksum: str,
    feature_name: str,
    underlying_dataset_version: str,
    underlying_price_basis: str,
) -> dict[str, str]:
    metadata = build_metadata(
        dataset=dataset,
        dataset_version=dataset_version,
        ingestion_timestamp=creation_timestamp,
        checksum=checksum,
    )

    metadata.update(
        {
            "feature_name": feature_name,
            "underlying_dataset_version": underlying_dataset_version,
            "underlying_price_basis": underlying_price_basis,
        }
    )

    return metadata


def build_dataset_artifact_metadata(
    *,
    dataset: ParquetDataset,
    dataset_version: str,
    ingestion_timestamp: str,
    checksum: str,
    row_count: int,
    file_count: int,
    total_file_size_bytes: int,
    partition_columns: Sequence[str],
    checksum_algorithm: str | None = None,
) -> dict[str, Any]:
    """The content of a version's ``_metadata.json``. ``checksum_algorithm`` names how
    ``checksum`` was computed; a file without the key was written before the key existed
    (a table checksum there is the legacy, layout-dependent one) or holds a value that
    is the build's own (a staged build's seal)."""
    metadata: dict[str, Any] = {
        "dataset_name": dataset.dataset_key,
        "schema_version": dataset.schema_version,
        "dataset_version": dataset_version,
        "ingestion_timestamp": ingestion_timestamp,
        "checksum": checksum,
        "row_count": row_count,
        "file_count": file_count,
        "total_file_size_bytes": total_file_size_bytes,
        "partition_columns": list(partition_columns),
    }
    if checksum_algorithm is not None:
        metadata["checksum_algorithm"] = checksum_algorithm
    return metadata


def build_metadata(
    dataset: ParquetDataset,
    dataset_version: str,
    ingestion_timestamp: str,
    checksum: str,
    checksum_algorithm: str | None = None,
) -> dict[str, str]:
    """A Parquet file's footer metadata. ``checksum_algorithm`` as in
    ``build_dataset_artifact_metadata``; left out when not given."""
    metadata = {
        "dataset_name": dataset.dataset_key,
        "schema_version": dataset.schema_version,
        "dataset_version": dataset_version,
        "ingestion_timestamp": ingestion_timestamp,
        "checksum": checksum,
    }
    if checksum_algorithm is not None:
        metadata["checksum_algorithm"] = checksum_algorithm
    return metadata


def encode_metadata(metadata: Mapping[str, str]) -> dict[bytes, bytes]:
    return {key.encode("utf-8"): value.encode("utf-8") for key, value in metadata.items()}


def decode_metadata(metadata: Mapping[bytes, bytes] | None) -> dict[str, str]:
    if metadata is None:
        return {}

    return {key.decode("utf-8"): value.decode("utf-8") for key, value in metadata.items()}


def attach_metadata(
    schema: pa.Schema,
    metadata: Mapping[str, str],
) -> pa.Schema:
    encoded_new = encode_metadata(metadata)
    existing = schema.metadata or {}
    merged = {**existing, **encoded_new}
    return schema.with_metadata(merged)


def extract_metadata(schema: pa.Schema) -> dict[str, str]:
    return decode_metadata(schema.metadata)


def validate_required_metadata(metadata: Mapping[str, str]) -> None:
    missing = [key for key in REQUIRED_METADATA_KEYS if key not in metadata]
    if missing:
        raise ValueError(f"Missing required parquet metadata keys: {missing}")
