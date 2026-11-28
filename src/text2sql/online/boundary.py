"""Bound upload duration and apply headers to every public response."""

import asyncio
from time import monotonic

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class Boundary:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        deadline = monotonic() + 10
        complete = False
        started = False

        async def bounded() -> Message:
            nonlocal complete
            if complete:
                return await receive()
            message = await asyncio.wait_for(receive(), max(0, deadline - monotonic()))
            complete = not message.get("more_body", False)
            return message

        async def secure(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                message.setdefault("headers", []).extend(
                    [
                        (b"cache-control", b"no-store"),
                        (b"x-content-type-options", b"nosniff"),
                        (
                            b"content-security-policy",
                            b"default-src 'none'; frame-ancestors 'none'",
                        ),
                        (b"referrer-policy", b"no-referrer"),
                        (b"strict-transport-security", b"max-age=31536000"),
                    ]
                )
            await send(message)

        try:
            await self.app(scope, bounded, secure)
        except Exception:
            if not started:
                await JSONResponse({"code": "dependency_unavailable"}, status_code=503)(
                    scope, receive, secure
                )
