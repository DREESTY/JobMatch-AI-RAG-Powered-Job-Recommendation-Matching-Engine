"""Domain exceptions and their translation to HTTP responses.

Services raise these so that they stay independent of FastAPI. Every error body
has the shape ``{"detail": str, "code": str}``; validation errors add ``errors``.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError

logger = logging.getLogger(__name__)


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "payload_too_large"


class UnsupportedFileError(AppError):
    status_code = 415
    code = "unsupported_file"


class UnprocessableError(AppError):
    status_code = 422
    code = "unprocessable"


class ProfileRequiredError(AppError):
    status_code = 409
    code = "profile_required"


class UpstreamError(AppError):
    status_code = 502
    code = "upstream_error"


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse({"detail": exc.detail, "code": exc.code}, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # `input` is dropped so that submitted passwords are never echoed back.
        errors = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]}
            for e in exc.errors()
        ]
        first = errors[0] if errors else {"field": "", "message": "Invalid request"}
        detail = f"{first['field']}: {first['message']}" if first["field"] else first["message"]
        return JSONResponse(
            jsonable_encoder({"detail": detail, "code": "validation_error", "errors": errors}), 422
        )

    @app.exception_handler(OperationalError)
    @app.exception_handler(InterfaceError)
    async def _database_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error("Database failure on %s: %s", request.url.path, type(exc).__name__)
        return JSONResponse(
            {
                "detail": "The database is temporarily unavailable. Please try again.",
                "code": "database_unavailable",
            },
            503,
        )
