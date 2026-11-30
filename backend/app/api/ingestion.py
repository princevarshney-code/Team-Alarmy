import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.audit import record_audit
from app.auth.dependencies import get_current_user, require_role
from app.auth.schemas import Role
from app.database.connection import get_db
from app.database.models import Incident, IngestedEvent, IngestionSourceState, User
from app.ingestion.service import IngestionService
from app.ingestion.types import classify_field_confidence, field_confidence_warnings
from app.schemas.ingestion import (
    IngestedIncidentPage,
    IngestedIncidentResponse,
    IngestedSourceAttribution,
    IngestionRunResponse,
    IngestionSourceDefinition,
    IngestionSourceStatus,
    IngestionStatusResponse,
)
from app.schemas.incident import IncidentResponse

router = APIRouter(
    prefix="/ingestion",
    tags=["ingestion"],
    dependencies=[
        Depends(
            require_role(Role.ADMIN, Role.DISPATCHER, Role.ANALYST, Role.VIEWER)
        )
    ],
)


def _eonet_event_status(
    row: IngestedEvent, metadata: dict[str, Any], service: IngestionService
) -> str | None:
    if row.source != "nasa_eonet":
        return None
    if metadata.get("closed") is not None or metadata.get("eonet_event_status") == "closed":
        return "closed"
    if row.event_time is None:
        return "unknown"

    now = datetime.now(timezone.utc)

    def as_utc(value: datetime) -> datetime:
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

    recency_cutoff = now - timedelta(days=service.settings.eonet_recency_days)
    freshness_seconds = service.settings.intervals["nasa_eonet"] * 3
    freshness_cutoff = now - timedelta(seconds=freshness_seconds)
    if (
        as_utc(row.event_time) < recency_cutoff
        or row.last_fetched_at is None
        or as_utc(row.last_fetched_at) < freshness_cutoff
    ):
        return "historical"
    if metadata.get("eonet_event_status") == "open":
        return "open"
    return "unknown"


def _service(request: Request) -> IngestionService:
    service = getattr(request.app.state, "ingestion_service", None)
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Disaster-data ingestion is not configured.",
        )
    return service


@router.get("/status", response_model=IngestionStatusResponse)
def get_ingestion_status(request: Request) -> IngestionStatusResponse:
    service = _service(request)
    try:
        with request.app.state.session_factory() as session:
            states = {
                row.source: row
                for row in session.scalars(
                    select(IngestionSourceState).order_by(IngestionSourceState.source)
                ).all()
            }
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to read ingestion status from the database.",
        ) from error

    source_statuses = []
    for definition in service.source_definitions():
        state = states.get(definition["source"])
        source_statuses.append(
            IngestionSourceStatus(
                **definition,
                last_attempt_at=state.last_attempt_at if state else None,
                last_successful_fetch_at=(
                    state.last_successful_fetch_at if state else None
                ),
                events_fetched=state.events_fetched if state else 0,
                incidents_created=state.incidents_created if state else 0,
                incidents_updated=state.incidents_updated if state else 0,
                duplicates_skipped=state.duplicates_skipped if state else 0,
                records_skipped=state.records_skipped if state else 0,
                last_error=state.last_error if state else None,
            )
        )
    return IngestionStatusResponse(
        enabled=service.settings.enabled,
        scheduler_running=service.scheduler_running,
        sources=source_statuses,
    )


@router.get("/sources", response_model=list[IngestionSourceDefinition])
def list_ingestion_sources(request: Request) -> list[dict[str, Any]]:
    return _service(request).source_definitions()


@router.post(
    "/run",
    response_model=IngestionRunResponse,
    dependencies=[Depends(require_role(Role.ADMIN))],
)
async def run_ingestion(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> IngestionRunResponse:
    service = _service(request)
    record_audit(
        db,
        user_id=current_user.id,
        action="trigger",
        entity_type="ingestion",
        entity_id="all",
    )
    try:
        db.commit()
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to record the ingestion request.",
        ) from error
    try:
        result = await service.run_once()
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to persist ingested disaster data.",
        ) from error
    return IngestionRunResponse.model_validate(result)


