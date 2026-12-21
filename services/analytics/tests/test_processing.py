"""Counting, with a real PostgreSQL started by the Dockerfile."""

from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError, OperationalError

from app.models import DailyStatistic, ProcessedEvent, ResourceUsage
from app.processing import Outcome, process

DOWN = "postgresql+psycopg://x:y@127.0.0.1:1/x"


def daily(connection):
    rows = connection.execute(
        select(DailyStatistic.stat_date, DailyStatistic.event_type, DailyStatistic.event_count)
    )
    return {(str(day), kind): count for day, kind, count in rows}


def usage(connection):
    rows = connection.execute(
        select(
            ResourceUsage.usage_date,
            ResourceUsage.resource_type,
            ResourceUsage.resource_id,
            ResourceUsage.request_count,
            ResourceUsage.reserved_minutes,
        )
    )
    return {(str(day), kind, name): (requests, minutes) for day, kind, name, requests, minutes in rows}


def test_the_same_event_is_counted_once(connection, begin, make_event):
    assert process(make_event(), begin).outcome is Outcome.COUNTED
    assert process(make_event(), begin).outcome is Outcome.DUPLICATE
    assert daily(connection) == {("2026-12-07", "BookingCreated"): 1}
    assert usage(connection) == {("2026-12-10", "room", "LAB-03"): (1, 120)}
    assert connection.scalar(select(ProcessedEvent.event_id)) == "evt-1"


def test_different_events_add_up(connection, begin, make_event):
    for number in range(3):
        process(make_event(event_id=f"evt-{number}"), begin)
    assert daily(connection) == {("2026-12-07", "BookingCreated"): 3}
    assert usage(connection) == {("2026-12-10", "room", "LAB-03"): (3, 360)}


def test_days_are_counted_in_utc(connection, begin, make_event):
    process(make_event("EventCreated", occurred_at="2026-12-07T23:30:00-02:00"), begin)
    assert daily(connection) == {("2026-12-08", "EventCreated"): 1}
    assert usage(connection) == {}


def test_a_cancellation_gives_the_time_back(connection, begin, make_event):
    process(make_event(), begin)
    process(make_event("BookingCancelled", event_id="evt-2"), begin)
    assert usage(connection) == {("2026-12-10", "room", "LAB-03"): (1, 0)}


def test_a_cancellation_arriving_first_never_goes_below_zero(connection, begin, make_event):
    assert process(make_event("BookingCancelled"), begin).outcome is Outcome.COUNTED
    assert usage(connection) == {("2026-12-10", "room", "LAB-03"): (0, 0)}


def test_a_rejected_booking_still_counts_as_a_request(connection, begin, make_event):
    process(make_event("BookingRejected"), begin)
    assert usage(connection) == {("2026-12-10", "room", "LAB-03"): (1, 0)}


def test_borrowed_equipment_counts_on_the_day_it_was_borrowed(connection, begin, make_event):
    process(make_event("EquipmentBorrowed", equipment_id="PROJ-1", quantity=2), begin)
    assert usage(connection) == {("2026-12-07", "equipment", "PROJ-1"): (1, 0)}


def test_an_invalid_message_changes_nothing(connection, begin):
    result = process(b"not json", begin)
    assert result.outcome is Outcome.REJECTED
    assert "Invalid JSON" in result.reason
    assert daily(connection) == {}
    assert usage(connection) == {}


def test_a_database_refusal_sets_the_message_aside(make_event):
    @contextmanager
    def refusing():
        raise IntegrityError("INSERT ...", {}, ValueError("refused"))
        yield

    result = process(make_event(), refusing)
    assert result.outcome is Outcome.REJECTED
    assert result.reason == "database refused it: ValueError"


def test_a_database_that_is_down_means_try_again(make_event):
    down = create_engine(DOWN, connect_args={"connect_timeout": 1})
    with pytest.raises(OperationalError):
        process(make_event(), down.begin)
