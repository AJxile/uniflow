"""Reads UniFlow events from Kafka and counts them. Start it with: python -m app.consumer

Messages are handled in batches. The offsets (Kafka's bookmarks) are committed only
after the batch's counts are saved. If the database is down, the same messages are
tried again a bit later.
Messages that can never be counted are copied to the dead letter topic, then skipped.
"""

import logging
import signal
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from confluent_kafka import Consumer, KafkaException, Message, Producer, TopicPartition
from prometheus_client import Counter as Metric
from prometheus_client import start_http_server
from sqlalchemy import Connection

from app.config import settings
from app.database import engine
from app.processing import TEMPORARY_ERRORS, Outcome, process

log = logging.getLogger("analytics.consumer")

# The Docker health check looks at how recently this file was touched.
HEARTBEAT = Path("/tmp/consumer-alive")
MAX_DELAY_SECONDS = 30
# Messages read and saved together.
BATCH = 200
REPORT_EVERY_SECONDS = 60
METRICS_PORT = 9100

EVENTS = Metric("analytics_events_total", "Kafka messages handled", ["outcome"])
RETRIES = Metric("analytics_retries_total", "Messages that will be tried again")


class DeadLetterError(Exception):
    """The message could not be copied to the dead letter topic."""


def where(message: Message) -> str:
    return f"{message.topic()} [{message.partition()}] offset {message.offset()}"


def first_offsets(messages: list[Message]) -> dict[tuple[str, int], int]:
    found: dict[tuple[str, int], int] = {}
    for message in messages:
        key = (message.topic(), message.partition())
        found[key] = min(found.get(key, message.offset()), message.offset())
    return found


def last_offsets(messages: list[Message]) -> dict[tuple[str, int], int]:
    found: dict[tuple[str, int], int] = {}
    for message in messages:
        key = (message.topic(), message.partition())
        found[key] = max(found.get(key, message.offset()), message.offset())
    return found


