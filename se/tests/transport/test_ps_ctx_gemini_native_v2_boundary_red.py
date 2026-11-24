"""RED-first native Gemini -> ContextEngine summary contract, synthetic only.

httpx.MockTransport: no egress, no API credentials, no personal database.
The QA router returns the UNMODIFIED GatewayResponse from GeminiChat.
"""
import json
from datetime import timedelta

import httpx
import pytest

from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.config.schemas import ProviderConfig
from se.src.provider.exceptions import ResponseValidationError
from se.src.provider.gemini import GeminiProvider
from se.tests.transport.test_ps_ctx_claim_evidence_v2_red import (
    claim_payload,
    propose,
    transcript,
)

MODEL = "gemini-2.5-flash"
FAKE_KEY = "qa-fake-key-no-network"
SQLITE_QUOTE = "Tôi chọn SQLite làm cơ sở dữ liệu của server."


class GeminiNativeRouter:
    """QA-only direct call: never coerce response content or fallback."""

    def __init__(self, payload, *, gemini_parts=None):
        self.gemini_parts = gemini_parts
        self.calls = 0
        self.requests = []
        self.responses = []
        self.payload = payload
        self.provider = GeminiProvider(ProviderConfig(
            enabled=True,
            api_key=FAKE_KEY,
            base_url="https://generativelanguage.googleapis.com",
        ))

    async def execute_with_fallback(self, client, body, **kwargs):
        self.calls += 1
        self.owner_user_id = kwargs.get("owner_user_id")
        self.input_body = body
        result = await self.provider.chat.chat(
            body=body, http_client=client, timeout=5.0,
        )
        self.responses.append(result)
        return result

    def fake_transport(self):
        def respond(request):
            self.requests.append(request)
            response = httpx.Response(200, json={
                "modelVersion": MODEL,
                "candidates": [{
                    "content": {"role": "model", "parts": (
                        self.gemini_parts if self.gemini_parts is not None
                        else [{"text": self.payload}]
                    )},
                    "finishReason": "STOP",
                }],
                "usageMetadata": {
                    "promptTokenCount": 45,
                    "candidatesTokenCount": 50,
                    "totalTokenCount": 95,
                },
            })
            response._elapsed = timedelta(milliseconds=4)
            return response
        return httpx.MockTransport(respond)


def _owner():
    return Identity(user_id="owner", auth_type="jwt")


def _assert_only_synthetic_transport(router):
    assert router.calls == 1
    assert router.owner_user_id == "owner"
    assert len(router.requests) == 1
    req = router.requests[0]
    assert req.method == "POST"
    assert str(req.url) == (
        "https://generativelanguage.googleapis.com/v1beta/"
        "models/gemini-2.5-flash:generateContent"
    )
    assert req.headers["x-goog-api-key"] == FAKE_KEY
    assert FAKE_KEY not in str(req.url)
    native = json.loads(req.content)
    assert "systemInstruction" in native
    assert "Summarize only the conversation evidence" in (
        native["systemInstruction"]["parts"][0]["text"]
    )
    assert "New transcript evidence" in (
        native["contents"][0]["parts"][0]["text"]
    )
    assert not any("metadata" in item for item in native["contents"])


def _model_text(payload):
    return json.dumps(payload, ensure_ascii=False)


@pytest.mark.asyncio
async def test_gemini_text_response_is_structured_gateway_content():
    """Baseline PASS: characterize adapter output without flattening."""
    payload = _model_text(claim_payload("SQLite", SQLITE_QUOTE, 1))
    router = GeminiNativeRouter(payload)
    body = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": "Synthetic fixture only."},
            {"role": "user", "content": SQLITE_QUOTE},
        ],
        "config": {"max_tokens": 256},
    }
    async with httpx.AsyncClient(
        transport=router.fake_transport(),
        trust_env=False, follow_redirects=False, timeout=5.0,
    ) as client:
        result = await router.provider.chat.chat(
            body=body, http_client=client, timeout=5.0,
        )
    assert len(router.requests) == 1
    assert router.requests[0].headers["x-goog-api-key"] == FAKE_KEY
    assert result.metadata.provider == "gemini"
    assert result.usage.total_tokens == 95
    parts = result.choices[0].message.content
    assert isinstance(parts, list)
    assert len(parts) == 1
    assert parts[0].text == payload
    assert isinstance(parts[0].text, str)


