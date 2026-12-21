"""Writes the counts. Everything for one event happens in the caller's transaction."""

from typing import Any

from sqlalchemy import Connection, Table, func
from sqlalchemy.dialects.postgresql import insert

from app.events import Envelope, UsageChange, utc_day
from app.models import DailyStatistic, ProcessedEvent, ResourceUsage


def record(connection: Connection, event: Envelope, change: UsageChange | None) -> bool:
    """Count the event. Returns False, changing nothing, if it was already counted."""
    first_time = connection.execute(
        insert(ProcessedEvent)
        .values(event_id=event.event_id, event_type=event.event_type)
        .on_conflict_do_nothing(index_elements=["event_id"])
        .returning(ProcessedEvent.event_id)
    ).first()
    if first_time is None:
        return False

    add(
        connection,
        DailyStatistic.__table__,
        key={"stat_date": utc_day(event.occurred_at), "event_type": event.event_type},
        amounts={"event_count": 1},
    )
    if change is not None:
        add(
            connection,
            ResourceUsage.__table__,
            key={
                "usage_date": change.usage_date,
                "resource_type": change.resource_type,
                "resource_id": change.resource_id,
            },
            amounts={"request_count": change.requests, "reserved_minutes": change.minutes},
        )
    return True


def add(connection: Connection, table: Table, key: dict[str, Any], amounts: dict[str, int]) -> None:
    """Add to a row's counters, creating the row if needed. Never goes below zero,
    for example when a cancellation arrives before its booking."""
    statement = insert(table).values(
        **key, **{name: max(amount, 0) for name, amount in amounts.items()}
    )
    connection.execute(
        statement.on_conflict_do_update(
            index_elements=list(key),
            set_={name: func.greatest(table.c[name] + amount, 0) for name, amount in amounts.items()},
        )
    )
