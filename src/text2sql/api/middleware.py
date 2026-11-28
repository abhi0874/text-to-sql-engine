"""Bound actual ASGI request bytes before FastAPI parses JSON or invokes routes."""

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from text2sql.api.errors import MESSAGES

BODY_LIMIT = 16384


class BodyLimit:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        lengths = [
            v for k, v in scope.get("headers", []) if k.lower() == b"content-length"
        ]
        try:
            declared = max([int(value) for value in lengths] or [0])
        except ValueError:
            declared = BODY_LIMIT + 1
        chunks = []
        size = 0
        if declared <= BODY_LIMIT:
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                size += len(chunk)
                if size > BODY_LIMIT:
                    break
                chunks.append(chunk)
                if not message.get("more_body", False):
                    break
        if declared > BODY_LIMIT or size > BODY_LIMIT:
            response = JSONResponse(
                {"code": "body_too_large", "message": MESSAGES["body_too_large"]},
                status_code=413,
            )
            await response(scope, receive, send)
            return
        body = b"".join(chunks)
        delivered = False

        async def bounded_receive() -> Message:
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, bounded_receive, send)
