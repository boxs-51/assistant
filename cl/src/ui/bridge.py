import base64
import json
import uuid
import logging
import threading
import time
import requests
from ..core.gateway_client import GatewayLLMClient, GatewayStreamError
import webview
from .workspace import WorkspaceManager
from .session import SessionManager
from .hitl import HitlManager
from .encoder import FileEncoder
from ..schemas.message import GatewayMessage
from ..schemas.request import GatewayChatRequest, RequestConfig, MemorySelectionRef
from ..schemas.agent_execution import AgentExecutionLimits

logger = logging.getLogger(__name__)

MAX_CANONICAL_IN_MEMORY_CONTENT_BYTES = 32 * 1024 * 1024

class UIBridgeJSFacade:
    """Explicit least-privilege surface exposed to the privileged WebView."""

    def __init__(self, bridge):
        self._bridge = bridge

    def login(self, payload: dict): return self._bridge.login(payload)
    def register(self, payload: dict): return self._bridge.register(payload)
    def verify_registration(self, payload: dict): return self._bridge.verify_registration(payload)
    def initiate_password_reset(self, payload: dict): return self._bridge.initiate_password_reset(payload)
    def confirm_password_reset(self, payload: dict): return self._bridge.confirm_password_reset(payload)
    def logout(self): return self._bridge.logout()

    def get_app_snapshot(self): return self._bridge.get_app_snapshot()
    def set_chat_preferences(self, payload: dict): return self._bridge.set_chat_preferences(payload)
    def list_models(self, provider: str): return self._bridge.list_models(provider)
    def activate_skill(self, skill_name: str): return self._bridge.activate_skill(skill_name)
    def deactivate_skill(self, skill_name: str, revoke_publication: bool = False):
        return self._bridge.deactivate_skill(skill_name, revoke_publication)
    def execute_tool(self, tool_name: str = None, tool_arguments: dict = None):
        return self._bridge.execute_tool(tool_name, tool_arguments)
    def list_session_memory(self, session_id: str, limit=20, after_id=None, auth_generation=None):
        return self._bridge.list_session_memory(session_id, limit, after_id, auth_generation)
    def read_session_memory(self, session_id: str, memory_id: str, auth_generation=None):
        return self._bridge.read_session_memory(session_id, memory_id, auth_generation)
    def update_session_memory(self, session_id: str, memory_id: str, expected_revision: int,
                              action: str, content=None, auth_generation=None):
        return self._bridge.update_session_memory(session_id, memory_id, expected_revision, action, content, auth_generation)

    def get_personal_agent_configuration(self, agent_id: str, auth_generation=None):
        return self._bridge.get_personal_agent_configuration(agent_id, auth_generation)
    def save_agent(self, payload: dict, auth_generation=None):
        return self._bridge.save_agent(payload, auth_generation)
    def run_agent(self, payload: dict, auth_generation=None): return self._bridge.run_agent(payload, auth_generation)
    def list_agent_tasks(self, auth_generation=None): return self._bridge.list_agent_tasks(auth_generation)
    def get_agent_task_status(self, task_id: str, auth_generation=None): return self._bridge.get_agent_task_status(task_id, auth_generation)
    def cancel_agent_task(self, task_id: str, auth_generation=None): return self._bridge.cancel_agent_task(task_id, auth_generation)

    def read_asset_content(self, asset_id: str, byte_range: str = None, max_bytes: int = None, auth_generation=None):
        return self._bridge.read_asset_content(asset_id, byte_range, max_bytes, auth_generation)
    def submit_prompt(self, text: str, files: list = None, conversation_id: str = None):
        return self._bridge.submit_prompt(text, files, conversation_id)
    def get_sessions(self): return self._bridge.get_sessions()
    def get_session(self, session_id: str): return self._bridge.get_session(session_id)
    def prepare_files_async(self, files: list, request_ids: dict = None, auth_generation=None):
        return self._bridge.prepare_files_async(files, request_ids, auth_generation)
    def respond_approval(self, choice: bool, approval_id: str = None):
        return self._bridge.respond_approval(choice, approval_id)

    def get_workspace_info(self): return self._bridge.get_workspace_info()
    def get_workspace_files(self): return self._bridge.get_workspace_files()
    def create_file(self, target_path: str, name: str): return self._bridge.create_file(target_path, name)
    def create_folder(self, target_path: str, name: str): return self._bridge.create_folder(target_path, name)
    def paste_item(self, action: str, path: str, target_path: str = ""):
        return self._bridge.paste_item(action, path, target_path)
    def read_file_content(self, path: str): return self._bridge.read_file_content(path)
    def save_file_content(self, path: str, content: str): return self._bridge.save_file_content(path, content)
    def rename_file_content(self, old_path: str, new_name: str):
        return self._bridge.rename_file_content(old_path, new_name)
    def delete_file_content(self, path: str): return self._bridge.delete_file_content(path)
    def open_file_picker(self): return self._bridge.open_file_picker()


