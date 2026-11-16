"""R14-PG-01 test-only PostgreSQL race parity, fail closed without isolated DB.

No production DB fallback. Requires R14_PG01_TEST_ENABLED=1 and
R14_PG01_TEST_DSN with loopback postgresql+asyncpg dedicated EMPTY database.
"""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from importlib.util import find_spec
import asyncio
import hashlib
import os
import re

import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from se.src.infrastructure.storage.models.sql.base import Base
from se.src.infrastructure.storage.repositories.agent import AgentRepository
from se.src.runtimes.agent.persistence import DurableAgentStore, TaskConflictError
from se.src.runtimes.agent.resume_claim import ResumeClaimRejected
from se.tests.integration.test_r7_f_resume_claim_atomicity import _intent as _e1_intent
from se.tests.integration.test_r8_d_atomic_fork_consume import _Uow
from se.tests.integration.test_r9_h_race_matrix import (
    _E1_CHECKPOINT, _E1_CLIENT, _E1_EXECUTION, _E1_K2, _E1_USER,
    _r9_h_e1_planner_with_real_k2, _r9_h_e1_seed_sqlite_waiting,
)


# Frozen test-owned subset. Never let unrelated imports enlarge the DDL target.
_PG01_TABLE_NAMES = frozenset({
    "agent_checkpoint_pending_invocations",
    "agent_execution_checkpoints",
    "agent_executions",
    "agent_iterations",
    "agent_messages",
    "agent_resume_claims",
    "agent_session_members",
    "agent_sessions",
    "agent_task_aggregate_admissions",
    "agent_task_branch_contexts",
    "agent_task_branches",
    "agent_task_budget_incarnation_allocator",
    "agent_task_budget_reservations",
    "agent_task_budgets",
    "agent_task_fork_admissions",
    "agent_task_retry_admissions",
    "agent_tasks",
    "agent_tool_calls",
    "agent_tool_results",
    "agent_transcript_chunks",
    "agent_transcript_payload_nodes",
    "agent_transcript_representations",
    "capability_invocation_attempts",
    "capability_invocations",
})


def _pg01_tables():
    missing = _PG01_TABLE_NAMES - set(Base.metadata.tables)
    if missing:
        raise RuntimeError("PG01 test metadata missing required tables: " +
                           ", ".join(sorted(missing)))
    tables = tuple(Base.metadata.tables[name]
                   for name in sorted(_PG01_TABLE_NAMES))
    for table in tables:
        if table.schema is not None:
            raise RuntimeError("PG01 test DDL must be public-schema only")
        for fk in table.foreign_keys:
            if fk.column.table.name not in _PG01_TABLE_NAMES:
                raise RuntimeError("PG01 test DDL foreign-key scope expanded")
    return tables


