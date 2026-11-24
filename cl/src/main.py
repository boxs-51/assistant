import os
import webview
from urllib.parse import urlsplit

from .ui.personal_chat_bridge import PersonalChatBridge, PersonalChatJSFacade as UIBridgeJSFacade
from .loader.registry import DynamicRegistry
from .hitl.hitl_manager import HITLManager
from .core.agent_engine import AgentEngine
from .core.gateway_client import GatewayLLMClient
from .core.client_runtime import ClientRuntime


def resolve_personal_gateway_url(settings: dict) -> str:
    """Use existing client settings; accept only an explicit local Gateway port."""
    env_value = os.environ.get("ASSISTANT_PERSONAL_GATEWAY_URL")
    value = env_value if env_value is not None else settings.get(
        "gateway_url", "http://127.0.0.1:8000"
    )
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or any(char.isspace() or ord(char) < 32 for char in value)
    ):
        raise ValueError("Personal Gateway URL must be a loopback HTTP URL.")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Personal Gateway URL has invalid port or authority.") from exc
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost"}
        or port is None or port < 1
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or parsed.query or parsed.fragment
    ):
        raise ValueError("Personal Gateway must be http://127.0.0.1:PORT or http://localhost:PORT.")
    return f"http://{parsed.hostname}:{port}"


def main():
    registry = DynamicRegistry(
        tools_dir="tools/v1",
        config_dir="cl/config",
    )
    client_runtime = None

    try:
        registry.load_all()

        hitl=HITLManager()
        client_runtime = ClientRuntime(
            resolve_personal_gateway_url(registry.settings),
            registry,
            hitl=hitl,
            allow_guest=False,
        )

        engine = AgentEngine(
            registry=registry,
            hitl=hitl,
            gateway_client=client_runtime.gateway,
            mock_mode=False,
        )
        api = PersonalChatBridge(engine=engine, hitl=hitl, client_runtime=client_runtime)
        js_api = UIBridgeJSFacade(api)
        html_path = os.path.join(os.path.dirname(__file__), "ui", "web", "index.html")
        # 5. Mở giao diện ứng dụng
        window = webview.create_window(
                title="Modular Agent - Dynamic Risk HITL System",
                url=html_path,
                js_api=js_api,
                width=1000,
                height=750,
                resizable=True
            )
        api.set_window(window)
        debug_enabled = os.getenv("CL_WEBVIEW_DEBUG", "").strip().lower() in {
            "1", "true", "yes", "on"
        }
        webview.start(debug=debug_enabled)
    finally:
        try:
            if client_runtime is not None:
                client_runtime.stop()
        finally:
            registry.shutdown()

if __name__ == "__main__":
    main()
