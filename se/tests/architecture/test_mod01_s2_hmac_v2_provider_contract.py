"""V2-RED-01 synthetic KMS reference + current-production fail-closed RED."""
from __future__ import annotations

import pytest

from se.tests.fixtures.mod01_s2_hmac_v2_contract import (
    CurrentV1IdentityPath, SyntheticKms, V2ProviderUnavailable,
    frame_struct, vector,
)


@pytest.mark.parametrize("fault",["unavailable","denied","timeout"])
def test_oracle_fake_provider_faults_are_safe_and_never_expose_keys(fault):
    kms=SyntheticKms(fault=fault)
    with pytest.raises(V2ProviderUnavailable) as caught:
        kms.snapshot("A")
    assert str(caught.value) == "V2_KEY_PROVIDER_UNAVAILABLE"
    assert "ABCDEFGHIJKLMNOP" not in str(caught.value)


def test_oracle_fake_provider_rejects_unknown_ref_and_short_mac():
    kms=SyntheticKms()
    with pytest.raises(V2ProviderUnavailable):
        kms.mac("not-a-key",b"test")
    truncated=SyntheticKms(fault="short_mac").mac("identity",b"test")
    assert len(truncated)==8  # deliberate fault injected by synthetic fake
    valid=SyntheticKms().mac("identity",b"test")
    assert len(valid)==32


def test_oracle_fake_snapshots_expose_generation_not_secret_bytes():
    snapshot=SyntheticKms().snapshot("A")
    assert snapshot.generation == "test-generation-1"
    assert snapshot.identity_ref == "identity"
    assert snapshot.writer_ref() == "mac-a"
    assert not hasattr(snapshot,"secret")
    for fault in ("duplicate_kid","missing_kid","wrong_generation"):
        state=SyntheticKms(fault=fault).snapshot("A")
        assert (
            len(set(dict(state.writer_mac_refs))) != len(state.writer_mac_refs)
            or "A" not in dict(state.writer_mac_refs)
            or state.generation != "test-generation-1"
        )


@pytest.mark.parametrize("fault",["unavailable","denied","timeout"])
def test_red_provider_current_path_ignores_unavailable_kms(fault):
    v=vector()
    kms=SyntheticKms(fault=fault)
    with pytest.raises(V2ProviderUnavailable,match="V2_KEY_PROVIDER_UNAVAILABLE"):
        CurrentV1IdentityPath().resolve(
            owner=v["owner_user_id"],endpoint=v["endpoint"],
            raw=v["raw_key"],provider=kms,kid="A",
        )


def test_red_provider_current_path_does_not_use_key_authority():
    v=vector()
    kms=SyntheticKms()
    CurrentV1IdentityPath().resolve(
        owner=v["owner_user_id"],endpoint=v["endpoint"],
        raw=v["raw_key"],provider=kms,kid="A",
    )
    assert kms.call_count > 0  # production v1 never invokes the KMS port


@pytest.mark.parametrize("fault",["short_mac","missing_kid","duplicate_kid",
                                   "wrong_generation"])
def test_red_provider_v2_must_fail_closed_on_bad_snapshot_or_mac(fault):
    v=vector()
    kms=SyntheticKms(fault=fault)
    with pytest.raises(V2ProviderUnavailable):
        CurrentV1IdentityPath().resolve(
            owner=v["owner_user_id"],endpoint=v["endpoint"],
            raw=v["raw_key"],provider=kms,kid="A",
        )


def test_red_provider_client_must_not_select_writer_kid():
    v=vector()
    kms=SyntheticKms()
    one=CurrentV1IdentityPath().resolve(
        owner=v["owner_user_id"],endpoint=v["endpoint"],
        raw=v["raw_key"],provider=kms,kid="A",client_kid="B",
    )
    assert one.active_kid=="A"
    assert one.writer_digest==v["expected"]["writer_hmac_A"]
