"""Makes the login tokens that every UniFlow service accepts."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt

from app.config import settings


def make_token(user_id: uuid.UUID, role: str) -> tuple[str, int]:
    """Returns the token and how many seconds it is valid."""
    now = datetime.now(UTC)
    lifetime = timedelta(minutes=settings.token_minutes)
    claims = {
        "sub": str(user_id),
        "role": role,
        "aud": settings.jwt_audience,
        "iat": now,
        "exp": now + lifetime,
    }
    secret = settings.jwt_secret.get_secret_value()
    return jwt.encode(claims, secret, settings.jwt_algorithm), int(lifetime.total_seconds())
