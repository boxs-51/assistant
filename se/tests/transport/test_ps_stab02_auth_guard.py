"""PS-STAB-02 — Owner-only profile auth and OTP-log regression oracles.

All accounts, secrets, and credentials in tests are synthetic.
"""
from __future__ import annotations

import asyncio
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from se.src.infrastructure.config.schemas import ConfigSchema
from se.src.transport.gateway.api.v1 import auth_router
from se.src.transport.gateway.authentication.services import registration_service
from se.tests.architecture.test_ps_f01_personal_bootstrap import base_config, personal


def profile():
    return personal().prepare_personal_config(base_config())


class _Users:
    async def get_by_email(self, _email):
        return None


class _Uow:
    users=_Users()
    async def __aenter__(self):return self
    async def __aexit__(self,*_):return False


class _OtpStore:
    cooldown_ttl=60
    def __init__(self):self.stored=[]
    async def check_cooldown(self,_email):return 0
    async def save_pending_registration(self,email,payload,otp):
        self.stored.append((email,payload,otp))


def test_stab02_registration_does_not_log_otp_or_raw_email(monkeypatch):
    challenge="736492"
    log_entries=[]
    class Collector:
        def info(self,event,**kw):log_entries.append((event,kw))
    otp=_OtpStore()
    service=registration_service.RegistrationService(
        lambda:_Uow(),otp,object(),object(),object()
    )
    monkeypatch.setattr(service,"_generate_otp",lambda:challenge)
    monkeypatch.setattr(registration_service.PwdHelper,"get_password_hash",
                        lambda pw:"hash-only")
    monkeypatch.setattr(registration_service,"logger",Collector())
    payload=SimpleNamespace(email="qa-owner@example.com",name="Synthetic",password="X"*32)
    result=asyncio.run(service.initiate_registration(payload))
    assert result["status"]=="success"
    assert len(otp.stored)==1 and otp.stored[0][2]==challenge
    representation=repr(log_entries)
    assert challenge not in representation, "Plaintext OTP must never be logged"
    assert payload.email not in representation, "Do not include the Owner email in challenge log"


def test_stab02_profile_gate_fences_only_explicit_owner_loopback_signature():
    cfg=profile()
    assert auth_router._is_personal_single_owner_profile(cfg) is True
    raw=base_config()
    assert auth_router._is_personal_single_owner_profile(raw) is False
    shifted=cfg.model_copy(update={"gateway":cfg.gateway.model_copy(
        update={"host":"0.0.0.0"})})
    assert auth_router._is_personal_single_owner_profile(shifted) is False
    permissive=cfg.model_copy(update={"auth":cfg.auth.model_copy(
        update={"allow_guest":True})})
    assert auth_router._is_personal_single_owner_profile(permissive) is False
    origin_mismatch=cfg.model_copy(update={"gateway":cfg.gateway.model_copy(
        update={"allowed_origins":["http://localhost:1000","*"]})})
    assert auth_router._is_personal_single_owner_profile(origin_mismatch) is False


def test_stab02_personal_gate_fails_closed_before_auth_service_invocation():
    cfg=profile()
    with pytest.raises(HTTPException) as error:
        auth_router._require_personal_self_service_disabled(cfg)
    assert error.value.status_code==403
    assert "OTP" not in str(error.value.detail)



@pytest.fixture(scope="module")
def actual_personal_client(tmp_path_factory):
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import create_async_engine
    from se.src.infrastructure.storage.models.sql.base import Base
    import se.src.main
    folder=tmp_path_factory.mktemp("ps_stab02_http")
    db=folder/"auth.sqlite"
    async def initialize():
        engine=create_async_engine("sqlite+aiosqlite:///"+db.as_posix())
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
                from alembic.migration import MigrationContext
                from alembic.operations import Operations
                from importlib import import_module
                def migrate_publications(sync):
                    migration = import_module('se.src.infrastructure.storage.migrations.sql.versions.33b_personal_skill_publications')
                    with Operations.context(MigrationContext.configure(sync)):
                        migration.upgrade()
                await connection.run_sync(migrate_publications)
        finally:
            await engine.dispose()
    asyncio.run(initialize())
    raw=base_config().model_dump(mode="python")
    raw["storage"]={"drivers":{
       "sqlite":{"enabled":True,"required":True,"options":{"path":str(db)}},
       "in-memory":{"enabled":True,"required":False},
       "object-local":{"enabled":True,"required":True,"options":{"root":str(folder/"assets")}},
    }}
    raw["metrics"]={"enable":False}
    raw["tracing"]={"enable":False}
    raw["logging"]={"level":"WARNING","file":str(folder/"auth.log")}
    app=personal().create_personal_app(ConfigSchema.model_validate(raw))
    with TestClient(app) as client:
        assert client.get("/ready").status_code==200
        client._qa_db_path=db
        yield client


@pytest.mark.parametrize("path",[
    "register/initiate","register/verify",
    "password-reset/initiate","password-reset/confirm",
    "oauth/login/github","oauth/callback/github",
])
def test_stab02_real_personal_http_denies_self_service(actual_personal_client,path):
    if path.startswith("oauth/"):
        response=actual_personal_client.get("/v1/auth/"+path)
    else:
        data={"email":"qa-personal@example.com","name":"Synthetic",
              "password":"synthetic-test-only-passphrase",
              "otp":"000000","new_password":"synthetic-new-passphrase"}
        if path=="register/initiate":
            payload={k:data[k] for k in ("email","name","password")}
        elif path=="register/verify":
            payload={k:data[k] for k in ("email","otp")}
        elif path=="password-reset/initiate":
            payload={"email":data["email"]}
        else:
            payload={k:data[k] for k in ("email","otp","new_password")}
        response=actual_personal_client.post("/v1/auth/"+path,json=payload)
    assert response.status_code==403,(path,response.status_code)
    assert "000000" not in response.text
    # An attempted registration/reset must not mutate canonical SQL.
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(actual_personal_client._qa_db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]==0
        assert conn.execute(
            "SELECT COUNT(*) FROM pending_registrations"
        ).fetchone()[0]==0


def test_stab02_owner_login_and_refresh_routes_still_exist():
    routes={(tuple(sorted(r.methods or [])),r.path) for r in auth_router.router.routes}
    for endpoint in ("login","refresh","logout"):
        assert (("POST",),"/v1/auth/"+endpoint) in routes
    assert (("GET",),"/v1/auth/me") in routes
