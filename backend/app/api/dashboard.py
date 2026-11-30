from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.dependencies import require_role
from app.auth.schemas import Role
from app.database.connection import get_db
from app.database.models import Assignment, Incident, Resource

router = APIRouter(
    prefix="/api/dashboard",
    tags=["dashboard"],
    dependencies=[
        Depends(
            require_role(Role.ADMIN, Role.DISPATCHER, Role.ANALYST, Role.VIEWER)
        )
    ],
)


class DashboardSummary(BaseModel):
    total_incidents: int
    pending_incidents: int
    critical_incidents: int
    total_resources: int
    available_resources: int
    unavailable_resources: int


@router.get("/summary", response_model=DashboardSummary)
def get_dashboard_summary(db: Session = Depends(get_db)) -> DashboardSummary:
    total_incidents = db.scalar(select(func.count()).select_from(Incident)) or 0
    pending_incidents = (
        db.scalar(
            select(func.count()).select_from(Incident).where(Incident.status == "pending")
        )
        or 0
    )
    critical_incidents = (
        db.scalar(
            select(func.count()).select_from(Incident).where(Incident.severity == 5)
        )
        or 0
    )
    total_resources = db.scalar(select(func.count()).select_from(Resource)) or 0
    committed_resources = select(Assignment.resource_id).where(
        Assignment.status.in_(("APPROVED", "ACTIVE"))
    )
    available_resources = db.scalar(
        select(func.count())
        .select_from(Resource)
        .where(
            Resource.availability.is_(True),
            Resource.id.not_in(committed_resources),
        )
    ) or 0
    return DashboardSummary(
        total_incidents=total_incidents,
        pending_incidents=pending_incidents,
        critical_incidents=critical_incidents,
        total_resources=total_resources,
        available_resources=available_resources,
        unavailable_resources=total_resources - available_resources,
    )
