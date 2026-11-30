import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.auth.schemas import Role

_password_hasher = PasswordHasher()
_JWT_ALGORITHM = "HS256"
_DUMMY_PASSWORD_HASH = _password_hasher.hash(secrets.token_urlsafe(32))


def _jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET_KEY", "")
    if len(secret) < 32:
        raise RuntimeError(
            "JWT_SECRET_KEY must be configured with at least 32 characters."
        )
    return secret


def validate_jwt_configuration() -> None:
    _jwt_secret()
    try:
        lifetime_minutes = int(os.getenv("JWT_ACCESS_TOKEN_MINUTES", "30"))
    except ValueError as error:
        raise RuntimeError("JWT_ACCESS_TOKEN_MINUTES must be a positive integer.") from error
    if lifetime_minutes <= 0:
        raise RuntimeError("JWT_ACCESS_TOKEN_MINUTES must be a positive integer.")


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, hashed_password: str | None) -> bool:
    if hashed_password is None:
        hashed_password = _DUMMY_PASSWORD_HASH
    try:
        return _password_hasher.verify(hashed_password, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(
    user_id: int, expires_delta: timedelta | None = None
) -> tuple[str, int]:
    lifetime_seconds = int(
        (expires_delta or timedelta(minutes=int(os.getenv("JWT_ACCESS_TOKEN_MINUTES", "30"))))
        .total_seconds()
    )
    if lifetime_seconds <= 0:
        raise ValueError("Access-token lifetime must be greater than zero.")
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": str(user_id),
            "token_type": "access",
            "iat": now,
            "exp": now + timedelta(seconds=lifetime_seconds),
        },
        _jwt_secret(),
        algorithm=_JWT_ALGORITHM,
    )
    return token, lifetime_seconds


def decode_access_token(token: str) -> int:
    payload = jwt.decode(
        token,
        _jwt_secret(),
        algorithms=[_JWT_ALGORITHM],
        options={"require": ["exp", "sub"]},
    )
    if payload.get("token_type") != "access":
        raise jwt.InvalidTokenError("Invalid token type.")
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.isdecimal():
        raise jwt.InvalidTokenError("Invalid token subject.")
    return int(subject)


def normalize_role(role: Role | str) -> str:
    return role.value if isinstance(role, Role) else role
