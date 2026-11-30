from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents import DISASTER_TYPES, match_resources
from app.assignments import (
    COMMITTED_ASSIGNMENT_STATUSES,
    normalize_replan_history,
    propose_assignments,
    record_replan,
)
from app.auth.audit import record_audit
from app.auth.dependencies import get_current_user, require_role
from app.auth.schemas import Role
from app.database.connection import get_db
from app.database.models import (
    Assignment,
    AssignmentDecision,
    Incident,
    ReplanHistory,
    Resource,
    User,
)
from app.schemas.operations import (
    AssignmentDecisionRequest,
    AssignmentDecisionResponse,
    AssignmentRecommendationRequest,
    AssignmentResponse,
    AssignmentRouteStatusUpdate,
    AssignmentStatusUpdate,
    ReplanHistoryResponse,
)

router = APIRouter(
    prefix="/api/assignments",
    tags=["assignments"],
    dependencies=[
        Depends(
            require_role(Role.ADMIN, Role.DISPATCHER, Role.ANALYST, Role.VIEWER)
        )
    ],
)

_OPERATORS = (Role.ADMIN, Role.DISPATCHER)


def _resource_radius(request: Request) -> float:
    return request.app.state.ingestion_service.settings.resource_radius_km


def _incident_data(incident: Incident) -> dict[str, object]:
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
    }


def _assignment_or_404(db: Session, assignment_id: int) -> Assignment:
    assignment = db.get(Assignment, assignment_id)
    if assignment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found."
        )
    return assignment


@router.post(
    "/recommendations",
    response_model=list[AssignmentResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(*_OPERATORS))],
)
def create_assignment_recommendations(
    payload: AssignmentRecommendationRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Assignment]:
    incident = db.get(Incident, payload.incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found."
        )
    try:
        proposals = propose_assignments(
            db,
            incident,
            proposed_by=current_user.id,
            resource_radius_km=_resource_radius(request),
        )
        db.commit()
    except ValueError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)
        ) from error
    return proposals


@router.get("", response_model=list[AssignmentResponse])
def list_assignments(
    incident_id: int | None = None,
    assignment_status: str | None = None,
    db: Session = Depends(get_db),
) -> list[Assignment]:
    statement = select(Assignment).order_by(Assignment.id)
    if incident_id is not None:
        statement = statement.where(Assignment.incident_id == incident_id)
    if assignment_status is not None:
        statement = statement.where(Assignment.status == assignment_status.upper())
    return list(db.scalars(statement).all())


@router.get(
    "/replans/{incident_id}", response_model=list[ReplanHistoryResponse]
)
def list_replans(incident_id: int, db: Session = Depends(get_db)) -> list[dict]:
    histories = db.scalars(
        select(ReplanHistory)
        .where(ReplanHistory.incident_id == incident_id)
        .order_by(ReplanHistory.id)
    ).all()
    return [normalize_replan_history(history) for history in histories]


@router.get(
    "/{assignment_id}/decisions",
    response_model=list[AssignmentDecisionResponse],
)
def list_assignment_decisions(
    assignment_id: int, db: Session = Depends(get_db)
) -> list[AssignmentDecision]:
    _assignment_or_404(db, assignment_id)
    return list(
        db.scalars(
            select(AssignmentDecision)
            .where(AssignmentDecision.assignment_id == assignment_id)
            .order_by(AssignmentDecision.id)
        ).all()
    )


@router.get("/{assignment_id}", response_model=AssignmentResponse)
def get_assignment(
    assignment_id: int, db: Session = Depends(get_db)
) -> Assignment:
    return _assignment_or_404(db, assignment_id)


