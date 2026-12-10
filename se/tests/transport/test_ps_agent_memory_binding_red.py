"""MP-02: durable Memory reference binding is scoped and content-free."""
import pytest
from pydantic import ValidationError
from se.src.domain.schemas.identity import Identity


def test_binding_roundtrip_and_scope():
    from se.src.runtimes.context.memory_projection import AgentMemoryBinding
    owner = Identity(user_id="qa-owner", auth_type="jwt")
    refs = [{"memory_id": "a"*64, "expected_revision": 1}]
    binding = AgentMemoryBinding(owner_user_id="qa-owner", session_id="qa-session",
        execution_id="qa-execution", turn_id="qa-turn", refs=refs)
    encoded = binding.model_dump(mode="json")
    refs[0]["expected_revision"] = 2
    assert encoded["refs"] == [{"memory_id": "a"*64, "expected_revision": 1}]
    recovered = AgentMemoryBinding.model_validate(encoded)
    scope = dict(identity=owner, session_id="qa-session", execution_id="qa-execution",
                 turn_id="qa-turn")
    assert recovered.require_scope(**scope) == recovered.refs
    for change in [
        {"identity": Identity(user_id="foreign", auth_type="jwt")},
        {"identity": Identity(user_id="qa-owner", auth_type="api_key")},
        {"session_id": "foreign"}, {"execution_id": "other"},
        {"turn_id": None}, {"turn_id": "other"},
    ]:
        with pytest.raises(PermissionError):
            recovered.require_scope(**{**scope, **change})


def test_binding_rejects_ambiguous_or_content_bearing_refs():
    from se.src.runtimes.context.memory_projection import AgentMemoryBinding
    ref = {"memory_id": "a"*64, "expected_revision": 1}
    fields = dict(owner_user_id="qa-owner", session_id="qa-session",
                  execution_id="qa-execution", turn_id="qa-turn", refs=[ref])
    for bad in [
        {"refs": []}, {"refs": [ref, ref]}, {"refs": [ref]*5},
        {"refs": [{**ref, "content": "forged"}]},
        {"refs": [{**ref, "expected_revision": True}]},
        {"turn_id": ""}, {"session_id": ""}, {"owner_user_id": ""},
        {"content": "forged"},
    ]:
        with pytest.raises(ValidationError):
            AgentMemoryBinding.model_validate({**fields, **bad})
