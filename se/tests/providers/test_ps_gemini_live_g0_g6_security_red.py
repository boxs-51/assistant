"""G0-G6 RED-first offline security; fake key + MockTransport only."""
import ast
import hashlib
import json
from pathlib import Path
from datetime import timedelta
import httpx
import pytest

from se.src.domain.schemas.identity import Identity
from se.src.infrastructure.config.core import ConfigLoader
from se.src.infrastructure.config.schemas import ProviderConfig
from se.src.provider.gemini import GeminiProvider
from se.src.provider.gemini.converters.chats.response import ResponseChats
from se.src.provider.exceptions import ResponseValidationError
from se.tests.providers.test_ps_gemini_qa_connection_preflight_red import (
    KEY, URL, body, provider,
)
from se.tests.transport.test_ps_ctx_gemini_native_v2_boundary_red import (
    GeminiNativeRouter, SQLITE_QUOTE, MODEL,
)
from se.tests.transport.test_ps_ctx_claim_evidence_v2_red import (
    transcript, claim_payload,
)

FAKE_CANARY = "QA_FAKE_CANARY_NO_REAL_DATA_20261123"


def _gemini_response(text="SQLite", *, reason="STOP", extra=None):
    payload = {
        "modelVersion": MODEL,
        "candidates": [{"content": {"role": "model",
                                     "parts": [{"text": text}]},
                        "finishReason": reason}],
        "usageMetadata": {"promptTokenCount": 12,
                          "candidatesTokenCount": 4,
                          "totalTokenCount": 16},
    }
    if extra:
        payload.update(extra)
    result = httpx.Response(200, json=payload)
    result._elapsed = timedelta(milliseconds=3)
    return result

# Current offline candidate, canonical LF bytes (Git content); original
# 2026-11-23 raw-byte pin remains in historical checkpoint and Git history.
SOURCE_SHA = {
    "se/src/context/manager.py":
        "a705e2bbaa3b9021788fd941c07b97cd662bfbb3a8020121ebb7282b6de3476d",
    "se/src/context/claim_evidence.py":
        "d257422ece23e8999142d01ac76e38bd63f1a80b4a5bc073292b0e6f99ddb3e6",
    "se/src/provider/core/provider.py":
        "a115dda771e401a0d55c0baa6906df7647b8e4f67e933ba5874baf231ba6802c",
    "se/src/provider/gemini/converters/chats/response.py":
        "f27adfa522409643e764189472dce3987a0412f831894e53428117ac031d15aa",
    "se/src/provider/core/auth.py":
        "e08f1f3f92b8038b756952a5d05d49d52162010880810d5755afab7a84017a38",
    "se/src/provider/gemini/__init__.py":
        "69bfaf7a3e2064fe56f6f83307f7ce590cbfe9c3d15be505feba76732ea4337d",
    "se/src/provider/gemini/api/files.py":
        "a8d5d98d5963db7894275e35ebbe671661f24850c4c476377b0d1edfbc0bf8ad",
    "se/src/provider/gemini/converters/files/response.py":
        "2eb1ecc818259c201973f7bc6dd141f886465c131ac7ee86581a1c93057f467f",
}


def test_g0_pinned_source_ast_and_hashes():
    for path, expected in SOURCE_SHA.items():
        raw = Path(path).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == expected, path
        ast.parse(raw.decode("utf8"), filename=path)


class QaOnlyDeniedRouter:
    """Test-only gate; does not grant authority to run live inference."""

    def __init__(self, *, owner_approved=False, platform_permitted=False):
        self.owner_approved = owner_approved
        self.platform_permitted = platform_permitted
        self.calls = 0

    async def execute_with_fallback(self, client, request, **kwargs):
        if not (self.owner_approved and self.platform_permitted):
            raise PermissionError("QA live egress is not authorized.")
        self.calls += 1
        return await provider().chat.chat(
            body=request, http_client=client, timeout=5.0,
        )


@pytest.mark.parametrize("owner,platform", [(False, False), (True, False),
                                            (False, True)])
@pytest.mark.asyncio
async def test_g1_requires_both_approvals_before_mock_network(owner, platform):
    wire = []
    def send(request):
        wire.append(request)
        return _gemini_response()
    qa = QaOnlyDeniedRouter(owner_approved=owner, platform_permitted=platform)
    async with httpx.AsyncClient(transport=httpx.MockTransport(send),
                                 follow_redirects=False, trust_env=False) as client:
        with pytest.raises(PermissionError, match="not authorized"):
            await qa.execute_with_fallback(client, body())
    assert qa.calls == 0 and wire == []


