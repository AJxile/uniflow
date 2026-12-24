import logging
from contextlib import asynccontextmanager
from threading import Event, Thread
from app.routes.notifications import router as notifications_router
from fastapi import FastAPI

from app.services.kafka_consumer import consume_messages

logging.basicConfig(level=logging.INFO)

stop_event = Event()
consumer_thread = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global consumer_thread

    stop_event.clear()

    consumer_thread = Thread(
        target=consume_messages,
        args=(stop_event,),
        daemon=True
    )
    consumer_thread.start()

    yield

    stop_event.set()
    consumer_thread.join(timeout=10)


app = FastAPI(
    title="UniFlow Notification Service",
    description="Consumes campus event messages from Kafka.",
    version="1.0.0",
    lifespan=lifespan
)
app.include_router(notifications_router)


@app.get("/")
def root():
    return {
        "service": "Notification Service",
        "status": "running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "notification-service"
    }