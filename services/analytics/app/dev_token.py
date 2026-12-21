"""Makes a login token for trying the API before the Auth service exists.

    docker compose exec analytics python -m app.dev_token admin

Development only: it signs with your local JWT_SECRET.
"""

import sys
from datetime import UTC, datetime, timedelta

import jwt

from app.config import settings


def make_token(role: str, user_id: str = "dev-user", hours: int = 8) -> str:
    claims = {
        "sub": user_id,
        "role": role,
        "aud": settings.jwt_audience,
        "exp": datetime.now(UTC) + timedelta(hours=hours),
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), settings.jwt_algorithm)


if __name__ == "__main__":
    print(make_token(sys.argv[1] if len(sys.argv) > 1 else "admin"))