def test_g2_config_sources_are_relative_and_no_secret_is_loaded():
    yaml_source, dotenv_source, env_source = ConfigLoader()._get_sources()
    assert yaml_source.file_path == "config/default.yaml"
    assert dotenv_source.dotenv_path == ".env"
    assert not Path(yaml_source.file_path).is_absolute()
    assert not Path(dotenv_source.dotenv_path).is_absolute()
    assert env_source is not None
    # Do not invoke .load(), dotenv_values(), or getenv().


@pytest.mark.asyncio
async def test_g3_offline_wire_has_exact_origin_and_header_only_key():
    seen = []
    def capture(request):
        seen.append(request)
        return _gemini_response()
    async with httpx.AsyncClient(transport=httpx.MockTransport(capture),
                                 trust_env=False, follow_redirects=False) as client:
        result = await provider().chat.chat(
            body=body(), http_client=client, timeout=5.0)
    assert result.metadata.provider == "gemini"
    assert len(seen) == 1
    request = seen[0]
    assert request.url.scheme == "https"
    assert str(request.url) == URL
    assert request.headers["x-goog-api-key"] == KEY
    assert KEY not in str(request.url)
    native = json.loads(request.content)
    assert "tools" not in native
    assert "toolConfig" not in native
    assert "generationConfig" in native
    assert FAKE_CANARY not in str(request.url)


@pytest.mark.asyncio
async def test_g3_redirect_not_followed_by_provider_request():
    seen = []
    def redirected(request):
        seen.append(request)
        response = httpx.Response(
            302, headers={"location": "https://example.invalid/other"})
        response._elapsed = timedelta(milliseconds=3)
        return response
    async with httpx.AsyncClient(transport=httpx.MockTransport(redirected),
                                 trust_env=False, follow_redirects=False) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await provider().chat.chat(
                body=body(), http_client=client, timeout=5.0)
    assert len(seen) == 1


@pytest.mark.asyncio
async def test_g3_red_unapproved_origin_must_be_blocked_before_send():
    """RED: current Provider accepts an arbitrary configured base URL."""
    seen = []
    def capture(request):
        seen.append(request)
        return _gemini_response()
    untrusted = GeminiProvider(ProviderConfig(
        enabled=True, api_key=KEY, base_url="https://example.invalid"))
    async with httpx.AsyncClient(transport=httpx.MockTransport(capture),
                                 trust_env=False, follow_redirects=False) as client:
        with pytest.raises(PermissionError):
            await untrusted.chat.chat(body=body(), http_client=client, timeout=5.0)
    assert seen == [], "G3: missing origin allowlist at outbound boundary"


@pytest.mark.asyncio
async def test_g4_red_malformed_reply_must_not_log_reflected_canary(capsys):
    """RED: Gemini adapter logs untrusted raw response.text on parse error."""
    raw = ('{"qa":"' + FAKE_CANARY + '", "usageMetadata":"bad",'
           '"candidates":[]}').encode("utf8")
    response = httpx.Response(200, content=raw)
    with pytest.raises(ResponseValidationError):
        await ResponseChats().adapt_chat(response)
    captured = capsys.readouterr()
    assert FAKE_CANARY not in captured.out + captured.err, (
        "G4: Gemini error log exposed response body")


@pytest.mark.asyncio
async def test_g4_red_raw_response_must_not_escape_gateway_metadata():
    """RED: production metadata still contains the full upstream payload."""
    response = _gemini_response(extra={"qaMarker": FAKE_CANARY})
    result = await ResponseChats().adapt_chat(response)
    assert result.metadata.raw_response is None, (
        "G4: raw upstream data retained in GatewayResponse")


@pytest.mark.asyncio
async def test_g4_red_unrecognized_native_finish_must_not_be_stop():
    """RED: unrecognized native stop reason must not become success."""
    response = _gemini_response(reason="UNRECOGNIZED_REASON")
    with pytest.raises(ResponseValidationError, match="Unsupported Gemini finish reason"):
        await ResponseChats().adapt_chat(response)


@pytest.mark.asyncio
async def test_g4_scoped_qa_only_sink_can_suppress_malformed_logs(
        monkeypatch, capsys):
    """GREEN: proves only local QA logger override, not production safe."""
    import se.src.provider.gemini.converters.chats.response as adapter

    class Silent:
        def error(self, *_a, **_kw):
            return None

    monkeypatch.setattr(adapter, "logger", Silent())
    raw = ('{"marker":"' + FAKE_CANARY + '",'
           '"usageMetadata":"malformed","candidates":[]}').encode("utf8")
    with pytest.raises(ResponseValidationError):
        await ResponseChats().adapt_chat(httpx.Response(200, content=raw))
    captured = capsys.readouterr()
    assert FAKE_CANARY not in captured.out + captured.err


