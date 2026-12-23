"""Handles what the Event service asks for through Kafka (topic booking-commands).

RoomReservationRequested  -> answered with BookingCreated or BookingRejected
RoomReservationCancelled  -> answered with BookingCancelled, if there was a booking

The answers go to campus.events like all booking messages. The Event service finds its
own by campus_event_id, or by the correlation_id, which is copied from the command.
"""

from typing import Annotated, Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Connection
from sqlalchemy.dialects.postgresql import insert

from app import reservations
from app.correlation import correlation_id
from app.models import ProcessedCommand

Id = Annotated[str, Field(min_length=1, max_length=100)]


class InvalidCommand(ValueError):
    """The message can never be handled, so it is set aside instead of retried."""


class Command(BaseModel):
    # Extra fields are allowed, so producers can add some without breaking Booking.
    model_config = ConfigDict(extra="allow")

    event_id: Id
    event_type: Id
    aggregate_id: Id = Field(description="The campus event")
    correlation_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class RoomRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    room_id: Annotated[str, Field(min_length=1, max_length=50)]
    user_id: Id = Field(description="Who organizes the event")
    start_time: AwareDatetime
    end_time: AwareDatetime


def parse(raw: bytes) -> tuple[Command, RoomRequest | None]:
    """Check one message. Raises InvalidCommand if it can never be handled."""
    try:
        command = Command.model_validate_json(raw)
        if command.event_type == "RoomReservationRequested":
            return command, RoomRequest.model_validate(command.payload)
    except ValidationError as error:
        raise InvalidCommand(describe(error)) from None
    if command.event_type == "RoomReservationCancelled":
        return command, None
    raise InvalidCommand(f"unknown event_type {command.event_type}")


def handle(connection: Connection, command: Command, request: RoomRequest | None) -> str:
    """Do what the command asks, in the caller's transaction. Returns what happened."""
    new = connection.execute(
        insert(ProcessedCommand)
        .values(event_id=command.event_id)
        .on_conflict_do_nothing()
        .returning(ProcessedCommand.event_id)
    ).first()
    if new is None:
        return "duplicate"
    token = correlation_id.set(command.correlation_id)
    try:
        if request is None:
            found = reservations.cancel_for_campus_event(connection, command.aggregate_id)
            return "cancelled" if found else "nothing to cancel"
        return reserve(connection, command.aggregate_id, request)
    finally:
        correlation_id.reset(token)


def reserve(connection: Connection, campus_event_id: str, request: RoomRequest) -> str:
    if reservations.event_booking(connection, campus_event_id) is not None:
        # Asked again under a new event_id. The first answer still counts.
        return "already reserved"
    where = (request.user_id, request.room_id, request.start_time, request.end_time)
    try:
        reservations.check_times(request.start_time, request.end_time)
        booking, _ = reservations.book(connection, *where, campus_event_id)
        return "reserved" if booking is not None else "rejected"
    except (reservations.Invalid, reservations.NotFound) as error:
        reservations.reject(connection, *where, str(error), campus_event_id)
        return "rejected"


def describe(error: ValidationError) -> str:
    """Which fields are wrong, without repeating their values (they may be personal data)."""
    problems = error.errors(include_url=False, include_input=False, include_context=False)
    return "; ".join(f"{'.'.join(map(str, p['loc'])) or 'message'}: {p['msg']}" for p in problems)[:500]
