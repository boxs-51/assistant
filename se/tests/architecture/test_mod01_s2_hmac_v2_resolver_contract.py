"""V2-RED-01: read-only v1 compatibility, future resolver behavioral RED.

No agent/tool/database calls; these tests exercise the actual production
SHA helper through a scoped test adapter, not fake a GREEN v2 resolver.
"""
from __future__ import annotations

from types import SimpleNamespace
import pytest

from se.src.application.messages.idempotency_v2 import KeyIdentityResolver
from se.src.application.messages.idempotency import (
    digest_idempotency_key, fingerprint_client_intent,
)
from se.tests.fixtures.mod01_s2_hmac_v2_contract import (
    CurrentV1IdentityPath, SyntheticKms, vector,
)


def _candidate(kid: str = "A", *, owner: str | None = None,
               endpoint: str | None = None):
    v=vector()
    return CurrentV1IdentityPath().resolve(
        owner=owner or v["owner_user_id"],
        endpoint=endpoint or v["endpoint"],
        raw=v["raw_key"],provider=SyntheticKms(),kid=kid,
    )


def test_oracle_legacy_existing_mapping_is_owner_and_endpoint_scoped():
    v=vector()
    sha=digest_idempotency_key(v["raw_key"])
    table={(v["owner_user_id"],v["endpoint"],sha):
           ("canonical-session","canonical-turn")}
    path=CurrentV1IdentityPath()
    assert path.find_existing(table,owner=v["owner_user_id"],
                              endpoint=v["endpoint"],raw=v["raw_key"]) == (
                                  "canonical-session","canonical-turn")
    assert path.find_existing(table,owner="other-user",
                              endpoint=v["endpoint"],raw=v["raw_key"]) is None
    assert path.find_existing(table,owner=v["owner_user_id"],
                              endpoint="/other",raw=v["raw_key"]) is None


def test_oracle_legacy_mapping_key_never_exposes_raw_client_key():
    v=vector()
    digest=digest_idempotency_key(v["raw_key"])
    assert len(digest)==64
    assert all(ch in "0123456789abcdef" for ch in digest)
    assert v["raw_key"] not in digest
    assert _candidate().legacy_v1_digest==digest


def test_oracle_existing_client_intent_fingerprint_is_unchanged():
    base={"model":"synthetic","agent_enabled":True,
          "messages":[{"role":"user","content":"Hello"}]}
    a=fingerprint_client_intent(base)
    b=fingerprint_client_intent({**base,"session_id":None})
    c=fingerprint_client_intent({
        **base,"messages":[{"role":"user","content":"Changed"}]})
    assert len(a)==64 and a==b and c!=a


def test_oracle_legacy_default_remains_non_enforced():
    from se.src.infrastructure.config.schemas import AgentSettings
    settings=AgentSettings()
    assert settings.selection_policy.mode=="LEGACY"
    assert settings.durable_turn_writer_enabled is False
    assert settings.post_audit_lifecycle_enabled is False


def test_red_resolver_unknown_raw_key_must_not_allow_new_v1_mapping():
    v=vector()
    result=CurrentV1IdentityPath().propose_new(
        owner=v["owner_user_id"],endpoint=v["endpoint"],raw=v["raw_key"]
    )
    assert result=="INSERT_V2_ONLY_AFTER_SQL_V1_CUTOFF"


def test_red_resolver_v2_mapping_must_be_found_by_stable_identity():
    v=vector()
    table={(v["owner_user_id"],v["endpoint"],
            v["expected"]["identity_hmac"]):
           ("canonical-v2-session","canonical-v2-turn")}
    candidate=CurrentV1IdentityPath().find_existing(
        table,owner=v["owner_user_id"],endpoint=v["endpoint"],
        raw=v["raw_key"],
    )
    assert candidate==("canonical-v2-session","canonical-v2-turn")


def test_red_resolver_ambiguous_v1_and_v2_rows_must_fail_closed():
    v=vector()
    table={
        (v["owner_user_id"],v["endpoint"],v["expected"]["v1_sha256"]):
            ("legacy-session","legacy-turn"),
        (v["owner_user_id"],v["endpoint"],v["expected"]["identity_hmac"]):
            ("foreign-v2-session","foreign-v2-turn"),
    }
    # Current v1 lookup silently selects its row; desired resolver refuses
    # inconsistent identities and cannot invoke Agent/Tool for either.
    with pytest.raises(ValueError,match="AMBIGUOUS_IDEMPOTENCY_MAPPING"):
        CurrentV1IdentityPath().find_existing(
            table,owner=v["owner_user_id"],endpoint=v["endpoint"],
            raw=v["raw_key"],
        )


