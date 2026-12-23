"""UniFlow Booking service: rooms, availability and reservations."""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError

from app import metrics
from app.correlation import CorrelationMiddleware
from app.reservations import Conflict, Forbidden, Invalid, NotFound
from app.routes import bookings, health, rooms

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="UniFlow Booking", version="0.1.0")
app.add_middleware(CorrelationMiddleware)
app.add_middleware(metrics.MetricsMiddleware)
app.include_router(metrics.router)
app.include_router(health.router)
app.include_router(rooms.router)
app.include_router(bookings.router)

STATUS = {NotFound: 404, Forbidden: 403, Conflict: 409, Invalid: 422}


@app.exception_handler(NotFound)
@app.exception_handler(Forbidden)
@app.exception_handler(Conflict)
@app.exception_handler(Invalid)
def rule_broken(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=STATUS[type(error)])


@app.exception_handler(OperationalError)
@app.exception_handler(InterfaceError)
def database_unavailable(request: Request, error: Exception) -> JSONResponse:
    logger.warning("Database unavailable: %s", type(error).__name__)
    return JSONResponse({"detail": "database unavailable"}, status_code=503)
