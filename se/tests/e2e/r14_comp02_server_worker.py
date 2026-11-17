"""Disposable R14-COMP-02 Gateway worker, one OS process per generation.

This module is test-only. It attaches to the PG01 parent-owned PostgreSQL
schema; never creates/drops tables or manages a server/service.
"""
from __future__ import annotations

import argparse
import asyncio
import hmac
import os
from pathlib import Path

from fastapi import HTTPException, Request
from sqlalchemy import text
import uvicorn

from se.tests.e2e import test_r7_j_real_network_exit_gate as r7
from se.tests.e2e.r14_comp02_contract import TASK_ID, REQUEST_ID
from se.tests.integration.test_r14_pg01_postgres_races import (
    _require_test_dsn,
)
from se.tests.integration.test_r7_f_resume_claim_atomicity import (
    _intent as _make_intent,
)
from se.tests.integration.test_r9_h_race_matrix import (
    _E1_EXECUTION, _E1_CHECKPOINT, _E1_CLIENT, _E1_K2, _E1_USER,
    _r9_h_e1_planner_with_real_k2, _r9_h_e1_seed_sqlite_waiting,
)


async def _serve(*, mode: str, port: int) -> None:
    token = os.environ.get("R14_COMP02_TEST_TOKEN", "")
    if len(token) < 24:
        raise RuntimeError("COMP02 missing scoped test-only auth token")
    url = _require_test_dsn()
    state = await r7._build_server(
        Path.cwd(), database_url=url.render_as_string(hide_password=False),
        initialize_schema=False, seed_session=False,
    )
    factory = lambda: r7._SqliteUow(state.sessions)
    store = state.durable_store

    def _authorized(request: Request):
        supplied = request.headers.get("X-Comp02-Test-Token", "")
        if not hmac.compare_digest(supplied, token):
            raise HTTPException(status_code=403, detail="test token required")

    async def _plan():
        planner, _ = _r9_h_e1_planner_with_real_k2(factory, store)
        return await planner.build_resume_plan(
            _E1_EXECUTION, _E1_CHECKPOINT,
            target_user_id=_E1_USER,
            target_client_id=_E1_CLIENT,
            target_connection_id=_E1_K2,
        )

    async def _snapshot() -> dict:
        async with factory() as uow:
            task = await uow.agents.get_task(TASK_ID)
            claim = await uow.agents.get_resume_claim_by_request_id(
                REQUEST_ID
            )
            await uow.commit()
        execution = await store.load_execution(_E1_EXECUTION)
        checkpoint = await store.load_current_checkpoint(_E1_EXECUTION)
        async with state.sessions() as sql:
            backend = (await sql.execute(
                text("SELECT pg_backend_pid()")
            )).scalar_one()
        if not all((task, claim, execution, checkpoint)):
            raise HTTPException(
                status_code=409, detail="SQL durable state not complete",
            )
        return {
            "server_pid": os.getpid(),
            "database_backend_pid": int(backend),
            "task_state": task.status,
            "task_revision": task.revision,
            "execution_id": execution.id,
            "execution_state": execution.state,
            "execution_revision": execution.revision,
            "checkpoint_id": checkpoint.checkpoint_id,
            "checkpoint_execution_revision": checkpoint.execution_revision,
            "claim_id": claim.claim_id,
            "claim_state": claim.state,
            "claim_revision": claim.revision,
            "claim_rejection_code": claim.rejection_code,
        }

    @state.app.get("/_comp02/ready")
    async def ready(request: Request):
        _authorized(request)
        async with state.sessions() as session:
            pid = (await session.execute(
                text("SELECT pg_backend_pid()")
            )).scalar_one()
        return {
            "mode": mode,
            "server_pid": os.getpid(),
            "database_backend_pid": int(pid),
        }

    @state.app.post("/_comp02/seed")
    async def seed(request: Request):
        _authorized(request)
        if mode != "s1":
            raise HTTPException(status_code=409, detail="only S1 seeds")
        await _r9_h_e1_seed_sqlite_waiting(
            state.sessions, factory, store,
            task_id=TASK_ID, enforce_foreign_keys=True,
        )
        plan = await _plan()
        await store.get_or_create_resume_claim(
            _make_intent(plan, REQUEST_ID)
        )
        return await _snapshot()

    @state.app.get("/_comp02/snapshot")
    async def snapshot(request: Request):
        _authorized(request)
        return await _snapshot()

    @state.app.post("/_comp02/terminalize")
    async def terminalize(request: Request):
        _authorized(request)
        if mode != "s2":
            raise HTTPException(status_code=409, detail="only S2 terminalizes")
        plan = await _plan()
        await store.terminalize_legacy_task_and_reject_resume_claims(
            TASK_ID, allowed_source_states=("WAITING", "RUNNING"),
            target_state="COMPLETED", values={"wait_reasons": []},
        )
        replay = await store.get_or_create_resume_claim(
            _make_intent(plan, REQUEST_ID)
        )
        if replay.state != "REJECTED":
            raise HTTPException(
                status_code=409, detail="replay remains actionable",
            )
        return await _snapshot()

    try:
        server = uvicorn.Server(uvicorn.Config(
            state.app, host="127.0.0.1", port=port, log_level="warning",
            access_log=False, lifespan="off",
        ))
        await server.serve()
    finally:
        await state.supervisor.shutdown()
        await state.engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True, choices=("s1", "s2"))
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("invalid test port")
    asyncio.run(_serve(mode=args.mode, port=args.port))


if __name__ == "__main__":
    main()
