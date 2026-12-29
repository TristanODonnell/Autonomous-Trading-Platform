from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonomous_trading_platform.api.dependencies import require_operator_or_admin
from autonomous_trading_platform.application.services.dataset_version_command_service import (
    DatasetVersionCommandService,
)
from autonomous_trading_platform.application.services.feature_dataset_command_service import (
    FeatureDatasetCommandService,
)
from autonomous_trading_platform.application.services.ingestion_run_command_service import (
    IngestionRunCommandService,
)
from autonomous_trading_platform.db import get_request_session, get_session
from autonomous_trading_platform.interfaces.rest.schemas.dataset_version_schemas import (
    CreateDatasetVersionRequest,
)
from autonomous_trading_platform.interfaces.rest.schemas.feature_dataset_version_schema import (
    CreateFeatureDatasetVersionRequest,
)
from autonomous_trading_platform.interfaces.rest.schemas.ingestion_run_schemas import (
    CreateIngestionRunRequest,
    FailIngestionRunRequest,
    LatestDatasetVersionResponse,
    LatestFeatureVersionResponse,
    MetadataActionResponse,
)
from autonomous_trading_platform.storage.sor.models.dataset_versions import DatasetVersions
from autonomous_trading_platform.storage.sor.models.feature_dataset_versions import (
    FeatureDatasetVersions,
)

router = APIRouter(prefix="/metadata", tags=["metadata"])

# The writes below register pipeline metadata (dataset versions, ingestion runs). The
# JWT middleware accepts any valid role, the research worker's token included, so each
# write names the role that may call it.
_pipeline_write_roles = [Depends(require_operator_or_admin)]


@router.post(
    "/dataset-versions",
    response_model=MetadataActionResponse,
    dependencies=_pipeline_write_roles,
)
def create_dataset_version(payload: CreateDatasetVersionRequest) -> MetadataActionResponse:
    service = DatasetVersionCommandService(session_factory=get_session)
    dataset_version_id = service.create_dataset_version(
        dataset_version_id=payload.dataset_version_id,
        dataset_name=payload.dataset_name,
        source=payload.source,
        price_basis=payload.price_basis,
        interval=payload.interval,
        schema_version=payload.schema_version,
        validation_status=payload.validation_status,
        source_manifest=payload.source_manifest,
        metadata_json=payload.metadata_json,
        symbol_coverage=payload.symbol_coverage,
        date_coverage_start=payload.date_coverage_start,
        date_coverage_end=payload.date_coverage_end,
        checksum=payload.checksum,
        created_at=payload.created_at,
    )
    return MetadataActionResponse(message=f"Dataset version created: {dataset_version_id}")


@router.post(
    "/ingestion-runs",
    response_model=MetadataActionResponse,
    dependencies=_pipeline_write_roles,
)
def create_ingestion_run(payload: CreateIngestionRunRequest) -> MetadataActionResponse:
    service = IngestionRunCommandService(session_factory=get_session)
    ingestion_run_id = service.create_ingestion_run(
        ingestion_run_id=payload.ingestion_run_id,
        run_timestamp=payload.run_timestamp,
        run_type=payload.run_type,
        source=payload.source,
        dataset_version=payload.dataset_version,
        status=payload.status,
    )
    return MetadataActionResponse(message=f"Ingestion run created: {ingestion_run_id}")


@router.patch(
    "/ingestion-runs/{ingestion_run_id}/complete",
    response_model=MetadataActionResponse,
    dependencies=_pipeline_write_roles,
)
def complete_ingestion_run(ingestion_run_id: str) -> MetadataActionResponse:
    service = IngestionRunCommandService(session_factory=get_session)
    try:
        service.mark_ingestion_run_completed(ingestion_run_id=ingestion_run_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return MetadataActionResponse(message=f"Ingestion run marked complete: {ingestion_run_id}")


@router.patch(
    "/ingestion-runs/{ingestion_run_id}/fail",
    response_model=MetadataActionResponse,
    dependencies=_pipeline_write_roles,
)
def fail_ingestion_run(
    ingestion_run_id: str,
    payload: FailIngestionRunRequest,
) -> MetadataActionResponse:
    service = IngestionRunCommandService(session_factory=get_session)
    try:
        service.mark_ingestion_run_failed(
            ingestion_run_id=ingestion_run_id,
            error_message=payload.error_message,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return MetadataActionResponse(message=f"Ingestion run marked failed: {ingestion_run_id}")


@router.post(
    "/feature-dataset-versions",
    response_model=MetadataActionResponse,
    dependencies=_pipeline_write_roles,
)
def create_feature_dataset_version(
    payload: CreateFeatureDatasetVersionRequest,
) -> MetadataActionResponse:
    service = FeatureDatasetCommandService(session_factory=get_session)
    dataset_version_id = service.create_feature_dataset_version(
        dataset_version_id=payload.dataset_version_id,
        feature_name=payload.feature_name,
        dataset_name=payload.dataset_name,
        underlying_price_basis=payload.underlying_price_basis,
        underlying_dataset_version=payload.underlying_dataset_version,
        schema_version=payload.schema_version,
        validation_status=payload.validation_status,
        computation_parameters=payload.computation_parameters,
        computation_code_version=payload.computation_code_version,
        storage_path=payload.storage_path,
        source_manifest=payload.source_manifest,
        metadata_json=payload.metadata_json,
        symbol_coverage=payload.symbol_coverage,
        date_coverage_start=payload.date_coverage_start,
        date_coverage_end=payload.date_coverage_end,
        checksum=payload.checksum,
        created_at=payload.created_at,
    )
    return MetadataActionResponse(message=f"Feature dataset version created: {dataset_version_id}")


@router.get("/dataset-versions/latest", response_model=LatestDatasetVersionResponse | None)
def get_latest_dataset_version(
    session: Session = Depends(get_request_session),
) -> LatestDatasetVersionResponse | None:
    row = session.scalars(
        select(DatasetVersions).order_by(DatasetVersions.created_at.desc()).limit(1)
    ).first()
    if row is None:
        return None
    return LatestDatasetVersionResponse(
        dataset_version_id=row.dataset_version_id,
        dataset_name=row.dataset_name,
        created_at=row.created_at,
        source=row.source,
        price_basis=row.price_basis.value,
        interval=row.interval.value,
        schema_version=row.schema_version,
        symbol_coverage=row.symbol_coverage,
        date_coverage_start=row.date_coverage_start,
        date_coverage_end=row.date_coverage_end,
        validation_status=row.validation_status,
    )


@router.get("/feature-dataset-versions/latest", response_model=LatestFeatureVersionResponse | None)
def get_latest_feature_version(
    session: Session = Depends(get_request_session),
) -> LatestFeatureVersionResponse | None:
    row = session.scalars(
        select(FeatureDatasetVersions).order_by(FeatureDatasetVersions.created_at.desc()).limit(1)
    ).first()
    if row is None:
        return None
    return LatestFeatureVersionResponse(
        dataset_version_id=row.dataset_version_id,
        feature_name=row.feature_name,
        dataset_name=row.dataset_name,
        created_at=row.created_at,
        schema_version=row.schema_version,
        source_dataset_version=row.source_dataset_version,
        underlying_price_basis=row.underlying_price_basis.value,
        symbol_coverage=row.symbol_coverage,
        date_coverage_start=row.date_coverage_start,
        date_coverage_end=row.date_coverage_end,
        validation_status=row.validation_status,
    )
