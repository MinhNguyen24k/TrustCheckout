"""Application errors and the single error-response format (Phase 2).

Every business error raised by services / dependencies is an
``AppError`` and is rendered by ``app_error_handler`` as::

    {"error": {"code": "string", "message": "string"}}

Codes are the ones fixed by API_CONTRACT_PHASE2.md: ``validation_error``,
``unauthorized``, ``forbidden``, ``not_found``, ``conflict``,
``verification_failed`` (``rate_limited`` is reserved, not used yet).
Pydantic validation failures keep FastAPI's default 422 shape — that
is documented in the contract, not a deviation.
"""

from fastapi import Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    """Business error with an HTTP status and a contract error code."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def unauthorized(message: str = "Authentication required") -> AppError:
    return AppError(401, "unauthorized", message)


def forbidden(message: str = "You do not have permission for this action") -> AppError:
    return AppError(403, "forbidden", message)


def not_found(message: str = "Resource not found") -> AppError:
    return AppError(404, "not_found", message)


def conflict(message: str = "Resource already exists") -> AppError:
    return AppError(409, "conflict", message)


def validation_error(message: str) -> AppError:
    return AppError(400, "validation_error", message)


def verification_failed(message: str) -> AppError:
    return AppError(400, "verification_failed", message)


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
    )
