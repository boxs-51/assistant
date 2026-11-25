# src/gateway/http/embeddings_router.py
import structlog
from typing import Any
from fastapi import APIRouter, Request, HTTPException, Depends
from fastapi.responses import JSONResponse

from .....domain.schemas.identity import Identity
from ...authentication.dependency import get_current_identity

from ...dependencies import get_event_bus, get_config
from .....infrastructure.config.core import ConfigSchema
from .....infrastructure.event_bus.bus import EventBus

from .provider_dispatch import dispatch_provider_event

router = APIRouter(prefix="/v1", tags=["LLM APIs"])
logger = structlog.get_logger(__name__)

@router.post("/embeddings")
async def embeddings_proxy(
    request: Request, 
    identity: Identity = Depends(get_current_identity),
    event_bus: EventBus = Depends(get_event_bus),
    config: ConfigSchema = Depends(get_config)
):
    """
    HTTP Transport Adapter cho Vector Embeddings.
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid request body.")

    response_data = await dispatch_provider_event(
        event_bus, operation="embeddings",
        payload={"request_body": body, "identity": identity.model_dump(mode="json")},
        timeout=config.provider.timeout, result_key="response",
        failure_message="Embeddings execution failed",
        timeout_message="Embeddings request timed out.",
    )
    return JSONResponse(content=response_data)
