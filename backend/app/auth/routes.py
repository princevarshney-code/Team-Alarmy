from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user, require_role
from app.auth.audit import record_audit
from app.auth.schemas import (
    LoginRequest,
    Role,
    TokenResponse,
    UserCreate,
    UserResponse,
    UserRoleUpdate,
)
from app.auth.security import create_access_token, hash_password, normalize_role, verify_password
from app.database.connection import get_db
from app.database.models import User

router = APIRouter(prefix="/api/auth", tags=["authentication"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(User).where(User.username == payload.username))
    stored_hash = user.hashed_password if user is not None else None
    password_is_valid = verify_password(payload.password, stored_hash)
    if user is None or not user.is_active or not password_is_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token, expires_in = create_access_token(user.id)
    return TokenResponse(access_token=token, expires_in=expires_in)


@router.get("/me", response_model=UserResponse)
def get_me(user: User = Depends(get_current_user)) -> User:
    return user


@router.post(
    "/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.ADMIN))],
)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    user = User(
        username=payload.username,
        email=payload.email,
        hashed_password=hash_password(payload.password),
        role=normalize_role(payload.role),
        is_active=True,
    )
    db.add(user)
    try:
        db.flush()
        record_audit(
            db,
            user_id=current_user.id,
            action="create",
            entity_type="user",
            entity_id=user.id,
            after={
                "username": user.username,
                "role": user.role,
                "is_active": user.is_active,
            },
        )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username or email is already in use.",
        ) from error
    db.refresh(user)
    return user


@router.get(
    "/users",
    response_model=list[UserResponse],
    dependencies=[Depends(require_role(Role.ADMIN))],
)
def list_users(db: Session = Depends(get_db)) -> list[User]:
    return list(db.scalars(select(User).order_by(User.id)).all())


@router.patch(
    "/users/{user_id}/role",
    response_model=UserResponse,
    dependencies=[Depends(require_role(Role.ADMIN))],
)
def update_user_role(
    user_id: int,
    payload: UserRoleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    before = {"role": user.role}
    user.role = normalize_role(payload.role)
    record_audit(
        db,
        user_id=current_user.id,
        action="update_role",
        entity_type="user",
        entity_id=user.id,
        before=before,
        after={"role": user.role},
    )
    db.commit()
    db.refresh(user)
    return user
