import json
import logging
from threading import Event

from confluent_kafka import Consumer, KafkaException

from app.core.config import settings
from app.database import SessionLocal
from app.services.notification_service import process_event

logger = logging.getLogger(__name__)


def consume_messages(stop_event: Event):
    consumer = Consumer({
        "bootstrap.servers": settings.KAFKA_BOOTSTRAP_SERVERS,
        "group.id": settings.KAFKA_CONSUMER_GROUP,
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False
    })

    consumer.subscribe([settings.KAFKA_EVENTS_TOPIC])
    logger.info("Notification Service subscribed to Kafka topic.")

    try:
        while not stop_event.is_set():
            message = consumer.poll(timeout=1.0)

            if message is None:
                continue

            if message.error():
                logger.error("Kafka error: %s", message.error())
                continue

            try:
                event = json.loads(message.value().decode("utf-8"))

                db = SessionLocal()
                try:
                    process_event(db, event)
                finally:
                    db.close()

                consumer.commit(message=message)
                logger.info("Event processed and offset committed: %s",
                            event.get("event_type"))

            except (json.JSONDecodeError, UnicodeDecodeError):
                logger.exception("Invalid Kafka message.")

            except Exception:
                logger.exception("Failed to process event. Offset not committed.")

    except KafkaException:
        logger.exception("Kafka consumer failed.")

    finally:
        consumer.close()
        logger.info("Kafka consumer closed.")