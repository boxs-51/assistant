"""Gemini file diagnostics and delete outcomes never trust exception text."""
from io import BytesIO
from datetime import timedelta
import httpx
import pytest
from se.src.provider.gemini.converters.files.response import ResponseFiles
from se.tests.providers.test_ps_gemini_qa_connection_preflight_red import provider

CANARY = "QA_SYNTHETIC_PRIVATE_FILE_20261125"


@pytest.mark.asyncio
async def test_gemini_file_adapter_does_not_log_error_body_or_file_identity(capsys):
    with pytest.raises(ValueError) as denied:
        await ResponseFiles().adapt_file_upload_response(httpx.Response(400,text=CANARY))
    assert CANARY not in str(denied.value)
    result = await ResponseFiles().adapt_file_upload_response(
        {"file":{"name":"files/"+CANARY,"uri":"https://example.invalid/"+CANARY}})
    assert result.id == CANARY
    captured = capsys.readouterr()
    assert CANARY not in captured.out+captured.err


@pytest.mark.asyncio
async def test_gemini_upload_failure_does_not_log_private_filename_or_error(capsys):
    async def send(request):
        raise httpx.ConnectError(CANARY, request=request)
    async with httpx.AsyncClient(transport=httpx.MockTransport(send),trust_env=False) as client:
        with pytest.raises(httpx.ConnectError):
            await provider().files.upload_file(http_client=client,file_stream=BytesIO(b"qa"),
                file_size=2,mime_type="text/plain",display_name=CANARY,timeout=5)
    captured = capsys.readouterr()
    assert CANARY not in captured.out+captured.err


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [404, 403, 500])
async def test_delete_only_real_404_is_idempotent_success(status,capsys):
    def send(request):
        response = httpx.Response(status,text="404 "+CANARY)
        response._elapsed = timedelta(milliseconds=1)
        return response
    async with httpx.AsyncClient(transport=httpx.MockTransport(send),trust_env=False) as client:
        if status==404:
            assert await provider().files.delete_file(http_client=client,file_name=CANARY+"404",timeout=5)
        else:
            with pytest.raises(httpx.HTTPStatusError) as denied:
                await provider().files.delete_file(http_client=client,file_name=CANARY+"404",timeout=5)
            assert denied.value.response.status_code==status
    captured=capsys.readouterr()
    assert CANARY not in captured.out+captured.err


@pytest.mark.asyncio
async def test_delete_transport_error_with_404_in_text_is_not_success():
    async def send(request):
        raise httpx.ConnectError("synthetic 404 transport failure",request=request)
    async with httpx.AsyncClient(transport=httpx.MockTransport(send),trust_env=False) as client:
        with pytest.raises(httpx.ConnectError):
            await provider().files.delete_file(http_client=client,file_name="qa",timeout=5)


@pytest.mark.asyncio
async def test_get_and_delete_target_specific_file_not_collection():
    seen = []
    def send(request):
        seen.append((request.method,request.url.path))
        response=httpx.Response(200,json={"file":{"name":"files/qa123","uri":"https://generativelanguage.googleapis.com/v1beta/files/qa123"}})
        response._elapsed=timedelta(milliseconds=1)
        return response
    async with httpx.AsyncClient(transport=httpx.MockTransport(send),trust_env=False) as client:
        gemini=provider()
        assert (await gemini.files.get_file(http_client=client,file_name="files/qa123",timeout=5)).id=="qa123"
        assert await gemini.files.delete_file(http_client=client,file_name="qa123",timeout=5)
    assert seen == [("GET","/v1beta/files/qa123"),("DELETE","/v1beta/files/qa123")]


@pytest.mark.asyncio
@pytest.mark.parametrize("file_id", ["../models", "files/", "files/a/b", "qa?key=bad", "https://example.invalid", "%2e%2e"])
async def test_invalid_file_identifier_does_not_send(file_id):
    seen=[]
    def send(request):
        seen.append(request)
        return httpx.Response(200)
    async with httpx.AsyncClient(transport=httpx.MockTransport(send),trust_env=False) as client:
        gemini=provider()
        for operation in (gemini.files.get_file,gemini.files.delete_file):
            with pytest.raises(ValueError):
                await operation(http_client=client,file_name=file_id,timeout=5)
    assert not seen
