"""The outbox publisher, with a fake Kafka and a real PostgreSQL."""

import json
from datetime import UTC, datetime

from sqlalchemy import select

from app.models import OutboxEvent
from app.outbox import OutboxPublisher, add_event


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
    for n in range(count):
        add_event(connection, "Test", key=f"k{n}", aggregate_id=str(n), payload={"n": n}, moment=datetime.now(UTC))


def publisher(producer, begin, tmp_path):
    return OutboxPublisher(producer, begin, sleep=lambda _: None, heartbeat=tmp_path / "alive")


def unsent(connection):
    return len(connection.execute(select(OutboxEvent.event_id).where(OutboxEvent.published_at.is_(None))).all())


def test_messages_are_sent_once_and_in_order(connection, begin, tmp_path):
    queue(connection, 3)
    producer = FakeProducer()
    outbox = publisher(producer, begin, tmp_path)
    assert outbox.publish_batch() == (3, 0)
    assert outbox.publish_batch() == (0, 0)
    assert [(topic, key) for topic, key, _ in producer.sent] == [("campus.events", b"k%d" % n) for n in range(3)]
    envelope = producer.sent[0][2]
    assert envelope["source"] == "booking-service"
    assert {"event_id", "event_type", "occurred_at", "version", "aggregate_id", "payload"} <= set(envelope)


def test_messages_wait_while_kafka_is_down(connection, begin, tmp_path):
    queue(connection, 2)
    outbox = publisher(FakeProducer(broken=True), begin, tmp_path)
    outbox.step()
    assert unsent(connection) == 2
    assert outbox.delay == 2
    outbox.producer = FakeProducer()
    outbox.step()
    assert unsent(connection) == 0
    assert outbox.delay == 1
