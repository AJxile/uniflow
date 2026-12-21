import pytest

from app.events import InvalidEvent, parse


def test_a_valid_booking_is_read(make_event):
    event, change = parse(make_event())
    assert event.event_id == "evt-1"
    assert str(change.usage_date) == "2026-12-10"
    assert (change.resource_type, change.resource_id, change.requests, change.minutes) == (
        "room",
        "LAB-03",
        1,
        120,
    )


def test_extra_fields_and_unknown_event_types_are_fine(make_event):
    event, change = parse(make_event("EventCreated", title="Hackathon", new_field=1))
    assert event.event_type == "EventCreated"
    assert change is None


ON_TIME = b'"occurred_at": "2026-12-07T09:30:00Z"'


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b"not json", "Invalid JSON"),
        (b"[1, 2]", "message"),
        (b'{"event_type": "X", ' + ON_TIME + b"}", "event_id: Field required"),
        (b'{"event_id": "e", "event_type": "X", "occurred_at": "2026-12-07T09:30:00"}', "occurred_at"),
        (b'{"event_id": "' + b"x" * 101 + b'", "event_type": "X", ' + ON_TIME + b"}", "event_id"),
    ],
)
def test_broken_messages_are_refused(raw, expected):
    with pytest.raises(InvalidEvent, match=expected):
        parse(raw)


@pytest.mark.parametrize(
    ("event_type", "payload", "expected"),
    [
        ("BookingCreated", {"room_id": "LAB-03"}, "needs start_time and end_time"),
        ("BookingCreated", {"room_id": "LAB-03", "start_time": "2026-12-10T10:00:00Z"}, "together"),
        (
            "BookingCreated",
            {
                "room_id": "LAB-03",
                "start_time": "2026-12-10T12:00:00Z",
                "end_time": "2026-12-10T10:00:00Z",
            },
            "end_time must be after start_time",
        ),
        ("BookingCancelled", {"start_time": "2026-12-10T10:00:00Z"}, "payload.room_id"),
        ("EquipmentBorrowed", {"quantity": 1}, "payload.equipment_id"),
    ],
)
def test_wrong_payloads_are_refused(make_event, event_type, payload, expected):
    with pytest.raises(InvalidEvent, match=expected):
        parse(make_event(event_type, **payload))


def test_the_reason_does_not_repeat_the_values(make_event):
    with pytest.raises(InvalidEvent) as error:
        parse(make_event("EquipmentBorrowed", equipment_id=["private-value"]))
    assert "payload.equipment_id" in str(error.value)
    assert "private-value" not in str(error.value)
