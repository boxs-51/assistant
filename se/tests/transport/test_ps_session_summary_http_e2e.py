"""Real Personal ASGI Owner HTTP -> Mock Provider -> SQLite summary readback."""
import asyncio
import sqlite3
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from se.src.infrastructure.storage.models.sql.base import Base
from se.src.infrastructure.storage.models.sql.user_data.user import User
from se.src.infrastructure.storage.models.sql.chat_data.session import Session, Message
from se.src.infrastructure.config.schemas import ConfigSchema
from se.src.personal_server import create_personal_app
from se.src.transport.gateway.authentication.password import get_password_hash
from se.tests.architecture.test_ps_f01_personal_bootstrap import base_config
import se.src.main  # SQL model registration


def test_personal_owner_summary_http_sqlite_roundtrip(tmp_path):
    db = tmp_path / "owner_summary.sqlite"
    passwd = "Synthetic-Owner-Only-Test-2026"
    async def seed():
        eng = create_async_engine("sqlite+aiosqlite:///" + db.as_posix())
        try:
            async with eng.begin() as con:
                await con.run_sync(Base.metadata.create_all)
                from alembic.migration import MigrationContext
                from alembic.operations import Operations
                from importlib import import_module
                def migrate_publications(sync):
                    migration = import_module('se.src.infrastructure.storage.migrations.sql.versions.33b_personal_skill_publications')
                    with Operations.context(MigrationContext.configure(sync)):
                        migration.upgrade()
                await con.run_sync(migrate_publications)
            maker = async_sessionmaker(eng, expire_on_commit=False)
            async with maker() as session:
                session.add(User(id="owner-http", email="summary-qa@example.com",
                    password_hash=get_password_hash(passwd), status="active"))
                session.add(Session(id="qa-summary-http", user_id="owner-http",
                    next_message_sequence=2, status="active"))
                session.add_all([
                    Message(id="qmsg1", session_id="qa-summary-http",
                        role="user", content={"type":"text","data":"P0 storage"},
                        turn_id="qa-turn1", sequence=1),
                    Message(id="qmsg2", session_id="qa-summary-http",
                        role="assistant", content={"type":"text","data":"Use SQLite"},
                        turn_id="qa-turn1", sequence=2),
                ])
                await session.commit()
        finally:
            await eng.dispose()
    asyncio.run(seed())
    config = base_config().model_dump(mode="python")
    config["storage"] = {"drivers": {
        "sqlite": {"enabled": True, "required": True, "options": {"path": str(db)}},
        "in-memory": {"enabled": True, "required": False},
        "object-local": {"enabled": True, "required": True,
                         "options": {"root": str(tmp_path / "assets")}},
    }}
    config["metrics"] = {"enable": False}
    config["tracing"] = {"enable": False}
    config["logging"] = {"level": "WARNING", "file": str(tmp_path / "log.txt")}
    app = create_personal_app(ConfigSchema.model_validate(config))

    with TestClient(app) as client:
        assert client.get("/ready").status_code == 200
        handler = app.state.container.provider_runtime.chat_handler
        assert handler.context_summary_resolver.__self__ is (
            app.state.container.context_runtime.context_engine
        )
        provider = app.state.container.provider_runtime.providers["mock"]
        provider.scenario.fixed_chat_response = "Cuộc hội thoại bàn về lưu trữ."
        login = client.post("/v1/auth/login", json={
            "email": "summary-qa@example.com", "password": passwd,
        })
        assert login.status_code == 200, login.text[:200]
        token = login.json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        unauth = client.post("/v1/sessions/qa-summary-http/summary", json={})
        assert unauth.status_code == 401
        first = client.post("/v1/sessions/qa-summary-http/summary",
                            json={}, headers=headers)
        assert first.status_code == 200, first.text[:300]
        payload = first.json()
        assert payload["summary"] == "Cuộc hội thoại bàn về lưu trữ."
        assert payload["through_sequence"] == 2
        assert len(payload["source_digest"]) == 64
        second = client.post("/v1/sessions/qa-summary-http/summary",
                             json={}, headers=headers)
        assert second.status_code == 200 and second.json() == payload
        stored = client.get("/v1/sessions/qa-summary-http/summary",
                            headers=headers)
        assert stored.status_code == 200 and stored.json() == payload
        history = client.get("/v1/sessions/qa-summary-http", headers=headers)
        assert history.status_code == 200 and len(history.json()["messages"]) == 2
        with sqlite3.connect(db) as con:
            con.execute(
                "UPDATE messages SET content=? WHERE id='qmsg1'",
                ('{"type":"text","data":"Decision changed after summary."}',),
            )
            con.commit()
        stale = client.get("/v1/sessions/qa-summary-http/summary",
                           headers=headers)
        assert stale.status_code == 200
        assert stale.json() == {"status": "STALE"}
        regenerated = client.post("/v1/sessions/qa-summary-http/summary",
                                  json={}, headers=headers)
        assert regenerated.status_code == 200
        assert regenerated.json()["source_digest"] != payload["source_digest"]
        payload = regenerated.json()
        # The later chat/SSE oracle uses the original mock response text.
        provider.scenario.fixed_chat_response = "Use local canonical SQLite and CAS."
        # Real Personal HTTP direct and SSE calls exercise the compact hook.
        from se.src.domain.schemas.model import ContextLimits
        native_model = provider.models._model
        def constrained_model(mid):
            return native_model(mid).model_copy(update={
                "limits": ContextLimits(context_window=5000,
                                        max_output_tokens=128)})
        provider.models._model = constrained_model
        compact_seen = []
        handler = app.state.container.provider_runtime.chat_handler
        original_prepare = handler._prepare_model_context
        async def witnessed_prepare(prov, body, client, **kwargs):
            projected = await original_prepare(prov, body, client, **kwargs)
            compact_seen.append((len(body.get("messages") or []),
                                 len(projected.get("messages") or [])))
            return projected
        handler._prepare_model_context = witnessed_prepare
        long_history = [{"role": "system", "content": "Keep Owner scope"}]
        for n in range(9):
            long_history.extend([
                {"role": "user", "content": "old-context-" * 38},
                {"role": "assistant", "content": "old-answer-" * 38},
            ])
        long_history.append({"role": "user", "content": "Current request"})
        normal = client.post("/v1/chat/completions", json={
            "model": "mock-chat", "messages": long_history,
            "config": {"stream": False, "max_tokens": 100}}, headers=headers)
        assert normal.status_code == 200, normal.text[:180]
        assert normal.json()["choices"][0]["message"]["content"] == (
            "Use local canonical SQLite and CAS.")
        stream = client.post("/v1/chat/completions", json={
            "model": "mock-chat", "messages": long_history,
            "config": {"stream": True, "max_tokens": 100}}, headers=headers)
        assert stream.status_code == 200, stream.text[:180]
        assert "data:" in stream.text and "[DONE]" in stream.text
        assert len(compact_seen) >= 2 and any(before > after for before, after in compact_seen)
        oversized = client.post("/v1/chat/completions", json={
            "model": "mock-chat",
            "messages": [{"role":"user","content":"SENSITIVE_QA_MARKER_" * 700}],
            "config": {"stream": False, "max_tokens": 100},
        }, headers=headers)
        assert oversized.status_code == 413, oversized.text[:170]
        assert "SENSITIVE_QA_MARKER_" not in oversized.text

    with sqlite3.connect(db) as con:
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        assert con.execute("SELECT COUNT(*) FROM messages WHERE session_id=?", ("qa-summary-http",)).fetchone()[0] == 2
        assert con.execute("SELECT COUNT(*) FROM messages").fetchone()[0] >= 2
    with TestClient(app) as client:
        login = client.post("/v1/auth/login", json={
            "email": "summary-qa@example.com", "password": passwd})
        assert login.status_code == 200
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        restored = client.get("/v1/sessions/qa-summary-http/summary", headers=headers)
        assert restored.status_code == 200 and restored.json() == payload
