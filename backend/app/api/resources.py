from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.audit import record_audit
from app.auth.dependencies import get_current_user, require_role
from app.auth.schemas import Role
from app.database.connection import get_db
from app.database.models import Resource, User
from app.schemas.resource import (
    ResourceAvailabilityUpdate,
    ResourceCreate,
    ResourceResponse,
)

router = APIRouter(
    prefix="/api/resources",
    tags=["resources"],
    dependencies=[
        Depends(
            require_role(Role.ADMIN, Role.DISPATCHER, Role.ANALYST, Role.VIEWER)
        )
    ],
)


@router.post(
    "",
    response_model=ResourceResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.ADMIN, Role.DISPATCHER))],
)
def create_resource(
    payload: ResourceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Resource:
    resource = Resource(**payload.model_dump())
    db.add(resource)
    db.flush()
    record_audit(
        db,
        user_id=current_user.id,
        action="create",
        entity_type="resource",
        entity_id=resource.id,
        after=payload.model_dump(),
    )
    db.commit()
    db.refresh(resource)
    return resource


@router.get("", response_model=list[ResourceResponse])
def list_resources(db: Session = Depends(get_db)) -> list[Resource]:
    return list(db.scalars(select(Resource).order_by(Resource.id)).all())


@router.get("/available", response_model=list[ResourceResponse])
def list_available_resources(db: Session = Depends(get_db)) -> list[Resource]:
    statement = select(Resource).where(Resource.availability.is_(True)).order_by(Resource.id)
    return list(db.scalars(statement).all())


@router.get("/{resource_id}", response_model=ResourceResponse)
def get_resource(resource_id: int, db: Session = Depends(get_db)) -> Resource:
    resource = db.get(Resource, resource_id)
    if resource is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found")
    return resource


@router.patch(
    "/{resource_id}/availability",
    response_model=ResourceResponse,
    dependencies=[Depends(require_role(Role.ADMIN, Role.DISPATCHER))],
)
def update_resource_availability(
    resource_id: int,
    payload: ResourceAvailabilityUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Resource:
    resource = db.get(Resource, resource_id)
    if resource is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found")
    before = {"availability": resource.availability}
    resource.availability = payload.availability
    record_audit(
        db,
        user_id=current_user.id,
        action="update_availability",
        entity_type="resource",
        entity_id=resource.id,
        before=before,
        after={"availability": payload.availability},
    )
    db.commit()
    db.refresh(resource)
    return resource


@router.delete(
    "/{resource_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_role(Role.ADMIN))],
)
def delete_resource(
    resource_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    resource = db.get(Resource, resource_id)
    if resource is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found")
    record_audit(
        db,
        user_id=current_user.id,
        action="delete",
        entity_type="resource",
        entity_id=resource.id,
        before={"id": resource.id},
    )
    db.delete(resource)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
