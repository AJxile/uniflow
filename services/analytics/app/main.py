"""UniFlow Analytics service: turns Kafka events into statistics."""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError

from app import metrics
from app.routes import health, overview

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="UniFlow Analytics", version="0.2.0")
app.add_middleware(metrics.MetricsMiddleware)
app.include_router(metrics.router)
app.include_router(health.router)
app.include_router(overview.router)


@app.exception_handler(OperationalError)
@app.exception_handler(InterfaceError)
def database_unavailable(request: Request, error: Exception) -> JSONResponse:
    logger.warning("Database unavailable: %s", type(error).__name__)
    return JSONResponse({"detail": "database unavailable"}, status_code=503)
