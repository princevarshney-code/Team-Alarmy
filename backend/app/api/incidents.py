import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.audit import record_audit
from app.auth.dependencies import get_current_user, require_role
from app.auth.schemas import Role
from app.assignments import record_replan
from app.database.connection import get_db
from app.database.models import (
    Assignment,
    Incident,
    IncidentDuplicateMatch,
    IngestedEvent,
    User,
)
from app.duplicate_detection import find_possible_duplicate
from app.ingestion.types import classify_field_confidence, field_confidence_warnings
from app.schemas.incident import IncidentCreate, IncidentResponse, IncidentUpdate

router = APIRouter(
    prefix="/api/incidents",
    tags=["incidents"],
    dependencies=[
        Depends(
            require_role(Role.ADMIN, Role.DISPATCHER, Role.ANALYST, Role.VIEWER)
        )
    ],
)


def _source_metadata_by_incident(
    db: Session, incident_ids: list[int]
) -> dict[int, dict]:
    if not incident_ids:
        return {}
    rows = db.scalars(
        select(IngestedEvent)
        .where(IngestedEvent.incident_id.in_(incident_ids))
        .order_by(
            IngestedEvent.incident_id,
            IngestedEvent.ingested_at,
            IngestedEvent.id,
        )
    ).all()
    metadata_by_incident = {}
    for row in rows:
        if row.incident_id in metadata_by_incident:
            continue
        try:
            metadata = json.loads(row.metadata_json)
        except (json.JSONDecodeError, TypeError) as error:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Stored ingestion metadata is invalid.",
            ) from error
        if not isinstance(metadata, dict):
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Stored ingestion metadata is invalid.",
            )
        metadata_by_incident[row.incident_id] = metadata
    return metadata_by_incident


def _incident_response(
    incident: Incident,
    metadata: dict | None = None,
    duplicate_match: IncidentDuplicateMatch | None = None,
) -> IncidentResponse:
    response_data = IncidentResponse.model_validate(incident).model_dump()
    values = {
        "severity": incident.severity,
        "urgency": incident.urgency,
        "vulnerability": incident.vulnerability,
        "people_affected": incident.people_affected,
        "immediate_danger": None,
        "latitude": incident.latitude,
        "longitude": incident.longitude,
    }
    confidence = classify_field_confidence(values, metadata)
    for field, confidence_status in confidence.items():
        if confidence_status == "unknown" and field in response_data:
            response_data[field] = None
    response_data["field_confidence"] = confidence
    response_data["confidence_warnings"] = field_confidence_warnings(
        confidence, metadata
    )
    response_data["possible_duplicate"] = duplicate_match is not None
    response_data["possible_duplicate_of_id"] = (
        duplicate_match.possible_duplicate_of_id if duplicate_match else None
    )
    response_data["duplicate_reason"] = duplicate_match.reason if duplicate_match else None
    return IncidentResponse.model_validate(response_data)


@router.post(
    "",
    response_model=IncidentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.ADMIN, Role.DISPATCHER))],
)
def create_incident(
    payload: IncidentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> IncidentResponse:
    duplicate_candidate = find_possible_duplicate(
        db,
        disaster_type=payload.disaster_type,
        description=payload.description,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )
    incident = Incident(**payload.model_dump())
    db.add(incident)
    db.flush()
    duplicate_match = None
    if duplicate_candidate is not None:
        duplicate_match = IncidentDuplicateMatch(
            incident_id=incident.id,
            possible_duplicate_of_id=duplicate_candidate.incident.id,
            distance_km=duplicate_candidate.distance_km,
            description_similarity=duplicate_candidate.description_similarity,
            time_difference_minutes=duplicate_candidate.time_difference_minutes,
            reason=duplicate_candidate.reason,
        )
        db.add(duplicate_match)
    record_audit(
        db,
        user_id=current_user.id,
        action="create",
        entity_type="incident",
        entity_id=incident.id,
        after={
            **payload.model_dump(),
            "possible_duplicate_of_id": (
                duplicate_candidate.incident.id if duplicate_candidate else None
            ),
        },
    )
    db.commit()
    db.refresh(incident)
    return _incident_response(incident, duplicate_match=duplicate_match)


@router.get("", response_model=list[IncidentResponse])
def list_incidents(db: Session = Depends(get_db)) -> list[IncidentResponse]:
    incidents = list(db.scalars(select(Incident).order_by(Incident.id)).all())
    metadata_by_incident = _source_metadata_by_incident(
        db, [incident.id for incident in incidents]
    )
    duplicate_matches = {
        row.incident_id: row
        for row in db.scalars(
            select(IncidentDuplicateMatch).where(
                IncidentDuplicateMatch.incident_id.in_(
                    [incident.id for incident in incidents]
                )
            )
        ).all()
    } if incidents else {}
    return [
        _incident_response(
            incident,
            metadata_by_incident.get(incident.id),
            duplicate_matches.get(incident.id),
        )
        for incident in incidents
    ]


@router.get("/{incident_id}", response_model=IncidentResponse)
def get_incident(
    incident_id: int, db: Session = Depends(get_db)
) -> IncidentResponse:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    metadata_by_incident = _source_metadata_by_incident(db, [incident.id])
    duplicate_match = db.scalar(
        select(IncidentDuplicateMatch).where(
            IncidentDuplicateMatch.incident_id == incident.id
        )
    )
    return _incident_response(
        incident, metadata_by_incident.get(incident.id), duplicate_match
    )


@router.patch(
    "/{incident_id}",
    response_model=IncidentResponse,
    dependencies=[Depends(require_role(Role.ADMIN, Role.DISPATCHER))],
)
def update_incident(
    incident_id: int,
    payload: IncidentUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> IncidentResponse:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    updates = payload.model_dump(exclude_unset=True)
    before = {field: getattr(incident, field) for field in updates}
    for field, value in updates.items():
        setattr(incident, field, value)
    has_tracked_assignments = db.scalar(
        select(Assignment.id)
        .where(
            Assignment.incident_id == incident.id,
            Assignment.status.in_(("PROPOSED", "APPROVED", "ACTIVE")),
        )
        .limit(1)
    )
    if (
        "severity" in updates
        and before["severity"] != updates["severity"]
        and has_tracked_assignments is not None
    ):
        record_replan(
            db,
            incident,
            triggered_by=current_user.id,
            trigger_reason=(
                f"Incident severity changed from {before['severity']} "
                f"to {updates['severity']}."
            ),
            resource_radius_km=request.app.state.ingestion_service.settings.resource_radius_km,
        )
    record_audit(
        db,
        user_id=current_user.id,
        action="update",
        entity_type="incident",
        entity_id=incident.id,
        before=before,
        after=updates,
    )
    db.commit()
    db.refresh(incident)
    metadata_by_incident = _source_metadata_by_incident(db, [incident.id])
    return _incident_response(incident, metadata_by_incident.get(incident.id))


@router.delete(
    "/{incident_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_role(Role.ADMIN))],
)
def delete_incident(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    has_assignments = db.scalar(
        select(Assignment.id)
        .where(Assignment.incident_id == incident.id)
        .limit(1)
    )
    if has_assignments is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Incidents with assignment history cannot be deleted.",
        )
    record_audit(
        db,
        user_id=current_user.id,
        action="delete",
        entity_type="incident",
        entity_id=incident.id,
        before={"id": incident.id},
    )
    db.delete(incident)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
