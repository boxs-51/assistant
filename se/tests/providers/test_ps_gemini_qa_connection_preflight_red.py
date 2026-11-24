"""Gemini QA security preflight: fake key and no-network HTTP transport."""
import json
from datetime import timedelta

import httpx
import pytest

from se.src.infrastructure.config.schemas import ProviderConfig
from se.src.provider.gemini import GeminiProvider

KEY = "QA_FAKE_KEY_FOR_SECURITY_TEST_NOT_A_CREDENTIAL"
URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"


def provider():
    return GeminiProvider(ProviderConfig(
        enabled=True, api_key=KEY,
        base_url="https://generativelanguage.googleapis.com",
    ))


def body():
    return {
        "model": "gemini-2.5-flash",
        "config": {"max_tokens": 32, "temperature": 0},
        "messages": [
            {"role": "system", "content": "Use only synthetic verified choices."},
            {"role": "assistant", "content": "storage.database: SQLite",
             "metadata": {"source_kind": "SESSION_SUMMARY",
                          "source_digest": "a" * 64}},
            {"role": "user", "content": "Which database did the Owner choose?"},
        ],
    }

@pytest.mark.asyncio
async def test_header_origin_payload_mapping_and_fake_response(capsys):
    requests = []

    def capture(request):
        requests.append(request)
        response = httpx.Response(200, json={
            "modelVersion": "gemini-2.5-flash",
            "candidates": [{"content": {"role": "model",
                                      "parts": [{"text": "SQLite"}]},
                            "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 20,
                              "candidatesTokenCount": 2,
                              "totalTokenCount": 22},
        })
        response._elapsed = timedelta(milliseconds=5)
        return response

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(capture),
        trust_env=False, follow_redirects=False, timeout=5.0,
    ) as client:
        result = await provider().chat.chat(
            body=body(), http_client=client, timeout=5.0)
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == URL
    assert request.headers["x-goog-api-key"] == KEY
    assert KEY not in str(request.url)
    encoded = json.dumps(json.loads(request.content))
    assert "SESSION_SUMMARY" not in encoded
    assert "source_digest" not in encoded
    assert result.metadata.provider == "gemini"
    assert result.usage.total_tokens == 22
    assert result.choices[0].message.content[0].text == "SQLite"
    output = capsys.readouterr()
    assert KEY not in output.out + output.err

@pytest.mark.asyncio
async def test_reflected_credential_must_not_appear_in_error_logs(capsys):
    """RED security gate: remote error text is untrusted."""
    def blocked(request):
        response = httpx.Response(403, json={
            "error": {"message": "rejected token " + KEY},
        })
        response._elapsed = timedelta(milliseconds=5)
        return response

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(blocked),
        trust_env=False, follow_redirects=False, timeout=5.0,
    ) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await provider().chat.chat(
                body=body(), http_client=client, timeout=5.0)
    output = capsys.readouterr()
    assert KEY not in output.out + output.err

@pytest.mark.asyncio
async def test_scoped_qa_logging_suppression_prevents_error_echo(monkeypatch, capsys):
    """A test-only log sink can protect QA even when Gemini echoes text."""
    import se.src.provider.core.provider as provider_module

    class QaSilentSink:
        def debug(self, *_args, **_kw): pass
        def info(self, *_args, **_kw): pass
        def warning(self, *_args, **_kw): pass
        def error(self, *_args, **_kw): pass

    monkeypatch.setattr(provider_module, "logger", QaSilentSink())

    def fake_error(request):
        response = httpx.Response(403, json={
            "error": {"message": "rejected token " + KEY},
        })
        response._elapsed = timedelta(milliseconds=5)
        return response

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(fake_error),
        trust_env=False, follow_redirects=False, timeout=5.0,
    ) as client:
        with pytest.raises(httpx.HTTPStatusError) as caught:
            await provider().chat.chat(
                body=body(), http_client=client, timeout=5.0)
    assert caught.value.response.status_code == 403
    logs = capsys.readouterr()
    assert KEY not in logs.out + logs.err
