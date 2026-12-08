import requests
import json
import mimetypes
import structlog
from pathlib import Path
from typing import Any, Dict, Generator, Iterable, Optional, Union
from ..schemas.request import GatewayChatRequest
from ..schemas.response import GatewayResponse, GatewayStreamChunk, GatewayToolRiskWarning
from .realtime_client import GatewayRealtimeClient as PersistentGatewayRealtimeClient


logger = structlog.get_logger(__name__)

# Socket budgets are distinct from Agent task deadlines and Provider execution limits.
_CHAT_CONNECT_TIMEOUT_SECONDS = 5
_DIRECT_READ_TIMEOUT_SECONDS = 180
_STREAM_READ_TIMEOUT_SECONDS = 45  # Server heartbeat is sent every 15 seconds.
_METADATA_READ_TIMEOUT_SECONDS = 30
_MAX_SSE_LINE_BYTES = 1024 * 1024


class GatewayStreamError(requests.RequestException):
    """Sanitized public failure; never includes raw Provider data or signed URLs."""

    def __init__(self, error_code: str, *, retryable: bool = False, status_code: int | None = None):
        self.error_code = error_code
        self.retryable = retryable
        self.status_code = status_code
        super().__init__(f"Gateway stream failed: {error_code}")


def _bounded_sse_lines(response):
    """Stream finite lines without buffering an unbounded SSE event in Requests."""
    if not hasattr(response, "iter_content"):
        # Compatibility with the existing synthetic Response test doubles.
        for line in response.iter_lines():
            if len(line) > _MAX_SSE_LINE_BYTES:
                raise GatewayStreamError("SSE_FRAME_TOO_LARGE")
            yield line
        return
    pending = bytearray()
    for block in response.iter_content(chunk_size=4096):
        if not block:
            continue
        pieces = block.split(b"\n")
        for index, piece in enumerate(pieces):
            if len(pending) + len(piece) > _MAX_SSE_LINE_BYTES:
                raise GatewayStreamError("SSE_FRAME_TOO_LARGE")
            pending.extend(piece)
            if index < len(pieces) - 1:
                yield bytes(pending).rstrip(b"\r")
                pending.clear()
    if pending:
        yield bytes(pending).rstrip(b"\r")


_LEGACY_WAIT_REASONS = {
    "WAITING_FOR_CONNECTION": "CONNECTION",
    "WAITING_AGENT": "AGENT",
}


