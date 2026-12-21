"""One error format for every failure: `{"error": {"code", "message", "request_id"}}`.

Domain exceptions carry no HTTP knowledge; this module is the only place that maps them
to status codes, so the domain stays independent of the web framework.
"""

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.domain.errors import (
    CatalogNotReady,
    DomainError,
    InvalidCoordinates,
    InvalidLimit,
    InvalidRadius,
    TruckNotFound,
    UnknownCategory,
)
from app.logging_config import request_id_var

CATALOG_NOT_READY_RETRY_AFTER_S = 5

DOMAIN_ERRORS: dict[type[DomainError], tuple[int, str]] = {
    InvalidCoordinates: (status.HTTP_422_UNPROCESSABLE_CONTENT, "INVALID_COORDINATES"),
    InvalidRadius: (status.HTTP_422_UNPROCESSABLE_CONTENT, "INVALID_RADIUS"),
    InvalidLimit: (status.HTTP_422_UNPROCESSABLE_CONTENT, "INVALID_LIMIT"),
    UnknownCategory: (status.HTTP_422_UNPROCESSABLE_CONTENT, "UNKNOWN_CATEGORY"),
    TruckNotFound: (status.HTTP_404_NOT_FOUND, "TRUCK_NOT_FOUND"),
    CatalogNotReady: (status.HTTP_503_SERVICE_UNAVAILABLE, "CATALOG_NOT_READY"),
}

_HTTP_ERROR_CODES = {
    status.HTTP_404_NOT_FOUND: "NOT_FOUND",
    status.HTTP_405_METHOD_NOT_ALLOWED: "METHOD_NOT_ALLOWED",
}


def error_response(
    status_code: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "request_id": request_id_var.get()}},
        headers=headers,
    )


def catalog_not_ready_response() -> JSONResponse:
    status_code, code = DOMAIN_ERRORS[CatalogNotReady]
    return error_response(
        status_code,
        code,
        str(CatalogNotReady()),
        headers={"Retry-After": str(CATALOG_NOT_READY_RETRY_AFTER_S)},
    )


async def domain_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, CatalogNotReady):
        return catalog_not_ready_response()
    status_code, code = DOMAIN_ERRORS[type(exc)]
    return error_response(status_code, code, str(exc))


async def validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    problems = []
    for error in exc.errors():
        # Drop the leading "query"/"path" so the message names the parameter itself.
        field = ".".join(str(part) for part in error["loc"][1:]) or "request"
        problems.append(f"{field}: {error['msg']}")
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT, "VALIDATION_ERROR", "; ".join(problems)
    )


async def http_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = _HTTP_ERROR_CODES.get(exc.status_code, f"HTTP_{exc.status_code}")
    return error_response(exc.status_code, code, str(exc.detail), headers=exc.headers)


def register_error_handlers(app: FastAPI) -> None:
    for exc_type in DOMAIN_ERRORS:
        app.add_exception_handler(exc_type, domain_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
