import io
import json
import sys
import types
from pathlib import Path
import pytest

from cl.src.loader.config_loader import ConfigLoader


def test_client_config_can_load_with_redirected_windows_stdout(monkeypatch, tmp_path):
    config_dir = tmp_path / "Cấu hình"
    config_dir.mkdir()
    settings = {"gateway_url": "http://127.0.0.1:8765"}
    setting_file = config_dir / "setting.json"
    setting_file.write_text(json.dumps(settings), encoding="utf-8")
    loader = ConfigLoader(str(config_dir))

    with io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict") as stdout:
        with monkeypatch.context() as patches:
            patches.setattr(sys, "stdout", stdout)
            assert loader.load_settings() == settings
            assert loader.load_constitution() == ""
            (config_dir / "AGENT.md").write_text("# Thiết lập", encoding="utf-8")
            assert loader.load_constitution() == "# Thiết lập"
            setting_file.write_text("{", encoding="utf-8")
            assert loader.load_settings() == {}
            setting_file.unlink()
            assert loader.load_settings() == {}


@pytest.fixture
def client_main(monkeypatch):
    stub = types.ModuleType("webview")
    stub.Window = type("Window", (), {})
    monkeypatch.setitem(sys.modules, "webview", stub)
    from cl.src import main
    return main


def test_personal_gateway_uses_existing_registry_setting_and_env(client_main, monkeypatch):
    monkeypatch.delenv("ASSISTANT_PERSONAL_GATEWAY_URL", raising=False)
    assert client_main.resolve_personal_gateway_url({"gateway_url": "http://127.0.0.1:8799"}) == "http://127.0.0.1:8799"
    monkeypatch.setenv("ASSISTANT_PERSONAL_GATEWAY_URL", "http://localhost:8798/")
    assert client_main.resolve_personal_gateway_url({"gateway_url": "http://127.0.0.1:8799"}) == "http://localhost:8798"


def test_personal_gateway_default_is_loopback(client_main, monkeypatch):
    monkeypatch.delenv("ASSISTANT_PERSONAL_GATEWAY_URL", raising=False)
    assert client_main.resolve_personal_gateway_url({}) == "http://127.0.0.1:8000"
    settings_path = Path(__file__).resolve().parents[1] / "config" / "setting.json"
    data = json.loads(settings_path.read_text(encoding="utf8"))
    assert data["gateway_url"] == "http://127.0.0.1:8000"


@pytest.mark.parametrize("bad", [
    "https://127.0.0.1:8000", "http://example.org:8000",
    "http://127.0.0.2:8000", "http://user:password@127.0.0.1:8000",
    "http://localhost:8000/v1/auth", "http://localhost:8000?x=1",
    "http://localhost:8000#fragment", "http://localhost:0",
    "http://localhost:99999", "localhost:8000", "http://localhost",
    "http://localhost:8000\n", "",
])
def test_gateway_rejects_unsafe_or_ambiguous_endpoints(client_main, monkeypatch, bad):
    monkeypatch.delenv("ASSISTANT_PERSONAL_GATEWAY_URL", raising=False)
    with pytest.raises(ValueError):
        client_main.resolve_personal_gateway_url({"gateway_url": bad})

def test_desktop_entrypoint_passes_configured_gateway_and_owner_mode(client_main, monkeypatch):
    events = []
    class Registry:
        settings = {"gateway_url": "http://127.0.0.1:8765"}
        def load_all(self):
            events.append("settings_loaded")
        def shutdown(self):
            events.append("registry_closed")
    registry = Registry()
    class Runtime:
        gateway = object()
        def __init__(self, url, instance, *, hitl, allow_guest):
            assert instance is registry
            assert url == "http://127.0.0.1:8765"
            assert allow_guest is False
            events.append("client_built")
        def stop(self):
            events.append("client_stopped")
    class Bridge:
        def __init__(self, *, engine, hitl, client_runtime):
            assert isinstance(client_runtime, Runtime)
        def set_window(self, window):
            assert window is not None
    monkeypatch.delenv("ASSISTANT_PERSONAL_GATEWAY_URL", raising=False)
    monkeypatch.setattr(client_main, "DynamicRegistry", lambda **kwargs: registry)
    monkeypatch.setattr(client_main, "HITLManager", lambda: object())
    monkeypatch.setattr(client_main, "ClientRuntime", Runtime)
    monkeypatch.setattr(client_main, "AgentEngine", lambda **kwargs: object())
    monkeypatch.setattr(client_main, "PersonalChatBridge", Bridge)
    monkeypatch.setattr(client_main, "UIBridgeJSFacade", lambda bridge: object())
    monkeypatch.setattr(client_main.webview, "create_window",
                        lambda **kwargs: object(), raising=False)
    monkeypatch.setattr(client_main.webview, "start",
                        lambda **kwargs: events.append("webview_started"), raising=False)
    client_main.main()
    assert events == ["settings_loaded", "client_built", "webview_started",
                      "client_stopped", "registry_closed"]
