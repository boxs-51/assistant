"""P1-02 Skill local/remote consistency. Synthetic registry and Gateway."""
import requests

from cl.tests.test_ui_app_bridge import _bridge


def test_failed_remote_skill_publication_rolls_back_new_local_load(monkeypatch):
    bridge, registry, gateway = _bridge()
    assert registry.skills["review"]["loaded"] is False
    def unavailable(payload):
        response=requests.Response()
        response.status_code=503
        raise requests.HTTPError("publication unavailable",response=response)
    monkeypatch.setattr(gateway,"register_skill",unavailable)
    result=bridge.activate_skill("review")
    assert result["success"] is False
    assert registry.skills["review"]["loaded"] is False


def test_failed_remote_publication_preserves_preexisting_local_load(monkeypatch):
    bridge,registry,gateway=_bridge()
    registry.activate_skill("review")
    monkeypatch.setattr(gateway,"register_skill",lambda payload:(_ for _ in ()).throw(RuntimeError("synthetic error")))
    assert bridge.activate_skill("review")["success"] is False
    assert registry.skills["review"]["loaded"] is True


def test_deactivation_does_not_claim_remote_disable_for_published_skill(monkeypatch):
    bridge,registry,gateway=_bridge()
    registry.activate_skill("review")
    monkeypatch.setattr(gateway,"list_capabilities",lambda kind=None:[{
        "capability_id":"review","kind":"SKILL","definition":{
            "source":"HTTP_CALLER","metadata":{"server_managed":False,
                "provenance":"HTTP_CALLER","ownership":"CALLER_REGISTERED"}
        }
    }])
    result=bridge.deactivate_skill("review")
    assert result["success"] is False
    assert registry.skills["review"]["loaded"] is True


def test_local_unpublished_skill_can_unload():
    bridge,registry,gateway=_bridge()
    registry.activate_skill("review")
    result=bridge.deactivate_skill("review")
    assert result["success"] is True
    assert registry.skills["review"]["loaded"] is False


def published():
    return [{"capability_id":"review","kind":"SKILL","definition":{
        "source":"HTTP_CALLER","metadata":{"server_managed":False,"provenance":"HTTP_CALLER"}}}]


def test_explicit_caller_revoke_calls_server_before_unload(monkeypatch):
    bridge,registry,gateway=_bridge()
    registry.activate_skill("review")
    monkeypatch.setattr(gateway,"list_capabilities",lambda kind=None:published())
    seen=[]
    def revoke(name):
        assert registry.skills["review"]["loaded"] is True
        seen.append(name)
    monkeypatch.setattr(gateway,"revoke_skill",revoke,raising=False)
    result=bridge.deactivate_skill("review",True)
    assert result["success"] is True
    assert result["data"]["publication_revoked"] is True
    assert seen==["review"]
    assert registry.skills["review"]["loaded"] is False


def test_failed_remote_revoke_preserves_local_state(monkeypatch):
    bridge,registry,gateway=_bridge()
    registry.activate_skill("review")
    monkeypatch.setattr(gateway,"list_capabilities",lambda kind=None:published())
    monkeypatch.setattr(gateway,"revoke_skill",lambda name:(_ for _ in ()).throw(RuntimeError("unavailable")),raising=False)
    assert bridge.deactivate_skill("review",True)["success"] is False
    assert registry.skills["review"]["loaded"] is True


def test_server_managed_skill_never_revoked_by_client(monkeypatch):
    bridge,registry,gateway=_bridge()
    entry=published()
    entry[0]["definition"]["metadata"]["server_managed"]=True
    monkeypatch.setattr(gateway,"list_capabilities",lambda kind=None:entry)
    monkeypatch.setattr(gateway,"revoke_skill",lambda name:(_ for _ in ()).throw(AssertionError("must not revoke")),raising=False)
    assert bridge.deactivate_skill("review",True)["success"] is False


def test_truthy_revoke_string_rejected():
    bridge,registry,gateway=_bridge()
    registry.activate_skill("review")
    assert bridge.deactivate_skill("review","false")["success"] is False
    assert registry.skills["review"]["loaded"] is True


def test_gateway_revoke_uses_existing_authenticated_delete(monkeypatch):
    from cl.src.core.gateway_client import GatewayLLMClient
    calls=[]
    class Response:
        status_code=204
    def request(method,url,**kwargs):
        calls.append((method,url,kwargs["headers"].get("Authorization")))
        return Response()
    monkeypatch.setattr(requests,"request",request)
    GatewayLLMClient("http://127.0.0.1:1234",api_key="qa-token").revoke_skill("review")
    assert calls==[("DELETE","http://127.0.0.1:1234/v1/capabilities/skills/review","Bearer qa-token")]


def test_skill_panel_distinguishes_permanent_revoke():
    from pathlib import Path
    source=Path("cl/src/ui/web/js/components/gatewayPanel.js").read_text(encoding="utf8")
    assert "callerPublished" in source
    assert "Revoke (permanent)" in source
    assert "action === 'revoke' && !window.confirm" in source
