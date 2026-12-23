"""The rules for accounts. Each function runs inside the caller's transaction."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, RowMapping, select, update
from sqlalchemy.dialects.postgresql import insert

from app.models import User
from app.outbox import add_event

STUDENT = "student"


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def register(
    connection: Connection, first_name: str, last_name: str, email: str, password_hash: str
) -> RowMapping:
    """Everyone starts as a student. An administrator can change the role later."""
    user = connection.execute(
        insert(User)
        .values(
            first_name=first_name,
            last_name=last_name,
            email=email,
            password_hash=password_hash,
            role=STUDENT,
        )
        # Two sign-ups with the same email at the same moment: only one gets a row.
        .on_conflict_do_nothing(index_elements=[User.email])
        .returning(User)
    ).mappings().first()
    if user is None:
        raise Conflict("this email already has an account")
    announce(connection, "UserRegistered", user)
    return user


def find_by_email(connection: Connection, email: str) -> RowMapping | None:
    return connection.execute(select(User).where(User.email == email)).mappings().first()


def get_user(connection: Connection, user_id: uuid.UUID) -> RowMapping:
    user = connection.execute(select(User).where(User.user_id == user_id)).mappings().first()
    if user is None:
        raise NotFound("user not found")
    return user


def list_users(connection: Connection, limit: int, offset: int) -> list[RowMapping]:
    statement = select(User).order_by(User.created_at, User.user_id).limit(limit).offset(offset)
    return list(connection.execute(statement).mappings())


def change(connection: Connection, user_id: uuid.UUID, values: dict[str, Any]) -> RowMapping:
    """Change some columns of one user, for example the name or the role."""
    if not values:
        return get_user(connection, user_id)
    user = connection.execute(
        update(User).where(User.user_id == user_id).values(**values).returning(User)
    ).mappings().first()
    if user is None:
        raise NotFound("user not found")
    announce(connection, "UserUpdated", user)
    return user


def announce(connection: Connection, event_type: str, user: RowMapping) -> None:
    """No name or email: Kafka messages hold as little personal data as possible."""
    user_id = str(user["user_id"])
    add_event(
        connection,
        event_type,
        key=user_id,
        aggregate_id=user_id,
        payload={"user_id": user_id, "role": user["role"]},
        moment=datetime.now(UTC),
    )
