"""Tables in equipment_db. After a change here, add a migration."""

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
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "ix": "ix_%(table_name)s_%(column_0_name)s",
        }
    )


class Equipment(Base):
    """One kind of item, for example "Epson projector", and how many there are."""

    __tablename__ = "equipment"
    __table_args__ = (
        CheckConstraint("total_quantity >= 0", name="total_quantity_not_negative"),
        CheckConstraint(
            "available_quantity >= 0 AND available_quantity <= total_quantity",
            name="available_quantity_within_total",
        ),
    )

    equipment_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=NEW_ID)
    name: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(50))
    total_quantity: Mapped[int]
    available_quantity: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=NOW)


class Loan(Base):
    """One person borrowing some of an item."""

    __tablename__ = "loans"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("status IN ('ACTIVE', 'RETURNED')", name="status_known"),
        CheckConstraint(
            "(status = 'ACTIVE') = (returned_at IS NULL)", name="returned_at_matches_status"
        ),
    )

    loan_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=NEW_ID)
    equipment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("equipment.equipment_id"), index=True
    )
    # From the login token. Not a foreign key: users live in the Auth service.
    user_id: Mapped[str] = mapped_column(String(100), index=True)
    quantity: Mapped[int]
    borrowed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10))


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
    # (created_at is the same for every message saved in one transaction.)
    position: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    topic: Mapped[str] = mapped_column(String(200))
    key: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=NOW)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    last_error: Mapped[str | None] = mapped_column(String(500))
