"""Canonical committed Chat response shape shared by live/outbox and replay.

The committed Message is the only output body authority. No additional
response cache or serialized duplicate is stored in idempotency mappings.
"""
from __future__ import annotations


def committed_response(message) -> dict:
    if message is None or not getattr(message, "id", None):
        raise ValueError("Canonical committed Message is required.")
    return {
        "object": "gateway_response",
        "id": message.id,
        "choices": [{
            "index": 0,
            "message": {"role": message.role, "content": message.content},
            "finish_reason": "stop",
        }],
    }


def failed_detail(code: str | None, execution_id: str | None = None) -> dict:
    """Sanitized public error detail, identical on outbox and HTTP replay."""
    import re
    clean = (
        code if isinstance(code, str)
        and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", code)
        else "DURABLE_EXECUTION_FAILED"
    )
    return {
        "error": "Durable Agent execution failed.",
        "error_code": clean,
        "failure_domain": "AGENT",
        "retryable": False,
        **({"execution_id": execution_id}
           if isinstance(execution_id, str) and execution_id else {}),
    }


def expired_key_detail() -> dict:
    """No key digest, turn identity, or sensitive SQL included."""
    return {
        "error": "Idempotency replay eligibility has expired.",
        "error_code": "IDEMPOTENCY_KEY_EXPIRED",
        "failure_domain": "MESSAGE_PERSISTENCE",
        "retryable": False,
    }


def expired_result_detail() -> dict:
    """Stable HTTP 410 detail for an output tombstone."""
    return {
        "error": "Durable output is no longer available.",
        "error_code": "DURABLE_OUTPUT_EXPIRED",
        "failure_domain": "MESSAGE_PERSISTENCE",
        "retryable": False,
    }