def test_red_resolver_post_and_status_require_one_v2_identity():
    v=vector()
    post=_candidate("A")
    status=_candidate("B")
    assert post.identity_digest==status.identity_digest
    assert post.identity_digest==v["expected"]["identity_hmac"]
    assert post.digest_scheme==status.digest_scheme=="HMAC_V2"


def test_red_resolver_new_candidate_needs_server_pinned_active_kid():
    v=vector()
    proposed=_candidate("B")
    assert proposed.active_kid=="B"
    assert proposed.writer_digest==v["expected"]["writer_hmac_B"]


@pytest.mark.asyncio
async def test_red_real_sqlite_canonical_writer_still_inserts_v1_digest():
    """Actual existing CanonicalMessageService/Repository, not a shim.

    SQLite ephemeral UoW proves the old SQL claim path still inserts SHA-v1.
    This test should fail until a separately approved v2 schema+writer exists.
    """
    from sqlalchemy import select
    from se.src.application.messages import CanonicalMessageService
    from se.src.infrastructure.storage.models.sql.chat_data.turn_receipt import (
        ChatRequestIdempotency,
    )
    from se.tests.architecture.test_f4_message_asset_integration import _database, _Uow
    from se.tests.architecture.test_mod01_s2_fix02c_durable_writer import input_request
    from se.tests.fixtures.mod01_s2_hmac_v2_contract import CurrentV1IdentityPath, SyntheticKms
    v=vector()
    identity=CurrentV1IdentityPath().resolve(owner="synthetic-owner", endpoint=v["endpoint"], raw=v["raw_key"], provider=SyntheticKms(), kid="A")
    engine,factory=await _database()
    try:
        service=CanonicalMessageService(lambda:_Uow(factory))
        await service.persist_request_messages(**{
            **input_request(),
            "idempotency_key_digest":identity.writer_digest,
            "idempotency_digest_scheme":identity.digest_scheme,
            "idempotency_mac_key_id":identity.active_kid,
            "idempotency_identity_digest":identity.identity_digest,
            "legacy_idempotency_key_digest":identity.legacy_v1_digest,
            "client_intent_digest":"e"*64,
            "idempotency_endpoint":v["endpoint"],
        })
        async with _Uow(factory) as uow:
            mapping=(await uow.session.execute(
                select(ChatRequestIdempotency)
            )).scalar_one()
            assert mapping.owner_user_id=="synthetic-owner"
            assert mapping.endpoint==v["endpoint"]
            # Persisted writer representation is the server-derived HMAC.
            assert mapping.key_digest==identity.writer_digest
            assert mapping.digest_scheme=="HMAC_V2"
            assert mapping.mac_key_id=="A"
            assert mapping.identity_digest==identity.identity_digest
    finally:
        await engine.dispose()


def test_gateway_post_and_status_share_server_key_identity_resolver():
    from types import SimpleNamespace
    from se.src.transport.gateway.api.v1.chat_router import (
        _resolve_server_idempotency_identity,
    )
    v = vector()
    container = SimpleNamespace(
        chat_key_identity_resolver=KeyIdentityResolver(
            SyntheticKms(), expected_generation="test-generation-1",
        )
    )
    post = _resolve_server_idempotency_identity(
        container, owner=v["owner_user_id"], raw_key=v["raw_key"],
    )
    status = _resolve_server_idempotency_identity(
        container, owner=v["owner_user_id"], raw_key=v["raw_key"],
    )
    assert post == status
    assert post["digest_scheme"] == "HMAC_V2"
    assert post["identity_digest"] == v["expected"]["identity_hmac"]
    assert post["key_digest"] == v["expected"]["writer_hmac_A"]
    legacy = _resolve_server_idempotency_identity(
        SimpleNamespace(), owner=v["owner_user_id"], raw_key=v["raw_key"],
    )
    assert legacy["digest_scheme"] is None
    assert legacy["identity_digest"] is None
    assert legacy["key_digest"] == v["expected"]["v1_sha256"]


def test_gateway_key_provider_failure_is_sanitized_and_fail_closed():
    from types import SimpleNamespace
    from fastapi import HTTPException
    from se.src.transport.gateway.api.v1.chat_router import (
        _resolve_server_idempotency_identity,
    )
    container = SimpleNamespace(
        chat_key_identity_resolver=KeyIdentityResolver(
            SyntheticKms(fault="unavailable"),
            expected_generation="test-generation-1",
        )
    )
    with pytest.raises(HTTPException) as caught:
        _resolve_server_idempotency_identity(
            container, owner="user-1", raw_key=vector()["raw_key"],
        )
    assert caught.value.status_code == 503
    assert caught.value.detail == {
        "error_code": "IDEMPOTENCY_KEY_AUTHORITY_UNAVAILABLE",
    }
