"""The Kafka loop, with fake Kafka objects."""

from sqlalchemy import create_engine, func, select

from prometheus_client import REGISTRY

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
    def __init__(self, *messages):
        self.messages = list(messages)
        self.commits = []
        self.seeks = []

    def poll(self, timeout):
        return self.messages.pop(0) if self.messages else None

    def commit(self, message, asynchronous):
        assert asynchronous is False
        self.commits.append(message.offset())

    def seek(self, partition):
        self.seeks.append((partition.topic, partition.partition, partition.offset))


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
    analytics.step()
    assert kafka.commits == [7, 8]
    assert connection.scalar(select(func.count()).select_from(ProcessedEvent)) == 1
    assert analytics.totals == {"counted": 1, "duplicate": 1}
    assert REGISTRY.get_sample_value("analytics_events_total", {"outcome": "duplicate"}) >= 1
    assert (tmp_path / "alive").exists()


def test_an_invalid_message_is_set_aside_then_skipped(tmp_path):
    kafka = FakeConsumer(FakeMessage(b"not json"))
    producer = FakeProducer()
    reader(kafka, producer, None, tmp_path).step()
    [(topic, key, value, headers)] = producer.sent
    assert (topic, key, value) == ("campus.events.analytics.dlq", b"BK-101", b"not json")
    assert headers["traceparent"] == b"abc"
    assert headers["dlq.original_topic"] == "campus.events"
    assert headers["dlq.original_partition"] == "2"
    assert headers["dlq.original_offset"] == "7"
    assert "Invalid JSON" in headers["dlq.error"]
    assert kafka.commits == [7]


def test_if_setting_aside_fails_the_message_is_tried_again(tmp_path):
    kafka = FakeConsumer(FakeMessage(b"not json"))
    sleeps = []
    reader(kafka, FakeProducer(broken=True), None, tmp_path, sleeps).step()
    assert kafka.commits == []
    assert kafka.seeks == [("campus.events", 2, 7)]
    assert sleeps == [1]


def test_if_the_database_is_down_the_message_is_tried_again_more_slowly(make_event, tmp_path):
    down = create_engine("postgresql+psycopg://x:y@127.0.0.1:1/x", connect_args={"connect_timeout": 1})
    kafka = FakeConsumer(*(FakeMessage(make_event()) for _ in range(3)))
    sleeps = []
    analytics = reader(kafka, FakeProducer(), down.begin, tmp_path, sleeps)
    for _ in range(3):
        analytics.step()
    assert kafka.commits == []
    assert len(kafka.seeks) == 3
    assert sleeps == [1] * (1 + 2 + 4)
    assert analytics.delay == 8
