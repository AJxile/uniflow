"""The outbox publisher, with a fake Kafka and a real PostgreSQL."""

import json
import uuid

from sqlalchemy import create_engine, insert, select

from prometheus_client import REGISTRY

from app.models import OutboxEvent
from app.outbox import BATCH, OutboxPublisher


class FakeProducer:
    def __init__(self, broken=False):
        self.broken = broken
        self.sent = []
        self.callbacks = []

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key, json.loads(value)))
        self.callbacks.append(on_delivery)

    def flush(self, timeout):
        for callback in self.callbacks:
            callback("broker unavailable" if self.broken else None, None)
        self.callbacks.clear()
        return 0


def queue(connection, count):
    ids = []
    for n in range(count):
        event_id = uuid.uuid4()
        connection.execute(
            insert(OutboxEvent).values(
                event_id=event_id, topic="campus.events", key=f"item-{n}",
                payload={"event_id": str(event_id), "n": n},
            )
        )
        ids.append(event_id)
    return ids


def state(connection):
    rows = connection.execute(
        select(OutboxEvent.published_at, OutboxEvent.attempts, OutboxEvent.last_error)
        .order_by(OutboxEvent.position)
    )
    return [(published is not None, attempts, error) for published, attempts, error in rows]


def publisher(producer, begin, tmp_path, sleeps=None):
    sleep = sleeps.append if sleeps is not None else (lambda seconds: None)
    return OutboxPublisher(producer, begin, sleep=sleep, heartbeat=tmp_path / "alive")


def test_waiting_messages_are_sent_then_marked(connection, begin, tmp_path):
    queue(connection, 3)
    producer = FakeProducer()
    assert publisher(producer, begin, tmp_path).publish_batch() == (3, 0)
    assert [(topic, key) for topic, key, _ in producer.sent] == [("campus.events", b"item-%d" % n) for n in range(3)]
    assert state(connection) == [(True, 0, None)] * 3
    assert publisher(producer, begin, tmp_path).publish_batch() == (0, 0)
    assert len(producer.sent) == 3


def test_if_kafka_is_down_messages_wait_and_the_publisher_slows_down(connection, begin, tmp_path):
    queue(connection, 2)
    sleeps = []
    outbox = publisher(FakeProducer(broken=True), begin, tmp_path, sleeps)
    outbox.step()
    outbox.step()
    assert state(connection) == [(False, 2, "broker unavailable")] * 2
    assert REGISTRY.get_sample_value("outbox_pending_messages") == 2
    assert REGISTRY.get_sample_value("outbox_oldest_pending_age_seconds") >= 0
    assert sleeps == [1, 1, 1]
    assert outbox.delay == 4

    outbox.producer = FakeProducer()
    outbox.step()
    assert state(connection) == [(True, 2, "broker unavailable")] * 2
    assert outbox.delay == 1
    assert REGISTRY.get_sample_value("outbox_pending_messages") == 0


def test_a_full_batch_is_followed_by_the_next_without_waiting(connection, begin, tmp_path):
    queue(connection, BATCH + 1)
    sleeps = []
    outbox = publisher(FakeProducer(), begin, tmp_path, sleeps)
    outbox.step()
    assert sleeps == []
    outbox.step()
    assert sleeps == [1]
    assert all(published for published, _, _ in state(connection))


def test_if_the_database_is_down_the_publisher_waits(tmp_path):
    down = create_engine("postgresql+psycopg://x:y@127.0.0.1:1/x", connect_args={"connect_timeout": 1})
    sleeps = []
    outbox = publisher(FakeProducer(), down.begin, tmp_path, sleeps)
    outbox.step()
    assert sleeps == [1]
    assert (tmp_path / "alive").exists()
