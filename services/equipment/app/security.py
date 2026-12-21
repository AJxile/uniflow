"""Checks the login token (a JWT) that the website sends with each request.

PLACEHOLDER until Islem's Auth service decides the real format. Today a token must be
signed with JWT_SECRET (HS256) and contain:
  sub   the user id
  role  for example "student", "professor" or "admin"
  aud   "uniflow"
  exp   when it expires
"""

from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.config import settings

bearer = HTTPBearer(auto_error=False, description="Login token (JWT)")


class User(BaseModel):
    id: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == settings.admin_role


def unauthorized(reason: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, reason, headers={"WWW-Authenticate": "Bearer"}
    )


def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if credentials is None:
        raise unauthorized("missing login token")
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            audience=settings.jwt_audience,
            options={"require": ["exp", "sub", "aud"]},
        )
    except jwt.PyJWTError:
        raise unauthorized("invalid or expired login token") from None
    role = claims.get("role")
    if not isinstance(role, str):
        raise unauthorized("login token has no role")
    return User(id=claims["sub"], role=role)


def admin(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != settings.admin_role:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "administrators only")
    return user
