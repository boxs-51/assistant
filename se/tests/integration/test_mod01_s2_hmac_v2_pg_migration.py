"""Disposable PostgreSQL service verification for migration 32i."""
import asyncio
import os
from pathlib import Path
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from tools.s2_fix02c_pg_preflight import validate_isolated_pg_url

ROOT = Path(__file__).resolve().parents[3]


def test_pg_32i_v1_compatibility_and_identity_unique(monkeypatch):
    raw = os.getenv("S2_FIX02C_PG_MIGRATION_DSN")
    if not raw:
        pytest.skip("isolated migration DB is not configured")
    dsn = validate_isolated_pg_url(raw)
    url = dsn.render_as_string(hide_password=False)
    monkeypatch.setenv("ASSISTANT_ALEMBIC_DATABASE_URL", url)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "se/src/infrastructure/storage/migrations/sql"))

    async def attest():
        engine = create_async_engine(url)
        try:
            async with engine.connect() as conn:
                row = (await conn.execute(text(
                    "SELECT current_database(), current_user, host(inet_server_addr()), "
                    "pg_get_userbyid(d.datdba), r.rolsuper, r.rolcreatedb, "
                    "r.rolcreaterole, r.rolreplication, r.rolbypassrls "
                    "FROM pg_database d JOIN pg_roles r ON r.rolname=current_user "
                    "WHERE d.datname=current_database()"
                ))).one()
                assert row[:4] == (dsn.database, dsn.username, "127.0.0.1", dsn.username)
                assert not any(row[4:])
                assert (await conn.execute(text(
                    "SELECT count(*) FROM pg_class c JOIN pg_namespace n "
                    "ON n.oid=c.relnamespace WHERE n.nspname='public'"
                ))).scalar_one() == 0
        finally:
            await engine.dispose()

    asyncio.run(attest())
    command.upgrade(cfg, "32h_s_freeze04_key_retention")

    async def write_v1():
        engine = create_async_engine(url)
        try:
            async with engine.begin() as conn:
                await conn.execute(text(
                    "INSERT INTO chat_request_idempotency "
                    "(owner_user_id,endpoint,key_digest,intent_digest,session_id,turn_id) "
                    "VALUES ('owner','/v1/chat/completions',:k,:i,'s1','t1')"
                ), {"k": "a"*64, "i": "b"*64})
        finally:
            await engine.dispose()

    asyncio.run(write_v1())
    command.upgrade(cfg, "32i_s2_hmac_key_identity")

    async def verify():
        engine = create_async_engine(url)
        try:
            async with engine.begin() as conn:
                row = (await conn.execute(text(
                    "SELECT digest_scheme,mac_key_id,identity_digest "
                    "FROM chat_request_idempotency WHERE session_id='s1'"
                ))).one()
                assert row == (None, None, None)
                stmt = text(
                    "INSERT INTO chat_request_idempotency "
                    "(owner_user_id,endpoint,key_digest,intent_digest,session_id,turn_id,"
                    "digest_scheme,mac_key_id,identity_digest) "
                    "VALUES ('owner','/v1/chat/completions',:k,'d',:s,:t,'HMAC_V2',:kid,:id)"
                )
                await conn.execute(stmt, {"k":"c"*64,"s":"s2","t":"t2","kid":"A","id":"e"*64})
                with pytest.raises(Exception):
                    await conn.execute(stmt, {"k":"f"*64,"s":"s3","t":"t3","kid":"B","id":"e"*64})
        finally:
            await engine.dispose()

    asyncio.run(verify())
    with pytest.raises(RuntimeError, match="Refusing PostgreSQL HMAC identity downgrade"):
        command.downgrade(cfg, "32h_s_freeze04_key_retention")
