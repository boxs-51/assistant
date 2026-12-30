"""TEST-LOCAL protocols/oracles for the unimplemented MOD01 HMAC v2 contract.

This file is NOT a production identity, KMS adapter or persistence owner.
The observed-v1 shim calls the real existing SHA utility, so target REDs
are behavioral mismatches, never missing-import/collection failures.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import hmac
import json
import struct
from typing import Protocol

from se.src.application.messages.idempotency import digest_idempotency_key
from se.src.application.messages.idempotency_v2 import (IdempotencyKeyAuthorityUnavailable as V2ProviderUnavailable, KeyIdentityResolver, MacProviderPort)


def vector() -> dict:
    p = Path(__file__).with_name("mod01_s2_hmac_v2_vectors.json")
    return json.loads(p.read_text(encoding="utf8"))


def frame_struct(domain: str, owner: str, endpoint: str, raw: str) -> bytes:
    values = (owner.encode("utf8"), endpoint.encode("utf8"),
              raw.encode("ascii"))
    return domain.encode("ascii") + b"\0" + b"".join(
        struct.pack(">I", len(v)) + v for v in values
    )


def frame_manual(domain: str, owner: str, endpoint: str, raw: str) -> bytes:
    output = bytearray(domain.encode("ascii"))
    output.append(0)
    for field in (owner.encode("utf8"), endpoint.encode("utf8"),
                  raw.encode("ascii")):
        output.extend(len(field).to_bytes(4, "big"))
        output.extend(field)
    return bytes(output)


def hmac_manual(key: bytes, message: bytes) -> bytes:
    """Independent HMAC-SHA256 oracle: hash pads, NOT hmac.new."""
    if len(key) > 64:
        key = hashlib.sha256(key).digest()
    block = key.ljust(64, b"\0")
    inner = bytes(b ^ 0x36 for b in block)
    outer = bytes(b ^ 0x5c for b in block)
    return hashlib.sha256(
        outer + hashlib.sha256(inner + message).digest()
    ).digest()



@dataclass(frozen=True)
class SyntheticSnapshot:
    generation: str
    identity_ref: str
    writer_mac_refs: tuple[tuple[str, str], ...]
    active_kid: str

    def writer_ref(self) -> str:
        options = dict(self.writer_mac_refs)
        if self.active_kid not in options:
            raise V2ProviderUnavailable("V2_MAC_KEY_UNAVAILABLE")
        return options[self.active_kid]


class MacProviderPort(Protocol):
    def snapshot(self, kid: str) -> SyntheticSnapshot: ...
    def mac(self, key_ref: str, message: bytes) -> bytes: ...


class SyntheticKms:
    """Offline fake; only keys from public synthetic vectors exist."""

    def __init__(self, *, fault: str | None = None,
                 generation: str = "test-generation-1"):
        fixture = vector()
        self._keys = {
            "identity": bytes.fromhex(fixture["identity_key_hex"]),
            "mac-a": bytes.fromhex(fixture["writer_keys_hex"]["A"]),
            "mac-b": bytes.fromhex(fixture["writer_keys_hex"]["B"]),
        }
        self.fault = fault
        self.generation = generation
        self.call_count = 0

    def snapshot(self, kid: str = "A") -> SyntheticSnapshot:
        self.call_count += 1
        if self.fault in ("unavailable", "denied", "timeout"):
            raise V2ProviderUnavailable("V2_KEY_PROVIDER_UNAVAILABLE")
        if self.fault == "wrong_generation":
            return SyntheticSnapshot("foreign-generation", "identity",
                                     (("A", "mac-a"), ("B", "mac-b")), kid)
        if self.fault == "duplicate_kid":
            return SyntheticSnapshot(self.generation, "identity",
                                     (("A", "mac-a"), ("A", "mac-b")), kid)
        if self.fault == "missing_kid":
            return SyntheticSnapshot(self.generation, "identity",
                                     (("B", "mac-b"),), kid)
        return SyntheticSnapshot(self.generation, "identity",
                                 (("A", "mac-a"), ("B", "mac-b")), kid)

    def mac(self, key_ref: str, message: bytes) -> bytes:
        self.call_count += 1
        if self.fault in ("unavailable", "denied", "timeout"):
            raise V2ProviderUnavailable("V2_KEY_PROVIDER_UNAVAILABLE")
        if key_ref not in self._keys:
            raise V2ProviderUnavailable("V2_KEY_UNKNOWN")
        if self.fault == "short_mac":
            return b"\0" * 8
        return hmac.new(self._keys[key_ref], message, hashlib.sha256).digest()


@dataclass(frozen=True)
class ObservedIdentity:
    digest_scheme: str
    legacy_v1_digest: str
    identity_digest: str
    writer_digest: str
    active_kid: str | None


class CurrentV1IdentityPath:
    """Compatibility adapter exercising the production HMAC v2 resolver."""

    def resolve(self, *, owner: str, endpoint: str, raw: str,
                provider: MacProviderPort, kid: str,
                client_kid: str | None = None):
        return KeyIdentityResolver(
            provider, expected_generation=provider.generation,
        ).resolve(owner=owner, endpoint=endpoint, raw=raw,
                  active_kid=kid, client_kid=client_kid)

    def propose_new(self, *, owner: str, endpoint: str, raw: str) -> str:
        digest_idempotency_key(raw)
        if not owner or not endpoint.startswith("/"):
            raise ValueError("Invalid idempotency identity.")
        return "INSERT_V2_ONLY_AFTER_SQL_V1_CUTOFF"

    def find_existing(self, rows: dict, *, owner: str, endpoint: str, raw: str):
        identity = self.resolve(owner=owner, endpoint=endpoint, raw=raw,
                                provider=SyntheticKms(), kid="A")
        legacy = rows.get((owner, endpoint, identity.legacy_v1_digest))
        current = rows.get((owner, endpoint, identity.identity_digest))
        if legacy is not None and current is not None and legacy != current:
            raise ValueError("AMBIGUOUS_IDEMPOTENCY_MAPPING")
        return legacy if legacy is not None else current
