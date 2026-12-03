"""Short-lived signed access tokens and session-bound CSRF tokens."""

import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from jwt import InvalidTokenError

from app.core.config import settings

ALGORITHM = "HS256"


class InvalidApplicationToken(ValueError):
    """Raised when a signature, standard claim, or application token type is invalid."""


def create_access_token(user_id: UUID, session_id: UUID) -> tuple[str, int]:
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.access_token_minutes)
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "jti": secrets.token_urlsafe(18),
        "typ": "access",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "nbf": now,
        "exp": expires_at,
    }
    return jwt.encode(payload, settings.jwt_signing_key, algorithm=ALGORITHM), int(
        (expires_at - now).total_seconds()
    )


def create_csrf_token(session_id: UUID, session_expires_at: datetime) -> str:
    now = datetime.now(UTC)
    payload = {
        "sid": str(session_id),
        "jti": secrets.token_urlsafe(18),
        "typ": "csrf",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "nbf": now,
        "exp": session_expires_at,
    }
    return jwt.encode(payload, settings.jwt_signing_key, algorithm=ALGORITHM)


def decode_application_token(token: str, expected_type: str) -> dict[str, object]:
    required = ["sid", "jti", "typ", "iss", "aud", "iat", "nbf", "exp"]
    if expected_type == "access":
        required.append("sub")
    try:
        payload = jwt.decode(
            token,
            settings.jwt_signing_key,
            algorithms=[ALGORITHM],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": required},
        )
    except InvalidTokenError as exc:
        raise InvalidApplicationToken("Invalid token") from exc
    if payload.get("typ") != expected_type:
        raise InvalidApplicationToken("Invalid token type")
    return payload