def _validate_pg01_url(raw):
    """Accept ONLY an explicitly provisioned local, dedicated PG test database."""
    try:
        url = make_url(raw)
    except Exception as exc:
        raise ValueError("PostgreSQL test URL is invalid") from exc
    if url.drivername != "postgresql+asyncpg":
        raise ValueError("PostgreSQL asyncpg driver is required")
    if (url.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("PostgreSQL test must use a loopback host")
    if url.port is None or not 55000 <= url.port <= 55999:
        raise ValueError("PostgreSQL test requires a dedicated port 55000-55999")
    if not re.fullmatch(r"r14_pg01_[a-z0-9_]{6,}", url.database or ""):
        raise ValueError("PostgreSQL test database must be explicitly dedicated")
    if url.query:
        raise ValueError("PostgreSQL test URL query options are not allowed")
    return url


def _require_test_dsn():
    if os.environ.get("R14_PG01_TEST_ENABLED") != "1":
        if os.environ.get("R14_PG01_REQUIRE_BACKEND") == "1":
            pytest.fail("R14_PG01_REQUIRE_BACKEND=1 forbids PostgreSQL SKIP")
        pytest.skip("PG01 HOLD: isolated PostgreSQL not explicitly enabled")
    raw = os.environ.get("R14_PG01_TEST_DSN", "")
    if not raw:
        pytest.fail("PG01 opt-in set but R14_PG01_TEST_DSN is missing")
    url = _validate_pg01_url(raw)
    if find_spec("asyncpg") is None:
        pytest.fail("PG01 opt-in requires asyncpg; never substitute SQLite")
    return url



def _validate_pg01_role(
    *, role: str, database_owner: str, superuser: bool,
    createdb: bool, createrole: bool, replication: bool, bypassrls: bool,
) -> None:
    dedicated = bool(re.fullmatch(r"r14_pg01_[a-z0-9_]{6,}", role or ""))
    if (not dedicated or database_owner != role or
            any((superuser, createdb, createrole, replication, bypassrls))):
        raise ValueError("PG01 requires an isolated PostgreSQL role owning "
                         "the test DB with no elevated privileges")


def _pg01_advisory_key(database: str) -> int:
    if not re.fullmatch(r"r14_pg01_[a-z0-9_]{6,}", database):
        raise ValueError("PG01 advisory lock requires a dedicated database")
    digest = hashlib.sha256(("r14_pg01_exclusive/" + database).encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


@asynccontextmanager
async def _exclusive_pg01_lock(engine, database: str):
    lock_id = _pg01_advisory_key(database)
    async with engine.connect() as connection:
        acquired = bool((await connection.execute(
            text("SELECT pg_try_advisory_lock(:lock_id)"),
            {"lock_id": lock_id},
        )).scalar_one())
        await connection.commit()
        if not acquired:
            pytest.fail("PG01 concurrent runner owns this test database; DDL refused")
        try:
            yield
        finally:
            released = bool((await connection.execute(
                text("SELECT pg_advisory_unlock(:lock_id)"),
                {"lock_id": lock_id},
            )).scalar_one())
            await connection.commit()
            if not released:
                pytest.fail("PG01 advisory lock ownership was lost")




@asynccontextmanager
async def _postgres_store():
    url = _require_test_dsn()
    engine = create_async_engine(url, pool_pre_ping=True,
        connect_args={"server_settings": {"statement_timeout": "20000",
                                         "lock_timeout": "5000"}})
    try:
        async with _exclusive_pg01_lock(engine, url.database):
            created = False
            tables = _pg01_tables()
            try:
                async with engine.begin() as connection:
                    current_name = (await connection.execute(
                        text("SELECT current_database()")
                    )).scalar_one()
                    if current_name != url.database:
                        pytest.fail("PG01 actual database name differs from test DSN")
                    server_ip = (await connection.execute(
                        text("SELECT host(inet_server_addr())")
                    )).scalar_one()
                    if server_ip not in ("127.0.0.1", "::1"):
                        pytest.fail("PG01 actual server is not loopback; DDL refused")
                    role_row = (await connection.execute(text(
                        "SELECT current_user, pg_get_userbyid(d.datdba), "
                        "r.rolsuper, r.rolcreatedb, r.rolcreaterole, "
                        "r.rolreplication, r.rolbypassrls "
                        "FROM pg_catalog.pg_database d "
                        "JOIN pg_catalog.pg_roles r ON r.rolname = current_user "
                        "WHERE d.datname = current_database()"
                    ))).one()
                    try:
                        _validate_pg01_role(
                            role=role_row[0], database_owner=role_row[1],
                            superuser=role_row[2], createdb=role_row[3],
                            createrole=role_row[4], replication=role_row[5],
                            bypassrls=role_row[6],
                        )
                    except ValueError as exc:
                        pytest.fail(str(exc))
                    # pg_tables alone misses views, sequences, custom schemas, types
                    # and functions. Refuse any pre-existing user-owned database object.
                    occupied = (await connection.execute(text(
                        "SELECT "
                        "(SELECT count(*) FROM pg_catalog.pg_class c "
                        " JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace "
                        " WHERE n.nspname='public') + "
                        "(SELECT count(*) FROM pg_catalog.pg_proc p "
                        " JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace "
                        " WHERE n.nspname='public') + "
                        "(SELECT count(*) FROM pg_catalog.pg_type t "
                        " JOIN pg_catalog.pg_namespace n ON n.oid=t.typnamespace "
                        " WHERE n.nspname='public' AND t.typtype IN ('e','d','r','m')) + "
                        "(SELECT count(*) FROM pg_catalog.pg_extension "
                        " WHERE extname <> 'plpgsql') + "
                        "(SELECT count(*) FROM pg_catalog.pg_namespace n "
                        " WHERE n.nspname NOT IN "
                        " ('public','pg_catalog','information_schema') "
                        " AND n.nspname NOT LIKE 'pg_temp_%' "
                        " AND n.nspname NOT LIKE 'pg_toast%')"
                    ))).scalar_one()
                    if occupied:
                        pytest.fail("PG01 database contains existing objects; DDL refused")
                    await connection.run_sync(
                        lambda sync_conn: Base.metadata.create_all(
                            sync_conn, tables=tables
                        )
                    )
                created = True  # Transactional DDL committed, and only test tables.
                sessions = async_sessionmaker(engine, expire_on_commit=False)
                factory = lambda: _Uow(sessions)
                yield sessions, factory, DurableAgentStore(factory)
            finally:
                if created:
                    async with engine.begin() as connection:
                        await connection.run_sync(
                            lambda sync_conn: Base.metadata.drop_all(
                                sync_conn, tables=tables
                            )
                        )
    finally:
        await engine.dispose()

def test_pg01_guard_rejects_non_postgresql_uri():
    with pytest.raises(ValueError, match="PostgreSQL"):
        _validate_pg01_url("sqlite+aiosqlite:///unsafe.db")


@pytest.mark.parametrize("unsafe", [
    "postgresql+asyncpg://user@remote.example/r14_pg01_isolated",
    "postgresql+asyncpg://user@localhost/assistant",
    "postgresql+asyncpg://user@localhost/postgres",
    "postgresql+psycopg://user@localhost/r14_pg01_isolated",
    "postgresql+asyncpg://user@localhost/r14_pg01_isolated?sslmode=disable",
])
def test_pg01_guard_rejects_remote_shared_or_unexpected_backend(unsafe):
    with pytest.raises(ValueError, match="PostgreSQL"):
        _validate_pg01_url(unsafe)


def test_pg01_test_dsn_missing_is_explicit_hold(monkeypatch):
    monkeypatch.delenv("R14_PG01_TEST_ENABLED", raising=False)
    monkeypatch.delenv("R14_PG01_TEST_DSN", raising=False)
    with pytest.raises(pytest.skip.Exception, match="HOLD"):
        _require_test_dsn()


def test_pg01_row_lock_is_backend_specific():
    from sqlalchemy import column, table
    stmt = select(table("agent_tasks", column("id"))).with_for_update()
    assert "FOR UPDATE" not in str(stmt.compile(dialect=sqlite.dialect()))
    assert "FOR UPDATE" in str(stmt.compile(dialect=postgresql.dialect()))


@pytest.mark.asyncio
async def test_pg01_terminal_rejects_created_and_late_replays():
    async with _postgres_store() as (sessions, factory, store):
        task_id = "r14-pg01-legacy-terminal"
        await _r9_h_e1_seed_sqlite_waiting(
            sessions, factory, store, task_id=task_id,
        )
        planner, _ = _r9_h_e1_planner_with_real_k2(factory, store)
        plan = await planner.build_resume_plan(
            _E1_EXECUTION, _E1_CHECKPOINT,
            target_user_id=_E1_USER,
            target_client_id=_E1_CLIENT,
            target_connection_id=_E1_K2,
        )
        intent = _e1_intent(plan, "r14-pg01-replay")
        first = await store.get_or_create_resume_claim(intent)
        await store.terminalize_legacy_task_and_reject_resume_claims(
            task_id, allowed_source_states=("WAITING", "RUNNING"),
            target_state="COMPLETED", values={"wait_reasons": []},
        )
        replay = await store.get_or_create_resume_claim(intent)
        assert replay.claim_id == first.claim_id
        assert replay.state == "REJECTED"
        assert replay.rejection_code == "TASK_RESOLVED"
        with pytest.raises(ResumeClaimRejected) as late:
            await store.get_or_create_resume_claim(
                _e1_intent(plan, "r14-pg01-late"),
            )
        assert late.value.code == "TASK_TERMINAL"
        async with factory() as uow:
            task = await uow.agents.get_task(task_id)
            claim = await uow.agents.get_resume_claim(first.claim_id)
            assert task.status == "COMPLETED"
            assert claim.state == "REJECTED"
            await uow.commit()


@pytest.mark.asyncio
async def test_pg01_create_vs_terminal_never_leaves_actionable_created_claim():
    async with _postgres_store() as (sessions, factory, store):
        task_id = "r14-pg01-create-terminal"
        await _r9_h_e1_seed_sqlite_waiting(
            sessions, factory, store, task_id=task_id,
        )
        planner, _ = _r9_h_e1_planner_with_real_k2(factory, store)
        plan = await planner.build_resume_plan(
            _E1_EXECUTION, _E1_CHECKPOINT,
            target_user_id=_E1_USER,
            target_client_id=_E1_CLIENT,
            target_connection_id=_E1_K2,
        )
        intent = _e1_intent(plan, "r14-pg01-race-create")
        create, terminal = await asyncio.wait_for(
            asyncio.gather(
                store.get_or_create_resume_claim(intent),
                store.terminalize_legacy_task_and_reject_resume_claims(
                    task_id, allowed_source_states=("WAITING", "RUNNING"),
                    target_state="CANCELLED", values={"wait_reasons": []},
                ),
                return_exceptions=True,
            ),
            timeout=30,
        )
        assert not isinstance(terminal, BaseException), repr(terminal)
        if isinstance(create, BaseException):
            assert isinstance(create, ResumeClaimRejected), repr(create)
            assert create.code == "TASK_TERMINAL"
        async with factory() as uow:
            task = await uow.agents.get_task(task_id)
            claim = await uow.agents.get_resume_claim_by_request_id(
                intent.resume_request_id,
            )
            assert task.status == "CANCELLED"
            assert claim is None or claim.state == "REJECTED"
            await uow.commit()


class _RejectCasConflictRepository(AgentRepository):
    async def compare_and_set_resume_claim(
        self, claim_id, expected_revision, expected_state, values,
    ):
        if values.get("state") == "REJECTED":
            return None  # Inject a failed claim CAS, never a fake SQL result.
        return await super().compare_and_set_resume_claim(
            claim_id, expected_revision, expected_state, values,
        )


@pytest.mark.asyncio
async def test_pg01_terminal_rolls_back_task_when_claim_cas_loses():
    async with _postgres_store() as (sessions, factory, store):
        task_id = "r14-pg01-rollback"
        await _r9_h_e1_seed_sqlite_waiting(
            sessions, factory, store, task_id=task_id,
        )
        planner, _ = _r9_h_e1_planner_with_real_k2(factory, store)
        plan = await planner.build_resume_plan(
            _E1_EXECUTION, _E1_CHECKPOINT,
            target_user_id=_E1_USER, target_client_id=_E1_CLIENT,
            target_connection_id=_E1_K2,
        )
        created = await store.get_or_create_resume_claim(
            _e1_intent(plan, "r14-pg01-rollback-claim"),
        )
        failed_factory = lambda: _Uow(
            sessions, repository_cls=_RejectCasConflictRepository,
        )
        failed_store = DurableAgentStore(failed_factory)
        with pytest.raises(TaskConflictError, match="conflicts exhausted"):
            await failed_store.terminalize_legacy_task_and_reject_resume_claims(
                task_id, allowed_source_states=("WAITING",),
                target_state="FAILED", values={"error": "injected-cas"},
            )
        async with factory() as uow:
            task = await uow.agents.get_task(task_id)
            claim = await uow.agents.get_resume_claim(created.claim_id)
            assert task.status == "WAITING"
            assert claim.state == "CREATED"
            await uow.commit()


@pytest.mark.asyncio
async def test_pg01_consume_after_terminal_cannot_reactivate_claim():
    from se.src.runtimes.agent.contracts.resume import ResumeClaimConsumeSpec
    async with _postgres_store() as (sessions, factory, store):
        task_id = "r14-pg01-consume-after-terminal"
        await _r9_h_e1_seed_sqlite_waiting(
            sessions, factory, store, task_id=task_id,
        )
        planner, _ = _r9_h_e1_planner_with_real_k2(factory, store)
        plan = await planner.build_resume_plan(
            _E1_EXECUTION, _E1_CHECKPOINT,
            target_user_id=_E1_USER, target_client_id=_E1_CLIENT,
            target_connection_id=_E1_K2,
        )
        claim = await store.get_or_create_resume_claim(
            _e1_intent(plan, "r14-pg01-consume"),
        )
        await store.terminalize_legacy_task_and_reject_resume_claims(
            task_id, allowed_source_states=("WAITING",),
            target_state="CANCELLED", values={"wait_reasons": []},
        )
        with pytest.raises(ResumeClaimRejected) as rejected:
            await store.consume_resume_claim(ResumeClaimConsumeSpec(
                plan=plan, claim_id=claim.claim_id,
                resume_request_id=claim.resume_request_id,
                expected_claim_revision=claim.revision,
                now_utc=datetime.now(timezone.utc),
            ))
        assert rejected.value.code == "TASK_RESOLVED"
        async with factory() as uow:
            task = await uow.agents.get_task(task_id)
            durable = await uow.agents.get_resume_claim(claim.claim_id)
            assert task.status == "CANCELLED"
            assert durable.state == "REJECTED"
            await uow.commit()


@pytest.mark.parametrize("schedule", ("concurrent", "adopt_scan_first"))
@pytest.mark.asyncio
async def test_pg01_adopt_vs_resume_claim_create_serializes_on_real_pg(schedule):
    from datetime import timedelta
    from se.src.domain.schemas.task_budget import TaskBudgetPolicy
    from se.src.runtimes.agent.contracts.resume import (
        ResumeClaimIntent, ResumeTriggerType,
    )
    from se.src.runtimes.agent.fork_planning import AgentForkPlanningService
    from se.src.runtimes.agent.task_budget import TaskBudgetService
    from se.tests.integration.test_r8_d_atomic_fork_consume import (
        _limits, _seed_source,
    )
    async with _postgres_store() as (sessions, factory, store):
        scan_seen = asyncio.Event()
        release_adopt = asyncio.Event()
        create_lock_attempted = asyncio.Event()
        gate = {"armed": False}

        class _AdoptScanBarrierRepository(AgentRepository):
            async def list_created_resume_claims_for_task_for_update(self, task_id):
                claims = await super().list_created_resume_claims_for_task_for_update(
                    task_id
                )
                if gate["armed"] and not scan_seen.is_set():
                    assert claims == [], "ADOPT scan must be empty at barrier"
                    scan_seen.set()
                    await asyncio.wait_for(release_adopt.wait(), timeout=20)
                return claims

            async def lock_task_gc_serialization_fence(self, task_id):
                if gate["armed"] and scan_seen.is_set() and not release_adopt.is_set():
                    create_lock_attempted.set()
                return await super().lock_task_gc_serialization_fence(task_id)

        guarded_factory = lambda: _Uow(
            sessions, repository_cls=_AdoptScanBarrierRepository,
        )
        service = TaskBudgetService(
            guarded_factory, default_limits=_limits(),
            default_policy=TaskBudgetPolicy(version="r14-pg01"),
            max_conflict_retries=16,
        )
        planner = AgentForkPlanningService(store)
        source = await _seed_source(
            sessions, service, planner, task_id="r14-pg01-adopt",
        )
        fork = await service.consume_fork_plan(source["plan"])
        await service.finish_task_scoped_execution(
            source["task_id"], execution_id=fork.execution_id,
            source_revision=1,
            transition_values={
                "state": "COMPLETED", "result": {"winner": "fork"},
                "completed_at": datetime.now(timezone.utc),
            },
            delegated=False,
        )
        intent = ResumeClaimIntent(
            resume_request_id="r14-pg01-adopt-claim",
            execution_id=source["source_execution_id"],
            checkpoint_id=source["checkpoint_id"],
            expected_execution_revision=2, plan_fingerprint="c" * 64,
            user_id="user-r8-d", client_id=None, connection_id=None,
            wait_reason="RESOURCE",
            trigger_type=ResumeTriggerType.RESOURCE_READY,
            claim_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        if schedule == "adopt_scan_first":
            gate["armed"] = True
            # ADOPT holds its Task writer lock after an actual empty SELECT.
            # CREATE must reach that lock before ADOPT may commit.
            adopt_task = asyncio.create_task(service.adopt_branch(
                source["task_id"], fork.branch_id,
                target_user_id="user-r8-d",
            ))
            create_task = None
            try:
                await asyncio.wait_for(scan_seen.wait(), timeout=15)
                guarded_store = DurableAgentStore(guarded_factory)
                create_task = asyncio.create_task(
                    guarded_store.get_or_create_resume_claim(intent)
                )
                await asyncio.wait_for(
                    create_lock_attempted.wait(), timeout=15
                )
            except BaseException:
                release_adopt.set()
                adopt_task.cancel()
                if create_task is not None:
                    create_task.cancel()
                await asyncio.gather(
                    *(x for x in (adopt_task, create_task) if x is not None),
                    return_exceptions=True,
                )
                raise
            release_adopt.set()
            create, adopt = await asyncio.wait_for(
                asyncio.gather(create_task, adopt_task, return_exceptions=True),
                timeout=40,
            )
            assert scan_seen.is_set() and create_lock_attempted.is_set()
        else:
            create, adopt = await asyncio.wait_for(
                asyncio.gather(
                    store.get_or_create_resume_claim(intent),
                    service.adopt_branch(
                        source["task_id"], fork.branch_id,
                        target_user_id="user-r8-d",
                    ),
                    return_exceptions=True,
                ), timeout=40,
            )
        assert not isinstance(adopt, BaseException), repr(adopt)
        if isinstance(create, BaseException):
            assert isinstance(create, ResumeClaimRejected), repr(create)
            assert create.code == "TASK_TERMINAL"
        async with factory() as uow:
            task = await uow.agents.get_task(source["task_id"])
            claim = await uow.agents.get_resume_claim_by_request_id(
                intent.resume_request_id,
            )
            assert task.status == "COMPLETED"
            assert claim is None or claim.state == "REJECTED"
            await uow.commit()


def test_pg01_opt_in_without_dsn_fails_closed(monkeypatch):
    monkeypatch.setenv("R14_PG01_TEST_ENABLED", "1")
    monkeypatch.delenv("R14_PG01_TEST_DSN", raising=False)
    with pytest.raises(pytest.fail.Exception, match="missing"):
        _require_test_dsn()


def test_pg01_accepts_explicit_loopback_dedicated_name_without_connecting():
    url = _validate_pg01_url(
        "postgresql+asyncpg://test_user@127.0.0.1:55432/r14_pg01_isolated",
    )
    assert url.host == "127.0.0.1"
    assert url.database == "r14_pg01_isolated"


def test_pg01_metadata_scope_excludes_unrelated_models():
    from sqlalchemy import Column, Integer, Table
    extra = Table(
        "pg01_unrelated_do_not_touch", Base.metadata,
        Column("id", Integer, primary_key=True),
    )
    try:
        assert extra not in _pg01_tables()
        approved = {table.name for table in _pg01_tables()}
        assert "agent_tasks" in approved
        assert "agent_resume_claims" in approved
        assert len(approved) == 24
    finally:
        Base.metadata.remove(extra)


def test_pg01_ci_required_backend_cannot_silently_skip(monkeypatch):
    monkeypatch.setenv("R14_PG01_REQUIRE_BACKEND", "1")
    monkeypatch.delenv("R14_PG01_TEST_ENABLED", raising=False)
    with pytest.raises(BaseException) as error:
        _require_test_dsn()
    assert type(error.value).__name__ == "Failed"
    assert "REQUIRE_BACKEND" in str(error.value)


def test_pg01_advisory_lock_key_deterministic_and_name_scoped():
    first = _pg01_advisory_key("r14_pg01_isolated")
    assert isinstance(first, int)
    assert -(2 ** 63) <= first < 2 ** 63
    assert first == _pg01_advisory_key("r14_pg01_isolated")
    assert first != _pg01_advisory_key("r14_pg01_separate")
    with pytest.raises(ValueError, match="dedicated"):
        _pg01_advisory_key("postgres")


@pytest.mark.parametrize("dsn", (
    "postgresql+asyncpg://tester@localhost/r14_pg01_isolated",
    "postgresql+asyncpg://tester@localhost:5432/r14_pg01_isolated",
))
def test_pg01_rejects_default_or_unspecified_postgresql_port(dsn):
    with pytest.raises(ValueError, match="dedicated port"):
        _validate_pg01_url(dsn)


@pytest.mark.asyncio
async def test_pg01_advisory_lock_brackets_setup_and_cleanup():
    from types import SimpleNamespace

    events = []

    class FakeConnection:
        async def execute(self, statement, parameters):
            assert isinstance(parameters["lock_id"], int)
            sql = str(statement)
            if "pg_try_advisory_lock" in sql:
                events.append("lock")
            elif "pg_advisory_unlock" in sql:
                events.append("unlock")
            else:
                raise AssertionError("unexpected SQL")
            return SimpleNamespace(scalar_one=lambda: True)

        async def commit(self):
            events.append("commit")

    class FakeEngine:
        @asynccontextmanager
        async def connect(self):
            yield FakeConnection()

    async with _exclusive_pg01_lock(FakeEngine(), "r14_pg01_isolated"):
        events.append("test_body_and_cleanup")

    assert events == [
        "lock", "commit", "test_body_and_cleanup", "unlock", "commit",
    ]


@pytest.mark.asyncio
async def test_pg01_advisory_lock_fails_closed_when_already_owned():
    from types import SimpleNamespace

    events = []

    class BusyConnection:
        async def execute(self, statement, parameters):
            events.append(str(statement))
            return SimpleNamespace(scalar_one=lambda: False)

        async def commit(self):
            events.append("commit")

    class BusyEngine:
        @asynccontextmanager
        async def connect(self):
            yield BusyConnection()

    with pytest.raises(pytest.fail.Exception, match="concurrent runner"):
        async with _exclusive_pg01_lock(BusyEngine(), "r14_pg01_isolated"):
            pytest.fail("must not enter with concurrent runner")
    assert sum("pg_try_advisory_lock" in event for event in events) == 1
    assert not any("pg_advisory_unlock" in event for event in events)


@pytest.mark.parametrize("override", (
    {"role": "another_user"},
    {"superuser": True},
    {"createdb": True},
    {"createrole": True},
    {"replication": True},
    {"bypassrls": True},
))
def test_pg01_rejects_nonowner_or_privileged_roles(override):
    role = dict(
        role="r14_pg01_runner", database_owner="r14_pg01_runner",
        superuser=False, createdb=False, createrole=False,
        replication=False, bypassrls=False,
    )
    role.update(override)
    with pytest.raises(ValueError, match="isolated PostgreSQL role"):
        _validate_pg01_role(**role)


def test_pg01_accepts_dedicated_nonprivileged_database_owner():
    _validate_pg01_role(
        role="r14_pg01_runner", database_owner="r14_pg01_runner",
        superuser=False, createdb=False, createrole=False,
        replication=False, bypassrls=False,
    )
