"""RED-first BaseProvider log safety: synthetic-only in-memory HTTP tests."""
import json
from datetime import timedelta

import httpx
import pytest

from se.src.infrastructure.config.schemas import ProviderConfig
from se.src.provider.core.api import ApiType
from se.src.provider.gemini import GeminiProvider

FAKE_KEY = "QA_FAKE_KEY_LOGGING_NOT_REAL_83A1"
FAKE_BODY = "QA_SYNTHETIC_PRIVATE_PROMPT_23E5"
FAKE_ERROR = "QA_SYNTHETIC_REFLECTED_ERROR_7C99"
FAKE_PARAM = "QA_SYNTHETIC_QUERY_SECRET_98C2"
FAKE_HEADER = "QA_SYNTHETIC_OTHER_HEADER_517C"


def provider():
    return GeminiProvider(ProviderConfig(
        enabled=True, api_key=FAKE_KEY,
        base_url="https://generativelanguage.googleapis.com",
    ))


def fake_response(code=200, *, reflected=""):
    result = httpx.Response(
        code,
        json={"error": {"message": reflected}} if code >= 400
        else {"ok": True},
    )
    result._elapsed = timedelta(milliseconds=5)
    return result


def check_no_sensitive_log(capsys):
    stream = capsys.readouterr()
    content = stream.out + stream.err
    for token in (FAKE_KEY, FAKE_BODY, FAKE_ERROR, FAKE_PARAM, FAKE_HEADER):
        assert token not in content, "sensitive marker reached provider logging"


@pytest.mark.asyncio
async def test_send_success_preserves_wire_and_hides_headers_body_and_query(capsys):
    seen = []
    def ok(request):
        seen.append(request)
        return fake_response()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(ok), trust_env=False,
        follow_redirects=False,
    ) as client:
        response = await provider().send(
            client=client, api_type=ApiType.CHAT_COMPLETIONS, timeout=5.0,
            model="gemini-2.5-flash", action="generateContent",
            headers={"Content-Type": "application/json",
                     "X-Trace-Token": FAKE_HEADER},
            params={"session_secret": FAKE_PARAM},
            json={"messages": [{"role": "user", "content": FAKE_BODY}]},
        )
    assert response.status_code == 200 and len(seen) == 1
    assert seen[0].headers["x-goog-api-key"] == FAKE_KEY
    assert seen[0].headers["x-trace-token"] == FAKE_HEADER
    assert FAKE_PARAM in str(seen[0].url)
    assert FAKE_BODY in seen[0].content.decode("utf8")
    check_no_sensitive_log(capsys)


@pytest.mark.asyncio
async def test_send_http_error_does_not_echo_remote_body_or_url(capsys):
    def denied(request):
        return fake_response(403, reflected=FAKE_ERROR + " " + FAKE_KEY)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(denied), trust_env=False,
        follow_redirects=False,
    ) as client:
        with pytest.raises(httpx.HTTPStatusError) as captured:
            await provider().send(
                client=client, api_type=ApiType.CHAT_COMPLETIONS,
                timeout=5.0, model="gemini-2.5-flash",
                action="generateContent",
                params={"key": FAKE_PARAM},
                json={"prompt": FAKE_BODY},
            )
    assert captured.value.response.status_code == 403
    check_no_sensitive_log(capsys)


@pytest.mark.asyncio
async def test_send_connection_exception_does_not_log_url_or_exception(capsys):
    def broken(request):
        raise httpx.ConnectError(
            "Upstream diagnostic " + FAKE_ERROR,
            request=request,
        )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(broken), trust_env=False,
        follow_redirects=False,
    ) as client:
        with pytest.raises(httpx.ConnectError):
            await provider().send(
                client=client, api_type=ApiType.CHAT_COMPLETIONS,
                timeout=5.0, model="gemini-2.5-flash",
                action="generateContent",
                params={"key": FAKE_PARAM},
                json={"prompt": FAKE_BODY},
            )
    check_no_sensitive_log(capsys)


@pytest.mark.asyncio
async def test_stream_error_does_not_log_remote_body_query_or_headers(capsys):
    def denied(request):
        return fake_response(403, reflected=FAKE_ERROR + " " + FAKE_KEY)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(denied), trust_env=False,
        follow_redirects=False,
    ) as client:
        with pytest.raises(httpx.HTTPStatusError) as captured:
            async with provider().send_stream(
                client=client, api_type=ApiType.CHAT_COMPLETIONS,
                timeout=5.0, model="gemini-2.5-flash",
                action="streamGenerateContent",
                headers={"X-Trace-Token": FAKE_HEADER},
                params={"key": FAKE_PARAM},
                json={"prompt": FAKE_BODY},
            ):
                pass
    assert captured.value.response.status_code == 403
    check_no_sensitive_log(capsys)


@pytest.mark.asyncio
async def test_stream_connection_exception_does_not_log_text_or_url(capsys):
    def broken(request):
        raise httpx.ReadError(
            "Transport returned " + FAKE_ERROR, request=request,
        )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(broken), trust_env=False,
        follow_redirects=False,
    ) as client:
        with pytest.raises(httpx.ReadError):
            async with provider().send_stream(
                client=client, api_type=ApiType.CHAT_COMPLETIONS,
                timeout=5.0, model="gemini-2.5-flash",
                action="streamGenerateContent",
                params={"key": FAKE_PARAM},
                json={"prompt": FAKE_BODY},
            ):
                pass
    check_no_sensitive_log(capsys)


@pytest.mark.asyncio
async def test_endpoint_build_error_does_not_log_unsanitized_vars(capsys):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: fake_response()),
        trust_env=False, follow_redirects=False,
    ) as client:
        with pytest.raises(KeyError):
            await provider().send(
                client=client, api_type="v1beta/models/{missing}",
                timeout=5.0, injected_variable=FAKE_BODY,
            )
    check_no_sensitive_log(capsys)

@pytest.mark.asyncio
async def test_stream_success_keeps_content_and_omits_private_data(capsys):
    seen = []
    def ok(request):
        seen.append(request)
        return fake_response()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(ok), trust_env=False,
        follow_redirects=False,
    ) as client:
        async with provider().send_stream(
            client=client, api_type=ApiType.CHAT_COMPLETIONS,
            timeout=5.0, model="gemini-2.5-flash",
            action="streamGenerateContent",
            headers={"X-Trace-Token": FAKE_HEADER},
            params={"key": FAKE_PARAM},
            json={"prompt": FAKE_BODY},
        ) as response:
            assert response.status_code == 200
            assert json.loads(await response.aread()) == {"ok": True}
    assert len(seen) == 1
    assert seen[0].headers["x-goog-api-key"] == FAKE_KEY
    assert FAKE_BODY in seen[0].content.decode("utf8")
    check_no_sensitive_log(capsys)


@pytest.mark.asyncio
async def test_provider_http_error_with_plain_text_body_does_not_log_secret(capsys):
    def denial(request):
        response = httpx.Response(
            429, text="quota denied: " + FAKE_ERROR + " " + FAKE_KEY,
        )
        response._elapsed = timedelta(milliseconds=5)
        return response
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(denial), trust_env=False,
        follow_redirects=False,
    ) as client:
        with pytest.raises(httpx.HTTPStatusError) as raised:
            await provider().send(
                client=client, api_type=ApiType.CHAT_COMPLETIONS,
                timeout=5.0, model="gemini-2.5-flash",
                action="generateContent",
                json={"prompt": FAKE_BODY},
            )
    assert raised.value.response.status_code == 429
    check_no_sensitive_log(capsys)
