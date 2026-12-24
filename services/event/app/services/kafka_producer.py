import json

from confluent_kafka import Producer

from app.core.config import settings


producer = Producer({
    "bootstrap.servers": settings.KAFKA_BOOTSTRAP_SERVERS,
    "client.id": "uniflow-event-service"
})


def publish_event(event_type: str, event_data: dict):
    message = {
        "event_type": event_type,
        "data": event_data
    }

    producer.produce(
        topic=settings.KAFKA_EVENTS_TOPIC,
        key=str(event_data["id"]),
        value=json.dumps(message, default=str)
    )

    producer.flush()