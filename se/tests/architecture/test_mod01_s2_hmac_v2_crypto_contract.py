"""V2-RED-01: independent crypto reference GREEN and observed-source RED."""
from __future__ import annotations

import hashlib
import hmac
import pytest

from se.src.application.messages.idempotency import digest_idempotency_key
from se.tests.fixtures.mod01_s2_hmac_v2_contract import (
    CurrentV1IdentityPath, SyntheticKms, frame_manual, frame_struct,
    hmac_manual, vector,
)


def test_oracle_legacy_sha_and_existing_validation_unchanged():
    v = vector()
    assert digest_idempotency_key(v["raw_key"]) == v["expected"]["v1_sha256"]
    for invalid in ("short", "", "á" * 24, "a" * 15,
                    "x" * 129, "leading space" * 3):
        with pytest.raises(ValueError):
            digest_idempotency_key(invalid)


@pytest.mark.parametrize("domain,field", [
    ("assistant.chat.idem.v2.identity", "frame_identity_hex"),
    ("assistant.chat.idem.v2.key", "frame_writer_hex"),
])
def test_oracle_two_independent_framers_match_frozen_exact_bytes(domain,field):
    v = vector()
    args = (domain, v["owner_user_id"], v["endpoint"], v["raw_key"])
    one = frame_struct(*args)
    two = frame_manual(*args)
    assert one == two == bytes.fromhex(v[field])
    assert one.startswith(domain.encode("ascii") + b"\0")
    assert one[-len(v["raw_key"]):] == v["raw_key"].encode("ascii")


def test_oracle_framing_is_unambiguous_and_domain_separated():
    raw = vector()["raw_key"]
    assert frame_struct("d", "ab", "c", raw) != frame_manual(
        "d", "a", "bc", raw,
    )
    assert frame_struct("d1", "u", "e", raw) != frame_struct(
        "d2", "u", "e", raw,
    )
    assert frame_struct("d", "u", "e", raw) != frame_struct(
        "d", "v", "e", raw,
    )
    assert frame_struct("d", "u", "e", raw) != frame_struct(
        "d", "u", "f", raw,
    )


def test_oracle_independent_manual_hmac_matches_stdlib_and_frozen_vectors():
    v = vector()
    owner,endpoint,raw = v["owner_user_id"],v["endpoint"],v["raw_key"]
    material = [
        (bytes.fromhex(v["identity_key_hex"]),
         v["domains"]["identity"], v["expected"]["identity_hmac"]),
        (bytes.fromhex(v["writer_keys_hex"]["A"]),
         v["domains"]["writer"], v["expected"]["writer_hmac_A"]),
        (bytes.fromhex(v["writer_keys_hex"]["B"]),
         v["domains"]["writer"], v["expected"]["writer_hmac_B"]),
    ]
    for key,domain,expected in material:
        payload = frame_manual(domain,owner,endpoint,raw)
        assert hmac_manual(key,payload).hex() == expected
        assert hmac.new(key,payload,hashlib.sha256).hexdigest() == expected
    assert v["expected"]["writer_hmac_A"] != v["expected"]["writer_hmac_B"]


def test_oracle_fake_kms_emits_frozen_identity_and_two_writer_macs():
    v = vector()
    kms = SyntheticKms()
    for kid in ("A","B"):
        snapshot = kms.snapshot(kid)
        inp = frame_manual(v["domains"]["identity"],
                           v["owner_user_id"],v["endpoint"],v["raw_key"])
        assert kms.mac(snapshot.identity_ref,inp).hex() == (
            v["expected"]["identity_hmac"]
        )
        inp = frame_manual(v["domains"]["writer"],
                           v["owner_user_id"],v["endpoint"],v["raw_key"])
        assert kms.mac(snapshot.writer_ref(),inp).hex() == (
            v["expected"]["writer_hmac_"+kid]
        )


def test_red_crypto_current_production_key_is_not_hmac_v2_identity():
    v=vector()
    actual = CurrentV1IdentityPath().resolve(
        owner=v["owner_user_id"],endpoint=v["endpoint"],raw=v["raw_key"],
        provider=SyntheticKms(),kid="A",
    )
    # The existing source returns SHA(raw). This must be RED until the
    # separately authorized v2 identity implementation exists.
    assert actual.identity_digest == v["expected"]["identity_hmac"]
    assert actual.digest_scheme == "HMAC_V2"


def test_red_crypto_current_writer_digest_not_kid_rotatable():
    v=vector()
    target=CurrentV1IdentityPath()
    a=target.resolve(owner=v["owner_user_id"],endpoint=v["endpoint"],
                     raw=v["raw_key"],provider=SyntheticKms(),kid="A")
    b=target.resolve(owner=v["owner_user_id"],endpoint=v["endpoint"],
                     raw=v["raw_key"],provider=SyntheticKms(),kid="B")
    assert a.identity_digest == b.identity_digest
    assert a.writer_digest != b.writer_digest
    assert a.writer_digest == v["expected"]["writer_hmac_A"]


def test_red_crypto_current_digest_missing_owner_endpoint_domain_scope():
    v=vector()
    target=CurrentV1IdentityPath()
    a=target.resolve(owner="user-1",endpoint=v["endpoint"],raw=v["raw_key"],
                     provider=SyntheticKms(),kid="A")
    b=target.resolve(owner="user-2",endpoint=v["endpoint"],raw=v["raw_key"],
                     provider=SyntheticKms(),kid="A")
    c=target.resolve(owner="user-1",endpoint="/different",
                     raw=v["raw_key"],provider=SyntheticKms(),kid="A")
    assert len({a.identity_digest,b.identity_digest,c.identity_digest}) == 3