class AnalyticsConsumer:
    def __init__(
        self,
        consumer: Any,
        producer: Any,
        begin: Callable[[], AbstractContextManager[Connection]],
        sleep: Callable[[float], None] = time.sleep,
        heartbeat: Path = HEARTBEAT,
    ) -> None:
        self.consumer = consumer
        self.producer = producer
        self.begin = begin
        self.sleep = sleep
        self.heartbeat = heartbeat
        self.delay = 1
        self.stopping = False
        self.totals: Counter[str] = Counter()
        self.reported: Counter[str] = Counter()

    def run(self) -> None:
        self.consumer.subscribe(settings.topics)
        log.info("Reading %s as group %s", ", ".join(settings.topics), settings.kafka_group_id)
        next_report = time.monotonic() + REPORT_EVERY_SECONDS
        try:
            while not self.stopping:
                self.step()
                if time.monotonic() >= next_report:
                    self.report()
                    next_report += REPORT_EVERY_SECONDS
        finally:
            self.report()
            self.consumer.close()
            self.producer.flush(5)
            log.info("Stopped")

    def step(self) -> None:
        """Read and handle up to BATCH messages."""
        self.heartbeat.touch()
        messages = []
        for message in self.consumer.consume(BATCH, 1.0):
            if message.error():
                if message.error().fatal():
                    raise KafkaException(message.error())
                log.warning("Kafka: %s", message.error())
            else:
                messages.append(message)
        if not messages:
            return
        try:
            self.handle(messages)
        except (*TEMPORARY_ERRORS, DeadLetterError) as error:
            log.warning(
                "Will try %d message(s) from %s again in %ds: %s",
                len(messages), where(messages[0]), self.delay, type(error).__name__,
            )
            RETRIES.inc(len(messages))
            self.rewind(messages)
            self.wait(self.delay)
            self.delay = min(self.delay * 2, MAX_DELAY_SECONDS)
            return
        self.delay = 1
        self.commit(messages)

    def handle(self, messages: list[Message]) -> None:
        """Count the messages in one database transaction: the disk confirms one save per
        batch instead of one per message. Each message gets a savepoint, so a message the
        database refuses is undone alone. A temporary error undoes the whole batch."""
        results = []
        with self.begin() as connection:

            @contextmanager
            def savepoint() -> Iterator[Connection]:
                with connection.begin_nested():
                    yield connection

            for message in messages:
                results.append((message, process(message.value() or b"", savepoint)))
        self.dead_letter([(m, r.reason) for m, r in results if r.outcome is Outcome.REJECTED])
        for message, result in results:
            self.totals[result.outcome] += 1
            EVENTS.labels(result.outcome).inc()
            log.debug("%s %s: %s", where(message), result.event_id, result.outcome)

    def dead_letter(self, rejected: list[tuple[Message, str]]) -> None:
        """Copy each message, unchanged, to the dead letter topic with the reason in headers."""
        if not rejected:
            return
        failures: list[Any] = []
        try:
            for message, reason in rejected:
                self.producer.produce(
                    settings.kafka_dlq_topic,
                    key=message.key(),
                    value=message.value(),
                    headers=[
                        *(message.headers() or []),
                        ("dlq.original_topic", message.topic()),
                        ("dlq.original_partition", str(message.partition())),
                        ("dlq.original_offset", str(message.offset())),
                        ("dlq.consumer_group", settings.kafka_group_id),
                        ("dlq.error", reason),
                        ("dlq.failed_at", datetime.now(UTC).isoformat()),
                    ],
                    on_delivery=lambda error, _: failures.append(error) if error else None,
                )
            unsent = self.producer.flush(10)
        except (BufferError, KafkaException) as error:
            raise DeadLetterError(str(error)) from error
        if unsent or failures:
            raise DeadLetterError(f"not delivered: {failures[0] if failures else 'timed out'}")
        for message, reason in rejected:
            log.warning("Set aside %s: %s", where(message), reason)

    def rewind(self, messages: list[Message]) -> None:
        """Make the next read return these messages again: back to the first one of
        each partition."""
        for (topic, partition), offset in first_offsets(messages).items():
            try:
                self.consumer.seek(TopicPartition(topic, partition, offset))
            except KafkaException as error:
                # The partition moved to another consumer, which will read the messages instead.
                log.info("Could not rewind %s [%d]: %s", topic, partition, error)

    def commit(self, messages: list[Message]) -> None:
        """Save Kafka's bookmark: the next offset to read in each partition."""
        offsets = [
            TopicPartition(topic, partition, offset + 1)
            for (topic, partition), offset in last_offsets(messages).items()
        ]
        try:
            self.consumer.commit(offsets=offsets, asynchronous=False)
        except KafkaException as error:
            # The counts are saved. If Kafka delivers the messages again, they are duplicates.
            log.warning("Offsets not saved: %s", error)

    def wait(self, seconds: int) -> None:
        for _ in range(seconds):
            if self.stopping:
                return
            self.heartbeat.touch()
            self.sleep(1)

    def stop(self, *_: object) -> None:
        self.stopping = True

    def report(self) -> None:
        if self.totals != self.reported:
            log.info("Totals: %s", ", ".join(f"{n} {o}" for o, n in sorted(self.totals.items())))
            self.reported = self.totals.copy()


def build() -> AnalyticsConsumer:
    common = {"bootstrap.servers": settings.kafka_bootstrap_servers, "client.id": "analytics-service"}
    consumer = Consumer(
        common
        | {
            "group.id": settings.kafka_group_id,
            # Committed by hand, after the counts are saved.
            "enable.auto.commit": False,
            # A new group starts with the oldest message Kafka still has.
            "auto.offset.reset": "earliest",
        }
    )
    producer = Producer(common | {"acks": "all", "enable.idempotence": True})
    return AnalyticsConsumer(consumer, producer, engine.begin)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    start_http_server(METRICS_PORT)
    analytics = build()
    signal.signal(signal.SIGTERM, analytics.stop)
    signal.signal(signal.SIGINT, analytics.stop)
    analytics.run()


if __name__ == "__main__":
    main()
