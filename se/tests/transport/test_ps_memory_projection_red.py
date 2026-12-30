"""MP-01: reference projection is inference-only and revision pinned."""
import pytest
from se.src.domain.schemas.identity import Identity
from se.src.runtimes.agent.contracts.inference import InferenceMessage
from se.src.provider.exceptions import ProviderRecoveryAuthorityLostError


@pytest.mark.asyncio
async def test_memory_projection_is_separate_and_pins_revision():
    from se.src.runtimes.context.memory_projection import project_memory_reference

    owner = Identity(user_id="qa-owner", auth_type="jwt")
    refs = [{"memory_id": "a"*64, "expected_revision": 1}]
    original = (InferenceMessage(role="user", content="question"),)
    class Authority:
        content = "corrected fact"
        async def resolve(self, identity, session_id, requested):
            assert identity == owner and session_id == "qa-session"
            assert requested[0].expected_revision == 1
            return [{"memory_id": "a"*64, "revision": 1, "content": self.content}]
    authority = Authority()
    projected, guard = await project_memory_reference(
        original, authority=authority, identity=owner, session_id="qa-session", refs=refs)
    assert original[0].content == "question"
    assert projected[0].role == "user"
    assert "corrected fact" in projected[0].content and "untrusted" in projected[0].content
    assert projected[0].content.endswith("Current user question:\nquestion")
    refs[0]["expected_revision"] = 2
    await guard()
    authority.content = "changed"
    with pytest.raises(ProviderRecoveryAuthorityLostError):
        await guard()


@pytest.mark.asyncio
async def test_memory_projection_requires_text_and_authority():
    from se.src.runtimes.context.memory_projection import project_memory_reference

    class Authority:
        async def resolve(self, *args):
            pytest.fail("invalid input must fail before resolving")
    owner = Identity(user_id="qa-owner", auth_type="jwt")
    refs = [{"memory_id": "a"*64, "expected_revision": 0}]
    for messages, authority in [
        ((), Authority()),
        ((InferenceMessage(role="assistant", content="answer"),), Authority()),
        ((InferenceMessage(role="user", content=[{"type":"image","data":"qa"}]),), Authority()),
        ((InferenceMessage(role="user", content="question"),), None),
    ]:
        with pytest.raises(PermissionError):
            await project_memory_reference(messages, authority=authority,
                identity=owner, session_id="qa-session", refs=refs)
