"""Reads room requests from Kafka. Start it with: python -m app.consumer

One message at a time. The offset (Kafka's bookmark) is committed only after the result
is saved. If the database is down, the same message is tried again a bit later. Messages
that can never be handled are copied to the dead letter topic, then skipped.
"""

import logging
import signal
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from confluent_kafka import Consumer, KafkaException, Producer, TopicPartition
from prometheus_client import Counter, start_http_server
from sqlalchemy.exc import DataError, InterfaceError, OperationalError

from app import commands
from app.config import settings
from app.database import Begin, engine

log = logging.getLogger("booking.consumer")

# The Docker health check looks at how recently this file was touched.
HEARTBEAT = Path("/tmp/consumer-alive")
MAX_DELAY_SECONDS = 30
METRICS_PORT = 9100

COMMANDS = Counter("booking_commands_total", "Kafka commands handled", ["outcome"])


class DeadLetterError(Exception):
    """The message could not be copied to the dead letter topic."""


TEMPORARY_ERRORS = (OperationalError, InterfaceError, DeadLetterError)


class CommandConsumer:
    def __init__(self, consumer: Any, producer: Any, begin: Begin, sleep=time.sleep, heartbeat: Path = HEARTBEAT):
        self.consumer = consumer
        self.producer = producer
        self.begin = begin
        self.sleep = sleep
        self.heartbeat = heartbeat
        self.delay = 1
        self.stopping = False

    def run(self) -> None:
        self.consumer.subscribe([settings.kafka_commands_topic])
        log.info("Reading %s as group %s", settings.kafka_commands_topic, settings.kafka_group_id)
        try:
            while not self.stopping:
                self.step()
        finally:
            self.consumer.close()
            self.producer.flush(5)
            log.info("Stopped")

    def step(self) -> None:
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
            outcome = self.handle(message)
        except TEMPORARY_ERRORS as error:
            log.warning("Trying again in %ds: %s", self.delay, type(error).__name__)
            self.rewind(message)
            self.wait(self.delay)
            self.delay = min(self.delay * 2, MAX_DELAY_SECONDS)
            return
        self.delay = 1
        COMMANDS.labels(outcome).inc()
        log.info("%s [%s] offset %s: %s", message.topic(), message.partition(), message.offset(), outcome)
        self.commit(message)

    def handle(self, message: Any) -> str:
        try:
            command, request = commands.parse(message.value() or b"")
        except commands.InvalidCommand as error:
            self.dead_letter(message, str(error))
            return "set aside"
        try:
            with self.begin() as connection:
                return commands.handle(connection, command, request)
        except DataError:
            # A value PostgreSQL can't store. Trying again would never help.
            self.dead_letter(message, "the database refused a value")
            return "set aside"

    def dead_letter(self, message: Any, reason: str) -> None:
        """Copy the message, unchanged, to the dead letter topic with the reason in headers."""
        failures: list[Any] = []
        try:
            self.producer.produce(
                settings.kafka_commands_dlq_topic,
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
        log.warning("Set aside offset %s: %s", message.offset(), reason)

    def rewind(self, message: Any) -> None:
        """Make the next read return this message again."""
        try:
            self.consumer.seek(TopicPartition(message.topic(), message.partition(), message.offset()))
        except KafkaException as error:
            # The partition moved to another consumer, which will read the message instead.
            log.info("Could not rewind: %s", error)

    def commit(self, message: Any) -> None:
        offset = TopicPartition(message.topic(), message.partition(), message.offset() + 1)
        try:
            self.consumer.commit(offsets=[offset], asynchronous=False)
        except KafkaException as error:
            # The result is saved. If Kafka delivers the message again, it is a duplicate.
            log.warning("Offset not saved: %s", error)

    def wait(self, seconds: int) -> None:
        for _ in range(seconds):
            if self.stopping:
                return
            self.heartbeat.touch()
            self.sleep(1)

    def stop(self, *_: object) -> None:
        self.stopping = True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    common = {"bootstrap.servers": settings.kafka_bootstrap_servers, "client.id": "booking-service"}
    consumer = Consumer(
        common
        | {
            "group.id": settings.kafka_group_id,
            # Committed by hand, after the result is saved.
            "enable.auto.commit": False,
            # A new group starts with the oldest message Kafka still has.
            "auto.offset.reset": "earliest",
            # Nobody has sent a command yet, so the topic may not exist.
            "allow.auto.create.topics": True,
        }
    )
    producer = Producer(common | {"acks": "all", "enable.idempotence": True})
    start_http_server(METRICS_PORT)
    booking = CommandConsumer(consumer, producer, engine.begin)
    signal.signal(signal.SIGTERM, booking.stop)
    signal.signal(signal.SIGINT, booking.stop)
    booking.run()


if __name__ == "__main__":
    main()
