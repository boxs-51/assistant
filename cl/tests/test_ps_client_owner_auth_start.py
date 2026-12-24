from concurrent.futures import ThreadPoolExecutor
import threading

import pytest
import requests
from cl.src.core.auth_session import AuthSessionStore
from cl.src.core.client_runtime import ClientRuntime, ClientRuntimeState
from cl.src.ui.bridge import UIBridge

class Registry:
    settings = {"loaded": True}

def setup_client(tmp_path):
    store = AuthSessionStore(tmp_path / "owner-session.json")
    runtime = ClientRuntime("http://127.0.0.1:8797", Registry(), session_store=store, allow_guest=False)
    calls = []
    runtime.gateway.create_guest = lambda: calls.append("guest")
    runtime.realtime.connect = lambda: calls.append("ws")
    runtime.capabilities.register = lambda: {"payload": {"capabilities": []}}
    return runtime, store, calls

def test_first_boot_requires_owner_without_guest_network_call(tmp_path):
    runtime, store, calls = setup_client(tmp_path)
    runtime.start()
    assert runtime.state == ClientRuntimeState.AUTH_REQUIRED
    assert runtime.ready is False
    assert runtime.owner_id is None
    assert runtime.gateway.access_token is None
    assert store.load() is None
    assert calls == []
    runtime.stop()


def test_sidebar_start_waits_for_owner_login_before_connecting(tmp_path):
    runtime, _, calls = setup_client(tmp_path)
    runtime.start()
    token_set = threading.Event()
    finish_login = threading.Event()
    sidebar_started = threading.Event()
    connected = threading.Event()

    def login(payload):
        runtime.gateway.set_access_token("qa-access")
        token_set.set()
        assert finish_login.wait(5)
        return {"access_token": "qa-access"}

    def connect():
        calls.append("ws")
        connected.set()

    def start_sidebar():
        sidebar_started.set()
        runtime.start()

    runtime.gateway.login = login
    runtime.gateway.current_session = lambda: {"user_id": "qa-owner"}
    runtime.realtime.connect = connect
    runtime._build_realtime = lambda *_: runtime.realtime
    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            signing_in = workers.submit(runtime.login, {})
            try:
                assert token_set.wait(5)
                sidebar = workers.submit(start_sidebar)
                assert sidebar_started.wait(5)
                assert not connected.wait(0.25)
            finally:
                finish_login.set()
            assert signing_in.result(timeout=5)["user"]["user_id"] == "qa-owner"
            sidebar.result(timeout=5)
        assert runtime.ready
        assert calls == ["ws"]
    finally:
        runtime.stop()

def test_owner_login_after_auth_required_uses_existing_gateway_and_ws(tmp_path):
    runtime, store, calls = setup_client(tmp_path)
    runtime.start()
    def signed_login(payload):
        assert payload == {"email": "owner@example.com", "password": "synthetic"}
        runtime.gateway.set_access_token("qa-access")
        runtime.gateway.refresh_token_value = "qa-refresh"
        return {"access_token": "qa-access", "refresh_token": "qa-refresh"}
    runtime.gateway.login = signed_login
    runtime.gateway.current_session = lambda: {"user_id": "qa-owner", "principal_type": "user", "roles": []}
    result = runtime.login({"email": "owner@example.com", "password": "synthetic"})
    assert result["user"]["user_id"] == "qa-owner"
    assert runtime.ready is True
    assert runtime.state == ClientRuntimeState.READY
    assert store.load()["user_id"] == "qa-owner"
    assert calls == ["ws"]
    runtime.gateway.logout = lambda token: None
    runtime.realtime.close = lambda: None
    bridge = UIBridge.__new__(UIBridge)
    bridge._client_runtime = runtime
    bridge._state_lock = __import__("threading").RLock()
    bridge._asset_auth_transition = False
    events = []
    bridge._notify_identity_changed = lambda authenticated: events.append(authenticated)
    assert bridge.logout()["success"] is True
    assert events == [False]
    assert runtime.state == ClientRuntimeState.AUTH_REQUIRED
    assert store.load() is None
    assert calls == ["ws"]
    runtime.stop()

def test_invalid_saved_owner_auth_clears_without_guest(tmp_path):
    store = AuthSessionStore(tmp_path / "owner-session.json")
    store.save({"access_token": "expired", "refresh_token": "stale", "user_id": "qa-owner", "gateway_url": "http://127.0.0.1:8797"})
    runtime, store, calls = setup_client(tmp_path)
    runtime.gateway.current_session = lambda: (_ for _ in ()).throw(requests.HTTPError("401 expired"))
    runtime.gateway.refresh_token = lambda _: (_ for _ in ()).throw(requests.HTTPError("401 refresh"))
    runtime.start()
    assert runtime.state == ClientRuntimeState.AUTH_REQUIRED
    assert runtime.ready is False and store.load() is None
    assert runtime.gateway.access_token is None
    assert calls == []
    runtime.stop()

