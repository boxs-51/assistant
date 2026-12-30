"""Server-only HMAC v2 identity derivation; no concrete KMS or secret storage."""
from __future__ import annotations
from dataclasses import dataclass
import re
from typing import Protocol
from .idempotency import digest_idempotency_key

_IDENTITY_DOMAIN = "assistant.chat.idem.v2.identity"
_WRITER_DOMAIN = "assistant.chat.idem.v2.key"
_KID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")

class IdempotencyKeyAuthorityUnavailable(RuntimeError):
    """Sanitized fail-closed error for absent or invalid key authority."""

    def __init__(self, code='V2_KEY_PROVIDER_UNAVAILABLE'):
        allowed = {'V2_KEY_PROVIDER_UNAVAILABLE', 'V2_KEY_UNKNOWN'}
        super().__init__(code if code in allowed else 'V2_KEY_PROVIDER_UNAVAILABLE')


@dataclass(frozen=True)
class KeyProviderSnapshot:
    generation: str
    identity_ref: str
    writer_mac_refs: tuple[tuple[str, str], ...]
    active_kid: str

class V2WriterCutoverAuthority(Protocol):
    """Must prove legacy-writer drain, restart fencing and SQL v1-insert cutoff."""
    async def assert_ready(self) -> bool: ...

class MacProviderPort(Protocol):
    def snapshot(self, active_kid: str | None = None) -> KeyProviderSnapshot: ...
    def mac(self, key_ref: str, message: bytes) -> bytes: ...

@dataclass(frozen=True)
class ResolvedKeyIdentity:
    digest_scheme: str
    legacy_v1_digest: str
    identity_digest: str
    writer_digest: str
    active_kid: str
    snapshot_generation: str

def _frame(domain: str, owner: str, endpoint: str, raw: str) -> bytes:
    try:
        out = bytearray(domain.encode("ascii") + b"\x00")
        fields = (owner.encode("utf-8"), endpoint.encode("utf-8"), raw.encode("ascii"))
    except (AttributeError, UnicodeEncodeError) as exc:
        raise ValueError("Invalid idempotency identity.") from exc
    for field in fields:
        if len(field) > 0xFFFFFFFF:
            raise ValueError("Invalid idempotency identity.")
        out.extend(len(field).to_bytes(4, "big"))
        out.extend(field)
    return bytes(out)

class KeyIdentityResolver:
    """Derive lookup-only v1 SHA plus stable and rotatable server HMACs."""
    def __init__(self, provider: MacProviderPort, *, expected_generation: str):
        if not isinstance(expected_generation, str) or not expected_generation:
            raise ValueError("Invalid key authority generation.")
        self._provider = provider
        self._expected_generation = expected_generation

    def resolve(self, *, owner: str, endpoint: str, raw: str,
                active_kid: str | None = None, client_kid: str | None = None):
        legacy = digest_idempotency_key(raw)
        if (not isinstance(owner, str) or not owner.strip() or len(owner) > 255
                or not isinstance(endpoint, str) or not endpoint.startswith("/")
                or len(endpoint) > 128):
            raise ValueError("Invalid idempotency identity.")
        del client_kid
        try:
            snapshot = (self._provider.snapshot(active_kid)
                        if active_kid is not None else self._provider.snapshot())
            if (snapshot.generation != self._expected_generation
                    or not isinstance(snapshot.identity_ref, str) or not snapshot.identity_ref
                    or not isinstance(snapshot.active_kid, str)
                    or _KID.fullmatch(snapshot.active_kid) is None
                    or (active_kid is not None and snapshot.active_kid != active_kid)
                    or not isinstance(snapshot.writer_mac_refs, tuple)):
                raise IdempotencyKeyAuthorityUnavailable()
            refs = snapshot.writer_mac_refs
            if any(not isinstance(p, tuple) or len(p) != 2 for p in refs):
                raise IdempotencyKeyAuthorityUnavailable()
            kids = [p[0] for p in refs]
            if len(set(kids)) != len(kids):
                raise IdempotencyKeyAuthorityUnavailable()
            mapping = {}
            for kid, ref in refs:
                if (not isinstance(kid, str) or _KID.fullmatch(kid) is None
                        or not isinstance(ref, str) or not ref):
                    raise IdempotencyKeyAuthorityUnavailable()
                mapping[kid] = ref
            writer_ref = mapping.get(snapshot.active_kid)
            if not writer_ref or writer_ref == snapshot.identity_ref:
                raise IdempotencyKeyAuthorityUnavailable()
            identity_mac = self._provider.mac(snapshot.identity_ref,
                _frame(_IDENTITY_DOMAIN, owner, endpoint, raw))
            writer_mac = self._provider.mac(writer_ref,
                _frame(_WRITER_DOMAIN, owner, endpoint, raw))
            if (not isinstance(identity_mac, bytes) or len(identity_mac) != 32
                    or not isinstance(writer_mac, bytes) or len(writer_mac) != 32):
                raise IdempotencyKeyAuthorityUnavailable()
        except Exception:
            raise IdempotencyKeyAuthorityUnavailable() from None
        return ResolvedKeyIdentity("HMAC_V2", legacy, identity_mac.hex(),
            writer_mac.hex(), snapshot.active_kid, snapshot.generation)

def frame_identity(owner: str, endpoint: str, raw: str) -> bytes:
    return _frame(_IDENTITY_DOMAIN, owner, endpoint, raw)

def frame_writer(owner: str, endpoint: str, raw: str) -> bytes:
    return _frame(_WRITER_DOMAIN, owner, endpoint, raw)
