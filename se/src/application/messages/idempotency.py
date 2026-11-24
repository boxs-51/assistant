"""Canonical client intent/key digests for opt-in chat idempotency.

The key is never stored or logged verbatim. No session/turn is synthesized
inside the fingerprint: absence and explicit null are equivalent.
"""
from __future__ import annotations
import hashlib
import json
import re
from collections.abc import Mapping
from typing import Any

_VALID_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._~-]{15,127}\Z")

# New keys have seven days of replay eligibility. The mapping is NEVER
# deleted automatically: expiry is a durable tombstone that blocks reuse,
# protects against replaying Agent/Tool, and preserves the intent digest.
# NULL expiry on pre-32h rows retains historical indefinite replay semantics.
IDEMPOTENCY_TTL_DAYS = 7


def digest_idempotency_key(raw: str) -> str:
    if not isinstance(raw, str) or _VALID_KEY.fullmatch(raw) is None:
        raise ValueError("Invalid Idempotency-Key.")
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def fingerprint_client_intent(payload: Mapping[str, Any]) -> str:
    if not isinstance(payload, Mapping):
        raise ValueError("Invalid client request.")
    # Pydantic produces the same normalized wire form for omitted and null.
    # Exclude only null values; do not ignore content/options/endpoint changes.
    from se.src.domain.schemas.request import GatewayChatRequest
    normalized = GatewayChatRequest.model_validate(dict(payload)).model_dump(
        mode="json", exclude_none=True,
    )
    encoded = json.dumps(normalized, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode("utf8")
    return hashlib.sha256(encoded).hexdigest()



def server_attempt_failure_fields(payload: Mapping[str, Any]) -> dict[str, str]:
    """Attach only the admission-issued attempt ID to pre-claim failures."""
    if not isinstance(payload, Mapping):
        return {}
    proof = payload.get("_server_idempotency")
    if not isinstance(proof, Mapping):
        return {}
    attempt = proof.get("attempt_id")
    if not isinstance(attempt, str):
        return {}
    return {"_server_attempt_id": attempt}
