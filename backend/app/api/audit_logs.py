from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.dependencies import require_role
from app.auth.schemas import Role
from app.database.connection import get_db
from app.database.models import AuditLog, User
from app.schemas.audit import AuditLogPage, AuditLogResponse

router = APIRouter(prefix="/api/audit-logs", tags=["audit logs"])


@router.get(
    "",
    response_model=AuditLogPage,
    dependencies=[Depends(require_role(Role.ADMIN))],
)
def list_audit_logs(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> AuditLogPage:
    total = db.scalar(select(func.count()).select_from(AuditLog)) or 0
    rows = db.execute(
        select(AuditLog, User.username)
        .outerjoin(User, User.id == AuditLog.user_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    items = [
        AuditLogResponse(
            id=audit_log.id,
            user_id=audit_log.user_id,
            username=username,
            action=audit_log.action,
            entity_type=audit_log.entity_type,
            entity_id=audit_log.entity_id,
            created_at=audit_log.created_at,
        )
        for audit_log, username in rows
    ]
    return AuditLogPage(items=items, total=total, offset=offset, limit=limit)
