"""UniFlow Equipment service: stock, borrowing and returning."""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError

from app import metrics
from app.correlation import CorrelationMiddleware
from app.routes import equipment, health, loans
from app.stock import Conflict, Forbidden, NotFound

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="UniFlow Equipment", version="0.1.0")
app.add_middleware(CorrelationMiddleware)
app.add_middleware(metrics.MetricsMiddleware)
app.include_router(metrics.router)
app.include_router(health.router)
app.include_router(equipment.router)
app.include_router(loans.router)

STATUS = {NotFound: 404, Forbidden: 403, Conflict: 409}


@app.exception_handler(NotFound)
@app.exception_handler(Forbidden)
@app.exception_handler(Conflict)
def rule_broken(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=STATUS[type(error)])


@app.exception_handler(OperationalError)
@app.exception_handler(InterfaceError)
def database_unavailable(request: Request, error: Exception) -> JSONResponse:
    logger.warning("Database unavailable: %s", type(error).__name__)
    return JSONResponse({"detail": "database unavailable"}, status_code=503)
