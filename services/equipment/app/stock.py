"""The rules for stock and loans. Each function runs inside the caller's transaction.

Borrowing takes stock with a single UPDATE that only succeeds if enough is left,
so two people asking for the last item at the same time can't both get it.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Connection, RowMapping, insert, select, update

from app.config import settings
from app.correlation import correlation_id
from app.models import Equipment, Loan, OutboxEvent
from app.security import User

ACTIVE = "ACTIVE"
RETURNED = "RETURNED"


class NotFound(Exception):
    pass


class Forbidden(Exception):
    pass


class Conflict(Exception):
    pass


def now() -> datetime:
    return datetime.now(UTC)


def list_equipment(connection: Connection) -> list[RowMapping]:
    statement = select(Equipment).order_by(Equipment.category, Equipment.name)
    return list(connection.execute(statement).mappings())


def get_equipment(connection: Connection, equipment_id: uuid.UUID) -> RowMapping:
    row = connection.execute(
        select(Equipment).where(Equipment.equipment_id == equipment_id)
    ).mappings().first()
    if row is None:
        raise NotFound("equipment not found")
    return row


def add_equipment(connection: Connection, name: str, category: str, quantity: int) -> RowMapping:
    return connection.execute(
        insert(Equipment)
        .values(name=name, category=category, total_quantity=quantity, available_quantity=quantity)
        .returning(Equipment)
    ).mappings().one()


def change_total(connection: Connection, equipment_id: uuid.UUID, total: int) -> RowMapping:
    """Set how many exist in total. Items that are out on loan stay out."""
    item = connection.execute(
        select(Equipment).where(Equipment.equipment_id == equipment_id).with_for_update()
    ).mappings().first()
    if item is None:
        raise NotFound("equipment not found")
    on_loan = item["total_quantity"] - item["available_quantity"]
    if total < on_loan:
        raise Conflict(f"{on_loan} are on loan, so the total can't be lower than that")
    return connection.execute(
        update(Equipment)
        .where(Equipment.equipment_id == equipment_id)
        .values(total_quantity=total, available_quantity=total - on_loan)
        .returning(Equipment)
    ).mappings().one()


def borrow(connection: Connection, user: User, equipment_id: uuid.UUID, quantity: int) -> RowMapping:
    taken = connection.execute(
        update(Equipment)
        .where(Equipment.equipment_id == equipment_id, Equipment.available_quantity >= quantity)
        .values(available_quantity=Equipment.available_quantity - quantity)
        .returning(Equipment.name)
    ).first()
    if taken is None:
        get_equipment(connection, equipment_id)  # raises NotFound if it doesn't exist
        raise Conflict("not enough in stock")

    moment = now()
    loan = connection.execute(
        insert(Loan)
        .values(
            equipment_id=equipment_id,
            user_id=user.id,
            quantity=quantity,
            borrowed_at=moment,
            due_at=moment + timedelta(days=settings.loan_days),
            status=ACTIVE,
        )
        .returning(Loan)
    ).mappings().one()
    add_event(
        connection,
        "EquipmentBorrowed",
        equipment_id,
        {
            "loan_id": str(loan["loan_id"]),
            "equipment_id": str(equipment_id),
            "user_id": user.id,
            "quantity": quantity,
            "borrowed_at": moment.isoformat(),
            "due_at": loan["due_at"].isoformat(),
        },
        moment,
    )
    return loan


def return_loan(connection: Connection, user: User, loan_id: uuid.UUID) -> RowMapping:
    # FOR UPDATE: a second "return" click waits here, then sees RETURNED.
    loan = connection.execute(
        select(Loan).where(Loan.loan_id == loan_id).with_for_update()
    ).mappings().first()
    if loan is None:
        raise NotFound("loan not found")
    if loan["user_id"] != user.id and not user.is_admin:
        raise Forbidden("this loan belongs to someone else")
    if loan["status"] != ACTIVE:
        raise Conflict("this loan was already returned")

    moment = now()
    returned = connection.execute(
        update(Loan)
        .where(Loan.loan_id == loan_id)
        .values(status=RETURNED, returned_at=moment)
        .returning(Loan)
    ).mappings().one()
    connection.execute(
        update(Equipment)
        .where(Equipment.equipment_id == loan["equipment_id"])
        .values(available_quantity=Equipment.available_quantity + loan["quantity"])
    )
    add_event(
        connection,
        "EquipmentReturned",
        loan["equipment_id"],
        {
            "loan_id": str(loan_id),
            "equipment_id": str(loan["equipment_id"]),
            "user_id": loan["user_id"],
            "quantity": loan["quantity"],
            "returned_at": moment.isoformat(),
        },
        moment,
    )
    return returned


def loans_of(connection: Connection, user_id: str) -> list[RowMapping]:
    statement = (
        select(Loan, Equipment.name.label("equipment_name"))
        .join(Equipment, Equipment.equipment_id == Loan.equipment_id)
        .where(Loan.user_id == user_id)
        .order_by(Loan.borrowed_at.desc())
    )
    return list(connection.execute(statement).mappings())


def add_event(
    connection: Connection,
    event_type: str,
    equipment_id: uuid.UUID,
    payload: dict[str, Any],
    moment: datetime,
) -> None:
    """Put a message in the outbox, in Tesnim's envelope format. The outbox publisher
    sends it to Kafka after this transaction is saved."""
    event_id = uuid.uuid4()
    connection.execute(
        insert(OutboxEvent).values(
            event_id=event_id,
            topic=settings.kafka_topic,
            key=str(equipment_id),
            payload={
                "event_id": str(event_id),
                "event_type": event_type,
                "occurred_at": moment.isoformat(),
                "source": "equipment-service",
                "version": 1,
                "aggregate_id": str(equipment_id),
                "correlation_id": correlation_id.get(),
                "payload": payload,
            },
        )
    )