class UIBridge:
    def __init__(self, engine, hitl, client_runtime):
        self._engine = engine
        self._client_runtime = client_runtime
        self._window = None
        self._execution_local = threading.local()
        self._state_lock = threading.RLock()
        self._activity = []
        self._auth_generation = 0
        self._asset_auth_transition = False
        self._skill_action_lock = threading.RLock()
        self._chat_preferences = {
            "provider": "gemini",
            "model": "gemini-2.5-flash",
            "execution_mode": "ONLINE_AGENT",
            "agent_enabled": True,
            "agent_id": "agent-coordinator",
        }
        
        # Gắn kết các module
        raw_ws = getattr(engine, "workspace_dir", __import__("os").getcwd())
        self.workspace = WorkspaceManager(raw_ws)
        self.sessions = SessionManager()
        
        timeout = getattr(engine, "approval_timeout_seconds", 300.0)
        self.hitl = HitlManager(self._eval_js, self._execution_local, timeout)
        self.encoder = FileEncoder(self._eval_js)
        
        hitl.set_approval_callback(self.hitl.show_dialog)

    def login(self, payload: dict):
        with self._state_lock:
            if self._asset_auth_transition:
                return {"success": False, "error": "Authentication transition in progress."}
            self._asset_auth_transition = True
        try:
            data = self._client_runtime.login(payload)
            self._notify_identity_changed(authenticated=True)
            return {
                "success": True,
                "data": data,
            }
        except Exception as error:
            logger.exception("Login failed")
            return {
                "success": False,
                "error": str(error),
            }
        finally:
            with self._state_lock:
                self._asset_auth_transition = False

    def _auth_action(self, action, payload: dict):
        try:
            return {"success": True, "data": action(payload)}
        except Exception as error:
            logger.exception("Authentication action failed")
            return {"success": False, "error": str(error)}

    def register(self, payload: dict):
        return self._auth_action(self._client_runtime.register, payload)

    def verify_registration(self, payload: dict):
        return self._auth_action(self._client_runtime.verify_registration, payload)

    def initiate_password_reset(self, payload: dict):
        return self._auth_action(self._client_runtime.initiate_password_reset, payload)

    def confirm_password_reset(self, payload: dict):
        return self._auth_action(self._client_runtime.confirm_password_reset, payload)

    def logout(self):
        with self._state_lock:
            if self._asset_auth_transition:
                return {"success": False, "error": "Authentication transition in progress."}
            self._asset_auth_transition = True
        try:
            result = self._auth_action(lambda _payload: self._client_runtime.logout(), {})
            if result.get("success"):
                self._notify_identity_changed(authenticated=False)
            return result
        finally:
            with self._state_lock:
                self._asset_auth_transition = False

    def _record_activity(self, action: str, status: str, detail=None):
        item = {
            "id": uuid.uuid4().hex,
            "action": action,
            "status": status,
            "detail": detail,
            "created_at": time.time(),
        }
        with self._state_lock:
            self._activity.insert(0, item)
            del self._activity[100:]
        return item

    @staticmethod
    def _public_skill(skill: dict) -> dict:
        return {
            key: value for key, value in skill.items()
            if key not in {"path", "content", "mtime_ns"}
        }

    def get_app_snapshot(self):
        registry = self._engine.registry
        with self._state_lock:
            activity = list(self._activity)
            preferences = dict(self._chat_preferences)

        startup_error = None
        if not self._client_runtime.ready:
            try:
                self._client_runtime.start()
            except Exception as error:
                logger.exception("Gateway session initialization failed")
                startup_error = str(error)

        capabilities = []
        agents = []
        gateway_status = {
            "connected": self._client_runtime.ready,
            "owner_only": not getattr(self._client_runtime, "allow_guest", True),
            "auth_required": getattr(getattr(self._client_runtime, "state", None), "value", None) == "AUTH_REQUIRED",
            "principal_type": getattr(self._client_runtime, "principal_type", None),
            "user_id": getattr(self._client_runtime, "owner_id", None),
        }
        if startup_error:
            gateway_status["error"] = startup_error
        if self._client_runtime.ready:
            try:
                gateway_status["health"] = self._engine.gateway_client.health()
                capabilities = self._engine.gateway_client.list_capabilities()
                agents = self._engine.gateway_client.list_agents()
            except Exception as error:
                gateway_status["error"] = str(error)

        local_tools = []
        for name, item in registry.tools.items():
            metadata = item.get("metadata", {}) if isinstance(item, dict) else {}
            local_tools.append({
                "name": name,
                "description": metadata.get("description", name),
                "parameters": metadata.get("parameters", metadata.get("input_schema", {"type": "object"})),
                "base_risk": metadata.get("base_risk", "MEDIUM"),
                "source": "MCP" if item.get("is_mcp") else "LOCAL",
            })

        return {
            "gateway": gateway_status,
            "preferences": preferences,
            "skills": [self._public_skill(item) for item in registry.skills.values()],
            "tools": local_tools,
            "capabilities": capabilities,
            "support_catalog": {
                kind.lower() + "s": [
                    item for item in capabilities if item.get("kind") == kind
                ]
                for kind in ("TOOL", "SKILL", "AGENT")
            },
            "agents": agents,
            "activity": activity,
        }

    def set_chat_preferences(self, payload: dict):
        provider = str(payload.get("provider") or "").strip()
        model = str(payload.get("model") or "").strip()
        if not provider or not model:
            return {"success": False, "error": "Provider và model không được để trống."}
        execution_mode = str(
            payload.get("execution_mode")
            or self._chat_preferences.get("execution_mode")
            or "ONLINE_AGENT"
        ).upper()
        if execution_mode not in {"ONLINE_AGENT", "LOCAL_OFFLINE"}:
            return {"success": False, "error": "execution_mode khong hop le."}
        agent_enabled = payload.get(
            "agent_enabled", self._chat_preferences.get("agent_enabled", True)
        )
        if not isinstance(agent_enabled, bool):
            return {"success": False, "error": "agent_enabled phai la boolean."}
        raw_agent_id = payload.get(
            "agent_id", self._chat_preferences.get("agent_id")
        )
        if raw_agent_id is not None and not isinstance(raw_agent_id, str):
            return {"success": False, "error": "agent_id phai la chuoi hoac null."}
        agent_id = (raw_agent_id or "").strip() or None
        requested_limits = payload.get(
            "agent_limits", self._chat_preferences.get("agent_limits")
        )
        if requested_limits is not None:
            try:
                agent_limits = AgentExecutionLimits.model_validate(requested_limits).model_dump()
            except (TypeError, ValueError):
                return {"success": False, "error": "agent_limits khong hop le."}
        else:
            agent_limits = None
        with self._state_lock:
            self._chat_preferences = {
                "provider": provider,
                "model": model,
                "execution_mode": execution_mode,
                "agent_enabled": agent_enabled,
                "agent_id": agent_id,
                "agent_limits": agent_limits,
            }
        return {"success": True, "data": dict(self._chat_preferences)}

    def list_models(self, provider: str):
        try:
            return {"success": True, "data": self._engine.gateway_client.list_models(provider)}
        except Exception as error:
            return {"success": False, "error": str(error)}

    def activate_skill(self, skill_name: str):
        registry = self._engine.registry
        with self._skill_action_lock:
            was_loaded = bool(registry.skills.get(skill_name, {}).get("loaded"))
            try:
                scope = self._asset_scope()
                skill = registry.activate_skill(skill_name)
                with self._state_lock:
                    if not self._asset_scope_current(scope):
                        raise PermissionError("Skill identity changed.")
                registered = scope[2].register_skill({
                    "name": skill["name"],
                    "description": skill.get("description", skill["name"]),
                    "version": skill.get("version", "1.0"),
                    "instruction": skill["content"],
                    "metadata": {"base_risk": skill.get("base_risk", "MEDIUM")},
                })
                with self._state_lock:
                    if not self._asset_scope_current(scope):
                        raise PermissionError("Skill identity changed.")
                    self._record_activity("skill.activate", "success", skill_name)
                    return {"success": True, "data": {
                        "skill": self._public_skill(skill), "registration": registered}}
            except Exception:
                if not was_loaded and registry.skills.get(skill_name, {}).get("loaded"):
                    try:
                        registry.deactivate_skill(skill_name)
                    except Exception:
                        return {"success": False, "error": "Skill publication failed; local rollback failed."}
                # An ambiguous POST may have committed remotely. Do not auto-replay.
                return {"success": False, "error": "Skill publication not confirmed. Refresh Server state."}

    def deactivate_skill(self, skill_name: str, revoke_publication: bool = False):
        if type(revoke_publication) is not bool:
            return {"success": False, "error": "Explicit revoke confirmation must be boolean."}
        registry = self._engine.registry
        with self._skill_action_lock:
            try:
                scope = self._asset_scope()
                gateway = scope[2]
                matches = [item for item in gateway.list_capabilities("SKILL")
                           if item.get("capability_id") == skill_name]
                if len(matches) > 1:
                    raise ValueError("Ambiguous Skill publication.")
                if matches:
                    definition = matches[0].get("definition") or {}
                    metadata = definition.get("metadata") or {}
                    if (definition.get("source") != "HTTP_CALLER"
                        or metadata.get("provenance") != "HTTP_CALLER"
                        or metadata.get("server_managed") is not False):
                        return {"success": False, "error": "Server-managed Skill cannot be revoked here."}
                    if not revoke_publication:
                        return {"success": False, "error": "Published Skill requires explicit permanent revoke confirmation."}
                    with self._state_lock:
                        if not self._asset_scope_current(scope):
                            raise PermissionError("Skill identity changed.")
                    gateway.revoke_skill(skill_name)
                elif revoke_publication:
                    return {"success": False, "error": "No visible caller publication to revoke."}
                with self._state_lock:
                    if not self._asset_scope_current(scope):
                        raise PermissionError("Skill identity changed.")
                    local = registry.skills.get(skill_name)
                    unloaded = not local or not local.get("loaded") or registry.deactivate_skill(skill_name)
                    self._record_activity("skill.deactivate", "success" if unloaded else "error", skill_name)
                    return {"success": bool(unloaded), "data": {
                        "name": skill_name, "loaded": False, "publication_revoked": bool(matches)}}
            except Exception:
                return {"success": False, "error": "Skill state not confirmed. Refresh Server state."}

    def execute_tool(self, tool_name: str = None, tool_arguments: dict = None):
        if not isinstance(tool_name, str) or not tool_name.strip():
            return {"success": False, "error": "Tool name is required."}
        tool_name = tool_name.strip()
        tool_arguments = tool_arguments or {}
        if not isinstance(tool_arguments, dict):
            return {"success": False, "error": "Tool arguments phải là object."}
        try:
            local = self._engine.registry.get_tool(tool_name)
            metadata = local.get("metadata", {}) if isinstance(local, dict) else {}
            risk_level = str(metadata.get("base_risk", "HIGH")).upper()
            approved = self._engine.hitl.request_approval(
                tool_name,
                tool_arguments,
                risk_level,
                "Thực thi Tool trực tiếp từ giao diện.",
            )
            if not approved:
                raise PermissionError("Tool execution was not approved.")
            result = self._engine.gateway_client.execute_capability(
                tool_name,
                {"arguments": tool_arguments},
            )
            self._record_activity("tool.execute", "success", tool_name)
            return {"success": True, "data": result}
        except Exception as error:
            self._record_activity("tool.execute", "error", str(error))
            return {"success": False, "error": str(error)}

    @staticmethod
    def _validate_memory_read(result, session_id, memory_id, limit):
        items = result if memory_id is None else [result]
        if not isinstance(items, list) or len(items) > (limit if memory_id is None else 1):
            raise ValueError("Invalid Memory response.")
        fields = {"memory_id", "memory_scope", "created_at", "content_digest",
                  "canonical_bytes", "source_ref", "original_content_digest",
                  "revision", "state", "updated_at"}
        for item in items:
            if (not isinstance(item, dict)
                    or not isinstance(item.get("source_ref"), dict)
                    or item["source_ref"].get("session_id") != session_id
                    or type(item.get("revision")) is not int or item["revision"] < 0
                    or item.get("state") not in ("ORIGINAL", "CORRECTED")
                    or set(item) - (fields if memory_id is None else fields | {"content"})
                    or (memory_id is not None and (item.get("memory_id") != memory_id
                        or "content" not in item))):
                raise ValueError("Memory response scope mismatch.")
            GatewayLLMClient._memory_path(session_id, item["memory_id"])

    def _memory_action(self, session_id, memory_id, auth_generation, *, limit=20, after_id=None, update=None):
        try:
            if type(auth_generation) is not int:
                raise PermissionError("Memory requires an authenticated view generation.")
            scope = self._asset_scope(auth_generation)
            gateway = scope[2]
            if update is not None:
                revision, action, content = update
                result = gateway.update_session_memory(session_id, memory_id, revision, action, content)
            elif memory_id is None:
                result = gateway.list_session_memory(session_id, limit=limit, after_id=after_id)
            else:
                result = gateway.read_session_memory(session_id, memory_id)
            with self._state_lock:
                if not self._asset_scope_current(scope):
                    raise PermissionError("Memory identity changed.")
                if update is not None:
                    if (not isinstance(result, dict) or result.get("memory_id") != memory_id
                            or type(result.get("revision")) is not int or result["revision"] != revision + 1
                            or result.get("state") != ("CORRECTED" if action == "correct" else "REVOKED")
                            or set(result) - {"memory_id", "revision", "state", "updated_at"}):
                        raise ValueError("Memory update response mismatch.")
                else:
                    self._validate_memory_read(result, session_id, memory_id, limit)
                return {"success": True, "data": result, "auth_generation": scope[0]}
        except Exception:
            return {"success": False, "error": "Memory state not confirmed. Reload Memory before trying again."}

    def list_session_memory(self, session_id: str, limit=20, after_id=None, auth_generation=None):
        return self._memory_action(session_id, None, auth_generation, limit=limit, after_id=after_id)

    def read_session_memory(self, session_id: str, memory_id: str, auth_generation=None):
        return self._memory_action(session_id, memory_id, auth_generation)

    def update_session_memory(self, session_id: str, memory_id: str, expected_revision: int,
                              action: str, content=None, auth_generation=None):
        return self._memory_action(session_id, memory_id, auth_generation, update=(expected_revision, action, content))

    def get_personal_agent_configuration(self, agent_id: str, auth_generation=None):
        try:
            scope = self._asset_scope(auth_generation)
            result = scope[2].get_personal_agent_configuration(agent_id)
            with self._state_lock:
                if not self._asset_scope_current(scope):
                    raise PermissionError("Agent identity changed.")
                if (not isinstance(result, dict) or not isinstance(result.get("definition"), dict)
                        or result["definition"].get("name") != agent_id):
                    raise ValueError("Agent configuration identity mismatch.")
                return {"success": True, "data": result, "auth_generation": scope[0]}
        except Exception:
            return {"success": False, "error": "Owner Agent configuration unavailable."}

    def save_agent(self, payload: dict, auth_generation=None):
        try:
            scope = self._asset_scope(auth_generation)
            result = scope[2].register_capability_agent(payload)
            with self._state_lock:
                if not self._asset_scope_current(scope):
                    raise PermissionError("Agent identity changed.")
                self._record_activity("agent.save", "success", payload.get("name"))
                return {"success": True, "data": result, "auth_generation": scope[0]}
        except Exception:
            return {"success": False, "error": "Agent save not confirmed. Refresh Server state; use a new ID for a changed definition."}

    def run_agent(self, payload: dict, auth_generation=None):
        try:
            scope = self._asset_scope(auth_generation)
            gateway = scope[2]
            agent_id = str(payload.get("agent_id") or "").strip()
            prompt = str(payload.get("prompt") or "").strip()
            if not agent_id or not prompt:
                raise ValueError("Agent and prompt are required.")
            with self._state_lock:
                if not self._asset_scope_current(scope):
                    raise PermissionError("Agent identity changed.")
                model = self._chat_preferences["model"]
                connection_id = getattr(self._client_runtime, "connection_id", None)
            session = gateway.create_agent_session([agent_id])
            with self._state_lock:
                if not self._asset_scope_current(scope):
                    raise PermissionError("Agent identity changed.")
            task_payload = {"session_id": session["session_id"],
                            "assigned_agent_id": agent_id,
                            "input": {"prompt": prompt, "model": model}}
            if connection_id:
                task_payload["connection_id"] = connection_id
            task = gateway.create_agent_task(task_payload)
            with self._state_lock:
                if not self._asset_scope_current(scope):
                    raise PermissionError("Agent identity changed.")
            started = gateway.start_agent_task(task["task_id"])
            with self._state_lock:
                if not self._asset_scope_current(scope):
                    raise PermissionError("Agent identity changed.")
                if started.get("task_id") != task["task_id"]:
                    raise ValueError("Task response identity mismatch.")
                self._record_activity("agent.run", "running", agent_id)
                return {"success": True, "data": {"session": session, "task": started},
                        "auth_generation": scope[0]}
        except Exception:
            return {"success": False, "error": "Task start not confirmed. Check Server state before retrying."}

    def list_agent_tasks(self, auth_generation=None):
        try:
            scope = self._asset_scope(auth_generation)
            result = scope[2].list_agent_tasks()
            fields = {"task_id", "session_id", "assigned_agent_id", "status", "updated_at"}
            if not isinstance(result, list) or len(result) > 50:
                raise ValueError("Invalid Task history.")
            seen = set()
            for item in result:
                if (not isinstance(item, dict) or set(item) != fields
                        or any(not isinstance(item[key], str) or not item[key]
                               for key in fields)
                        or item["task_id"] in seen):
                    raise ValueError("Invalid Task history.")
                seen.add(item["task_id"])
            with self._state_lock:
                if not self._asset_scope_current(scope):
                    raise PermissionError("Task identity changed.")
                return {"success": True, "data": result, "auth_generation": scope[0]}
        except Exception:
            return {"success": False, "error": "Owner Task history unavailable."}

    def _agent_task_action(self, task_id, auth_generation, *, cancel=False):
        try:
            scope = self._asset_scope(auth_generation)
            gateway = scope[2]
            action = gateway.cancel_agent_task if cancel else gateway.get_agent_task
            task = action(task_id)
            with self._state_lock:
                if not self._asset_scope_current(scope) or task.get("task_id") != task_id:
                    raise PermissionError("Task identity changed.")
                if cancel:
                    self._record_activity("agent.cancel", "success", task_id)
                return {"success": True, "data": task, "auth_generation": scope[0]}
        except Exception:
            return {"success": False, "error": "Task state not confirmed. Refresh Server state."}

    def get_agent_task_status(self, task_id: str, auth_generation=None):
        return self._agent_task_action(task_id, auth_generation)

    def cancel_agent_task(self, task_id: str, auth_generation=None):
        return self._agent_task_action(task_id, auth_generation, cancel=True)

    def set_window(self, window: webview.Window):
        self._window = window

    def _eval_js(self, js_code: str):
        if not self._window:
            return False
        try:
            return self._window.evaluate_js(js_code)
        except Exception as error:
            logger.warning("Lỗi JS: %s", error)
            return False

    def _notify_identity_changed(self, authenticated: bool):
        with self._state_lock:
            self._auth_generation += 1
            generation = self._auth_generation
            self.sessions = SessionManager()
        payload = {
            "generation": generation,
            "authenticated": bool(authenticated),
        }
        self._eval_js(
            "window.onConversationIdentityChanged && window.onConversationIdentityChanged("
            + json.dumps(payload, ensure_ascii=False)
            + ")"
        )

    def _emit_conversation_execution_state(
        self,
        conversation_id: str,
        execution_id: str,
        state: str,
        auth_generation: int,
    ):
        payload = {
            "conversation_id": conversation_id,
            "execution_id": execution_id,
            "state": state,
            "auth_generation": auth_generation,
        }
        self._eval_js(
            "window.onConversationExecutionState && window.onConversationExecutionState("
            + json.dumps(payload, ensure_ascii=False)
            + ")"
        )

    def render_block(
        self,
        role="assistant",
        btype=None,
        data=None,
        conversation_id: str = None,
        execution_id: str = None,
        auth_generation: int = None,
        **kwargs,
    ):
        payload = {"role": role, "data": data, **kwargs}
        if btype:
            payload["type"] = btype
        if conversation_id:
            payload["conversation_id"] = conversation_id
        if execution_id:
            payload["execution_id"] = execution_id
        if auth_generation is not None:
            payload["auth_generation"] = auth_generation

        encoded = json.dumps(payload, ensure_ascii=False)
        if conversation_id:
            self._eval_js(
                "window.onConversationBlock && window.onConversationBlock("
                + encoded
                + ")"
            )
        else:
            self._eval_js(f"window.renderBlock && window.renderBlock({encoded})")

    @staticmethod
    def _canonical_attachment_from_descriptor(descriptor: dict) -> dict:
        asset_id = str(descriptor.get("asset_id") or "").strip()
        if not asset_id:
            raise ValueError("Canonical asset upload did not return asset_id.")
        if str(descriptor.get("state") or "").upper() != "READY":
            raise ValueError("Canonical asset upload did not reach READY state.")
        return {
            "asset_id": asset_id,
            "source": "asset",
            "uri": f"asset://{asset_id}",
            "filename": descriptor.get("filename"),
            "mime_type": descriptor.get("mime_type") or "application/octet-stream",
            "size": descriptor.get("size_bytes"),
        }

    @classmethod
    def _online_message_content(cls, text: str, files: list | None):
        attachments = files or []
        if not attachments:
            return text

        parts = []
        if text:
            parts.append({"type": "text", "text": text})

        for item in attachments:
            if not isinstance(item, dict):
                raise ValueError("ONLINE attachment payload must be canonical asset metadata.")
            asset_id = str(item.get("asset_id") or "").strip()
            if not asset_id or item.get("source") != "asset":
                raise ValueError(
                    "ONLINE attachments must be READY canonical assets; re-attach failed or legacy files."
                )
            if any(item.get(field) not in (None, "") for field in (
                "base64_data", "b64_data", "bytes_data", "provider_file_id", "path"
            )):
                raise ValueError(
                    "ONLINE canonical attachments cannot carry local/base64/provider identity."
                )

            attachment = {
                "asset_id": asset_id,
                "source": "asset",
                "uri": f"asset://{asset_id}",
                "filename": item.get("filename"),
                "mime_type": item.get("mime_type") or "application/octet-stream",
                "size": item.get("size"),
            }
            mime_type = attachment["mime_type"]
            if mime_type.startswith("image/"):
                parts.append({
                    "type": "image",
                    "data": {"attachment": attachment, "detail": "auto"},
                })
            elif mime_type.startswith("audio/"):
                parts.append({"type": "audio", "data": {"attachment": attachment}})
            elif mime_type.startswith("video/"):
                parts.append({"type": "video", "data": {"attachment": attachment}})
            else:
                parts.append({"type": "file", "data": {"attachment": attachment}})
        return parts

    def _asset_scope(self, expected_generation=None):
        with self._state_lock:
            if (self._asset_auth_transition or not self._client_runtime.ready
                or (expected_generation is not None and
                    (type(expected_generation) is not int or expected_generation != self._auth_generation))):
                raise PermissionError("Gateway authentication is not ready or identity changed.")
            gateway = self._engine.gateway_client
            snapshot = gateway.asset_request_snapshot() if isinstance(gateway, GatewayLLMClient) else gateway
            return self._auth_generation, gateway, snapshot

    def _asset_scope_current(self, scope):
        generation, gateway, snapshot = scope
        return (
            not self._asset_auth_transition and self._client_runtime.ready
            and generation == self._auth_generation
            and gateway is self._engine.gateway_client
            and (not isinstance(gateway, GatewayLLMClient)
                 or gateway.headers.get("Authorization") == snapshot.headers.get("Authorization"))
        )

    def _emit_asset_event(self, scope, name, payload, request_id=None):
        with self._state_lock:
            if not self._asset_scope_current(scope):
                return
            payload["auth_generation"] = scope[0]
            if request_id is not None:
                payload["request_id"] = request_id
            self._eval_js("window." + name + " && window." + name + "("
                          + json.dumps(payload, ensure_ascii=False) + ")")

    def _upload_asset_worker(self, file_path: str, scope=None, request_id=None):
        try:
            scope = scope if scope is not None else self._asset_scope()
            with self._state_lock:
                if not self._asset_scope_current(scope):
                    return
            self._emit_asset_event(scope, "onFilePrepareProgress",
                                   {"path": file_path, "progress": 5}, request_id)
            descriptor = scope[2].upload_asset(file_path)
            attachment = self._canonical_attachment_from_descriptor(descriptor)
            self._emit_asset_event(scope, "onFilePrepareComplete",
                                   {"path": file_path, "payload": attachment}, request_id)
        except Exception as error:
            if scope is not None:
                self._emit_asset_event(scope, "onFilePrepareError",
                                       {"path": file_path, "error": "Canonical asset upload failed."}, request_id)

    def prepare_files_async(self, files: list, request_ids: dict = None, auth_generation=None):
        if not files:
            return None
        with self._state_lock:
            execution_mode = self._chat_preferences.get("execution_mode")
            generation = self._auth_generation
            if auth_generation is not None and (type(auth_generation) is not int or auth_generation != generation):
                return None
            if execution_mode == "LOCAL_OFFLINE":
                if request_ids is None:
                    return self.encoder.encode_async(files)
                def emit_offline(js_code):
                    with self._state_lock:
                        if generation == self._auth_generation and not self._asset_auth_transition:
                            self._eval_js(js_code)
                return self.encoder.encode_async(files, request_ids, generation, emit_offline)
            try:
                scope = self._asset_scope()
            except PermissionError:
                for file_path in files:
                    payload = {"path": file_path, "error": "Gateway authentication is not ready.",
                               "auth_generation": generation, "request_id": (request_ids or {}).get(file_path)}
                    self._eval_js("window.onFilePrepareError && window.onFilePrepareError("
                                  + json.dumps(payload, ensure_ascii=False) + ")")
                return None
        for file_path in files:
            threading.Thread(target=self._upload_asset_worker,
                             args=(file_path, scope, (request_ids or {}).get(file_path)),
                             daemon=True).start()
        return None

    def read_asset_content(self, asset_id: str, byte_range: str = None, max_bytes: int = None, auth_generation=None):
        import re
        try:
            scope = self._asset_scope(auth_generation)
            if not isinstance(asset_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,255}", asset_id):
                raise ValueError("Invalid canonical asset identity.")
            bound = MAX_CANONICAL_IN_MEMORY_CONTENT_BYTES if max_bytes is None else max_bytes
            if type(bound) is not int or bound <= 0:
                raise ValueError("Canonical asset content bound must be positive.")
            bound = min(bound, MAX_CANONICAL_IN_MEMORY_CONTENT_BYTES)
            gateway = scope[2]
            metadata = gateway.asset_metadata(asset_id)
            if metadata.get("asset_id") != asset_id or metadata.get("state") != "READY":
                raise ValueError("Canonical asset metadata mismatch.")
            size = metadata.get("size_bytes")
            if type(size) is not int or size < 0:
                raise ValueError("Canonical asset size metadata is invalid.")
            expected = size
            if byte_range is not None:
                match = re.fullmatch(r"bytes=([0-9]{1,19})-([0-9]{0,19})", byte_range)
                if not match or size == 0:
                    raise ValueError("Invalid canonical asset range.")
                start = int(match[1])
                end = min(int(match[2]), size - 1) if match[2] else size - 1
                if not 0 <= start <= end:
                    raise ValueError("Invalid canonical asset range.")
                expected = end - start + 1
            if expected > bound:
                raise ValueError(f"Canonical asset exceeds the bounded in-memory content limit ({expected} > {bound} bytes).")
            with self._state_lock:
                if not self._asset_scope_current(scope):
                    raise PermissionError("Asset identity changed.")
            kwargs = {"byte_range": byte_range}
            if isinstance(gateway, GatewayLLMClient):
                kwargs["max_bytes"] = bound
            content = gateway.asset_content(asset_id, **kwargs)
            if len(content) != expected or len(content) > bound:
                raise ValueError("Canonical asset content size mismatch.")
            encoded = base64.b64encode(content).decode("ascii")
            with self._state_lock:
                if not self._asset_scope_current(scope):
                    raise PermissionError("Asset identity changed.")
                return {"success": True, "auth_generation": scope[0], "data": {
                    "asset_id": asset_id,
                    "filename": metadata.get("filename"),
                    "mime_type": metadata.get("mime_type") or "application/octet-stream",
                    "base64_data": encoded,
                }}
        except (PermissionError, ValueError) as error:
            return {"success": False, "error": str(error)}
        except Exception:
            return {"success": False, "error": "Canonical asset content read failed."}

    def submit_prompt(self, text: str, files: list = None, conversation_id: str = None, *, memory_selection=None):
        requested_cid = str(conversation_id).strip() if conversation_id else None

        if not self._client_runtime.ready:
            self.render_block(
                role="system",
                text="Vui lòng đăng nhập trước khi sử dụng Gateway.",
                conversation_id=requested_cid,
            )
            return {"success": False, "error": "Gateway client is not ready."}

        selected_refs = None
        selected_scope = None
        selected_preferences = None
        with self._state_lock:
            auth_generation = self._auth_generation
            session_manager = self.sessions
            if memory_selection is not None:
                try:
                    if (not isinstance(memory_selection, dict)
                            or set(memory_selection) != {"session_id", "auth_generation", "refs"}
                            or not requested_cid or memory_selection["session_id"] != requested_cid
                            or type(memory_selection["auth_generation"]) is not int
                            or getattr(self._client_runtime, "principal_type", None) != "user"
                            or not isinstance(text, str) or not text.strip()
                            or text.lstrip().startswith("/") or files):
                        raise ValueError("Invalid selected Memory turn.")
                    refs = memory_selection["refs"]
                    if not isinstance(refs, list) or not 1 <= len(refs) <= 4:
                        raise ValueError("Invalid selected Memory count.")
                    selected_refs = [MemorySelectionRef.model_validate(ref) for ref in refs]
                    if len({ref.memory_id for ref in selected_refs}) != len(selected_refs):
                        raise ValueError("Duplicate selected Memory.")
                    selected_preferences = dict(self._chat_preferences)
                    if (selected_preferences.get("execution_mode") != "ONLINE_AGENT"
                            or selected_preferences.get("agent_enabled")):
                        raise PermissionError("Selected Memory requires DIRECT mode.")
                    selected_scope = self._asset_scope(memory_selection["auth_generation"])
                    if not isinstance(selected_scope[1], GatewayLLMClient):
                        raise PermissionError("Selected Memory requires authenticated Gateway.")
                except Exception:
                    return {"success": False, "error_code": "MEMORY_SELECTION_NOT_ACCEPTED",
                            "error": "Memory selection unavailable. Select again for a text-only DIRECT turn."}
        cid, session, lock = session_manager.get_or_create(conversation_id)
        execution_id = uuid.uuid4().hex

        def _scoped_render(*args, **kwargs):
            kwargs.pop("conversation_id", None)
            kwargs.pop("execution_id", None)
            return self.render_block(
                *args,
                conversation_id=cid,
                execution_id=execution_id,
                auth_generation=auth_generation,
                **kwargs,
            )

        def _worker():
            acquired = False
            execution_started = False
            terminal_state = "TERMINAL"
            try:
                lock.acquire()
                acquired = True

                with self._state_lock:
                    if auth_generation != self._auth_generation:
                        return

                execution_started = True
                self._execution_local.execution_id = execution_id
                self._emit_conversation_execution_state(
                    cid,
                    execution_id,
                    "BUSY",
                    auth_generation,
                )

                if text and text.startswith("/"):
                    res = self._engine.registry.execute_slash_command(text)
                    _scoped_render(role="system", text=str(res))
                    return

                logger.info("thong tin cua file", files=files)
                _scoped_render(role="user", data={"text": text, "files": files or []})

                with self._state_lock:
                    preferences = dict(self._chat_preferences)
                    if selected_scope is not None and (
                        not self._asset_scope_current(selected_scope)
                        or preferences != selected_preferences
                    ):
                        raise PermissionError("Selected Memory identity or preferences changed.")
                if preferences.get("execution_mode") == "LOCAL_OFFLINE":
                    self._engine.run_agent_session(
                        session=session,
                        user_input=text,
                        attached_files=files or [],
                        render_cb=_scoped_render,
                        enable_stream=True,
                        provider_name=preferences["provider"],
                        model_name=preferences["model"],
                    )
                else:
                    message_content = self._online_message_content(text, files)
                    # Selected turns have no tool/realtime authority. Pin
                    # Gateway headers through delayed SSE iteration.
                    send_chat = selected_scope[2].send_request if selected_scope is not None else self._client_runtime.chat
                    response = send_chat(
                        GatewayChatRequest(
                            memory_selection=selected_refs,
                            model=preferences["model"],
                            messages=[GatewayMessage(role="user", content=message_content)],
                            session_id=cid,
                            agent_enabled=bool(preferences.get("agent_enabled")),
                            agent_id=(
                                preferences.get("agent_id")
                                if preferences.get("agent_enabled")
                                else None
                            ),
                            config=RequestConfig(
                                stream=True,
                                agent_activity_stream=bool(preferences.get("agent_enabled")),
                            ),
                            agent_limits=(
                                preferences.get("agent_limits")
                                if preferences.get("agent_enabled")
                                else None
                            ),
                        )
                    )
                    if isinstance(response, dict):
                        _scoped_render(
                            role="system",
                            btype="execution_status",
                            data=response,
                        )
                    else:
                        for chunk in response:
                            if isinstance(chunk, dict):
                                if chunk.get("object") == "tool_risk_warning":
                                    labels = {
                                        "project": "Dự án",
                                        "session": "Phiên",
                                        "prompt": "Yêu cầu của bạn",
                                    }
                                    sources = ", ".join(labels[source] for source in chunk["sources"])
                                    _scoped_render(
                                        role="system",
                                        btype="tool_risk_warning",
                                        text=f"⚠️ Cảnh báo: {chunk['capability_id']} khớp quy định của {sources}.",
                                    )
                                    continue
                                block_type = (
                                    "agent_event"
                                    if chunk.get("object") == "agent_stream_event"
                                    else "execution_status"
                                )
                                _scoped_render(
                                    role="system",
                                    btype=block_type,
                                    data=chunk,
                                )
                            else:
                                _scoped_render(
                                    role="assistant",
                                    btype="stream_content",
                                    data=chunk.model_dump(mode="json"),
                                )
            except GatewayStreamError as error:
                transport_unknown = error.error_code in {
                    "SSE_INCOMPLETE", "SSE_INVALID_FRAME",
                    "SSE_INVALID_CHUNK", "SSE_FRAME_TOO_LARGE",
                }
                terminal_state = "INDETERMINATE" if transport_unknown else "FAILED"
                _scoped_render(
                    role="system",
                    text=(
                        "⚠️ Kết quả chưa xác định. Hãy tải lại lịch sử hội thoại trước khi gửi tiếp."
                        if transport_unknown else f"❌ Chat thất bại ({error.error_code})."
                    ),
                )
            except (requests.ConnectionError, requests.Timeout):
                terminal_state = "INDETERMINATE"
                _scoped_render(
                    role="system",
                    text="⚠️ Mất kết nối: kết quả chưa xác định. Hãy tải lại lịch sử trước khi gửi tiếp.",
                )
            except requests.HTTPError as error:
                terminal_state = "FAILED"
                status = getattr(getattr(error, "response", None), "status_code", None)
                _scoped_render(role="system", text=f"❌ Gateway trả lỗi HTTP {status or 'không xác định'}.")
            except Exception as error:
                terminal_state = "FAILED"
                logger.warning("Chat execution failed", extra={"error_type": type(error).__name__})
                _scoped_render(role="system", text="❌ Không thể hoàn thành hội thoại.")
            finally:
                if execution_started:
                    # stream_end only flushes text; it does not signal success.
                    _scoped_render(role="assistant", btype="stream_end")
                    self._emit_conversation_execution_state(
                        cid,
                        execution_id,
                        terminal_state,
                        auth_generation,
                    )
                if acquired:
                    lock.release()

        threading.Thread(target=_worker, daemon=True).start()
        return {
            "success": True,
            "conversation_id": cid,
            "execution_id": execution_id,
        }

    def execute_gateway_endpoint(self, endpoint: str, payload: dict = None):
        """Execute a user-selected, allowlisted Gateway client operation."""
        payload = payload or {}
        client = self._engine.gateway_client

        operations = {
            "health": lambda: client.health(),
            "readiness": lambda: client.readiness(),
            "stats": lambda: client.stats(),
            "metrics": lambda: client.metrics(),
            "login": lambda: client.login(payload),
            "register": lambda: client.register(payload),
            "verify_registration": lambda: client.verify_registration(payload),
            "refresh_token": lambda: client.refresh_token(payload["refresh_token"]),
            "logout": lambda: client.logout(payload["refresh_token"]),
            "oauth_login": lambda: client.oauth_login(payload["provider"], payload),
            "current_user": lambda: client.current_user(),
            "list_api_keys": lambda: client.list_api_keys(),
            "create_api_key": lambda: client.create_api_key(payload),
            "revoke_api_key": lambda: client.revoke_api_key(payload["key_id"]),
            "embeddings": lambda: client.embeddings(payload),
            "list_models": lambda: client.list_models(payload["provider_name"]),
            "model_details": lambda: client.model_details(payload["provider_name"], payload["model_id"]),
            "register_agent": lambda: client.register_agent(payload),
            "register_tool": lambda: client.register_tool(payload),
            "register_capability_tool": lambda: client.register_capability_tool(payload),
            "register_skill": lambda: client.register_skill(payload),
            "register_capability_agent": lambda: client.register_capability_agent(payload),
            "get_sessions": lambda: client.get_sessions(),
            "get_session": lambda: client.get_session(payload["session_id"]),
            "edit_session_message": lambda: client.edit_session_message(payload["session_id"], payload["message_id"], payload["content"]),
            "regenerate_session_response": lambda: client.regenerate_session_response(payload["session_id"], payload),
            "create_agent_session": lambda: client.create_agent_session(payload["agent_ids"]),
            "add_agent_to_session": lambda: client.add_agent_to_session(payload["session_id"], payload["agent_id"]),
            "list_agent_messages": lambda: client.list_agent_messages(payload["session_id"]),
            "send_agent_message": lambda: client.send_agent_message(payload),
            "create_agent_task": lambda: client.create_agent_task(payload),
            "get_agent_task": lambda: client.get_agent_task(payload["task_id"]),
            "cancel_agent_task": lambda: client.cancel_agent_task(payload["task_id"]),
            "execute_agent_task": lambda: client.execute_agent_task(payload["task_id"]),
            "close_agent_session": lambda: client.close_agent_session(payload["session_id"]),
            "get_agent_execution": lambda: client.get_agent_execution(payload["execution_id"]),
            "reload_routing": lambda: client.reload_routing(),
            "circuit_breakers_status": lambda: client.circuit_breakers_status(),
        }
        if endpoint not in operations:
            return {"success": False, "error": f"Endpoint không được phép: {endpoint}"}

        try:
            return {"success": True, "endpoint": endpoint, "data": operations[endpoint]()}
        except Exception as error:
            logger.exception("Gateway endpoint failed: %s", endpoint)
            return {"success": False, "endpoint": endpoint, "error": str(error)}

    # --- Uỷ quyền API cho frontend JS gọi ---
    def _owner_sign_in_required(self):
        return (
            not getattr(self._client_runtime, "allow_guest", True)
            and getattr(getattr(self._client_runtime, "state", None), "value", None)
            == "AUTH_REQUIRED"
        )

    def get_sessions(self):
        # Sidebar initialization races with the Gateway panel during pywebview
        # startup, so session bootstrap must not depend on panel ordering.
        self._client_runtime.start()
        if self._owner_sign_in_required():
            return []
        return self._engine.gateway_client.get_sessions()

    def get_session(self, session_id: str):
        sid = str(session_id or "").strip()
        if not sid or len(sid) > 256:
            raise ValueError("session_id không hợp lệ")
        self._client_runtime.start()
        if self._owner_sign_in_required():
            raise PermissionError("Owner sign-in is required to view session history.")
        session = self._engine.gateway_client.get_session(sid)
        if not isinstance(session, dict) or str(session.get("session_id") or "") != sid:
            raise ValueError("Gateway trả về session_id không khớp")
        return session

    def encode_files_async(self, files: list): return self.encoder.encode_async(files)
    def respond_approval(self, choice: bool, approval_id: str = None): return self.hitl.respond(choice, approval_id)
    def get_workspace_info(self): return self.workspace.get_workspace_info()
    def get_workspace_files(self): return self.workspace.get_files()
    def create_file(self, target_path: str, name: str): return self.workspace.create_file(target_path, name)
    def create_folder(self, target_path: str, name: str): return self.workspace.create_folder(target_path, name)
    def paste_item(self, action: str, path: str, target_path: str = ""):
        return self.workspace.paste_item(action, path, target_path)
    def read_file_content(self, path: str): return self.workspace.read_file(path)
    def save_file_content(self, path: str, content: str): return self.workspace.save_file(path, content)
    def rename_file_content(self, old_path:str, new_name:str): return self.workspace.rename_item(old_path, new_name)
    def delete_file_content(self, path: str): return self.workspace.delete_item(path)
    def open_file_picker(self) -> list:
        if not self._window:
            return []
        try:
            result = self._window.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=True,
            )
            return list(result) if result else []
        except Exception as e:
            logger.error("Lỗi mở File Picker: %s", e)
            return []
