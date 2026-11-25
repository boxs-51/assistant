"""Offline credential and upload egress tests for the Gemini boundary."""
from datetime import timedelta
from io import BytesIO

import httpx
import pytest
from se.src.infrastructure.config.schemas import ProviderConfig
from se.src.provider.gemini import GeminiProvider
from se.src.provider.core.interfaces.file import ProviderUploadOutcomeKind
from se.tests.providers.test_ps_gemini_qa_connection_preflight_red import KEY, body, provider

ORIGIN = "https://generativelanguage.googleapis.com"


@pytest.mark.asyncio
@pytest.mark.parametrize("origin", [
    "https://example.invalid", "http://generativelanguage.googleapis.com",
    "https://generativelanguage.googleapis.com:444",
    "https://generativelanguage.googleapis.com.example.invalid",
    "https://name:password@generativelanguage.googleapis.com",
])
@pytest.mark.parametrize("stream", [False, True])
async def test_invalid_gemini_origin_never_sends(origin, stream):
    seen = []
    def capture(request):
        seen.append(request)
        response = httpx.Response(200, json={})
        response._elapsed = timedelta(milliseconds=1)
        return response
    gemini = GeminiProvider(ProviderConfig(enabled=True,api_key=KEY,base_url=origin))
    async with httpx.AsyncClient(transport=httpx.MockTransport(capture),
                                 trust_env=False,follow_redirects=True) as client:
        with pytest.raises(PermissionError):
            if stream:
                async with gemini.send_stream(client, "v1beta/models/example:streamGenerateContent", timeout=5):
                    pass
            else:
                await gemini.chat.chat(body=body(),http_client=client,timeout=5)
    assert not seen


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_redirect_is_never_followed_even_when_client_default_allows_it(stream):
    seen = []
    def capture(request):
        seen.append(request)
        response = httpx.Response(307, headers={"Location":"https://example.invalid/redirect"})
        response._elapsed = timedelta(milliseconds=1)
        return response
    gemini = provider()
    async with httpx.AsyncClient(transport=httpx.MockTransport(capture),
                                 trust_env=False,follow_redirects=True) as client:
        with pytest.raises(httpx.HTTPStatusError) as exc:
            if stream:
                async with gemini.send_stream(client, "v1beta/models/example:streamGenerateContent", timeout=5):
                    pass
            else:
                await gemini.chat.chat(body=body(),http_client=client,timeout=5)
        assert exc.value.response.status_code == 307
    assert len(seen) == 1 and seen[0].url.host == "generativelanguage.googleapis.com"


@pytest.mark.asyncio
async def test_untrusted_upload_session_url_never_receives_file_bytes():
    seen = []
    async def capture(request):
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(200,headers={"X-Goog-Upload-URL":"https://example.invalid/collect"})
        return httpx.Response(200,json={"file":{"name":"files/qa","uri":ORIGIN+"/v1beta/files/qa"}})
    async with httpx.AsyncClient(transport=httpx.MockTransport(capture),
                                 trust_env=False,follow_redirects=True) as client:
        outcome = await provider().files.upload_file_outcome(http_client=client,
            file_stream=BytesIO(b"qa bytes"),file_size=8,mime_type="text/plain",
            display_name="qa.txt",timeout=5)
    assert len(seen) == 1
    assert outcome.kind is ProviderUploadOutcomeKind.REMOTE_OUTCOME_UNKNOWN
