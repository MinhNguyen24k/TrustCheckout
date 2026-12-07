"""Consistent error envelope.

Every error response from this API has the shape:
    {"error": {"code": "...", "message": "...", "details": ...}}
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger(__name__)


def error_response(status_code: int, code: str, message: str, details: Any = None) -> JSONResponse:
    body: dict[str, Any] = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return JSONResponse(status_code=status_code, content=body)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return error_response(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(422, "validation_error", "Request validation failed", exc.errors())

    @app.exception_handler(Exception)
    async def unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
        # Last resort only: Starlette 1.10 routes a handler registered
        # for Exception to the outermost ServerErrorMiddleware, so this
        # runs for exceptions raised in middleware *above*
        # UnhandledErrorMiddleware (e.g. in CORSMiddleware itself).
        # Endpoint exceptions are answered by that middleware instead —
        # see below — because a ServerErrorMiddleware 500 bypasses CORS
        # and the browser reports a CORS error instead of this body.
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return error_response(500, "internal_error", "Internal server error")


class UnhandledErrorMiddleware:
    """Answer unhandled endpoint exceptions with the standard JSON
    error envelope — from *inside* CORSMiddleware.

    Starlette 1.10's ``build_middleware_stack`` sends a handler
    registered for ``Exception`` to the outermost ServerErrorMiddleware,
    not to ExceptionMiddleware. An endpoint exception therefore
    propagates through CORSMiddleware (which never sees a response to
    attach headers to) and the 500 comes back with no
    ``Access-Control-Allow-Origin`` header: the browser blocks it, the
    frontend sees a network error, and the user gets a misleading
    "Network Error" instead of the real message (seen 2026-12-05: a
    missing-table 500 on register surfaced exactly this way).

    This middleware must be added *before* CORSMiddleware (added-first
    is innermost among user middleware), so its response flows back out
    through CORS and carries the header. It only sees exceptions that
    ExceptionMiddleware did not handle — HTTP/validation errors are
    answered there first. It deliberately does not re-raise: the
    traceback is already logged here, and re-raising would only add
    uvicorn's "Exception in ASGI application" noise.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        try:
            await self.app(scope, receive, send)
        except Exception:
            request = Request(scope, receive)
            logger.exception("Unhandled error on %s %s", request.method, request.url.path)
            response = error_response(500, "internal_error", "Internal server error")
            await response(scope, receive, send)