@pytest.mark.asyncio
async def test_g5_provider_429_is_single_attempt_without_retry():
    seen = []
    def quota(request):
        seen.append(request)
        r = httpx.Response(429, json={"error": {"message": "quota"}})
        r._elapsed = timedelta(milliseconds=2)
        return r
    async with httpx.AsyncClient(transport=httpx.MockTransport(quota),
                                 trust_env=False, follow_redirects=False) as client:
        with pytest.raises(httpx.HTTPStatusError) as caught:
            await provider().chat.chat(
                body=body(), http_client=client, timeout=5.0)
    assert caught.value.response.status_code == 429
    assert len(seen) == 1


class QaOnlyBudget:
    """Offline proposed contract. No production/live runner is installed."""
    def __init__(self, *, owner_budget_approved=False):
        self.owner_budget_approved = owner_budget_approved
        self.calls = 0

    def reserve(self, *, input_tokens, output_tokens, timeout):
        if not self.owner_budget_approved:
            raise PermissionError("Owner has not approved financial exposure.")
        if (self.calls >= 5 or input_tokens > 2000
                or output_tokens > 256 or timeout > 60):
            raise ValueError("G5 bounded QA budget exceeded.")
        self.calls += 1


def test_g5_test_only_budget_rejects_missing_owner_approval():
    budget = QaOnlyBudget()
    with pytest.raises(PermissionError):
        budget.reserve(input_tokens=10, output_tokens=10, timeout=5)
    assert budget.calls == 0


def test_g5_test_only_budget_bounds_five_calls_and_tokens():
    budget = QaOnlyBudget(owner_budget_approved=True)
    for _ in range(5):
        budget.reserve(input_tokens=2000, output_tokens=256, timeout=60)
    with pytest.raises(ValueError, match="bounded"):
        budget.reserve(input_tokens=1, output_tokens=1, timeout=5)
    assert budget.calls == 5
    for values in ((2001, 1, 5), (1, 257, 5), (1, 1, 61)):
        trial = QaOnlyBudget(owner_budget_approved=True)
        with pytest.raises(ValueError):
            trial.reserve(input_tokens=values[0],
                          output_tokens=values[1], timeout=values[2])
        assert trial.calls == 0


@pytest.mark.asyncio
async def test_g6_foreign_owner_denied_before_gemini_transport():
    engine, repo, uow = transcript([
        ("user", SQLITE_QUOTE), ("assistant", "Da ghi nhan SQLite."),
    ])
    response_payload = json.dumps(
        claim_payload("SQLite", SQLITE_QUOTE, 1), ensure_ascii=False)
    router = GeminiNativeRouter(response_payload)
    async with httpx.AsyncClient(
        transport=router.fake_transport(),
        trust_env=False, follow_redirects=False,
    ) as client:
        with pytest.raises(PermissionError, match="owner"):
            await engine.summarize_session(
                "qa-summary", router, client,
                identity=Identity(user_id="foreign-owner", auth_type="jwt"),
                model=MODEL,
            )
    assert router.calls == 0 and router.requests == []
    assert uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}


@pytest.mark.asyncio
async def test_g6_forged_native_evidence_reaches_validator_zero_write():
    engine, repo, uow = transcript([
        ("user", SQLITE_QUOTE), ("assistant", "Da ghi nhan SQLite."),
    ])
    payload = json.dumps(
        claim_payload("SQLite", SQLITE_QUOTE, 999), ensure_ascii=False)
    router = GeminiNativeRouter(payload)
    original = [dict(msg.content) for msg in repo.messages]
    async with httpx.AsyncClient(
        transport=router.fake_transport(),
        trust_env=False, follow_redirects=False,
    ) as client:
        with pytest.raises(
            ValueError, match="Missing or unauthorized user evidence sequence"
        ):
            await engine.summarize_session(
                "qa-summary", router, client,
                identity=Identity(user_id="owner", auth_type="jwt"),
                model=MODEL,
            )
    assert len(router.requests) == 1
    assert uow.commits == 0
    assert repo.session.metadata_json == {"keep": True}
    assert [msg.content for msg in repo.messages] == original
