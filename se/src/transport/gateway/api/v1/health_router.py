import psutil
from fastapi import APIRouter, Depends, HTTPException, Response
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from sqlalchemy import text

from .....application.container import ApplicationContainer
from ...dependencies import get_container

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health_check():
    """Kubernetes liveness probe."""
    return {"status": "ok"}


@router.get("/ready")
async def readiness_check(
    container: ApplicationContainer = Depends(get_container),
):
    """Kubernetes readiness probe backed by the application dependency graph."""
    try:
        provider_runtime = container.provider_runtime
        if (
            provider_runtime is None
            or not provider_runtime.providers
            or getattr(provider_runtime, "chat_handler", None) is None
        ):
            raise RuntimeError("Provider chat runtime is not ready.")

        # A provider dictionary alone does not prove the durable session DB
        # can read or write. Use the existing UoW; never create a second engine.
        async with container.uow_factory() as uow:
            await uow.session.execute(text("SELECT 1 FROM sessions, messages LIMIT 1"))

        cache_driver = container.storage.get_cache_driver()
        if cache_driver:
            await cache_driver.ping()
    except Exception:
        # /ready is public. Never echo DSNs, SQL, provider keys, or cache URLs.
        raise HTTPException(
            status_code=503,
            detail="Service unavailable.",
        ) from None
    return {"status": "ready"}


@router.get("/metrics")
def get_metrics():
    """Prometheus metrics scraper."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@router.get("/stats")
async def get_stats(
    container: ApplicationContainer = Depends(get_container),
):
    process = psutil.Process()
    config = container.config
    return {
        "gateway_name": config.gateway.name,
        "gateway_version": config.gateway.version,
        "cpu_usage_percent": process.cpu_percent(interval=0.1),
        "memory_usage_mb": process.memory_info().rss / (1024 * 1024),
    }
