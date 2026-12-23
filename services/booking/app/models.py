"""Tables in booking_db. After a change here, add a migration."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    MetaData,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NOW = func.now()
NEW_ID = func.gen_random_uuid()


class Base(DeclarativeBase):
    # Predictable names, so later migrations can refer to a constraint.
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "ix": "ix_%(table_name)s_%(column_0_name)s",
        }
    )


class Room(Base):
    """A room people can book."""

    __tablename__ = "rooms"
    __table_args__ = (
        CheckConstraint("capacity > 0", name="capacity_positive"),
        CheckConstraint("status IN ('ACTIVE', 'INACTIVE')", name="status_known"),
    )

    # Chosen by an administrator, such as LAB-03, so messages and statistics are readable.
    room_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    building: Mapped[str] = mapped_column(String(100))
    capacity: Mapped[int]
    room_type: Mapped[str] = mapped_column(String(50))
    # INACTIVE: can't be booked, for example during repairs. Existing bookings stay.
    status: Mapped[str] = mapped_column(String(10))


class Booking(Base):
    """One room, for one person, for some time.

    The database itself refuses overlapping confirmed bookings of a room, with the
    exclusion constraint "ex_bookings_no_overlap". SQLAlchemy doesn't need to know about
    it, so it is written only in migrations/versions/0001_create_tables.py."""

    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint("end_time > start_time", name="end_after_start"),
        CheckConstraint("status IN ('CONFIRMED', 'CANCELLED')", name="status_known"),
        # A campus event holds at most one room at a time.
        Index(
            "uq_bookings_campus_event",
            "campus_event_id",
            unique=True,
            postgresql_where=text("status = 'CONFIRMED'"),
        ),
    )

    booking_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=NEW_ID)
    room_id: Mapped[str] = mapped_column(ForeignKey("rooms.room_id"), index=True)
    # From the login token. Not a foreign key: users live in the Auth service.
    user_id: Mapped[str] = mapped_column(String(100), index=True)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10))
    # Set when the Event service asked for the room, otherwise empty.
    campus_event_id: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=NOW)


class ProcessedCommand(Base):
    """A Kafka command that was handled. Kafka may deliver it again; then it is skipped."""

    __tablename__ = "processed_commands"

    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=NOW)


class OutboxEvent(Base):
    """A Kafka message waiting to be sent. Saved in the same transaction as the change
    it describes, so a change is never saved without its message."""

    __tablename__ = "outbox_events"
    __table_args__ = (
        Index(
            "ix_outbox_events_unpublished",
            "position",
            postgresql_where=text("published_at IS NULL"),
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    # 1, 2, 3... in the order the messages were saved, so they are sent in that order.
    position: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    topic: Mapped[str] = mapped_column(String(200))
    key: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=NOW)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    last_error: Mapped[str | None] = mapped_column(String(500))
