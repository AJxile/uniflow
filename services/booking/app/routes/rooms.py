"""Rooms and when they are free: /api/rooms"""

from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from app import reservations
from app.database import Begin, get_begin
from app.security import User, admin, current_user

router = APIRouter(prefix="/api/rooms", tags=["rooms"])

MAX_CALENDAR_DAYS = 31
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Kind = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class RoomOut(BaseModel):
    room_id: str
    name: str
    building: str
    capacity: int
    room_type: str
    status: str


class NewRoom(BaseModel):
    room_id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{0,49}$", examples=["LAB-03"])
    name: Name = Field(examples=["Computer Lab 03"])
    building: Name = Field(examples=["Building A"])
    capacity: int = Field(ge=1, le=10_000)
    room_type: Kind = Field(examples=["laboratory"])


class RoomChange(BaseModel):
    name: Name = None
    building: Name = None
    capacity: int = Field(default=None, ge=1, le=10_000)
    room_type: Kind = None
    status: Literal["ACTIVE", "INACTIVE"] = None


class SlotOut(BaseModel):
    start_time: datetime
    end_time: datetime


class Availability(BaseModel):
    room_id: str
    status: str
    busy: list[SlotOut]
    free: list[SlotOut]


def check_period(start: datetime, end: datetime) -> None:
    if end <= start:
        raise reservations.Invalid("the end must be after the start")
    if end - start > timedelta(days=MAX_CALENDAR_DAYS):
        raise reservations.Invalid(f"ask for {MAX_CALENDAR_DAYS} days at most")


@router.get("", response_model=list[RoomOut])
def list_rooms(
    begin: Annotated[Begin, Depends(get_begin)],
    user: Annotated[User, Depends(current_user)],
    building: str | None = None,
    room_type: str | None = None,
    min_capacity: Annotated[int | None, Query(ge=1)] = None,
    free_from: AwareDatetime | None = None,
    free_to: AwareDatetime | None = None,
):
    """Rooms, with filters. Give free_from and free_to to see only rooms free all that time.
    Administrators also see inactive rooms."""
    free = None
    if free_from is not None or free_to is not None:
        if free_from is None or free_to is None:
            raise reservations.Invalid("give free_from and free_to together")
        check_period(free_from, free_to)
        free = (free_from, free_to)
    with begin() as connection:
        return reservations.list_rooms(
            connection, building, room_type, min_capacity, free,
            include_inactive=user.is_admin and free is None,
        )


@router.get("/{room_id}", response_model=RoomOut)
def get_room(
    room_id: str, begin: Annotated[Begin, Depends(get_begin)], _: Annotated[User, Depends(current_user)]
):
    with begin() as connection:
        return reservations.get_room(connection, room_id)


@router.get("/{room_id}/availability", response_model=Availability)
def availability(
    room_id: str,
    start: AwareDatetime,
    end: AwareDatetime,
    begin: Annotated[Begin, Depends(get_begin)],
    _: Annotated[User, Depends(current_user)],
):
    """Busy and free times between start and end, for the room calendar."""
    check_period(start, end)
    with begin() as connection:
        found = reservations.availability(connection, room_id, start, end)
    slots = {
        name: [SlotOut(start_time=a, end_time=b) for a, b in found[name]] for name in ("busy", "free")
    }
    return Availability(room_id=found["room_id"], status=found["status"], **slots)


@router.post("", response_model=RoomOut, status_code=status.HTTP_201_CREATED)
def add_room(
    room: NewRoom, begin: Annotated[Begin, Depends(get_begin)], _: Annotated[User, Depends(admin)]
):
    """Add a room. Administrators only."""
    with begin() as connection:
        return reservations.add_room(connection, room.model_dump())


@router.patch("/{room_id}", response_model=RoomOut)
def change_room(
    room_id: str,
    change: RoomChange,
    begin: Annotated[Begin, Depends(get_begin)],
    _: Annotated[User, Depends(admin)],
):
    """Change a room, or make it INACTIVE. Existing bookings stay. Administrators only."""
    with begin() as connection:
        return reservations.change_room(connection, room_id, change.model_dump(exclude_unset=True))
