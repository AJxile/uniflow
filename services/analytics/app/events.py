"""What a Kafka message must look like, and what it changes in resource_usage.

The envelope follows Tesnim's draft contract (docs/architecture/kafka_integration.md
on the Tesnim branch). Booking fields follow the design document.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

Name = Annotated[str, Field(min_length=1, max_length=100)]


class InvalidEvent(ValueError):
    """The message can never be counted, so it is set aside instead of retried."""


class Envelope(BaseModel):
    # Extra fields are allowed, so producers can add some without breaking Analytics.
    model_config = ConfigDict(extra="allow")

    event_id: Name
    event_type: Name
    occurred_at: AwareDatetime
    source: str | None = None
    version: int = 1
    aggregate_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class RoomPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    room_id: Name
    start_time: AwareDatetime | None = None
    end_time: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_times(self) -> "RoomPayload":
        if (self.start_time is None) != (self.end_time is None):
            raise ValueError("start_time and end_time must be given together")
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self

    @property
    def minutes(self) -> int:
        if self.start_time is None or self.end_time is None:
            return 0
        return int((self.end_time - self.start_time).total_seconds() // 60)


class EquipmentPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    equipment_id: Name


@dataclass(frozen=True)
class UsageChange:
    """Amounts to add to one resource_usage row. Negative amounts take away."""

    usage_date: date
    resource_type: str
    resource_id: str
    requests: int
    minutes: int


def utc_day(moment: datetime) -> date:
    return moment.astimezone(UTC).date()


def parse(raw: bytes) -> tuple[Envelope, UsageChange | None]:
    """Check one message. Raises InvalidEvent if it can never be counted."""
    try:
        event = Envelope.model_validate_json(raw)
    except ValidationError as error:
        raise InvalidEvent(describe(error)) from None
    try:
        return event, usage_change(event)
    except ValidationError as error:
        raise InvalidEvent(describe(error, "payload")) from None


def usage_change(event: Envelope) -> UsageChange | None:
    """What this event changes in resource_usage. Other event types are only counted per day."""
    kind = event.event_type
    if kind in ("BookingCreated", "BookingCancelled", "BookingRejected"):
        room = RoomPayload.model_validate(event.payload)
        if kind == "BookingCreated" and room.start_time is None:
            raise InvalidEvent("payload: BookingCreated needs start_time and end_time")
        # A booking counts on the day it takes place.
        day = utc_day(room.start_time or event.occurred_at)
        if kind == "BookingCreated":
            return UsageChange(day, "room", room.room_id, requests=1, minutes=room.minutes)
        if kind == "BookingRejected":
            return UsageChange(day, "room", room.room_id, requests=1, minutes=0)
        # BookingCancelled: give the booked time back. The request itself still happened.
        if room.start_time is None:
            return None
        return UsageChange(day, "room", room.room_id, requests=0, minutes=-room.minutes)
    if kind == "EquipmentBorrowed":
        item = EquipmentPayload.model_validate(event.payload)
        return UsageChange(
            utc_day(event.occurred_at), "equipment", item.equipment_id, requests=1, minutes=0
        )
    return None


def describe(error: ValidationError, prefix: str = "") -> str:
    """Which fields are wrong, without repeating their values (they may be personal data)."""
    problems = []
    for problem in error.errors(include_url=False, include_input=False, include_context=False):
        where = ".".join(str(part) for part in (prefix, *problem["loc"]) if part != "")
        problems.append(f"{where or 'message'}: {problem['msg']}")
    return "; ".join(problems)[:500]
