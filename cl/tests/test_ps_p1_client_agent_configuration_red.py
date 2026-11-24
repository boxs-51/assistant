"""Client configuration copy keeps an immutable source and pinned auth scope."""
from cl.tests.test_ui_app_bridge import _bridge

def config(name):
    return {"definition":{"name":name,"goal":"qa","instruction":"source",
                          "tools":[],"skills":[],"workflow_definition":{"steps":[]},
                          "memory_config":{"type":"summary","window_size":8}},
            "revision":1,"state":"ACTIVE","canonical_digest":"a"*64}

def test_get_personal_agent_configuration(monkeypatch):
    bridge,_,gateway=_bridge()
    monkeypatch.setattr(gateway,"get_personal_agent_configuration",config,raising=False)
    result=bridge.get_personal_agent_configuration("reviewer",0)
    assert result["success"] is True
    assert result["data"]==config("reviewer")
    assert result["auth_generation"]==0

def test_stale_configuration_read_discarded(monkeypatch):
    bridge,_,gateway=_bridge()
    def read(name):
        bridge._notify_identity_changed(False)
        bridge._notify_identity_changed(True)
        return config(name)
    monkeypatch.setattr(gateway,"get_personal_agent_configuration",read,raising=False)
    result=bridge.get_personal_agent_configuration("reviewer",0)
    assert result["success"] is False
    assert "data" not in result

def test_stale_agent_save_denied_before_post():
    bridge,_,gateway=_bridge()
    bridge._notify_identity_changed(True)
    result=bridge.save_agent(config("reviewer")["definition"],0)
    assert result["success"] is False
    assert gateway.registered_agents==[]
