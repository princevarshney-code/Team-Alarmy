import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import DISASTER_TYPES, estimate_resource_routes, match_resources
from app.auth.audit import record_audit
from app.database.models import (
    Assignment,
    Incident,
    ReplanHistory,
    Resource,
)

COMMITTED_ASSIGNMENT_STATUSES = ("APPROVED", "ACTIVE")


def committed_resource_ids(db: Session) -> set[int]:
    return set(
        db.scalars(
            select(Assignment.resource_id).where(
                Assignment.status.in_(COMMITTED_ASSIGNMENT_STATUSES)
            )
        ).all()
    )


def propose_assignments(
    db: Session,
    incident: Incident,
    *,
    proposed_by: int,
    resource_radius_km: float,
    excluded_resource_ids: set[int] | None = None,
) -> list[Assignment]:
    if incident.disaster_type.strip().lower() not in DISASTER_TYPES:
        raise ValueError("Incident disaster type is not supported for resource matching.")
    excluded = committed_resource_ids(db)
    if excluded_resource_ids:
        excluded.update(excluded_resource_ids)
    resource_query = select(Resource).where(Resource.availability.is_(True))
    if excluded:
        resource_query = resource_query.where(Resource.id.not_in(excluded))
    resources = list(db.scalars(resource_query.order_by(Resource.id)).all())
    incident_data = {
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
    matches, reason = match_resources(
        incident_data, resources, nearby_radius_km=resource_radius_km
    )
    estimates_by_resource = {
        estimate["resource_id"]: estimate
        for estimate in estimate_resource_routes(incident_data, matches)
    }
    proposals: list[Assignment] = []
    for resource in matches:
        already_proposed = db.scalar(
            select(Assignment.id).where(
                Assignment.incident_id == incident.id,
                Assignment.resource_id == resource.id,
                Assignment.status == "PROPOSED",
                Assignment.approval_status == "PENDING",
            )
        )
        if already_proposed is not None:
            continue
        assignment = Assignment(
            incident_id=incident.id,
            resource_id=resource.id,
            status="PROPOSED",
            approval_status="PENDING",
            estimated_distance_km=estimates_by_resource[resource.id]["distance_km"],
            assignment_reason=(
                f"{reason} Resource capacity is {resource.capacity}; capacity influences "
                "matching rank. This is an estimated straight-line distance, not a road route."
            ),
            proposed_by=proposed_by,
        )
        db.add(assignment)
        db.flush()
        record_audit(
            db,
            user_id=proposed_by,
            action="recommend",
            entity_type="assignment",
            entity_id=assignment.id,
            after={
                "incident_id": incident.id,
                "resource_id": resource.id,
                "approval_status": "PENDING",
                "estimated_distance_km": assignment.estimated_distance_km,
            },
        )
        proposals.append(assignment)
    return proposals


def _assignment_snapshot(assignments: list[Assignment]) -> list[dict[str, object]]:
    return [
        {
            "assignment_id": assignment.id,
            "resource_id": assignment.resource_id,
            "status": assignment.status,
            "approval_status": assignment.approval_status,
            "estimated_distance_km": assignment.estimated_distance_km,
            "route_status": assignment.route_status,
        }
        for assignment in assignments
    ]


def record_replan(
    db: Session,
    incident: Incident,
    *,
    triggered_by: int,
    trigger_reason: str,
    resource_radius_km: float,
    excluded_resource_ids: set[int] | None = None,
) -> ReplanHistory:
    tracked_assignments = list(
        db.scalars(
            select(Assignment)
            .where(
                Assignment.incident_id == incident.id,
                Assignment.status.in_(
                    ("PROPOSED", *COMMITTED_ASSIGNMENT_STATUSES)
                ),
            )
            .order_by(Assignment.id)
        ).all()
    )
    previous = _assignment_snapshot(tracked_assignments)
    invalid_resource_ids: set[int] = set(excluded_resource_ids or ())
    for assignment in tracked_assignments:
        resource = db.get(Resource, assignment.resource_id)
        if assignment.status == "PROPOSED":
            assignment.status = "CANCELLED"
        elif (
            resource is None
            or not resource.availability
            or assignment.route_status == "BLOCKED"
            or assignment.resource_id in invalid_resource_ids
        ):
            assignment.status = "CANCELLED"
            invalid_resource_ids.add(assignment.resource_id)
    db.flush()

    proposals = propose_assignments(
        db,
        incident,
        proposed_by=triggered_by,
        resource_radius_km=resource_radius_km,
        excluded_resource_ids=invalid_resource_ids,
    )
    remaining_commitments = list(
        db.scalars(
            select(Assignment)
            .where(
                Assignment.incident_id == incident.id,
                Assignment.status.in_(COMMITTED_ASSIGNMENT_STATUSES),
            )
            .order_by(Assignment.id)
        ).all()
    )
    revised = _assignment_snapshot(remaining_commitments + proposals)
    history = ReplanHistory(
        incident_id=incident.id,
        triggered_by=triggered_by,
        trigger_reason=trigger_reason,
        previous_recommendation_json=json.dumps(previous, sort_keys=True),
        revised_recommendation_json=json.dumps(revised, sort_keys=True),
    )
    db.add(history)
    db.flush()
    record_audit(
        db,
        user_id=triggered_by,
        action="replan",
        entity_type="replan_history",
        entity_id=history.id,
        before={"assignments": previous},
        after={"assignments": revised, "reason": trigger_reason},
    )
    return history


def replan_for_unavailable_resource(
    db: Session,
    resource: Resource,
    *,
    triggered_by: int,
    resource_radius_km: float,
) -> list[ReplanHistory]:
    impacted_incident_ids = list(
        db.scalars(
            select(Assignment.incident_id)
            .where(
                Assignment.resource_id == resource.id,
                Assignment.status.in_(
                    ("PROPOSED", *COMMITTED_ASSIGNMENT_STATUSES)
                ),
            )
            .distinct()
        ).all()
    )
    histories = []
    for incident_id in impacted_incident_ids:
        incident = db.get(Incident, incident_id)
        if incident is not None:
            histories.append(
                record_replan(
                    db,
                    incident,
                    triggered_by=triggered_by,
                    trigger_reason=(
                        f"Resource {resource.id} became unavailable; its committed "
                        "assignment was cancelled and replacements were proposed."
                    ),
                    resource_radius_km=resource_radius_km,
                    excluded_resource_ids={resource.id},
                )
            )
    return histories


def normalize_replan_history(history: ReplanHistory) -> dict[str, object]:
    return {
        "id": history.id,
        "incident_id": history.incident_id,
        "triggered_by": history.triggered_by,
        "trigger_reason": history.trigger_reason,
        "previous_recommendation": json.loads(
            history.previous_recommendation_json
        ),
        "revised_recommendation": json.loads(
            history.revised_recommendation_json
        ),
        "created_at": history.created_at or datetime.now(timezone.utc),
    }