def test_failed_owner_login_stays_unauthenticated(tmp_path):
    runtime, store, calls = setup_client(tmp_path)
    runtime.start()
    runtime.gateway.login = lambda _: (_ for _ in ()).throw(requests.HTTPError("401 invalid"))
    with pytest.raises(requests.HTTPError):
        runtime.login({"email": "bad@example.com", "password": "wrong"})
    assert runtime.state == ClientRuntimeState.AUTH_REQUIRED
    assert runtime.ready is False and store.load() is None
    assert calls == []
    runtime.stop()

def test_late_ws_disconnect_preserves_auth_required(tmp_path):
    runtime, _, calls = setup_client(tmp_path)
    runtime.start()
    runtime._handle_disconnect(RuntimeError("late socket"))
    assert runtime.state == ClientRuntimeState.AUTH_REQUIRED
    assert calls == []
    runtime.stop()

def test_personal_bridge_snapshot_marks_auth_required_for_login(tmp_path):
    import threading
    from types import SimpleNamespace
    runtime, _, calls = setup_client(tmp_path)
    bridge = UIBridge.__new__(UIBridge)
    bridge._client_runtime = runtime
    bridge._engine = SimpleNamespace(registry=SimpleNamespace(tools={}, skills={}))
    bridge._state_lock = threading.RLock()
    bridge._activity = []
    bridge._chat_preferences = {}
    snapshot = bridge.get_app_snapshot()
    assert snapshot["gateway"]["connected"] is False
    assert snapshot["gateway"]["owner_only"] is True
    assert snapshot["gateway"]["auth_required"] is True
    assert "error" not in snapshot["gateway"]
    assert calls == []
    runtime.stop()

def test_owner_token_never_moves_between_configured_gateway_ports(tmp_path):
    from cl.src.core.auth_session import AuthSessionStore
    from cl.src.core.client_runtime import ClientRuntime, ClientRuntimeState
    store = AuthSessionStore(tmp_path / "shared-owner.json")
    first = ClientRuntime("http://127.0.0.1:8765", Registry(),
                          session_store=store, allow_guest=False)
    first.gateway.set_access_token("synthetic-private-token")
    first._persist_session({"user_id": "qa-owner", "principal_type": "user"})
    assert store.load()["gateway_url"] == "http://127.0.0.1:8765"
    second = ClientRuntime("http://127.0.0.1:8766", Registry(),
                           session_store=store, allow_guest=False)
    assert second.gateway.access_token is None
    second.gateway.create_guest = lambda: (_ for _ in ()).throw(
        AssertionError("must not try Guest or forward Owner credential"))
    second.start()
    assert second.state == ClientRuntimeState.AUTH_REQUIRED
    assert second.ready is False
    assert store.load()["access_token"] == "synthetic-private-token"
    third = ClientRuntime("http://127.0.0.1:8765", Registry(),
                          session_store=store, allow_guest=False)
    assert third.gateway.access_token == "synthetic-private-token"
    first.stop()
    second.stop()
    third.stop()


def test_owner_sidebar_does_not_fetch_history_before_login(tmp_path):
    from types import SimpleNamespace
    runtime, _, calls = setup_client(tmp_path)
    reads = []
    gateway = SimpleNamespace(
        get_sessions=lambda: reads.append("list") or [{"session_id": "old-private-chat"}],
        get_session=lambda sid: reads.append(("detail", sid)) or {
            "session_id": sid, "messages": [{"content": "old-private-message"}],
        },
    )
    bridge = UIBridge.__new__(UIBridge)
    bridge._client_runtime = runtime
    bridge._engine = SimpleNamespace(gateway_client=gateway)
    assert bridge.get_sessions() == []
    assert runtime.state == ClientRuntimeState.AUTH_REQUIRED
    assert reads == []
    assert calls == []
    with pytest.raises(PermissionError, match="Owner"):
        bridge.get_session("old-private-chat")
    assert reads == []
    runtime.stop()


def test_owner_sidebar_fetches_history_only_after_authenticated_runtime(tmp_path):
    from types import SimpleNamespace
    runtime, _, calls = setup_client(tmp_path)
    reads = []
    gateway = SimpleNamespace(
        get_sessions=lambda: reads.append("list") or [{"session_id": "owner-chat"}],
        get_session=lambda sid: reads.append(("detail", sid)) or {
            "session_id": sid, "messages": [],
        },
    )
    bridge = UIBridge.__new__(UIBridge)
    bridge._client_runtime = runtime
    bridge._engine = SimpleNamespace(gateway_client=gateway)
    runtime.start()
    runtime.gateway.set_access_token("synthetic-owner-token")
    runtime.owner_id = "synthetic-owner"
    runtime.principal_type = "user"
    runtime.start()
    assert runtime.ready is True
    assert bridge.get_sessions() == [{"session_id": "owner-chat"}]
    assert bridge.get_session("owner-chat")["session_id"] == "owner-chat"
    assert reads == ["list", ("detail", "owner-chat")]
    runtime.stop()