def normalize_waiting_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Accept legacy and canonical server payloads, expose one CL shape."""
    normalized = dict(payload)
    status = normalized.get("status") or normalized.get("state")
    legacy_reason = _LEGACY_WAIT_REASONS.get(status)
    if legacy_reason is not None:
        logger.info(
            "ae_r13_legacy_waiting_wire_consumed",
            legacy_status=status,
            normalized_wait_reason=legacy_reason,
        )
        normalized["status"] = "WAITING"
        normalized["wait_reason"] = legacy_reason
    elif status == "WAITING":
        if not normalized.get("wait_reason"):
            raise ValueError("Canonical WAITING payload requires wait_reason")
        normalized["status"] = "WAITING"
    return normalized

class GatewayLLMClient:
    def __init__(self, gateway_url: str, api_key: str = ""):
        self.base_url = gateway_url.rstrip('/')
        self.gateway_url = self.base_url + "/v1/chat/completions"

        self.access_token = api_key or None
        self.refresh_token_value = None

        self.headers = {
            "Content-Type": "application/json",
        }
        if self.access_token:
            self.headers["Authorization"] = f"Bearer {self.access_token}"

    def set_access_token(self, access_token: str) -> None:
        self.access_token = access_token
        self.headers["Authorization"] = f"Bearer {access_token}"

    def clear_access_token(self) -> None:
        self.access_token = None
        self.headers.pop("Authorization", None)

    def _request(
        self,
        method: str,
        path: str,
        *,
        authenticated: bool = True,
        **kwargs: Any,
    ) -> requests.Response:
        headers = self.headers.copy()
        if not authenticated:
            headers.pop("Authorization", None)
        request_headers = kwargs.pop("headers", None)
        if request_headers:
            headers.update(request_headers)
        if "files" in kwargs:
            headers.pop("Content-Type", None)
        # Only retry the explicitly read-only Session history surface.
        # Never replay ambiguous POST operations (including tool/Agent actions).
        kwargs.setdefault("timeout", (_CHAT_CONNECT_TIMEOUT_SECONDS, _METADATA_READ_TIMEOUT_SECONDS))
        retryable_history_get = (
            method.upper() == "GET"
            and (path == "/v1/sessions" or path.startswith("/v1/sessions/"))
        )
        for attempt in range(2 if retryable_history_get else 1):
            try:
                response = requests.request(
                    method,
                    f"{self.base_url}/{path.lstrip('/')}",
                    headers=headers,
                    **kwargs,
                )
                break
            except (requests.ConnectionError, requests.Timeout):
                if attempt or not retryable_history_get:
                    raise
        if response.status_code >= 400:
            if kwargs.get("stream"):
                response.close()
                raise requests.HTTPError(f"{response.status_code}: streaming request failed", response=response)
            try:
                body = response.json()
                detail = body.get("detail", body) if isinstance(body, dict) else body
            except ValueError:
                detail = response.text
            raise requests.HTTPError(
                f"{response.status_code}: {detail}",
                response=response,
            )
        return response

    def send_request(self, payload: GatewayChatRequest) -> Union[GatewayResponse, Dict[str, Any], Generator[Union[GatewayStreamChunk, Dict[str, Any]], None, None]]:
        # Chuyển Pydantic Model thành JSON Dict
        json_data = payload.model_dump(exclude_none=True)

        if payload.config.stream:
            return self._stream_response(json_data)

        # Task limits are not socket limits. Long-running Agent requests must
        # retain their existing budget rather than inheriting the DIRECT cap.
        read_budget = _DIRECT_READ_TIMEOUT_SECONDS
        if payload.agent_enabled:
            limits = payload.agent_limits
            proposed = (
                getattr(limits, "task_timeout_seconds", None)
                or getattr(limits, "timeout_seconds", None)
                or 600
            )
            read_budget = max(read_budget, proposed + 30)
        response = requests.post(
            self.gateway_url, headers=self.headers, json=json_data,
            timeout=(_CHAT_CONNECT_TIMEOUT_SECONDS, read_budget),
        )
        response.raise_for_status()
        if response.status_code == 202:
            body = response.json()
            return normalize_waiting_payload(body) if isinstance(body, dict) else body
        return GatewayResponse.model_validate(response.json())

    def _stream_response(self, json_data: dict) -> Generator[Union[GatewayStreamChunk, Dict[str, Any]], None, None]:
        with requests.post(
            self.gateway_url, headers=self.headers, json=json_data, stream=True,
            timeout=(_CHAT_CONNECT_TIMEOUT_SECONDS, _STREAM_READ_TIMEOUT_SECONDS),
        ) as response:
            response.raise_for_status()
            completed = False
            for raw_line in _bounded_sse_lines(response):
                if not raw_line or raw_line.startswith(b":"):
                    continue
                if not raw_line.startswith(b"data:"):
                    continue  # SSE event/id/retry metadata
                try:
                    data_str = raw_line[5:].strip().decode("utf-8")
                    if data_str == "[DONE]":
                        completed = True
                        break
                    chunk_dict = json.loads(data_str)
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise GatewayStreamError("SSE_INVALID_FRAME") from exc

                if not isinstance(chunk_dict, dict):
                    raise GatewayStreamError("SSE_INVALID_FRAME")
                if chunk_dict.get("object") == "agent_stream_event":
                    yield chunk_dict
                    continue
                if chunk_dict.get("object") == "tool_risk_warning":
                    try:
                        yield GatewayToolRiskWarning.model_validate(chunk_dict).model_dump()
                    except ValueError as exc:
                        raise GatewayStreamError("SSE_INVALID_CHUNK") from exc
                    continue
                status = chunk_dict.get("status")
                if status in {
                    "WAITING", "WAITING_FOR_CONNECTION", "WAITING_AGENT", "AGENT_FALLBACK",
                }:
                    yield normalize_waiting_payload(chunk_dict)
                    if status in {"WAITING", "WAITING_FOR_CONNECTION", "WAITING_AGENT"}:
                        # Canonical pending has no [DONE] and is not a successful turn.
                        return
                    continue
                if ("error" in chunk_dict or "error_code" in chunk_dict) and "choices" not in chunk_dict:
                    public_code = chunk_dict.get("error_code")
                    if not (
                        isinstance(public_code, str) and 1 <= len(public_code) <= 64
                        and public_code[0].isalpha()
                        and all(ch.isupper() or ch.isdigit() or ch == "_" for ch in public_code)
                    ):
                        public_code = "GATEWAY_STREAM_FAILED"
                    raise GatewayStreamError(
                        public_code,
                        retryable=chunk_dict.get("retryable") is True,
                        status_code=(
                            chunk_dict.get("status_code")
                            if type(chunk_dict.get("status_code")) is int
                            and 400 <= chunk_dict["status_code"] <= 599 else None
                        ),
                    )
                try:
                    yield GatewayStreamChunk.model_validate(chunk_dict)
                except ValueError as exc:
                    raise GatewayStreamError("SSE_INVALID_CHUNK") from exc

            if not completed:
                # A partial provider response or lost SSE socket cannot be
                # presented as successful, nor safely replayed as a new POST.
                raise GatewayStreamError("SSE_INCOMPLETE")

    def health(self) -> Dict[str, Any]:
        return self._request("GET", "/health").json()

    def readiness(self) -> Dict[str, Any]:
        return self._request("GET", "/ready").json()

    def stats(self) -> Dict[str, Any]:
        return self._request("GET", "/stats").json()

    def metrics(self) -> str:
        return self._request("GET", "/metrics").text

    def register(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request(
            "POST", "/v1/auth/register/initiate", authenticated=False, json=payload
        ).json()

    def verify_registration(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        response = self._request("POST", "/v1/auth/register/verify", json=payload).json()
        self.set_access_token(response["access_token"])
        self.refresh_token_value = response.get("refresh_token")
        return response

    def initiate_password_reset(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request(
            "POST", "/v1/auth/password-reset/initiate", authenticated=False, json=payload
        ).json()

    def confirm_password_reset(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request(
            "POST", "/v1/auth/password-reset/confirm", authenticated=False, json=payload
        ).json()

    def create_guest(self) -> Dict[str, Any]:
        response = self._request(
            "POST", "/v1/auth/guest", authenticated=False
        ).json()
        self.set_access_token(response["access_token"])
        self.refresh_token_value = None
        return response

    def current_session(self) -> Dict[str, Any]:
        return self._request("GET", "/v1/auth/session").json()

    def login(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        response = self._request(
            "POST",
            "/v1/auth/login",
            json=payload,
        ).json()

        self.set_access_token(response["access_token"])
        self.refresh_token_value = response.get("refresh_token")

        return response

    def refresh_token(self, refresh_token: str) -> Dict[str, Any]:
        response = self._request(
            "POST",
            "/v1/auth/refresh",
            authenticated=False,
            json={"refresh_token": refresh_token},
        ).json()

        self.set_access_token(response["access_token"])
        return response

    def logout(self, refresh_token: str) -> None:
        self._request(
            "POST",
            "/v1/auth/logout",
            authenticated=False,
            json={"refresh_token": refresh_token},
        )

    def oauth_redirect_url(self, provider: str) -> str:
        return f"{self.base_url}/v1/auth/oauth/login/{provider}"

    def oauth_login(self, provider: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", f"/v1/auth/oauth/{provider}", json=payload).json()

    def current_user(self) -> Dict[str, Any]:
        return self._request("GET", "/v1/auth/me").json()

    def create_api_key(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/auth/api-keys", json=payload).json()

    def list_api_keys(self) -> Any:
        return self._request("GET", "/v1/auth/api-keys").json()

    def revoke_api_key(self, key_id: str) -> None:
        self._request("DELETE", f"/v1/auth/api-keys/{key_id}")

    def embeddings(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/embeddings", json=payload).json()

    def list_models(self, provider_name: str) -> Any:
        return self._request("GET", "/v1/models/", params={"provider_name": provider_name}).json()

    def model_details(self, provider_name: str, model_id: str) -> Dict[str, Any]:
        return self._request(
            "GET",
            f"/v1/models/{model_id}",
            params={"provider_name": provider_name},
        ).json()

    def list_files(
        self,
        provider_name: str,
        page_size: Optional[int] = None,
        page_token: Optional[str] = None,
    ) -> Any:
        params = {"provider_name": provider_name}
        if page_size is not None:
            params["page_size"] = page_size
        if page_token is not None:
            params["page_token"] = page_token
        return self._request("GET", "/v1/files/", params=params).json()

    def upload_file(
        self,
        provider_name: str,
        file_path: Union[str, Path],
        display_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        path = Path(file_path)
        with path.open("rb") as file_handle:
            files = {"file": (path.name, file_handle, "application/octet-stream")}
            params = {"provider_name": provider_name}
            if display_name is not None:
                params["display_name"] = display_name
            return self._request("POST", "/v1/files/", params=params, files=files).json()

    def file_metadata(self, provider_name: str, file_id: str) -> Dict[str, Any]:
        return self._request(
            "GET",
            f"/v1/files/{file_id}",
            params={"provider_name": provider_name, "action": "metadata"},
        ).json()

    def download_file(self, provider_name: str, file_id: str) -> bytes:
        return self._request(
            "GET",
            f"/v1/files/{file_id}",
            params={"provider_name": provider_name, "action": "download"},
        ).content

    def delete_file(self, provider_name: str, file_id: str) -> None:
        self._request("DELETE", f"/v1/files/{file_id}", params={"provider_name": provider_name})

    def upload_asset(
        self,
        file_path: Union[str, Path],
        mime_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        path = Path(file_path)
        detected_mime = (
            mime_type
            or mimetypes.guess_type(path.name)[0]
            or "application/octet-stream"
        )
        with path.open("rb") as file_handle:
            files = {"file": (path.name, file_handle, detected_mime)}
            return self._request("POST", "/v1/assets", files=files).json()

    def list_assets(
        self,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> Any:
        params: Dict[str, Any] = {"offset": offset}
        if limit is not None:
            params["limit"] = limit
        return self._request("GET", "/v1/assets", params=params).json()

    def asset_metadata(self, asset_id: str) -> Dict[str, Any]:
        return self._request("GET", f"/v1/assets/{asset_id}").json()

    def asset_request_snapshot(self):
        """Pin the authenticated headers; do not share mutable login state."""
        import copy
        snapshot = copy.copy(self)
        snapshot.headers = self.headers.copy()
        if not snapshot.headers.get("Authorization"):
            raise PermissionError("Authenticated asset request required.")
        return snapshot

    def asset_content(
        self,
        asset_id: str,
        byte_range: Optional[str] = None,
        *,
        max_bytes: Optional[int] = None,
    ) -> bytes:
        headers = {"Range": byte_range} if byte_range else None
        path = f"/v1/assets/{asset_id}/content"
        if max_bytes is None:
            return self._request("GET", path, headers=headers).content
        if type(max_bytes) is not int or max_bytes <= 0:
            raise ValueError("Invalid asset content bound.")
        response = self._request("GET", path, headers=headers, stream=True)
        try:
            data = bytearray()
            length = response.headers.get("Content-Length")
            if length is not None and int(length) > max_bytes:
                raise ValueError("Asset body exceeds bounded content limit.")
            for chunk in response.iter_content(chunk_size=64*1024):
                if len(data) + len(chunk) > max_bytes:
                    raise ValueError("Asset body exceeds bounded content limit.")
                data.extend(chunk)
            return bytes(data)
        finally:
            response.close()

    def get_personal_agent_configuration(self, agent_id: str) -> Dict[str, Any]:
        from urllib.parse import quote
        if not isinstance(agent_id, str) or not agent_id or len(agent_id) > 255 or agent_id in (".", "..") or "/" in agent_id:
            raise ValueError("Invalid Agent identifier.")
        return self._request("GET", "/v1/agents/" + quote(agent_id, safe="") + "/configuration").json()

    def register_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/agents/", json=payload).json()

    def list_agents(self) -> Any:
        return self._request("GET", "/v1/agents/").json()

    def register_tool(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/tools/", json=payload).json()

    def list_tools(self) -> Any:
        return self._request("GET", "/v1/tools/").json()

    def register_capability_tool(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/capabilities/tools", json=payload).json()

    def register_skill(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/capabilities/skills", json=payload).json()

    def revoke_skill(self, capability_id: str) -> None:
        from urllib.parse import quote
        if not isinstance(capability_id, str) or not capability_id or capability_id in (".", "..") or "/" in capability_id:
            raise ValueError("Invalid Skill identifier.")
        self._request("DELETE", "/v1/capabilities/skills/" + quote(capability_id, safe=""))

    def register_capability_agent(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/capabilities/agents", json=payload).json()

    def list_capabilities(self, kind: Optional[str] = None) -> Any:
        params = {"kind": kind} if kind else None
        return self._request("GET", "/v1/capabilities/", params=params).json()

    def execute_capability(self, capability_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request(
            "POST",
            f"/v1/capabilities/{capability_id}/execute",
            json=payload,
        ).json()

    def get_sessions(self) -> Any:
        return self._request("GET", "/v1/sessions").json()

    def get_session(self, session_id: str) -> Dict[str, Any]:
        return self._request("GET", f"/v1/sessions/{session_id}").json()

    def get_session_messages(
        self, session_id: str, *, after_sequence: int | None = None, limit: int = 100
    ) -> list[dict]:
        """Read an Owner-authorized, bounded sequence window. Never retry POST."""
        if (not isinstance(session_id, str) or not session_id or
                len(session_id) > 256 or "/" in session_id or "?" in session_id):
            raise ValueError("Invalid session_id.")
        if (after_sequence is not None and
                (type(after_sequence) is not int or after_sequence < 0)):
            raise ValueError("Invalid history cursor.")
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("Invalid history limit.")
        params = {"limit": limit}
        if after_sequence is not None:
            params["after_sequence"] = after_sequence
        return self._request(
            "GET", f"/v1/sessions/{session_id}/messages", params=params
        ).json()

    @staticmethod
    def _memory_path(session_id: str, memory_id: str | None = None) -> str:
        import re
        if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", session_id):
            raise ValueError("Invalid Memory session identifier.")
        path = f"/v1/sessions/{session_id}/memory"
        if memory_id is not None:
            if not isinstance(memory_id, str) or not re.fullmatch(r"[0-9a-f]{64}", memory_id):
                raise ValueError("Invalid Memory identifier.")
            path += "/" + memory_id
        return path

    def list_session_memory(self, session_id: str, *, limit: int = 20, after_id: str | None = None):
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("Invalid Memory limit.")
        params = {"limit": limit}
        if after_id is not None:
            self._memory_path(session_id, after_id)
            params["after_id"] = after_id
        return self._request("GET", self._memory_path(session_id), params=params).json()

    def read_session_memory(self, session_id: str, memory_id: str):
        if memory_id is None:
            raise ValueError("Memory identifier required.")
        return self._request("GET", self._memory_path(session_id, memory_id)).json()

    def update_session_memory(self, session_id: str, memory_id: str,
                              expected_revision: int, action: str, content: str | None = None):
        if memory_id is None or type(expected_revision) is not int or not 0 <= expected_revision < 2147483647:
            raise ValueError("Invalid Memory update.")
        if action == "correct":
            if not isinstance(content, str) or not content.strip() or len(content.encode("utf-8")) > 262144:
                raise ValueError("Invalid Memory correction.")
        elif action != "revoke" or content is not None:
            raise ValueError("Invalid Memory operation.")
        return self._request("PATCH", self._memory_path(session_id, memory_id),
            json={"expected_revision": expected_revision, "action": action, "content": content}).json()

    def edit_session_message(self, session_id: str, message_id: str, content: Any) -> Dict[str, Any]:
        return self._request("PATCH", f"/v1/sessions/{session_id}/messages/{message_id}", json={"content": content}).json()

    def regenerate_session_response(self, session_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", f"/v1/sessions/{session_id}/regenerate", json=payload).json()

    def sync_registry(self, registry, agent: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        result = {"tools": [], "skills": [], "agent": None}
        for name, item in registry.tools.items():
            metadata = item.get("metadata", {})
            result["tools"].append(self.register_capability_tool({"name": name, "description": metadata.get("description", name), "parameters": metadata.get("parameters", {"type": "object"})}))
        for name in registry.skills:
            skill = registry.get_skill(name, load=True)
            result["skills"].append(self.register_skill({
                "name": name,
                "description": skill.get("description", name),
                "version": skill.get("version", "1.0"),
                "instruction": skill["content"],
                "metadata": {"base_risk": skill.get("base_risk", "MEDIUM")},
            }))
        if agent:
            result["agent"] = self.register_capability_agent(agent)
        return result

    def open_realtime_connection(self, connection_id: Optional[str] = None, session_id: Optional[str] = None):
        return PersistentGatewayRealtimeClient(self.base_url, self.headers, connection_id=connection_id, session_id=session_id)

    def create_agent_session(self, agent_ids: Iterable[str]) -> Dict[str, Any]:
        return self._request("POST", "/v1/multi-agent/sessions", json={"agent_ids": list(agent_ids)}).json()

    def add_agent_to_session(self, session_id: str, agent_id: str) -> Dict[str, Any]:
        return self._request(
            "POST",
            f"/v1/multi-agent/sessions/{session_id}/agents",
            json={"agent_id": agent_id},
        ).json()

    def list_agent_messages(self, session_id: str) -> Any:
        return self._request("GET", f"/v1/multi-agent/sessions/{session_id}/messages").json()

    def send_agent_message(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/multi-agent/messages", json=payload).json()

    def create_agent_task(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/multi-agent/tasks", json=payload).json()

    def list_agent_tasks(self):
        return self._request("GET", "/v1/multi-agent/tasks").json()

    def get_agent_task(self, task_id: str) -> Dict[str, Any]:
        return self._request("GET", f"/v1/multi-agent/tasks/{task_id}").json()

    def cancel_agent_task(self, task_id: str) -> Dict[str, Any]:
        return self._request("POST", f"/v1/multi-agent/tasks/{task_id}/cancel").json()

    def execute_agent_task(self, task_id: str) -> Dict[str, Any]:
        return self._request("POST", f"/v1/multi-agent/tasks/{task_id}/execute").json()

    def start_agent_task(self, task_id: str) -> Dict[str, Any]:
        return self._request("POST", f"/v1/multi-agent/tasks/{task_id}/start").json()

    def close_agent_session(self, session_id: str) -> Dict[str, Any]:
        return self._request("POST", f"/v1/multi-agent/sessions/{session_id}/close").json()

    def get_agent_execution(self, execution_id: str) -> Dict[str, Any]:
        return self._request("GET", f"/v1/multi-agent/executions/{execution_id}").json()

    def reload_routing(self) -> Dict[str, Any]:
        return self._request("POST", "/v1/admin/reload/routing").json()

    def circuit_breakers_status(self) -> Any:
        return self._request("GET", "/v1/admin/circuit-breakers/status").json()


# Backward-compatible import name without maintaining a second protocol stack.
GatewayRealtimeClient = PersistentGatewayRealtimeClient
