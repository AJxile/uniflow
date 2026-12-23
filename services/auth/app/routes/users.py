"""Profiles and roles: /api/users"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app import accounts
from app.database import Begin, get_begin
from app.schemas import ProfileChange, RoleChange, UserOut
from app.security import User, admin, current_user, unauthorized

router = APIRouter(prefix="/api/users", tags=["users"])


def own_id(user: Annotated[User, Depends(current_user)]) -> uuid.UUID:
    try:
        return uuid.UUID(user.id)
    except ValueError:
        # A test token from dev_token, for example: valid, but nobody's account.
        raise unauthorized("this token does not belong to an account") from None


@router.get("/me", response_model=UserOut)
def me(user_id: Annotated[uuid.UUID, Depends(own_id)], begin: Annotated[Begin, Depends(get_begin)]):
    """Your own account."""
    with begin() as connection:
        return accounts.get_user(connection, user_id)


@router.patch("/me", response_model=UserOut)
def change_me(
    change: ProfileChange,
    user_id: Annotated[uuid.UUID, Depends(own_id)],
    begin: Annotated[Begin, Depends(get_begin)],
):
    """Change your own name."""
    with begin() as connection:
        return accounts.change(connection, user_id, change.model_dump(exclude_unset=True))


@router.get("", response_model=list[UserOut])
def list_users(
    begin: Annotated[Begin, Depends(get_begin)],
    _: Annotated[User, Depends(admin)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """All accounts, oldest first. Administrators only."""
    with begin() as connection:
        return accounts.list_users(connection, limit, offset)


@router.patch("/{user_id}/role", response_model=UserOut)
def change_role(
    user_id: uuid.UUID,
    change: RoleChange,
    begin: Annotated[Begin, Depends(get_begin)],
    user: Annotated[User, Depends(admin)],
):
    """Make someone a student, professor or administrator. Administrators only.
    The person gets the new role at their next login."""
    if str(user_id) == user.id:
        # Otherwise the last administrator could lock everyone out.
        raise accounts.Conflict("you can't change your own role")
    with begin() as connection:
        return accounts.change(connection, user_id, {"role": change.role})