@pytest.mark.asyncio
async def test_native_v2_from_gemini_gateway_response_persists_verified_claim():
    """RED: an unmodified real GatewayResponse must work end-to-end."""
    engine, repo, uow = transcript([
        ("user", SQLITE_QUOTE),
        ("assistant", "Đã ghi nhận lựa chọn SQLite."),
    ])
    original = [dict(m.content) for m in repo.messages]
    router = GeminiNativeRouter(
        _model_text(claim_payload("SQLite", SQLITE_QUOTE, 1))
    )
    async with httpx.AsyncClient(
        transport=router.fake_transport(),
        trust_env=False, follow_redirects=False, timeout=5.0,
    ) as client:
        try:
            record = await engine.summarize_session(
                "qa-summary", router, client,
                identity=_owner(), model=MODEL,
            )
        finally:
            _assert_only_synthetic_transport(router)
            assert [m.content for m in repo.messages] == original

    assert record["version"] == 2
    assert repo.session.metadata_json["summary_v2"] == record
    assert record["claims"][0]["value"] == "SQLite"
    assert record["claims"][0]["evidence"][0]["message_id"] == "qa-m1"
    assert uow.commits == 1


@pytest.mark.asyncio
async def test_native_v2_gemini_correction_supersedes_sqlite():
    """RED: a corrected Owner decision survives native Gemini response."""
    correction = "Tôi đính chính: bỏ SQLite, từ giờ hãy dùng PostgreSQL."
    engine, repo, uow = transcript([
        ("user", SQLITE_QUOTE),
        ("assistant", "Đã ghi nhận SQLite."),
        ("user", correction),
        ("assistant", "Đã ghi nhận thay đổi."),
    ])
    router = GeminiNativeRouter(_model_text(
        claim_payload("PostgreSQL", correction, 3, supersedes=(1,))
    ))
    async with httpx.AsyncClient(
        transport=router.fake_transport(),
        trust_env=False, follow_redirects=False, timeout=5.0,
    ) as client:
        try:
            record = await engine.summarize_session(
                "qa-summary", router, client,
                identity=_owner(), model=MODEL,
            )
        finally:
            _assert_only_synthetic_transport(router)

    assert record["version"] == 2
    assert record["claims"][0]["value"] == "PostgreSQL"
    assert record["claims"][0]["supersedes_sequences"] == [1]
    assert record["claims"][0]["evidence"][0]["sequence"] == 3
    assert uow.commits == 1
    assert repo.session.metadata_json["summary_v2"] == record


@pytest.mark.asyncio
async def test_native_gemini_rejects_forged_v2_without_sql_write():
    """Safety baseline: invalid source references must never be committed."""
    engine, repo, uow = transcript([
        ("user", SQLITE_QUOTE),
        ("assistant", "Đã ghi nhận SQLite."),
    ])
    router = GeminiNativeRouter(_model_text(
        claim_payload("SQLite", SQLITE_QUOTE, 999)
    ))
    async with httpx.AsyncClient(
        transport=router.fake_transport(),
        trust_env=False, follow_redirects=False, timeout=5.0,
    ) as client:
        # Must reach the canonical evidence validator, not merely reject a list.
        with pytest.raises(
            ValueError, match="Missing or unauthorized user evidence sequence"
        ):
            await engine.summarize_session(
                "qa-summary", router, client,
                identity=_owner(), model=MODEL,
            )
    _assert_only_synthetic_transport(router)
    assert uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}


@pytest.mark.asyncio
async def test_native_gemini_v1_text_compatibility_is_not_broken():
    """RED: even valid v1 prose should remain readable via Gateway DTO."""
    engine, repo, uow = transcript([
        ("user", SQLITE_QUOTE),
        ("assistant", "Đã ghi nhận SQLite."),
    ])
    router = GeminiNativeRouter("Người dùng đã chọn SQLite.")
    async with httpx.AsyncClient(
        transport=router.fake_transport(),
        trust_env=False, follow_redirects=False, timeout=5.0,
    ) as client:
        try:
            record = await engine.summarize_session(
                "qa-summary", router, client,
                identity=_owner(), model=MODEL,
            )
        finally:
            _assert_only_synthetic_transport(router)
    assert record["version"] == 1
    assert repo.session.metadata_json["summary_v1"] == record
    assert uow.commits == 1

