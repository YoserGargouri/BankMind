"""Gestion d'erreurs uniforme : toutes les erreurs ont la forme ``{"error": {code, message, details}}``."""

from __future__ import annotations

import logging
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class AppError(Exception):
    def __init__(
        self, status_code: int, code: str, message: str, details: list[dict[str, Any]] | None = None
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def error_body(code: str, message: str, details: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details}}


def is_backend_unavailable(exc: BaseException) -> bool:
    """Qdrant injoignable (connexion refusée, délai dépassé) plutôt qu'un bug du code."""
    from qdrant_client.http.exceptions import ResponseHandlingException

    return isinstance(exc, httpx.TransportError | ResponseHandlingException | ConnectionError | TimeoutError)


def to_app_error(exc: BaseException) -> AppError:
    if isinstance(exc, AppError):
        return exc
    if is_backend_unavailable(exc):
        return AppError(503, "qdrant_unavailable", "La base vectorielle Qdrant ne répond pas.")
    return AppError(500, "internal_error", "Erreur interne du serveur.")


def _clean_errors(errors: Any) -> list[dict[str, Any]]:
    out = []
    for err in errors:
        item = {k: err[k] for k in ("loc", "msg", "type") if k in err}
        item["loc"] = [str(x) for x in item.get("loc", [])]
        out.append(item)
    return out


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(error_body(exc.code, exc.message, exc.details), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            error_body("validation_error", "La requête est invalide.", _clean_errors(exc.errors())),
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return JSONResponse(error_body(code, str(exc.detail)), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        error = to_app_error(exc)
        if error.status_code >= 500:
            logger.exception("erreur non gérée", exc_info=exc)
        return JSONResponse(error_body(error.code, error.message), status_code=error.status_code)
