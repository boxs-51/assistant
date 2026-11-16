"""R14-PG-01 test-only PostgreSQL race parity, fail closed without isolated DB.

No production DB fallback. Requires R14_PG01_TEST_ENABLED=1 and
R14_PG01_TEST_DSN with loopback postgresql+asyncpg dedicated EMPTY database.
"""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from importlib.util import find_spec
import asyncio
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
    if not re.fullmatch(r"r14_pg01_[a-z0-9_]{6,}", url.database or ""):
        raise ValueError("PostgreSQL test database must be explicitly dedicated")
    if url.query:
        raise ValueError("PostgreSQL test URL query options are not allowed")
    return url


def _require_test_dsn():
    if os.environ.get("R14_PG01_TEST_ENABLED") != "1":
        pytest.skip("PG01 HOLD: isolated PostgreSQL not explicitly enabled")
    raw = os.environ.get("R14_PG01_TEST_DSN", "")
    if not raw:
        pytest.fail("PG01 opt-in set but R14_PG01_TEST_DSN is missing")
    url = _validate_pg01_url(raw)
    if find_spec("asyncpg") is None:
        pytest.fail("PG01 opt-in requires asyncpg; never substitute SQLite")
    return url


@asynccontextmanager
async def _postgres_store():
    url = _require_test_dsn()
    engine = create_async_engine(url, pool_pre_ping=True,
        connect_args={"server_settings": {"statement_timeout": "20000",
                                         "lock_timeout": "5000"}})
    created = False
    try:
        async with engine.begin() as connection:
            count = (await connection.execute(text(
                "SELECT count(*) FROM pg_catalog.pg_tables "
                "WHERE schemaname = 'public'"
            ))).scalar_one()
            if count:
                pytest.fail("PG01 database is not EMPTY; refusing destructive test DDL")
            await connection.run_sync(Base.metadata.create_all)
            created = True
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        factory = lambda: _Uow(sessions)
        yield sessions, factory, DurableAgentStore(factory)
    finally:
        if created:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.drop_all)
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


@pytest.mark.asyncio
async def test_pg01_adopt_vs_resume_claim_create_serializes_on_real_pg():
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
        service = TaskBudgetService(
            factory, default_limits=_limits(),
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