@router.get("/incidents", response_model=IngestedIncidentPage)
def list_ingested_incidents(
    request: Request,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
    disaster_type: str | None = Query(default=None, min_length=1, max_length=100),
    severity: int | None = Query(default=None, ge=1, le=5),
    source: str | None = Query(default=None, min_length=1, max_length=40),
    min_latitude: float | None = Query(default=None, ge=-90, le=90),
    max_latitude: float | None = Query(default=None, ge=-90, le=90),
    min_longitude: float | None = Query(default=None, ge=-180, le=180),
    max_longitude: float | None = Query(default=None, ge=-180, le=180),
) -> IngestedIncidentPage:
    service = _service(request)
    area_bounds = (min_latitude, max_latitude, min_longitude, max_longitude)
    if any(value is not None for value in area_bounds) and not all(
        value is not None for value in area_bounds
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Provide all four geographic bounds: min_latitude, max_latitude, "
                "min_longitude, and max_longitude."
            ),
        )
    if (
        min_latitude is not None
        and max_latitude is not None
        and min_latitude > max_latitude
    ) or (
        min_longitude is not None
        and max_longitude is not None
        and min_longitude > max_longitude
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Minimum geographic bounds must not exceed maximum bounds.",
        )

    try:
        with request.app.state.session_factory() as session:
            filters = []
            if disaster_type is not None:
                filters.append(Incident.disaster_type == disaster_type)
            if severity is not None:
                filters.append(Incident.severity == severity)
            if source is not None:
                filters.append(IngestedEvent.source == source)
            if min_latitude is not None:
                filters.extend(
                    (
                        Incident.latitude >= min_latitude,
                        Incident.latitude <= max_latitude,
                        Incident.longitude >= min_longitude,
                        Incident.longitude <= max_longitude,
                    )
                )
            filtered_incidents = (
                select(Incident.id)
                .select_from(IngestedEvent)
                .join(Incident, Incident.id == IngestedEvent.incident_id)
                .where(*filters)
                .group_by(Incident.id)
            )
            total = session.scalar(
                select(func.count()).select_from(filtered_incidents.subquery())
            ) or 0
            incident_ids = list(
                session.scalars(
                    filtered_incidents
                    .order_by(Incident.created_at.desc(), Incident.id.desc())
                    .offset(offset)
                    .limit(limit)
                ).all()
            )
            incidents = {
                incident.id: incident
                for incident in session.scalars(
                    select(Incident).where(Incident.id.in_(incident_ids))
                ).all()
            } if incident_ids else {}
            source_rows = session.scalars(
                select(IngestedEvent)
                .where(IngestedEvent.incident_id.in_(incident_ids))
                .order_by(
                    IngestedEvent.incident_id,
                    IngestedEvent.ingested_at,
                    IngestedEvent.id,
                )
            ).all() if incident_ids else []
            sources_by_incident: dict[int, list[IngestedSourceAttribution]] = {}
            for row in source_rows:
                try:
                    metadata = json.loads(row.metadata_json)
                    if not isinstance(metadata, dict):
                        raise HTTPException(
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="Stored ingestion metadata is invalid.",
                        )
                except (json.JSONDecodeError, TypeError) as error:
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="Stored ingestion metadata is invalid.",
                    ) from error
                try:
                    analysis = (
                        json.loads(row.analysis_json)
                        if row.analysis_json is not None
                        else None
                    )
                    if analysis is not None and not isinstance(analysis, dict):
                        raise HTTPException(
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="Stored ingestion analysis is invalid.",
                        )
                except (json.JSONDecodeError, TypeError) as error:
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="Stored ingestion analysis is invalid.",
                    ) from error
                incident_record = incidents[row.incident_id]
                incident_values = {
                    "severity": incident_record.severity,
                    "urgency": incident_record.urgency,
                    "vulnerability": incident_record.vulnerability,
                    "people_affected": incident_record.people_affected,
                    "immediate_danger": None,
                    "latitude": incident_record.latitude,
                    "longitude": incident_record.longitude,
                }
                field_confidence = classify_field_confidence(
                    incident_values, metadata
                )
                sources_by_incident.setdefault(row.incident_id, []).append(
                    IngestedSourceAttribution(
                        source=row.source,
                        data_classification=row.data_classification,
                        source_event_id=row.source_event_id,
                        source_event_url=row.source_event_url,
                        source_updated_at=row.source_updated_at,
                        event_time=row.event_time,
                        source_confidence=row.source_confidence,
                        alert_level=row.alert_level,
                        event_status=_eonet_event_status(row, metadata, service),
                        metadata=metadata,
                        field_confidence=field_confidence,
                        confidence_warnings=field_confidence_warnings(
                            field_confidence, metadata
                        ),
                        analysis_status=row.analysis_status,
                        analysis_error=row.analysis_error,
                        analysis=analysis,
                        ingested_at=row.ingested_at,
                        last_fetched_at=row.last_fetched_at,
                    )
                )
            items = []
            for incident_id in incident_ids:
                if incident_id not in incidents:
                    continue
                source_attributions = sources_by_incident.get(incident_id, [])
                if not source_attributions:
                    continue
                field_confidence = source_attributions[0].field_confidence
                incident_data = IncidentResponse.model_validate(
                    incidents[incident_id]
                ).model_dump()
                for field, confidence in field_confidence.items():
                    if confidence == "unknown" and field in incident_data:
                        incident_data[field] = None
                items.append(
                    IngestedIncidentResponse(
                        incident=incident_data,
                        data_classification=incidents[
                            incident_id
                        ].data_classification,
                        sources=source_attributions,
                        field_confidence=field_confidence,
                        confidence_warnings=source_attributions[
                            0
                        ].confidence_warnings,
                    )
                )
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to read ingested incidents from the database.",
        ) from error
    return IngestedIncidentPage(
        items=items,
        total=total,
        offset=offset,
        limit=limit,
    )
