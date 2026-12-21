"""Health checks used by Docker and, later, by monitoring."""

import logging

from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.database import check_database

logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict[str, str]:
    """The program is running."""
    return {"status": "ok"}


@router.get("/ready")
def ready() -> dict[str, str]:
    """The program is running and can do its job, so its database must answer."""
    try:
        check_database()
    except SQLAlchemyError as error:
        logger.warning("Database check failed: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail="database unavailable") from error
    return {"status": "ok", "database": "ok"}
