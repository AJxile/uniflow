"""UniFlow Analytics service: turns Kafka events into statistics."""

from fastapi import FastAPI

from app.routes import health

app = FastAPI(title="UniFlow Analytics", version="0.1.0")
app.include_router(health.router)
