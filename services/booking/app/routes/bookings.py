"""Booking and cancelling: /api/bookings"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime, BaseModel, Field

from app import reservations
from app.database import Begin, get_begin
from app.security import User, admin, current_user

router = APIRouter(prefix="/api/bookings", tags=["bookings"])


class BookingOut(BaseModel):
    booking_id: uuid.UUID
    room_id: str
    user_id: str
    start_time: datetime
    end_time: datetime
    status: str
    campus_event_id: str | None
    created_at: datetime


class MyBooking(BookingOut):
    room_name: str
    building: str


class NewBooking(BaseModel):
    room_id: str = Field(min_length=1, max_length=50, examples=["LAB-03"])
    # With a time zone, for example 2026-12-10T10:00:00Z or 2026-12-10T11:00:00+01:00.
    start_time: AwareDatetime
    end_time: AwareDatetime


@router.post("", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
def book(
    request: NewBooking,
    begin: Annotated[Begin, Depends(get_begin)],
    user: Annotated[User, Depends(current_user)],
):
    """Book a room. 409 if it is already taken at that time."""
    reservations.check_times(request.start_time, request.end_time)
    with begin() as connection:
        booking, reason = reservations.book(
            connection, user.id, request.room_id, request.start_time, request.end_time
        )
    # Raised after the transaction is saved, so the BookingRejected message is kept.
    if booking is None:
        raise reservations.Conflict(reason)
    return booking


@router.get("/me", response_model=list[MyBooking])
def my_bookings(begin: Annotated[Begin, Depends(get_begin)], user: Annotated[User, Depends(current_user)]):
    """Your own bookings, latest first, cancelled ones included."""
    with begin() as connection:
        return reservations.bookings_of(connection, user.id)


@router.get("", response_model=list[BookingOut])
def list_bookings(
    begin: Annotated[Begin, Depends(get_begin)],
    _: Annotated[User, Depends(admin)],
    room_id: str | None = None,
    booking_status: Annotated[Literal["CONFIRMED", "CANCELLED"] | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Everyone's bookings. Administrators only."""
    with begin() as connection:
        return reservations.list_bookings(connection, room_id, booking_status, limit, offset)


@router.delete("/{booking_id}", response_model=BookingOut)
def cancel(
    booking_id: uuid.UUID,
    begin: Annotated[Begin, Depends(get_begin)],
    user: Annotated[User, Depends(current_user)],
):
    """Cancel a booking: your own, or anyone's if you are an administrator."""
    with begin() as connection:
        return reservations.cancel(connection, user, booking_id)
