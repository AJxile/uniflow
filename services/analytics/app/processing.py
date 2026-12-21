"""One message in, one result out. No Kafka here, so it is easy to test."""

import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import Connection
from sqlalchemy.exc import InterfaceError, OperationalError, SQLAlchemyError

from app.events import InvalidEvent, parse
from app.statistics import record

log = logging.getLogger(__name__)

# Problems that go away by themselves, such as the database restarting.
TEMPORARY_ERRORS = (OperationalError, InterfaceError)


class Outcome(StrEnum):
    COUNTED = "counted"
    DUPLICATE = "duplicate"
    REJECTED = "rejected"


@dataclass(frozen=True)
class Result:
    outcome: Outcome
    reason: str = ""
    event_id: str = ""


def process(raw: bytes, begin: Callable[[], AbstractContextManager[Connection]]) -> Result:
    """Count one message. Raises one of TEMPORARY_ERRORS if it must be tried again later.

    begin() opens a database transaction, for example engine.begin.
    """
    try:
        event, change = parse(raw)
    except InvalidEvent as error:
        return Result(Outcome.REJECTED, str(error))
    try:
        with begin() as connection:
            counted = record(connection, event, change)
    except TEMPORARY_ERRORS:
        raise
    except SQLAlchemyError as error:
        cause = getattr(error, "orig", None) or error
        return Result(Outcome.REJECTED, f"database refused it: {type(cause).__name__}", event.event_id)
    except Exception:
        # A bug. Set this message aside rather than block every message after it.
        log.exception("Unexpected error for event %s", event.event_id)
        return Result(Outcome.REJECTED, "unexpected error in Analytics", event.event_id)
    return Result(Outcome.COUNTED if counted else Outcome.DUPLICATE, event_id=event.event_id)
