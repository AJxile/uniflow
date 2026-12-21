"""The Kafka loop, with fake Kafka objects."""

from sqlalchemy import create_engine, func, select, text

from prometheus_client import REGISTRY

from app import processing
from app.consumer import AnalyticsConsumer
from app.models import ProcessedEvent


class FakeMessage:
    def __init__(self, value, offset=7):
        self._value = value
        self._offset = offset

    def topic(self):
        return "campus.events"

    def partition(self):
        return 2

    def offset(self):
        return self._offset

    def value(self):
        return self._value

    def key(self):
        return b"BK-101"

    def headers(self):
        return [("traceparent", b"abc")]

    def error(self):
        return None


class FakeConsumer:
    """Hands out messages in batches and, like Kafka, delivers them again after a seek."""

    def __init__(self, *messages):
        self.messages = list(messages)
        self.position = 0
        self.commits = []
        self.seeks = []

    def consume(self, num_messages, timeout):
        batch = self.messages[self.position : self.position + num_messages]
        self.position += len(batch)
        return batch

    def commit(self, offsets, asynchronous):
        assert asynchronous is False
        self.commits.append([(o.topic, o.partition, o.offset) for o in offsets])

    def seek(self, partition):
        self.seeks.append((partition.topic, partition.partition, partition.offset))
        self.position = next(
            n for n, message in enumerate(self.messages) if message.offset() == partition.offset
        )


class FakeProducer:
    def __init__(self, broken=False):
        self.broken = broken
        self.sent = []
        self.callbacks = []

    def produce(self, topic, key, value, headers, on_delivery):
        self.sent.append((topic, key, value, dict(headers)))
        self.callbacks.append(on_delivery)

    def flush(self, timeout):
        for callback in self.callbacks:
            callback("broker unavailable" if self.broken else None, None)
        self.callbacks.clear()
        return 0


def reader(consumer, producer, begin, tmp_path, sleeps=None):
    sleep = sleeps.append if sleeps is not None else (lambda seconds: None)
    return AnalyticsConsumer(consumer, producer, begin, sleep=sleep, heartbeat=tmp_path / "alive")


def test_the_offset_is_committed_after_the_counts_are_saved(connection, begin, make_event, tmp_path):
    kafka = FakeConsumer(FakeMessage(make_event(), offset=7), FakeMessage(make_event(), offset=8))
    analytics = reader(kafka, FakeProducer(), begin, tmp_path)
    analytics.step()
    assert kafka.commits == [[("campus.events", 2, 9)]]
    assert connection.scalar(select(func.count()).select_from(ProcessedEvent)) == 1
    assert analytics.totals == {"counted": 1, "duplicate": 1}
    assert REGISTRY.get_sample_value("analytics_events_total", {"outcome": "duplicate"}) >= 1
    assert (tmp_path / "alive").exists()


def test_a_batch_is_read_in_one_go_and_bad_messages_are_set_aside(connection, begin, make_event, tmp_path):
    kafka = FakeConsumer(
        FakeMessage(make_event(event_id="evt-1"), offset=7),
        FakeMessage(b"not json", offset=8),
        FakeMessage(make_event(event_id="evt-2"), offset=9),
    )
    producer = FakeProducer()
    analytics = reader(kafka, producer, begin, tmp_path)
    analytics.step()
    assert analytics.totals == {"counted": 2, "rejected": 1}
    assert [headers["dlq.original_offset"] for _, _, _, headers in producer.sent] == ["8"]
    assert kafka.commits == [[("campus.events", 2, 10)]]


def test_a_message_the_database_refuses_does_not_undo_the_others(
    connection, begin, make_event, tmp_path, monkeypatch
):
    real_record = processing.record

    def refuse_evt_2(conn, event, change):
        if event.event_id == "evt-2":
            conn.execute(text("SELECT 1 / 0"))  # the database refuses: division by zero
        return real_record(conn, event, change)

    monkeypatch.setattr(processing, "record", refuse_evt_2)
    kafka = FakeConsumer(*(FakeMessage(make_event(event_id=f"evt-{n}"), offset=n) for n in (1, 2, 3)))
    producer = FakeProducer()
    analytics = reader(kafka, producer, begin, tmp_path)
    analytics.step()
    assert analytics.totals == {"counted": 2, "rejected": 1}
    assert set(connection.scalars(select(ProcessedEvent.event_id))) == {"evt-1", "evt-3"}
    assert "database refused it" in producer.sent[0][3]["dlq.error"]


def test_an_invalid_message_is_set_aside_then_skipped(begin, tmp_path):
    kafka = FakeConsumer(FakeMessage(b"not json"))
    producer = FakeProducer()
    reader(kafka, producer, begin, tmp_path).step()
    [(topic, key, value, headers)] = producer.sent
    assert (topic, key, value) == ("campus.events.analytics.dlq", b"BK-101", b"not json")
    assert headers["traceparent"] == b"abc"
    assert headers["dlq.original_topic"] == "campus.events"
    assert headers["dlq.original_partition"] == "2"
    assert headers["dlq.original_offset"] == "7"
    assert "Invalid JSON" in headers["dlq.error"]
    assert kafka.commits == [[("campus.events", 2, 8)]]


def test_if_setting_aside_fails_the_messages_are_tried_again(begin, make_event, tmp_path):
    kafka = FakeConsumer(FakeMessage(make_event(), offset=6), FakeMessage(b"not json", offset=7))
    sleeps = []
    analytics = reader(kafka, FakeProducer(broken=True), begin, tmp_path, sleeps)
    analytics.step()
    assert kafka.commits == []
    assert kafka.seeks == [("campus.events", 2, 6)]
    assert sleeps == [1]
    analytics.producer = FakeProducer()
    analytics.step()
    # The first message was saved the first time, so now it is a repeat.
    assert analytics.totals == {"duplicate": 1, "rejected": 1}
    assert kafka.commits == [[("campus.events", 2, 8)]]


def test_if_the_database_is_down_the_batch_is_tried_again_more_slowly(make_event, tmp_path):
    down = create_engine("postgresql+psycopg://x:y@127.0.0.1:1/x", connect_args={"connect_timeout": 1})
    kafka = FakeConsumer(*(FakeMessage(make_event(event_id=f"evt-{n}"), offset=n) for n in range(3)))
    sleeps = []
    analytics = reader(kafka, FakeProducer(), down.begin, tmp_path, sleeps)
    for _ in range(3):
        analytics.step()
    assert kafka.commits == []
    assert kafka.seeks == [("campus.events", 2, 0)] * 3
    assert sleeps == [1] * (1 + 2 + 4)
    assert analytics.delay == 8
