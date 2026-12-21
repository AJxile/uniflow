"""Sends the messages waiting in the outbox to Kafka. Start it with: python -m app.outbox

A message is marked as published only after Kafka confirms it. If Kafka is down,
messages stay in the outbox and are sent once it is back. A crash between Kafka's
confirmation and the marking can send a message twice; consumers ignore repeats
using the event_id.
"""

import json
import logging
import signal
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from confluent_kafka import KafkaException, Producer
from sqlalchemy import select, update
from sqlalchemy.exc import InterfaceError, OperationalError

from app.config import settings
from app.database import Begin, engine
from app.models import OutboxEvent

log = logging.getLogger("equipment.outbox")

# The Docker health check looks at how recently this file was touched.
HEARTBEAT = Path("/tmp/outbox-alive")
BATCH = 100
MAX_DELAY_SECONDS = 30
TEMPORARY_ERRORS = (OperationalError, InterfaceError)


class OutboxPublisher:
    def __init__(self, producer: Any, begin: Begin, sleep=time.sleep, heartbeat: Path = HEARTBEAT):
        self.producer = producer
        self.begin = begin
        self.sleep = sleep
        self.heartbeat = heartbeat
        self.delay = 1
        self.stopping = False

    def publish_batch(self) -> tuple[int, int]:
        """Send up to BATCH waiting messages, oldest first. Returns (sent, failed)."""
        with self.begin() as connection:
            rows = connection.execute(
                select(OutboxEvent.event_id, OutboxEvent.topic, OutboxEvent.key, OutboxEvent.payload)
                .where(OutboxEvent.published_at.is_(None))
                .order_by(OutboxEvent.created_at, OutboxEvent.event_id)
                .limit(BATCH)
                # Another publisher, if one runs, skips the rows this one is sending.
                .with_for_update(skip_locked=True)
            ).all()
            if not rows:
                return 0, 0

            errors: dict[uuid.UUID, str] = {}
            confirmed: set[uuid.UUID] = set()

            def report(event_id: uuid.UUID):
                def on_delivery(error, _message):
                    if error:
                        errors[event_id] = str(error)
                    else:
                        confirmed.add(event_id)

                return on_delivery

            try:
                for row in rows:
                    self.producer.produce(
                        row.topic,
                        key=row.key.encode(),
                        value=json.dumps(row.payload).encode(),
                        on_delivery=report(row.event_id),
                    )
                self.producer.flush(15)
            except (BufferError, KafkaException) as error:
                log.warning("Kafka refused the messages: %s", error)

            sent = [row.event_id for row in rows if row.event_id in confirmed]
            failed = [row.event_id for row in rows if row.event_id not in confirmed]
            if sent:
                connection.execute(
                    update(OutboxEvent)
                    .where(OutboxEvent.event_id.in_(sent))
                    .values(published_at=datetime.now(UTC))
                )
            for event_id in failed:
                connection.execute(
                    update(OutboxEvent)
                    .where(OutboxEvent.event_id == event_id)
                    .values(
                        attempts=OutboxEvent.attempts + 1,
                        last_error=errors.get(event_id, "not confirmed in time")[:500],
                    )
                )
            return len(sent), len(failed)

    def step(self) -> None:
        self.heartbeat.touch()
        try:
            sent, failed = self.publish_batch()
        except TEMPORARY_ERRORS as error:
            log.warning("Database unavailable (%s), trying again in %ds", type(error).__name__, self.delay)
            self.backoff()
            return
        if sent:
            log.info("Published %d message(s)", sent)
        if failed:
            log.warning("%d message(s) not published, trying again in %ds", failed, self.delay)
            self.backoff()
            return
        self.delay = 1
        if sent < BATCH:
            self.wait(1)

    def backoff(self) -> None:
        self.wait(self.delay)
        self.delay = min(self.delay * 2, MAX_DELAY_SECONDS)

    def wait(self, seconds: int) -> None:
        for _ in range(seconds):
            if self.stopping:
                return
            self.heartbeat.touch()
            self.sleep(1)

    def run(self) -> None:
        log.info("Publishing the outbox to Kafka")
        try:
            while not self.stopping:
                self.step()
        finally:
            self.producer.flush(5)
            log.info("Stopped")

    def stop(self, *_: object) -> None:
        self.stopping = True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    producer = Producer(
        {
            "bootstrap.servers": settings.kafka_bootstrap_servers,
            "client.id": "equipment-service",
            "acks": "all",
            "enable.idempotence": True,
            # Give up on a message after 10 s, so it is retried from the outbox
            # instead of piling up inside the producer while Kafka is down.
            "message.timeout.ms": 10000,
        }
    )
    publisher = OutboxPublisher(producer, engine.begin)
    signal.signal(signal.SIGTERM, publisher.stop)
    signal.signal(signal.SIGINT, publisher.stop)
    publisher.run()


if __name__ == "__main__":
    main()
