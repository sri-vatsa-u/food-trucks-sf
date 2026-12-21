"""Liveness and readiness probes, used by the hosting platform and load balancers."""

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from app.logging_config import request_id_var

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness probe")
def health() -> dict[str, str]:
    """Returns 200 whenever the process is up, even if no data has been loaded yet."""
    return {"status": "ok"}


@router.get(
    "/ready",
    summary="Readiness probe",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Catalog not loaded yet"}},
)
def ready(request: Request) -> JSONResponse:
    """Returns 200 only once the food truck catalog has been loaded at least once."""
    if request.app.state.readiness.is_ready:
        return JSONResponse({"status": "ready"})
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "error": {
                "code": "CATALOG_NOT_READY",
                "message": "The food truck catalog has not been loaded yet.",
                "request_id": request_id_var.get(),
            }
        },
    )
