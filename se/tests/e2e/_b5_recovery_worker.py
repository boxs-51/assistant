"""Subprocess entrypoint for isolated B5 two-PID recovery crash proof (test-only)."""
import asyncio
import os
import pickle
import sys

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

# Register the complete SQL ORM relationship graph in each cold-start PID.
import se.src.infrastructure.storage.core.unit_of_work  # noqa: F401

from se.src.runtimes.agent.persistence import DurableAgentStore
from se.src.runtimes.agent.recovery_execution import AgentRecoveryExecutionService
from se.tests.integration.test_r12_f2_recovery_activation import _Capabilities
from se.tests.integration.test_uar01b3_lineage_activation import _Uow


async def main(database, payload, mode):
    with open(payload, "rb") as source:
        plan, activation, identity, agent = pickle.load(source)
    engine = create_async_engine("sqlite+aiosqlite:///" + database)
    factory = lambda: _Uow(async_sessionmaker(engine, expire_on_commit=False))
    store = DurableAgentStore(factory, allow_sqlite_fixture_runner=True)

    class NoPhysicalToolDispatch:
        async def continue_invocations(self, *args, **kwargs):
            raise AssertionError("Recovery worker must not replay an already committed Tool.")

    try:
        context = await store.prepare_recovery_plan_context(
            plan, activation, identity=identity, agent=agent,
        )
        recovered = await AgentRecoveryExecutionService(
            store, _Capabilities(), NoPhysicalToolDispatch(),
        ).execute_active_tool_batch(
            context, plan=plan, activation=activation,
        )
        assert [item.output for item in recovered] == [
            "first saved result", "second saved result",
        ]
        print("B5_WORKER_READY", os.getpid(), mode, len(recovered), flush=True)
        if mode == "hold":
            await asyncio.Event().wait()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
