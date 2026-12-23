"""The correlation ID of the current request, so it can travel on with Kafka messages.

The gateway gives every request an X-Correlation-ID header. Searching the logs and
messages for that ID shows everything one click caused.
"""

import re
import uuid
from contextvars import ContextVar

from starlette.types import ASGIApp, Receive, Scope, Send

correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)
VALID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class CorrelationMiddleware:
    """Reads X-Correlation-ID (or makes one) and sends it back in the response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        sent = dict(scope["headers"]).get(b"x-correlation-id", b"").decode("latin-1")
        value = sent if VALID.match(sent) else str(uuid.uuid4())
        token = correlation_id.set(value)

        async def send_with_id(message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-correlation-id"]
                message["headers"] = [*headers, (b"x-correlation-id", value.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            correlation_id.reset(token)
