import pytest
import requests

from cl.src.core.auth_session import AuthSessionStore
from cl.src.core.client_runtime import ClientRuntime, ClientRuntimeState
from cl.src.ui.bridge import UIBridge


class _Registry:
    settings = {"loaded": True}


def _denied(status):
    response = requests.Response()
    response.status_code = status
    response.url = "http://gateway/v1/auth/guest"
    raise requests.HTTPError(f"{status} Guest access is disabled", response=response)


def _signed_in_runtime(tmp_path):
    runtime = ClientRuntime("http://gateway", _Registry(),
                            session_store=AuthSessionStore(tmp_path / "auth.json"))
    runtime.gateway.set_access_token("synthetic-access")
    runtime.gateway.refresh_token_value = "synthetic-refresh"
    runtime.session_store.save({"access_token": "synthetic-access",
                                "refresh_token": "synthetic-refresh",
                                "principal_type": "user", "user_id": "owner-qa"})
    runtime.owner_id = "owner-qa"
    runtime.principal_type = "user"
    runtime._ready = True
    runtime.realtime.close = lambda: None
    runtime.gateway.logout = lambda token: None
    return runtime


def test_owner_logout_after_denied_guest_is_success_and_clears_identity(tmp_path):
    runtime = _signed_in_runtime(tmp_path)
    runtime.gateway.create_guest = lambda: _denied(403)
    bridge = UIBridge.__new__(UIBridge)
    bridge._client_runtime = runtime
    bridge._state_lock = __import__("threading").RLock()
    bridge._asset_auth_transition = False
    events = []
    bridge._notify_identity_changed = lambda authenticated: events.append(authenticated)
    result = bridge.logout()
    assert result["success"] is True
    assert events == [False]
    assert runtime.ready is False
    assert runtime.state == ClientRuntimeState.DISCONNECTED
    assert runtime.owner_id is None
    assert runtime.principal_type is None
    assert runtime.gateway.access_token is None
    assert runtime.session_store.load() is None


def test_owner_logout_does_not_mask_non_guest_forbidden_failure(tmp_path):
    runtime = _signed_in_runtime(tmp_path)
    runtime.gateway.create_guest = lambda: _denied(503)
    with pytest.raises(requests.HTTPError) as exc:
        runtime.logout()
    assert exc.value.response.status_code == 503
    assert runtime.gateway.access_token is None
    assert runtime.session_store.load() is None


def test_existing_legacy_guest_after_logout_is_preserved(tmp_path):
    runtime = _signed_in_runtime(tmp_path)
    called = []
    def create_guest():
        called.append("guest")
        runtime.gateway.set_access_token("synthetic-guest")
        return {"access_token": "synthetic-guest", "expires_in": 200}
    runtime.gateway.create_guest = create_guest
    runtime.gateway.current_session = lambda: {
        "user_id": "guest-qa", "principal_type": "guest", "roles": ["guest"]}
    runtime.realtime.connect = lambda: called.append("connect")
    runtime.capabilities.register = lambda: {"payload": {"capabilities": []}}
    result = runtime.logout()
    assert result["user"]["principal_type"] == "guest"
    assert runtime.ready is True
    assert runtime.owner_id == "guest-qa"
    assert runtime.session_store.load()["principal_type"] == "guest"
    assert called == ["guest", "connect"]


def test_owner_can_sign_in_again_after_guest_denied_logout(tmp_path):
    runtime = _signed_in_runtime(tmp_path)
    runtime.gateway.create_guest = lambda: _denied(403)
    assert runtime.logout()["user"]["user_id"] is None
    assert runtime.ready is False

    def owner_login(payload):
        assert payload["email"] == "synthetic@example.com"
        runtime.gateway.set_access_token("signed-in-again")
        runtime.gateway.refresh_token_value = "new-refresh"
        return {"access_token": "signed-in-again", "refresh_token": "new-refresh"}

    runtime.gateway.login = owner_login
    runtime.gateway.current_session = lambda: {
        "user_id": "owner-qa", "principal_type": "user", "roles": []}
    runtime.realtime.connect = lambda: None
    runtime.capabilities.register = lambda: {"payload": {"capabilities": []}}
    result = runtime.login({"email": "synthetic@example.com", "password": "test-password"})
    assert result["user"]["user_id"] == "owner-qa"
    assert runtime.ready is True
    assert runtime.session_store.load()["access_token"] == "signed-in-again"


def test_logout_never_swallows_non_guest_http_403(tmp_path):
    runtime = _signed_in_runtime(tmp_path)

    def create_guest():
        runtime.gateway.set_access_token("guest-access")
        return {"access_token": "guest-access", "expires_in": 300}

    runtime.gateway.create_guest = create_guest
    runtime.gateway.current_session = lambda: {
        "user_id": "guest-qa", "principal_type": "guest", "roles": []}
    runtime.realtime.connect = lambda: None
    runtime.capabilities.register = lambda: _denied(403)
    with pytest.raises(requests.HTTPError) as exc:
        runtime.logout()
    assert exc.value.response.status_code == 403
    assert runtime.gateway.access_token == "guest-access"


def test_late_disconnect_after_owner_logout_cannot_schedule_guest_reconnect(tmp_path):
    runtime = _signed_in_runtime(tmp_path)
    runtime.gateway.create_guest = lambda: _denied(403)
    assert runtime.logout()["user"]["user_id"] is None
    scheduled = []
    runtime._schedule_reconnect = lambda: scheduled.append("reconnect")
    runtime._handle_disconnect(RuntimeError("old transport closed"))
    assert scheduled == []
    assert runtime.owner_id is None
    assert runtime.gateway.access_token is None
    assert runtime.state == ClientRuntimeState.DISCONNECTED


def test_already_scheduled_reconnect_exits_if_owner_has_logged_out(tmp_path, monkeypatch):
    runtime = _signed_in_runtime(tmp_path)
    runtime.gateway.create_guest = lambda: _denied(403)
    assert runtime.logout()["user"]["user_id"] is None
    attempts = []
    runtime.start = lambda: attempts.append("unexpected-start")
    monkeypatch.setattr("cl.src.core.client_runtime.time.sleep", lambda _: None)
    monkeypatch.setattr("cl.src.core.client_runtime.random.uniform", lambda *_: 0)
    runtime._reconnect_loop()
    assert attempts == []
    assert runtime.state == ClientRuntimeState.DISCONNECTED
