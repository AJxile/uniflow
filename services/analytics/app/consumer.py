"""Reads UniFlow events from Kafka and counts them. Start it with: python -m app.consumer

The offset (Kafka's bookmark) is committed only after the counts are saved.
If the database is down, the same message is tried again a bit later.
Messages that can never be counted are copied to the dead letter topic, then skipped.
"""

import logging
import signal
import time
from collections import Counter
from collections.abc import Callable
from contextlib import AbstractContextManager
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
REPORT_EVERY_SECONDS = 60
METRICS_PORT = 9100

EVENTS = Metric("analytics_events_total", "Kafka messages handled", ["outcome"])
RETRIES = Metric("analytics_retries_total", "Messages that will be tried again")


class DeadLetterError(Exception):
    """The message could not be copied to the dead letter topic."""


def where(message: Message) -> str:
    return f"{message.topic()} [{message.partition()}] offset {message.offset()}"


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
        """Read and handle at most one message."""
        self.heartbeat.touch()
        message = self.consumer.poll(1.0)
        if message is None:
            return
        if message.error():
            if message.error().fatal():
                raise KafkaException(message.error())
            log.warning("Kafka: %s", message.error())
            return
        try:
            self.handle(message)
        except (*TEMPORARY_ERRORS, DeadLetterError) as error:
            log.warning(
                "Will try %s again in %ds: %s", where(message), self.delay, type(error).__name__
            )
            RETRIES.inc()
            self.rewind(message)
            self.wait(self.delay)
            self.delay = min(self.delay * 2, MAX_DELAY_SECONDS)
            return
        self.delay = 1
        self.commit(message)

    def handle(self, message: Message) -> None:
        result = process(message.value() or b"", self.begin)
        if result.outcome is Outcome.REJECTED:
            self.dead_letter(message, result.reason)
        self.totals[result.outcome] += 1
        EVENTS.labels(result.outcome).inc()
        log.debug("%s %s: %s", where(message), result.event_id, result.outcome)

    def dead_letter(self, message: Message, reason: str) -> None:
        """Copy the message, unchanged, to the dead letter topic with the reason in headers."""
        failures: list[Any] = []
        headers = [
            *(message.headers() or []),
            ("dlq.original_topic", message.topic()),
            ("dlq.original_partition", str(message.partition())),
            ("dlq.original_offset", str(message.offset())),
            ("dlq.consumer_group", settings.kafka_group_id),
            ("dlq.error", reason),
            ("dlq.failed_at", datetime.now(UTC).isoformat()),
        ]
        try:
            self.producer.produce(
                settings.kafka_dlq_topic,
                key=message.key(),
                value=message.value(),
                headers=headers,
                on_delivery=lambda error, _: failures.append(error) if error else None,
            )
            unsent = self.producer.flush(10)
        except (BufferError, KafkaException) as error:
            raise DeadLetterError(str(error)) from error
        if unsent or failures:
            raise DeadLetterError(f"not delivered: {failures[0] if failures else 'timed out'}")
        log.warning("Set aside %s: %s", where(message), reason)

    def rewind(self, message: Message) -> None:
        """Make the next poll return this message again."""
        try:
            self.consumer.seek(TopicPartition(message.topic(), message.partition(), message.offset()))
        except KafkaException as error:
            # The partition moved to another consumer, which will read the message instead.
            log.info("Could not rewind %s: %s", where(message), error)

    def commit(self, message: Message) -> None:
        try:
            self.consumer.commit(message=message, asynchronous=False)
        except KafkaException as error:
            # The counts are saved. If Kafka delivers the message again, it is a duplicate.
            log.warning("Offset not saved for %s: %s", where(message), error)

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
