"""The rules for rooms and bookings. Each function runs inside the caller's transaction.

Two people can never get the same room at the same time: PostgreSQL itself refuses
a confirmed booking that overlaps another one (constraint ex_bookings_no_overlap).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg.errors import ExclusionViolation
from sqlalchemy import Connection, RowMapping, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.models import Booking, Room
from app.outbox import add_event
from app.security import User
from app.times import Slot, free_slots

ACTIVE = "ACTIVE"
CONFIRMED = "CONFIRMED"
CANCELLED = "CANCELLED"


class NotFound(Exception):
    pass


class Forbidden(Exception):
    pass


class Conflict(Exception):
    pass


class Invalid(Exception):
    pass


def now() -> datetime:
    return datetime.now(UTC)


# Rooms


def list_rooms(
    connection: Connection,
    building: str | None = None,
    room_type: str | None = None,
    min_capacity: int | None = None,
    free: Slot | None = None,
    include_inactive: bool = False,
) -> list[RowMapping]:
    statement = select(Room).order_by(Room.building, Room.room_id)
    if not include_inactive:
        statement = statement.where(Room.status == ACTIVE)
    if building is not None:
        statement = statement.where(Room.building == building)
    if room_type is not None:
        statement = statement.where(Room.room_type == room_type)
    if min_capacity is not None:
        statement = statement.where(Room.capacity >= min_capacity)
    if free is not None:
        start, end = free
        taken = select(Booking.room_id).where(*overlapping(start, end))
        statement = statement.where(Room.room_id.not_in(taken))
    return list(connection.execute(statement).mappings())


def overlapping(start: datetime, end: datetime) -> tuple[Any, ...]:
    """Conditions for confirmed bookings that touch this time. A booking that ends at
    12:00 doesn't overlap one that starts at 12:00."""
    return (Booking.status == CONFIRMED, Booking.start_time < end, Booking.end_time > start)


def get_room(connection: Connection, room_id: str) -> RowMapping:
    room = connection.execute(select(Room).where(Room.room_id == room_id)).mappings().first()
    if room is None:
        raise NotFound("room not found")
    return room


def add_room(connection: Connection, values: dict[str, Any]) -> RowMapping:
    room = connection.execute(
        pg_insert(Room)
        .values(**values, status=ACTIVE)
        .on_conflict_do_nothing(index_elements=[Room.room_id])
        .returning(Room)
    ).mappings().first()
    if room is None:
        raise Conflict("a room with this id already exists")
    return room


def change_room(connection: Connection, room_id: str, values: dict[str, Any]) -> RowMapping:
    if not values:
        return get_room(connection, room_id)
    room = connection.execute(
        update(Room).where(Room.room_id == room_id).values(**values).returning(Room)
    ).mappings().first()
    if room is None:
        raise NotFound("room not found")
    return room


def availability(connection: Connection, room_id: str, start: datetime, end: datetime) -> dict[str, Any]:
    """When the room is taken and when it is free. Doesn't say who booked it."""
    room = get_room(connection, room_id)
    busy: list[Slot] = [
        (row.start_time, row.end_time)
        for row in connection.execute(
            select(Booking.start_time, Booking.end_time)
            .where(Booking.room_id == room_id, *overlapping(start, end))
            .order_by(Booking.start_time)
        )
    ]
    free = free_slots(start, end, busy) if room["status"] == ACTIVE else []
    return {"room_id": room_id, "status": room["status"], "busy": busy, "free": free}


# Bookings


def check_times(start: datetime, end: datetime) -> None:
    if end <= start:
        raise Invalid("end_time must be after start_time")
    if start <= now():
        raise Invalid("start_time must be in the future")
    if end - start > timedelta(hours=settings.max_booking_hours):
        raise Invalid(f"a booking can last {settings.max_booking_hours} hours at most")


