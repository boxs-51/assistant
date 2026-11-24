"""P1 Gemini invalid response semantics and sanitized diagnostics, entirely offline."""
import json
import httpx
import pytest
from se.src.provider.gemini.converters.chats.response import ResponseChats
from se.src.provider.exceptions import ResponseValidationError

MARKER="SYNTHETIC_RESPONSE_MARKER"
def response(reason):
    return {"candidates":[{"content":{"parts":[{"text":"qa"}]},"finishReason":reason}]}

@pytest.mark.asyncio
@pytest.mark.parametrize("stream",[False,True])
async def test_unknown_finish_reason_fails_closed(stream):
    raw=httpx.Response(200,json=response("UNKNOWN_FUTURE_REASON"))
    with pytest.raises(ResponseValidationError):
        if stream:
            _=[chunk async for chunk in ResponseChats().adapt_chat_stream(raw)]
        else:
            await ResponseChats().adapt_chat(raw)

@pytest.mark.asyncio
async def test_malformed_nonstream_response_does_not_log_or_echo_body(capsys):
    raw=httpx.Response(200,json={"marker":MARKER,"usageMetadata":"wrong"})
    with pytest.raises(ResponseValidationError) as exc:
        await ResponseChats().adapt_chat(raw)
    capture=capsys.readouterr()
    assert MARKER not in capture.out+capture.err+str(exc.value)

@pytest.mark.asyncio
async def test_incomplete_stream_does_not_log_raw_tail(capsys):
    raw=httpx.Response(200,content=('{"marker":"'+MARKER).encode())
    with pytest.raises(ResponseValidationError) as exc:
        _=[chunk async for chunk in ResponseChats().adapt_chat_stream(raw)]
    capture=capsys.readouterr()
    assert MARKER not in capture.out+capture.err+str(exc.value)

@pytest.mark.asyncio
async def test_malformed_stream_candidate_typed_failure():
    raw=httpx.Response(200,json={"candidates":[MARKER]})
    with pytest.raises(ResponseValidationError):
        _=[chunk async for chunk in ResponseChats().adapt_chat_stream(raw)]

@pytest.mark.asyncio
@pytest.mark.parametrize("reason,expected",[("STOP","stop"),("MAX_TOKENS","length"),("SAFETY","content_filter")])
async def test_known_finish_reason_compatibility(reason,expected):
    nonstream=await ResponseChats().adapt_chat(httpx.Response(200,json=response(reason)))
    chunks=[chunk async for chunk in ResponseChats().adapt_chat_stream(httpx.Response(200,json=response(reason)))]
    assert nonstream.choices[0].finish_reason==expected
    assert chunks[-1].choices[0].finish_reason==expected


@pytest.mark.asyncio
async def test_raw_upstream_fields_do_not_escape_adapter():
    payload=response("STOP")
    payload["internalMarker"]=MARKER
    result=await ResponseChats().adapt_chat(httpx.Response(200,json=payload))
    assert result.metadata.raw_response is None
    assert MARKER not in result.model_dump_json()
    assert result.choices[0].finish_reason=="stop"

@pytest.mark.asyncio
async def test_invalid_stream_usage_metadata_rejected():
    payload=response("STOP")
    payload["usageMetadata"]=MARKER
    with pytest.raises(ResponseValidationError):
        _=[chunk async for chunk in ResponseChats().adapt_chat_stream(httpx.Response(200,json=payload))]