@router.post(
    "/{assignment_id}/decision",
    response_model=AssignmentResponse,
    dependencies=[Depends(require_role(*_OPERATORS))],
)
def decide_assignment(
    assignment_id: int,
    payload: AssignmentDecisionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Assignment:
    assignment = _assignment_or_404(db, assignment_id)
    if assignment.status != "PROPOSED" or assignment.approval_status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only pending proposals can be approved or rejected.",
        )
    before = {
        "status": assignment.status,
        "approval_status": assignment.approval_status,
    }
    if payload.decision == "APPROVE":
        incident = db.get(Incident, assignment.incident_id)
        resource = db.get(Resource, assignment.resource_id)
        if incident is None or resource is None or not resource.availability:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The incident or resource is no longer available for assignment.",
            )
        if incident.disaster_type.strip().lower() not in DISASTER_TYPES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The incident type is not supported for resource matching.",
            )
        matches, _ = match_resources(
            _incident_data(incident), [resource], _resource_radius(request)
        )
        if not matches:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The resource no longer meets compatibility or distance requirements.",
            )
        already_committed = db.scalar(
            select(Assignment.id).where(
                Assignment.resource_id == resource.id,
                Assignment.status.in_(COMMITTED_ASSIGNMENT_STATUSES),
                Assignment.id != assignment.id,
            )
        )
        if already_committed is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The resource is already committed to another incident.",
            )
        assignment.status = "APPROVED"
        assignment.approval_status = "APPROVED"
        assignment.approved_by = current_user.id
        assignment.approved_at = datetime.now(timezone.utc)
    else:
        assignment.status = "REJECTED"
        assignment.approval_status = "REJECTED"

    decision = AssignmentDecision(
        assignment_id=assignment.id,
        operator_id=current_user.id,
        decision=payload.decision,
        comments=payload.comments,
    )
    db.add(decision)
    record_audit(
        db,
        user_id=current_user.id,
        action=payload.decision.lower(),
        entity_type="assignment",
        entity_id=assignment.id,
        before=before,
        after={
            "status": assignment.status,
            "approval_status": assignment.approval_status,
            "comments": payload.comments,
        },
    )
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The resource was committed to another assignment concurrently.",
        ) from error
    db.refresh(assignment)
    return assignment


@router.patch(
    "/{assignment_id}/status",
    response_model=AssignmentResponse,
    dependencies=[Depends(require_role(*_OPERATORS))],
)
def update_assignment_status(
    assignment_id: int,
    payload: AssignmentStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Assignment:
    assignment = _assignment_or_404(db, assignment_id)
    allowed_transitions = {
        "ACTIVE": {"APPROVED"},
        "COMPLETED": {"APPROVED", "ACTIVE"},
        "CANCELLED": {"PROPOSED", "APPROVED", "ACTIVE"},
    }
    if assignment.status not in allowed_transitions[payload.status]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot change assignment from {assignment.status} to {payload.status}.",
        )
    if payload.status == "ACTIVE":
        resource = db.get(Resource, assignment.resource_id)
        if (
            assignment.approval_status != "APPROVED"
            or assignment.route_status == "BLOCKED"
            or resource is None
            or not resource.availability
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only an approved assignment with an available, unblocked resource can become active.",
            )
    previous_status = assignment.status
    assignment.status = payload.status
    record_audit(
        db,
        user_id=current_user.id,
        action="status_change",
        entity_type="assignment",
        entity_id=assignment.id,
        before={"status": previous_status},
        after={"status": assignment.status},
    )
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The resource is already committed to another assignment.",
        ) from error
    db.refresh(assignment)
    return assignment


@router.patch(
    "/{assignment_id}/route-status",
    response_model=AssignmentResponse,
    dependencies=[Depends(require_role(*_OPERATORS))],
)
def update_assignment_route_status(
    assignment_id: int,
    payload: AssignmentRouteStatusUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Assignment:
    assignment = _assignment_or_404(db, assignment_id)
    if assignment.status not in COMMITTED_ASSIGNMENT_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Route status can only be updated for approved or active assignments.",
        )
    old_route_status = assignment.route_status
    assignment.route_status = payload.route_status
    record_audit(
        db,
        user_id=current_user.id,
        action="route_status_change",
        entity_type="assignment",
        entity_id=assignment.id,
        before={"route_status": old_route_status},
        after={"route_status": assignment.route_status},
    )
    if payload.route_status == "BLOCKED" and old_route_status != "BLOCKED":
        incident = db.get(Incident, assignment.incident_id)
        if incident is not None:
            record_replan(
                db,
                incident,
                triggered_by=current_user.id,
                trigger_reason=(
                    f"Route for assignment {assignment.id} was reported blocked; "
                    "the assignment was cancelled and replacements were proposed."
                ),
                resource_radius_km=_resource_radius(request),
                excluded_resource_ids={assignment.resource_id},
            )
    db.commit()
    db.refresh(assignment)
    return assignment


@router.post(
    "/replan/{incident_id}",
    response_model=ReplanHistoryResponse,
    dependencies=[Depends(require_role(*_OPERATORS))],
)
def request_replan(
    incident_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found."
        )
    history = record_replan(
        db,
        incident,
        triggered_by=current_user.id,
        trigger_reason="An authorized operator requested a fresh recommendation.",
        resource_radius_km=_resource_radius(request),
    )
    db.commit()
    db.refresh(history)
    return normalize_replan_history(history)
