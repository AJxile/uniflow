"""Room requests from the Event service, with a fake Kafka and a real PostgreSQL."""

import json

import pytest
from sqlalchemy import create_engine, insert

from app import commands
from app.consumer import CommandConsumer
from app.models import Room
from conftest import messages
from helpers import ROOM, times


class FakeMessage:
    def __init__(self, value, offset=0):
        self._value, self._offset = value, offset

    def value(self):
        return self._value

    def offset(self):
        return self._offset

    def key(self):
        return b"event-1"

    def topic(self):
        return "booking-commands"

    def partition(self):
        return 0

    def headers(self):
        return None

    def error(self):
        return None


class FakeConsumer:
    def __init__(self, *values):
        self.waiting = [FakeMessage(value, n) for n, value in enumerate(values)]
        self.position = 0
        self.committed = []

    def poll(self, timeout):
        if self.position >= len(self.waiting):
            return None
        self.position += 1
        return self.waiting[self.position - 1]

    def seek(self, partition):
        self.position = partition.offset

    def commit(self, offsets, asynchronous):
        self.committed.append(offsets[0].offset)


class FakeProducer:
    def __init__(self):
        self.headers = []

    def produce(self, topic, key, value, headers, on_delivery):
        self.headers.append(dict(headers))

    def flush(self, timeout):
        return 0


def request(event_id="c1", campus_event="event-1", kind="RoomReservationRequested", start=10, end=12, **changes):
    payload = times(start, end, room_id="LAB-03", user_id="prof") | changes
    return json.dumps(
        {"event_id": event_id, "event_type": kind, "aggregate_id": campus_event, "correlation_id": "req-1", "payload": payload}
    ).encode()


def run(begin, tmp_path, *values, steps=None):
    consumer, producer = FakeConsumer(*values), FakeProducer()
    booking = CommandConsumer(consumer, producer, begin, sleep=lambda _: None, heartbeat=tmp_path / "alive")
    for _ in range(steps or len(values)):
        booking.step()
    return consumer, producer


@pytest.fixture
def room(connection):
    connection.execute(insert(Room).values(**ROOM, status="ACTIVE"))


def answers(connection):
    return [(m["event_type"], m["payload"]["campus_event_id"], m["correlation_id"]) for m in messages(connection)]


def test_an_event_gets_its_room_once(connection, begin, room, tmp_path):
    # The same message twice, then the same request under a new id.
    consumer, _ = run(begin, tmp_path, request(), request(), request(event_id="c2"))
    assert answers(connection) == [("BookingCreated", "event-1", "req-1")]
    assert consumer.committed == [1, 2, 3]


def test_a_taken_room_is_refused(connection, begin, room, tmp_path):
    run(begin, tmp_path, request(), request(event_id="c2", campus_event="event-2", start=11, end=13))
    assert answers(connection)[1] == ("BookingRejected", "event-2", "req-1")


@pytest.mark.parametrize("change", [{"room_id": "NOPE"}, {"start": 12, "end": 10}, {"start": -50, "end": -48}])
def test_an_impossible_request_still_gets_an_answer(connection, begin, room, tmp_path, change):
    run(begin, tmp_path, request(**change))
    assert answers(connection) == [("BookingRejected", "event-1", "req-1")]
    assert messages(connection)[0]["payload"]["reason"]


def test_a_cancelled_event_gives_its_room_back(connection, begin, room, tmp_path):
    cancel = [request(event_id=f"c{n}", kind="RoomReservationCancelled") for n in (2, 3)]
    run(begin, tmp_path, request(), *cancel)
    assert [kind for kind, *_ in answers(connection)] == ["BookingCreated", "BookingCancelled"]


def test_broken_messages_are_set_aside(connection, begin, tmp_path):
    consumer, producer = run(begin, tmp_path, b"junk", request(kind="Nonsense"), request(event_id="bad\x00id"))
    assert len(producer.headers) == 3
    assert all(headers["dlq.error"] for headers in producer.headers)
    assert consumer.committed == [1, 2, 3]
    assert messages(connection) == []


def test_errors_do_not_repeat_personal_data():
    with pytest.raises(commands.InvalidCommand) as error:
        commands.parse(request(user_id="secret-user", start_time="secret-time"))
    assert "start_time" in str(error.value)
    assert "secret" not in str(error.value)


def test_if_the_database_is_down_the_message_is_kept(tmp_path):
    down = create_engine("postgresql+psycopg://x:y@127.0.0.1:1/x", connect_args={"connect_timeout": 1})
    consumer, _ = run(down.begin, tmp_path, request(), steps=2)
    assert consumer.committed == []
    assert consumer.position == 0
