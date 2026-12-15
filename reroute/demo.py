"""Admission control for a single public demo process."""

from asyncio import timeout
from collections import deque
from math import ceil
from re import fullmatch
from time import monotonic

from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

CANDIDATE_LIMIT = 25
SOLVER_LIMIT_S = 5
BODY_LIMIT = 512
REQUESTS_PER_MINUTE = 30
WINDOW_S = 60


class DemoAdmission:
    def __init__(self, app: ASGIApp):
        self.app = app
        self.starts: deque[float] = deque()
        self.active = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if (scope["type"] != "http" or scope["method"] != "POST"
                or not fullmatch(r"/scenarios/[^/]+/recover/?", scope["path"])):
            await self.app(scope, receive, send)
            return

        async def reject(status: int, detail: str, retry_after: int | None = None):
            headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
            await JSONResponse({"detail": detail}, status_code=status, headers=headers)(scope, receive, send)

        now = monotonic()
        while self.starts and now - self.starts[0] >= WINDOW_S:
            self.starts.popleft()
        if len(self.starts) >= REQUESTS_PER_MINUTE:
            wait = ceil(WINDOW_S - (now - self.starts[0]))
            await reject(429, "Demo recovery limit reached. Try again in a minute.", wait)
            return
        if self.active:
            await reject(503, "The demo is running another recovery. Try again shortly.", 1)
            return

        # No await between checking and claiming the single slot.
        self.active = True
        self.starts.append(now)
        try:
            body = bytearray()
            try:
                async with timeout(3):
                    async for chunk in Request(scope, receive).stream():
                        if len(body) + len(chunk) > BODY_LIMIT:
                            await reject(413, "Recovery request exceeds the 512-byte demo limit.")
                            return
                        body.extend(chunk)
            except TimeoutError:
                await reject(408, "Recovery request body took too long to arrive.")
                return
            except ClientDisconnect:
                return

            delivered = False

            async def replay() -> Message:
                nonlocal delivered
                if delivered:
                    return await receive()
                delivered = True
                return {"type": "http.request", "body": bytes(body)}

            await self.app(scope, replay, send)
        finally:
            self.active = False
