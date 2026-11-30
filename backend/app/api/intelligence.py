import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.dependencies import require_role
from app.auth.schemas import Role
from app.data_classification import DataClassification
from app.database.connection import get_db
from app.database.models import Incident, IngestedEvent
from app.ingestion.types import classify_field_confidence, field_confidence_warnings
from app.schemas.intelligence import (
    DispatchRecommendation,
    IntelligenceRequest,
    IntelligenceResponse,
    RecommendedResource,
    RoutingEstimate,
    TriageResponse,
    ValidationResponse,
)
from app.workflows.intelligence import analyze_incident

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/intelligence",
    tags=["intelligence"],
    dependencies=[
        Depends(require_role(Role.ADMIN, Role.DISPATCHER, Role.ANALYST))
    ],
)


def incident_to_dict(incident: Incident) -> dict[str, Any]:
    return {
        "id": incident.id,
        "title": incident.title,
        "description": incident.description,
        "disaster_type": incident.disaster_type,
        "severity": incident.severity,
        "urgency": incident.urgency,
        "vulnerability": incident.vulnerability,
        "latitude": incident.latitude,
        "longitude": incident.longitude,
        "people_affected": incident.people_affected,
        "status": incident.status,
        "created_at": incident.created_at,
        "immediate_danger": None,
        "data_classification": incident.data_classification,
    }


def _apply_field_confidence(
    incident: dict[str, Any], metadata: dict[str, Any] | None = None
) -> dict[str, Any]:
    confidence = classify_field_confidence(incident, metadata)
    warnings = field_confidence_warnings(confidence, metadata)
    for field, status_value in confidence.items():
        if status_value == "unknown" and field in incident:
            incident[field] = None
    incident["field_confidence"] = confidence
    incident["confidence_warnings"] = warnings
    return incident


@router.post("/analyze", response_model=IntelligenceResponse)
def analyze(
    payload: IntelligenceRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> IntelligenceResponse:
    try:
        if payload.incident_id is not None:
            record = db.get(Incident, payload.incident_id)
            if record is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Incident not found",
                )
            incident = incident_to_dict(record)
            source_event = db.scalar(
                select(IngestedEvent)
                .where(IngestedEvent.incident_id == record.id)
                .order_by(IngestedEvent.ingested_at, IngestedEvent.id)
            )
            source_metadata: dict[str, Any] = {}
            if source_event is not None:
                try:
                    source_metadata = json.loads(source_event.metadata_json)
                    if not isinstance(source_metadata, dict):
                        raise ValueError("metadata must be an object")
                except (json.JSONDecodeError, TypeError, ValueError) as error:
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="Stored ingestion metadata is invalid.",
                    ) from error
            incident = _apply_field_confidence(incident, source_metadata)
        else:
            if payload.incident is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Provide an incident or incident_id.",
                )
            incident = payload.incident.model_dump(exclude_none=True)
            incident.setdefault("status", "pending")
            incident.setdefault(
                "data_classification", DataClassification.UNKNOWN.value
            )
            incident = _apply_field_confidence(incident)

        result = analyze_incident(
            db, incident, request.app.state.ingestion_service.settings.resource_radius_km
        )
        resources = result.get("resources", [])
        estimates = result.get("routing_estimates", [])
        resources_by_id = {resource.id: resource for resource in resources}
        ordered_resources = [
            resources_by_id[estimate["resource_id"]]
            for estimate in estimates
            if estimate["resource_id"] in resources_by_id
        ]
        return IntelligenceResponse(
            incident=incident,
            validation=ValidationResponse.model_validate(
                result["validation"].model_dump()
            ),
            triage=(
                TriageResponse.model_validate(result["triage"].model_dump())
                if "triage" in result
                else None
            ),
            recommended_resources=[
                RecommendedResource.model_validate(resource) for resource in ordered_resources
            ],
            resource_matching_reason=result.get(
                "resource_reason", "Resource matching was skipped because validation failed."
            ),
            routing_estimates=[
                RoutingEstimate.model_validate(estimate)
                for estimate in estimates
            ],
            dispatch_recommendation=(
                DispatchRecommendation.model_validate(result["dispatch"])
                if "dispatch" in result
                else None
            ),
        )
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error during intelligence analysis")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database operation failed during intelligence analysis.",
        ) from exc
    except Exception as exc:
        logger.exception("Intelligence workflow failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Intelligence analysis failed.",
        ) from exc
