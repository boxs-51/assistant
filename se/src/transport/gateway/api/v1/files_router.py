# src/gateway/http/files_router.py
import io
import structlog
from typing import Optional, Literal, Any
from fastapi import APIRouter, Depends, HTTPException, Request, Query, UploadFile, File
from fastapi.responses import StreamingResponse, Response

from ...authentication.dependency import get_current_identity
from .....domain.schemas.identity import Identity

from ...dependencies import get_event_bus, get_config
from .....infrastructure.config.core import ConfigSchema
from .....infrastructure.event_bus.bus import EventBus

from .provider_dispatch import dispatch_provider_event

router = APIRouter(prefix="/v1/files", tags=["Files"])
logger = structlog.get_logger(__name__)

async def _dispatch_file_event(event_bus: EventBus,config: ConfigSchema, payload: dict) -> Any:
    return await dispatch_provider_event(
        event_bus, operation="file", payload=payload,
        timeout=config.provider.timeout,
        failure_message="File operation failed.",
        timeout_message="File operation timed out.",
    )



@router.get("/")
async def list_files_proxy(
    request: Request,
    provider_name: str = Query(..., description="Tên nhà cung cấp"),
    page_size: Optional[int] = Query(None, alias="page_size"),
    page_token: Optional[str] = Query(None, alias="page_token"),
    identity: Identity = Depends(get_current_identity),
    event_bus: EventBus = Depends(get_event_bus),
    config: ConfigSchema = Depends(get_config)
):
    structlog.contextvars.bind_contextvars(provider_name=provider_name)
    return await _dispatch_file_event(event_bus, config, {
        "action": "list",
        "provider_name": provider_name,
        "page_size": page_size,
        "page_token": page_token
    })


@router.post("/")
async def upload_file_proxy(
    request: Request,
    provider_name: str = Query(..., description="Tên nhà cung cấp"),
    display_name: Optional[str] = Query(None, description="Tên hiển thị tùy chọn"),
    file: UploadFile = File(..., description="Tệp tin cần tải lên"),
    identity: Identity = Depends(get_current_identity),
    event_bus: EventBus = Depends(get_event_bus),
    config: ConfigSchema = Depends(get_config)
):
    structlog.contextvars.bind_contextvars(provider_name=provider_name)
    content = await file.read()
    return await _dispatch_file_event(event_bus, config, {
        "action": "upload",
        "provider_name": provider_name,
        "file_bytes": content,
        "file_size": file.size,
        "mime_type": file.content_type or "application/octet-stream",
        "display_name": display_name or file.filename
    })


@router.get("/{file_id:path}")
async def get_or_download_file_proxy(
    request: Request,
    file_id: str,
    provider_name: str = Query(..., description="Tên nhà cung cấp"),
    action: Literal["metadata", "download"] = Query("metadata", description="Hành động: lấy thông tin hoặc tải file"),
    identity: Identity = Depends(get_current_identity),
    event_bus: EventBus = Depends(get_event_bus),
    config: ConfigSchema = Depends(get_config)
):
    structlog.contextvars.bind_contextvars(file_id=file_id, provider_name=provider_name)
    
    if action == "metadata":
        return await _dispatch_file_event(event_bus, config, {
            "action": "get_metadata",
            "provider_name": provider_name,
            "file_id": file_id
        })
    else:
        file_res = await _dispatch_file_event(event_bus, config, {
            "action": "download",
            "provider_name": provider_name,
            "file_id": file_id
        })
        return StreamingResponse(
            io.BytesIO(file_res["bytes"]),
            media_type=file_res["mime_type"] or "application/octet-stream",
            headers={"Content-Disposition": f"attachment; filename={file_res['filename'] or 'file'}"}
        )


@router.delete("/{file_id:path}")
async def delete_file_proxy(
    request: Request,
    file_id: str,
    provider_name: str = Query(..., description="Tên nhà cung cấp"),
    identity: Identity = Depends(get_current_identity),
    event_bus: EventBus = Depends(get_event_bus),
    config: ConfigSchema = Depends(get_config)
):
    structlog.contextvars.bind_contextvars(file_id=file_id, provider_name=provider_name)
    success = await _dispatch_file_event(event_bus, config, {
        "action": "delete",
        "provider_name": provider_name,
        "file_id": file_id
    })
    if success:
        return Response(status_code=204)
    raise HTTPException(status_code=400, detail=f"Provider failed to delete file '{file_id}'.")