# src/gateway/http/models_router.py
import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from typing import Any

from ...authentication.dependency import get_current_identity
from .....domain.schemas.identity import Identity

from ...dependencies import get_event_bus, get_config
from .....infrastructure.config.core import ConfigSchema
from .....infrastructure.event_bus.bus import EventBus

from .provider_dispatch import dispatch_provider_event

router = APIRouter(prefix="/v1/models", tags=["Models"])
logger = structlog.get_logger(__name__)

async def _dispatch_model_event(event_bus: EventBus, config: ConfigSchema, payload: dict) -> Any:
    return await dispatch_provider_event(
        event_bus, operation="model", payload=payload,
        timeout=config.provider.timeout,
        failure_message="Model operation failed.",
        timeout_message="Model query timed out.",
    )



@router.get("/")
async def list_models_proxy(
    request: Request,
    provider_name: str,
    identity: Identity = Depends(get_current_identity),
    event_bus: EventBus = Depends(get_event_bus),
    config: ConfigSchema = Depends(get_config)
):
    structlog.contextvars.bind_contextvars(provider_name=provider_name)
    return await _dispatch_model_event(
        event_bus, config,
        {"provider_name": provider_name}
    )


@router.get("/{model_id:path}")
async def get_model_details_proxy(
    request: Request,
    model_id: str,
    provider_name: str = Query(..., description="Tên nhà cung cấp (e.g., gemini, openai)"),
    identity: Identity = Depends(get_current_identity),
    event_bus: EventBus = Depends(get_event_bus),
    config: ConfigSchema = Depends(get_config)
):
    structlog.contextvars.bind_contextvars(model_id=model_id, provider_name=provider_name)
    return await _dispatch_model_event(
        event_bus, config,
        {"provider_name": provider_name, "model_id": model_id}
    )