@pytest.mark.asyncio
async def test_control_existing_string_candidate_can_commit_verified_v2():
    """Control PASS: ContextEngine v2 validation already handles str text."""
    engine, repo, uow = transcript([
        ("user", SQLITE_QUOTE),
        ("assistant", "Đã ghi nhận lựa chọn SQLite."),
    ])
    record, fake_model = await propose(
        engine, claim_payload("SQLite", SQLITE_QUOTE, 1)
    )
    assert fake_model.calls == 1
    assert record["version"] == 2
    assert record["claims"][0]["value"] == "SQLite"
    assert repo.session.metadata_json["summary_v2"] == record
    assert uow.commits == 1


@pytest.mark.asyncio
async def test_native_gemini_split_text_parts_preserve_v2_payload():
    """RED: two pure text parts must preserve ordered summary JSON."""
    engine, repo, uow = transcript([
        ("user", SQLITE_QUOTE),
        ("assistant", "Đã ghi nhận lựa chọn SQLite."),
    ])
    payload = _model_text(claim_payload("SQLite", SQLITE_QUOTE, 1))
    midpoint = len(payload) // 2
    router = GeminiNativeRouter(payload, gemini_parts=[
        {"text": payload[:midpoint]},
        {"text": payload[midpoint:]},
    ])
    async with httpx.AsyncClient(
        transport=router.fake_transport(),
        trust_env=False, follow_redirects=False, timeout=5.0,
    ) as client:
        try:
            record = await engine.summarize_session(
                "qa-summary", router, client, identity=_owner(), model=MODEL,
            )
        finally:
            _assert_only_synthetic_transport(router)
    assert record["version"] == 2
    assert record["claims"][0]["value"] == "SQLite"
    assert repo.session.metadata_json["summary_v2"] == record
    assert uow.commits == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("unsafe_parts,expected_error", [
    (
        [
            {"thought": True, "text": "internal reasoning is not evidence"},
            {"text": "PLACEHOLDER"},
        ],
        ValueError,
    ),
    (
        [
            {"functionCall": {"name": "lookup", "args": {"q": "synthetic"}}},
            {"text": "PLACEHOLDER"},
        ],
        ResponseValidationError,
    ),
])
async def test_native_gemini_mixed_nontext_is_rejected_without_write(
    unsafe_parts, expected_error,
):
    """Safety guard: do not flatten reasoning/tool output into SQL evidence."""
    engine, repo, uow = transcript([
        ("user", SQLITE_QUOTE),
        ("assistant", "Đã ghi nhận lựa chọn SQLite."),
    ])
    payload = _model_text(claim_payload("SQLite", SQLITE_QUOTE, 1))
    parts = [
        {"text": payload} if part.get("text") == "PLACEHOLDER" else part
        for part in unsafe_parts
    ]
    router = GeminiNativeRouter(payload, gemini_parts=parts)
    async with httpx.AsyncClient(
        transport=router.fake_transport(),
        trust_env=False, follow_redirects=False, timeout=5.0,
    ) as client:
        with pytest.raises(expected_error):
            await engine.summarize_session(
                "qa-summary", router, client, identity=_owner(), model=MODEL,
            )
    _assert_only_synthetic_transport(router)
    assert uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}


# Synthetic boundary safety cases for ContextEngine's native content handling.
from types import SimpleNamespace
from se.src.domain.schemas.message import MessageContentPart
from se.src.domain.schemas.enums import MessageContentType


class FixedSummaryRouter:
    def __init__(self, choices):
        self.choices = choices

    async def execute_with_fallback(self, client, body, **kwargs):
        return SimpleNamespace(choices=self.choices)


def _choice(parts, *, role="assistant", finish="stop", calls=None, results=None):
    return SimpleNamespace(
        message=SimpleNamespace(content=parts, role=role, tool_calls=calls,
                                tool_results=results),
        finish_reason=finish,
    )


