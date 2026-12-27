"""Every request must carry the token the app handed the service when it started it."""

import hmac
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response


def require_token(app: FastAPI, token: str) -> None:
    wanted = f"Bearer {token}".encode()

    @app.middleware("http")
    async def check(request: Request, call_next: Callable[..., Awaitable[Response]]) -> Response:
        given = request.headers.get("authorization", "").encode()
        if not hmac.compare_digest(given, wanted):
            return JSONResponse(
                {"detail": "unauthorized"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)