def book(
    connection: Connection,
    user_id: str,
    room_id: str,
    start: datetime,
    end: datetime,
    campus_event_id: str | None = None,
) -> tuple[RowMapping | None, str | None]:
    """Try to book. Returns (booking, None), or (None, reason) if the room can't be had.

    A refusal is returned and not raised, because its BookingRejected message must be
    saved: an exception would undo the transaction, message included."""
    # Requests for the same room take turns here. The constraint alone would also keep
    # bookings apart, but PostgreSQL may then stop one of two requests as a deadlock.
    room = connection.execute(
        select(Room).where(Room.room_id == room_id).with_for_update()
    ).mappings().first()
    if room is None:
        raise NotFound("room not found")
    if room["status"] != ACTIVE:
        reason = "this room can't be booked at the moment"
        reject(connection, user_id, room_id, start, end, reason, campus_event_id)
        return None, reason
    try:
        # A savepoint: if the database refuses, only this insert is undone.
        with connection.begin_nested():
            booking = connection.execute(
                insert(Booking)
                .values(
                    room_id=room_id,
                    user_id=user_id,
                    start_time=start,
                    end_time=end,
                    status=CONFIRMED,
                    campus_event_id=campus_event_id,
                )
                .returning(Booking)
            ).mappings().one()
    except IntegrityError as error:
        if not isinstance(error.orig, ExclusionViolation):
            raise
        reason = "the room is already booked at that time"
        reject(connection, user_id, room_id, start, end, reason, campus_event_id)
        return None, reason
    announce(connection, "BookingCreated", booking)
    return booking, None


def cancel(connection: Connection, user: User, booking_id: uuid.UUID) -> RowMapping:
    # FOR UPDATE: a second "cancel" click waits here, then sees CANCELLED.
    booking = connection.execute(
        select(Booking).where(Booking.booking_id == booking_id).with_for_update()
    ).mappings().first()
    if booking is None:
        raise NotFound("booking not found")
    if booking["user_id"] != user.id and not user.is_admin:
        raise Forbidden("this booking belongs to someone else")
    if booking["status"] != CONFIRMED:
        raise Conflict("this booking was already cancelled")
    if booking["end_time"] <= now():
        raise Conflict("this booking is already over")
    return free_room(connection, booking_id)


def cancel_for_campus_event(connection: Connection, campus_event_id: str) -> bool:
    """Give back the room of a campus event. False if it has none (any more)."""
    booking = event_booking(connection, campus_event_id)
    if booking is None:
        return False
    free_room(connection, booking["booking_id"])
    return True


def event_booking(connection: Connection, campus_event_id: str) -> RowMapping | None:
    return connection.execute(
        select(Booking)
        .where(Booking.campus_event_id == campus_event_id, Booking.status == CONFIRMED)
        .with_for_update()
    ).mappings().first()


def free_room(connection: Connection, booking_id: uuid.UUID) -> RowMapping:
    booking = connection.execute(
        update(Booking).where(Booking.booking_id == booking_id).values(status=CANCELLED).returning(Booking)
    ).mappings().one()
    announce(connection, "BookingCancelled", booking)
    return booking


def bookings_of(connection: Connection, user_id: str) -> list[RowMapping]:
    statement = (
        select(Booking, Room.name.label("room_name"), Room.building)
        .join(Room, Room.room_id == Booking.room_id)
        .where(Booking.user_id == user_id)
        .order_by(Booking.start_time.desc())
    )
    return list(connection.execute(statement).mappings())


def list_bookings(
    connection: Connection, room_id: str | None, status: str | None, limit: int, offset: int
) -> list[RowMapping]:
    statement = select(Booking).order_by(Booking.start_time.desc(), Booking.booking_id)
    if room_id is not None:
        statement = statement.where(Booking.room_id == room_id)
    if status is not None:
        statement = statement.where(Booking.status == status)
    return list(connection.execute(statement.limit(limit).offset(offset)).mappings())


# Messages for Kafka. The key is the room, so messages about one room stay in order.


def announce(connection: Connection, event_type: str, booking: RowMapping) -> None:
    add_event(
        connection,
        event_type,
        key=booking["room_id"],
        aggregate_id=str(booking["booking_id"]),
        payload={
            "booking_id": str(booking["booking_id"]),
            "room_id": booking["room_id"],
            "user_id": booking["user_id"],
            "start_time": booking["start_time"].isoformat(),
            "end_time": booking["end_time"].isoformat(),
            "status": booking["status"],
            "campus_event_id": booking["campus_event_id"],
        },
        moment=now(),
    )


def reject(
    connection: Connection,
    user_id: str,
    room_id: str,
    start: datetime,
    end: datetime,
    reason: str,
    campus_event_id: str | None,
) -> None:
    # Impossible times are left out: Analytics would set the whole message aside.
    times = {"start_time": start.isoformat(), "end_time": end.isoformat()} if start < end else {}
    add_event(
        connection,
        "BookingRejected",
        key=room_id,
        # There is no booking to point to.
        aggregate_id=campus_event_id or room_id,
        payload={
            "room_id": room_id,
            "user_id": user_id,
            **times,
            "status": "REJECTED",
            "reason": reason,
            "campus_event_id": campus_event_id,
        },
        moment=now(),
    )