@pytest.mark.parametrize("case", [
    "thinking", "tool_result", "image", "audio", "video", "file", "url",
    "raw_dict", "empty", "missing_text",
    "data_payload", "too_many_parts", "too_many_chars", "code_fence",
    "wrong_role", "length", "safety", "unknown_finish",
    "tool_calls", "tool_results", "multiple_choices", "no_choices",
])
@pytest.mark.asyncio
async def test_boundary_fail_closed_without_metadata_write(case):
    engine, repo, uow = transcript([
        ("user", SQLITE_QUOTE), ("assistant", "Đã ghi nhận SQLite."),
    ])
    payload = _model_text(claim_payload("SQLite", SQLITE_QUOTE, 1))
    part = MessageContentPart(type=MessageContentType.TEXT, text=payload)
    parts, kw = [part], {}
    if case == "thinking":
        parts = [MessageContentPart(type=MessageContentType.THINKING,
                                    text="private reasoning"), part]
    elif case == "tool_result":
        parts = [MessageContentPart(type=MessageContentType.TOOL_RESULT), part]
    elif case in ("image", "audio", "video", "file", "url"):
        parts = [MessageContentPart(type=MessageContentType(case)), part]
    elif case == "raw_dict":
        parts = [{"type": "text", "text": payload}]
    elif case == "empty":
        parts = []
    elif case == "missing_text":
        parts = [MessageContentPart(type=MessageContentType.TEXT)]
    elif case == "data_payload":
        parts = [SimpleNamespace(type=MessageContentType.TEXT,
                                 text=payload, data=object())]
    elif case == "too_many_parts":
        parts = [part] * 65
    elif case == "too_many_chars":
        parts = [MessageContentPart(type=MessageContentType.TEXT,
                                    text="x" * 16385)]
    elif case == "code_fence":
        fence = chr(96) * 3
        parts = [part, MessageContentPart(type=MessageContentType.TEXT,
                 text=fence[:1]), MessageContentPart(
                 type=MessageContentType.TEXT, text=fence[1:] + "python")]
    elif case == "wrong_role":
        kw["role"] = "tool"
    elif case in ("length", "safety", "unknown_finish"):
        kw["finish"] = {"length": "length", "safety": "content_filter",
                        "unknown_finish": "unknown"}[case]
    elif case == "tool_calls":
        kw["calls"] = [object()]
    elif case == "tool_results":
        kw["results"] = [object()]
    choices = [_choice(parts, **kw)]
    if case == "multiple_choices":
        choices.append(_choice([part]))
    elif case == "no_choices":
        choices = []
    router = FixedSummaryRouter(choices)
    original = [dict(m.content) for m in repo.messages]
    with pytest.raises(ValueError):
        await engine.summarize_session("qa-summary", router, object(),
                                       identity=_owner(), model=MODEL)
    assert uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}
    assert [m.content for m in repo.messages] == original


@pytest.mark.asyncio
async def test_boundary_exactly_64_parts_keeps_json_without_separators():
    engine, repo, uow = transcript([
        ("user", SQLITE_QUOTE), ("assistant", "Đã ghi nhận SQLite."),
    ])
    payload = _model_text(claim_payload("SQLite", SQLITE_QUOTE, 1))
    pieces = [payload[i:i + 1] for i in range(63)] + [payload[63:]]
    assert len(pieces) == 64
    parts = [MessageContentPart(type=MessageContentType.TEXT, text=s)
             for s in pieces]
    record = await engine.summarize_session(
        "qa-summary", FixedSummaryRouter([_choice(parts)]), object(),
        identity=_owner(), model=MODEL,
    )
    assert record["version"] == 2
    assert record["claims"][0]["value"] == "SQLite"
    assert repo.session.metadata_json["summary_v2"] == record
    assert uow.commits == 1


@pytest.mark.parametrize("unsafe_part", [
    {"codeExecutionResult": {"output": "synthetic stdout"}},
    {"executableCode": {"language": "PYTHON", "code": "print(1)"}},
])
@pytest.mark.asyncio
async def test_native_gemini_code_execution_lowered_to_text_is_rejected(unsafe_part):
    engine, repo, uow = transcript([
        ("user", SQLITE_QUOTE), ("assistant", "Đã ghi nhận SQLite."),
    ])
    payload = _model_text(claim_payload("SQLite", SQLITE_QUOTE, 1))
    router = GeminiNativeRouter(payload, gemini_parts=[
        {"text": payload},
        unsafe_part,
    ])
    async with httpx.AsyncClient(
        transport=router.fake_transport(),
        trust_env=False, follow_redirects=False, timeout=5.0,
    ) as client:
        with pytest.raises(ValueError, match="fenced summary content"):
            await engine.summarize_session(
                "qa-summary", router, client, identity=_owner(), model=MODEL,
            )
    _assert_only_synthetic_transport(router)
    assert uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}
