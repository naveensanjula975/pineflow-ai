import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.logging import correlation_id

logger = logging.getLogger(__name__)


class AppError(Exception):
    def __init__(self, code: str, message: str, status: int = 400, details: Any = None) -> None:
        super().__init__(message)
        self.code, self.message, self.status, self.details = code, message, status, details


def not_found(what: str) -> AppError:
    """Also used for rows in another workspace, so ids cannot be probed."""
    return AppError("NOT_FOUND", f"{what} not found", 404)


def _response(status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    error = {"code": code, "message": message, "details": details, "correlation_id": correlation_id.get()}
    return JSONResponse({"error": error}, status_code=status)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, error: AppError) -> JSONResponse:
        return _response(error.status, error.code, error.message, error.details)

    @app.exception_handler(HTTPException)
    async def handle_http_error(_: Request, error: HTTPException) -> JSONResponse:
        return _response(error.status_code, "HTTP_ERROR", str(error.detail))

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        # The rejected input is left out because it may contain secrets.
        details = [{"field": ".".join(map(str, e["loc"][1:])), "message": e["msg"]} for e in error.errors()]
        return _response(422, "VALIDATION_ERROR", "Some fields are invalid", details)

    @app.exception_handler(Exception)
    async def handle_unexpected(_: Request, error: Exception) -> JSONResponse:
        logger.error("unhandled error", exc_info=error)
        return _response(500, "INTERNAL_ERROR", "Something went wrong. Quote the correlation id for support.")
