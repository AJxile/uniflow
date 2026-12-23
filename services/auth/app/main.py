"""UniFlow Auth service: accounts, login and roles."""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError

from app import metrics
from app.accounts import Conflict, NotFound
from app.correlation import CorrelationMiddleware
from app.routes import auth, health, users

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="UniFlow Auth", version="0.1.0")
app.add_middleware(CorrelationMiddleware)
app.add_middleware(metrics.MetricsMiddleware)
app.include_router(metrics.router)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(users.router)

STATUS = {NotFound: 404, Conflict: 409}


@app.exception_handler(NotFound)
@app.exception_handler(Conflict)
def rule_broken(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=STATUS[type(error)])


@app.exception_handler(OperationalError)
@app.exception_handler(InterfaceError)
def database_unavailable(request: Request, error: Exception) -> JSONResponse:
    logger.warning("Database unavailable: %s", type(error).__name__)
    return JSONResponse({"detail": "database unavailable"}, status_code=503)
