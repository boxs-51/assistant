import time
import uuid
import asyncio
import inspect
import logging
from datetime import datetime
from typing import Dict, List, Optional

from ...agent.registry import AgentRegistry
from ...domain.schemas.agent import AgentDefinition
from ...domain.schemas.identity import Identity
from ...domain.schemas.multi_agent import (
    AgentSelectionRef,
    AgentMessage,
    AgentMessageType,
    AgentSession,
    AgentSessionStatus,
    AgentTask,
    AgentTaskForkRequest,
    AgentTaskForkResponse,
    AgentTaskRetryRequest,
    AgentTaskRetryResponse,
    AgentTaskBranchResolutionRequest,
    AgentTaskBranchResolutionResponse,
    AgentTaskAggregateRequest,
    AgentTaskAggregateResponse,
    AgentTaskRiskReadback,
    AgentTaskStatus,
    TaskMode,
    TaskBranch,
)
from ...domain.schemas.agent_execution import (
    AgentExecution,
    AgentExecutionState,
    AgentExecutionWaitReason,
)
from ...domain.schemas.agent_execution import AgentExecutionLimits
from .state_machine import AgentExecutionStateMachine
from .ids import AgentExecutionIdFactory
from .persistence import DurableAgentStore
from .public_failure import project_personal_failure


logger = logging.getLogger(__name__)


class MultiAgentCoordinator:
    """Opt-in control plane for multi-agent sessions and delegation."""

    def __init__(
        self,
        agent_registry: AgentRegistry,
        durable_store=None,
        executor=None,
        fork_executor=None,
        retry_executor=None,
        discard_executor=None,
        adopt_executor=None,
        aggregate_executor=None,
        execution_id_factory: AgentExecutionIdFactory | None = None,
        execution_supervisor=None,
        task_budget_service=None,
    ):
        self.agent_registry = agent_registry
        self.durable_store = durable_store
        self.executor = executor
        self.fork_executor = fork_executor
        self.retry_executor = retry_executor
        self.discard_executor = discard_executor
        self.adopt_executor = adopt_executor
        self.aggregate_executor = aggregate_executor
        self.execution_supervisor = execution_supervisor
        self.task_budget_service = task_budget_service
        self.execution_id_factory = (
            execution_id_factory or AgentExecutionIdFactory()
        )
        self.agent_authorizer = None
        self.personal_agent_admission = False
        self.personal_agent_catalog = None
        self._sessions: Dict[str, AgentSession] = {}
        self._tasks: Dict[str, AgentTask] = {}
        self._messages: Dict[str, List[AgentMessage]] = {}
        self._executions: Dict[str, AgentExecution] = {}
        self._running_tasks: Dict[str, asyncio.Task] = {}

    @staticmethod
    def _record_timestamp(value, fallback: float) -> float:
        if isinstance(value, datetime):
            return value.timestamp()
        if isinstance(value, (int, float)):
            return float(value)
        return fallback

    def _sync_task_from_record(
        self,
        task: AgentTask,
        record,
    ) -> AgentTask:
        """Refresh the in-memory Task view from the durable CAS winner."""
        task.revision = int(getattr(record, "revision", task.revision))
        task.task_mode = TaskMode(
            str(getattr(record, "task_mode", task.task_mode.value))
        )
        task.task_horizon_at = getattr(record, "task_horizon_at", None)
        task.review_horizon_at = getattr(record, "review_horizon_at", None)
        task.status = AgentTaskStatus(str(getattr(record, "status")))
        task.wait_reasons = list(
            getattr(record, "wait_reasons", None) or []
        )
        task.output = getattr(record, "output", None)
        task.error = getattr(record, "error", None)
        task.updated_at = self._record_timestamp(
            getattr(record, "updated_at", None),
            time.time(),
        )
        return self._project_task_failure(task)

    def _project_task_failure(self, task: AgentTask) -> AgentTask:
        if self.personal_agent_admission:
            task.error, task.output = project_personal_failure(task.status, task.output, task.error)
        return task

    @staticmethod
    def _task_from_record(record) -> AgentTask:
        """Materialize a response view from durable AgentTask authority."""
        now = time.time()
        return AgentTask(
            task_id=str(record.id),
            session_id=str(record.session_id),
            created_by=str(record.created_by),
            assigned_agent_id=str(record.assigned_agent_id),
            revision=int(getattr(record, "revision", 0)),
            parent_task_id=getattr(record, "parent_task_id", None),
            connection_id=getattr(record, "connection_id", None),
            client_id=getattr(record, "client_id", None),
            task_mode=TaskMode(str(getattr(record, "task_mode", "FINITE"))),
            task_horizon_at=getattr(record, "task_horizon_at", None),
            review_horizon_at=getattr(record, "review_horizon_at", None),
            status=AgentTaskStatus(str(record.status)),
            wait_reasons=list(getattr(record, "wait_reasons", None) or []),
            input=dict(getattr(record, "input", None) or {}),
            output=getattr(record, "output", None),
            error=getattr(record, "error", None),
            created_at=MultiAgentCoordinator._record_timestamp(
                getattr(record, "created_at", None),
                now,
            ),
            updated_at=MultiAgentCoordinator._record_timestamp(
                getattr(record, "updated_at", None),
                now,
            ),
        )

    async def _persist(self, method: str, values: dict):
        if self.durable_store is not None:
            await getattr(self.durable_store, method)(values)

    def _require_session(self, session_id: str, identity: Identity) -> AgentSession:
        session = self._sessions.get(session_id)
        if not session or session.owner_user_id != identity.user_id:
            raise LookupError("Agent session not found or access denied.")
        return session

    async def _restore_owned_session(self, session_id: str, identity: Identity) -> AgentSession:
        self._require_owner_jwt(identity)
        result = await self.durable_store.load_owned_session(session_id, identity.user_id)
        if result is None:
            raise PermissionError("Agent session access denied.")
        return self._cache_durable_session(*result)

    def _cache_durable_session(self, row, members) -> AgentSession:
        session_id = row.id
        session = AgentSession(session_id=row.id, owner_user_id=row.owner_user_id,
            agent_ids=members, status=AgentSessionStatus(row.status),
            created_at=self._record_timestamp(row.created_at, time.time()),
            updated_at=self._record_timestamp(row.updated_at, time.time()))
        cached = self._sessions.get(session_id)
        if cached is None:
            self._sessions[session_id] = session
            self._messages.setdefault(session_id, [])
        else:
            for field in AgentSession.model_fields:
                setattr(cached, field, getattr(session, field))
            session = cached
        return session

    def _require_agent(self, agent_id: str, identity: Identity) -> AgentDefinition:
        if self.agent_authorizer is not None and not self.agent_authorizer(
            identity, agent_id
        ):
            raise PermissionError(f"Agent '{agent_id}' is not permitted.")
        agent = self.agent_registry.get(agent_id)
        if not agent:
            raise LookupError(f"Agent '{agent_id}' is not registered.")
        return agent

    def create_session(self, identity: Identity, agent_ids: Optional[List[str]] = None) -> AgentSession:
        selected_agents = agent_ids or []
        for agent_id in selected_agents:
            self._require_agent(agent_id, identity)
        now = time.time()
        session = AgentSession(
            session_id=f"as_{uuid.uuid4().hex}",
            owner_user_id=identity.user_id or "anonymous",
            agent_ids=selected_agents,
            created_at=now,
            updated_at=now,
        )
        self._sessions[session.session_id] = session
        self._messages[session.session_id] = []
        return session

    async def create_session_async(self, identity: Identity, agent_ids: Optional[List[str]] = None) -> AgentSession:
        kwargs = {}
        if self.personal_agent_admission:
            if identity.auth_type != "jwt" or not identity.user_id:
                raise PermissionError("Owner JWT is required for Agent admission.")
            if self.durable_store is None:
                raise RuntimeError("Durable Agent admission unavailable.")
            from ...application.personal_agents import canonical_agent_values
            kwargs["personal_agent_digests"] = {
                name: canonical_agent_values(self._require_agent(name, identity), identity.user_id)["canonical_digest"]
                for name in (agent_ids or [])
            }
        session = self.create_session(identity, agent_ids)
        try:
            if self.durable_store:
                await self.durable_store.create_session(
                    session.session_id, session.owner_user_id, session.agent_ids, **kwargs)
        except BaseException:
            self._sessions.pop(session.session_id, None)
            self._messages.pop(session.session_id, None)
            raise
        return session

    def add_agent(self, session_id: str, agent_id: str, identity: Identity) -> AgentSession:
        session = self._require_session(session_id, identity)
        self._require_agent(agent_id, identity)
        if agent_id not in session.agent_ids:
            session.agent_ids.append(agent_id)
            session.updated_at = time.time()
        return session

    async def add_agent_async(self, session_id: str, agent_id: str, identity: Identity) -> AgentSession:
        if not self.personal_agent_admission:
            return self.add_agent(session_id, agent_id, identity)
        if identity.auth_type != "jwt" or not identity.user_id:
            raise PermissionError("Owner JWT is required for Agent admission.")
        if self.durable_store is None:
            raise RuntimeError("Durable Agent admission unavailable.")
        from ...application.personal_agents import canonical_agent_values
        session = await self._restore_owned_session(session_id, identity)
        agent = self._require_agent(agent_id, identity)
        digest = canonical_agent_values(agent, identity.user_id)["canonical_digest"]
        await self.durable_store.add_personal_session_agent(
            session_id, identity.user_id, agent_id, digest)
        if agent_id not in session.agent_ids:
            session.agent_ids.append(agent_id)
            session.updated_at = time.time()
        return session

    def send_message(
        self,
        session_id: str,
        sender_id: str,
        message_type: AgentMessageType,
        payload: dict,
        identity: Identity,
        recipient_id: Optional[str] = None,
    ) -> AgentMessage:
        session = self._require_session(session_id, identity)
        if sender_id != identity.user_id and sender_id not in session.agent_ids:
            raise PermissionError("Sender is not a member of this agent session.")
        if recipient_id and recipient_id not in session.agent_ids:
            raise PermissionError("Recipient is not a member of this agent session.")
        message = AgentMessage(
            message_id=f"msg_{uuid.uuid4().hex}",
            session_id=session_id,
            sender_id=sender_id,
            recipient_id=recipient_id,
            message_type=message_type,
            payload=payload,
            created_at=time.time(),
        )
        self._messages[session_id].append(message)
        session.updated_at = time.time()
        return message

    @staticmethod
    def _require_owner_jwt(identity: Identity):
        if identity.auth_type != "jwt" or not identity.user_id:
            raise PermissionError("Owner Session access denied.")

    def _message_from_record(self, row) -> AgentMessage:
        return AgentMessage(message_id=row.id, session_id=row.session_id,
            sender_id=row.sender_id, recipient_id=row.recipient_id,
            message_type=AgentMessageType(row.message_type), payload=row.payload,
            created_at=self._record_timestamp(row.created_at, time.time()))

    async def send_message_async(self, session_id: str, sender_id: str,
                                 message_type: AgentMessageType, payload: dict,
                                 identity: Identity, recipient_id: Optional[str] = None) -> AgentMessage:
        if self.personal_agent_admission:
            self._require_owner_jwt(identity)
            if self.durable_store is None:
                raise RuntimeError("Durable Session unavailable.")
            record = await self.durable_store.save_personal_session_message(identity.user_id, {
                "id": f"msg_{uuid.uuid4().hex}", "session_id": session_id,
                "sender_id": sender_id, "recipient_id": recipient_id,
                "message_type": message_type.value, "payload": payload,
            })
            return self._message_from_record(record)
        message = self.send_message(session_id, sender_id, message_type, payload, identity, recipient_id)
        await self._persist("save_message", {
            "id": message.message_id,
            "session_id": message.session_id,
            "sender_id": message.sender_id,
            "recipient_id": message.recipient_id,
            "message_type": message.message_type.value,
            "payload": message.payload,
        })
        return message

    def list_messages(self, session_id: str, identity: Identity) -> List[AgentMessage]:
        self._require_session(session_id, identity)
        return list(self._messages[session_id])

    async def list_messages_async(self, session_id: str, identity: Identity) -> List[AgentMessage]:
        if not self.personal_agent_admission:
            return self.list_messages(session_id, identity)
        self._require_owner_jwt(identity)
        if self.durable_store is None:
            raise RuntimeError("Durable Session unavailable.")
        rows = await self.durable_store.list_personal_session_messages(session_id, identity.user_id)
        return [self._message_from_record(row) for row in rows]

    async def close_session_async(self, session_id: str, identity: Identity) -> AgentSession:
        if not self.personal_agent_admission:
            return self.close_session(session_id, identity)
        self._require_owner_jwt(identity)
        if self.durable_store is None:
            raise RuntimeError("Durable Session unavailable.")
        row, members = await self.durable_store.close_personal_session(session_id, identity.user_id)
        return self._cache_durable_session(row, members)

    def create_task(
        self,
        session_id: str,
        assigned_agent_id: str,
        task_input: dict,
        identity: Identity,
        parent_task_id: Optional[str] = None,
        connection_id: Optional[str] = None,
        client_id: Optional[str] = None,
        task_mode: TaskMode = TaskMode.FINITE,
        task_horizon_at: Optional[float] = None,
        review_horizon_at: Optional[float] = None,
    ) -> AgentTask:
        session = self._require_session(session_id, identity)
        self._require_agent(assigned_agent_id, identity)
        if assigned_agent_id not in session.agent_ids:
            raise PermissionError("Assigned agent is not a member of this session.")
        now = time.time()
        task = AgentTask(
            task_id=f"task_{uuid.uuid4().hex}",
            session_id=session_id,
            created_by=identity.user_id or "anonymous",
            assigned_agent_id=assigned_agent_id,
            parent_task_id=parent_task_id,
            connection_id=connection_id,
            client_id=client_id,
            task_mode=task_mode,
            task_horizon_at=task_horizon_at,
            review_horizon_at=review_horizon_at,
            status=AgentTaskStatus.ASSIGNED,
            input=task_input,
            created_at=now,
            updated_at=now,
        )
        self._tasks[task.task_id] = task
        return task

    async def create_task_async(self, *args, selection: AgentSelectionRef | None = None, **kwargs) -> AgentTask:
        identity = kwargs.get("identity")
        if identity is None and len(args) >= 4:
            identity = args[3]
        if selection is not None or self.personal_agent_admission:
            if identity is None or identity.auth_type != "jwt" or not identity.user_id:
                raise PermissionError("Owner JWT is required for Agent selection.")
            if self.task_budget_service is None or self.durable_store is None:
                raise RuntimeError("Durable Agent selection admission unavailable.")
        if self.personal_agent_admission:
            session_id = kwargs.get("session_id", args[0] if args else None)
            await self._restore_owned_session(session_id, identity)
        task = self.create_task(*args, **kwargs)
        values = {
            "id": task.task_id,
            "session_id": task.session_id,
            "created_by": task.created_by,
            "assigned_agent_id": task.assigned_agent_id,
            "revision": task.revision,
            "parent_task_id": task.parent_task_id,
            "connection_id": task.connection_id,
            "client_id": task.client_id,
            "task_mode": task.task_mode.value,
            "task_horizon_at": task.task_horizon_at,
            "review_horizon_at": task.review_horizon_at,
            "status": task.status.value,
            "wait_reasons": task.wait_reasons,
            "input": task.input,
        }
        try:
            if self.task_budget_service is not None:
                selection_kwargs = {}
                if selection is not None or self.personal_agent_admission:
                    from ...application.personal_agents import canonical_agent_values
                    agent = self._require_agent(task.assigned_agent_id, identity)
                    selection_kwargs = {
                        "selection": selection,
                        "personal_agent_admission": self.personal_agent_admission,
                        "selection_agent_digest": canonical_agent_values(agent, identity.user_id)["canonical_digest"],
                    }
                await self.task_budget_service.create_task_with_budget(
                    values,
                    identity=identity,
                    **selection_kwargs,
                )
            else:
                await self._persist("save_task", values)
        except BaseException:
            if self._tasks.get(task.task_id) is task:
                self._tasks.pop(task.task_id, None)
            raise
        return task

    def get_task(self, task_id: str, identity: Identity) -> AgentTask:
        task = self._tasks.get(task_id)
        if not task:
            raise LookupError("Agent task not found.")
        self._require_session(task.session_id, identity)
        return task

    async def list_task_history(self, identity: Identity):
        if identity.auth_type != "jwt" or not identity.user_id:
            raise PermissionError("Owner Task history requires authentication.")
        if self.durable_store is None:
            raise RuntimeError("Durable Task history unavailable.")
        return await self.durable_store.list_owned_task_summaries(identity.user_id)

    async def get_task_readback(
        self,
        task_id: str,
        identity: Identity,
    ) -> AgentTask:
        """GET-only Owner readback from canonical durable Task storage.

        In-memory _tasks/_sessions are process-local and cannot prove a
        completed Task after restart. Never start/activate an execution here.
        """
        if self.durable_store is None:
            return self._project_task_failure(self.get_task(task_id, identity))
        record = await self._load_owned_task_record(task_id, identity)
        task = self._project_task_failure(self._task_from_record(record))
        if self.personal_agent_admission:
            warnings = await self.durable_store.list_owned_task_risk_warnings(task_id, identity.user_id)
            if warnings:
                return AgentTaskRiskReadback(**task.model_dump(), tool_risk_warnings=warnings)
        return task

    async def _load_owned_task_record(
        self,
        task_id: str,
        identity: Identity,
    ):
        if self.durable_store is None:
            raise RuntimeError("Durable AgentTask storage is unavailable.")
        if identity.auth_type != "jwt" or not identity.user_id:
            raise PermissionError("Owner Task access requires authentication.")
        task = await self.durable_store.load_owned_task(task_id, identity.user_id)
        if task is None:
            raise PermissionError("Agent task access denied.")
        return task

    @staticmethod
    def _branch_from_record(record) -> TaskBranch:
        now = time.time()
        return TaskBranch(
            branch_id=record.branch_id,
            task_id=record.task_id,
            parent_branch_id=record.parent_branch_id,
            base_execution_id=record.base_execution_id,
            base_checkpoint_id=record.base_checkpoint_id,
            current_execution_id=record.current_execution_id,
            resolution_state=str(record.resolution_state),
            revision=int(record.revision),
            created_by=record.created_by,
            reason=record.reason,
            created_at=MultiAgentCoordinator._record_timestamp(
                getattr(record, "created_at", None),
                now,
            ),
            updated_at=MultiAgentCoordinator._record_timestamp(
                getattr(record, "updated_at", None),
                now,
            ),
        )

    async def list_task_branches_durable(
        self,
        task_id: str,
        identity: Identity,
    ) -> List[TaskBranch]:
        await self._load_owned_task_record(task_id, identity)
        records = await self.durable_store.list_task_branches(task_id)
        return [self._branch_from_record(record) for record in records]

    async def get_task_branch_durable(
        self,
        branch_id: str,
        identity: Identity,
    ) -> TaskBranch:
        if self.durable_store is None:
            raise RuntimeError("Durable TaskBranch storage is unavailable.")
        branch = await self.durable_store.load_task_branch(branch_id)
        if branch is None:
            raise LookupError("Task branch not found.")
        await self._load_owned_task_record(branch.task_id, identity)
        return self._branch_from_record(branch)

    async def fork_task(
        self,
        task_id: str,
        request: AgentTaskForkRequest,
        identity: Identity,
    ) -> AgentTaskForkResponse:
        await self._load_owned_task_record(task_id, identity)
        if self.fork_executor is None:
            raise RuntimeError("Fork execution runtime is unavailable.")
        result = self.fork_executor(
            task_id,
            request,
            identity,
        )
        if inspect.isawaitable(result):
            result = await result
        return AgentTaskForkResponse.model_validate(result)

    async def retry_task(
        self,
        task_id: str,
        request: AgentTaskRetryRequest,
        identity: Identity,
    ) -> AgentTaskRetryResponse:
        await self._load_owned_task_record(task_id, identity)
        if self.retry_executor is None:
            raise RuntimeError("Retry execution runtime is unavailable.")
        result = self.retry_executor(task_id, request, identity)
        if inspect.isawaitable(result):
            result = await result
        return AgentTaskRetryResponse.model_validate(result)

    async def discard_task_branch(
        self,
        task_id: str,
        request: AgentTaskBranchResolutionRequest,
        identity: Identity,
    ) -> AgentTaskBranchResolutionResponse:
        await self._load_owned_task_record(task_id, identity)
        if self.discard_executor is None:
            raise RuntimeError("Branch resolution runtime is unavailable.")
        result = self.discard_executor(task_id, request, identity)
        if inspect.isawaitable(result):
            result = await result
        return AgentTaskBranchResolutionResponse.model_validate(result)

    async def adopt_task_branch(
        self,
        task_id: str,
        request: AgentTaskBranchResolutionRequest,
        identity: Identity,
    ) -> AgentTaskBranchResolutionResponse:
        await self._load_owned_task_record(task_id, identity)
        if self.adopt_executor is None:
            raise RuntimeError("Task resolution runtime is unavailable.")
        result = self.adopt_executor(task_id, request, identity)
        if inspect.isawaitable(result):
            result = await result
        return AgentTaskBranchResolutionResponse.model_validate(result)

    async def aggregate_task_branches(
        self,
        task_id: str,
        request: AgentTaskAggregateRequest,
        identity: Identity,
    ) -> AgentTaskAggregateResponse:
        await self._load_owned_task_record(task_id, identity)
        if self.aggregate_executor is None:
            raise RuntimeError("Aggregate execution runtime is unavailable.")
        result = self.aggregate_executor(task_id, request, identity)
        if inspect.isawaitable(result):
            result = await result
        return AgentTaskAggregateResponse.model_validate(result)

    def cancel_task(self, task_id: str, identity: Identity) -> AgentTask:
        """Compatibility facade.

        Production transport uses ``cancel_task_and_wait`` so process-local
        runner and Agent execution ownership are drained before returning.
        """
        if self.task_budget_service is not None:
            raise RuntimeError(
                "Durable AgentTask cancellation requires "
                "cancel_task_and_wait()."
            )
        task = self.get_task(task_id, identity)
        running = self._running_tasks.get(task_id)
        if running is not None and not running.done():
            running.cancel()
        task.status = AgentTaskStatus.CANCELLED
        task.updated_at = time.time()
        return task

    async def _persist_service_less_task_state(
        self,
        task: AgentTask,
        *,
        allowed_source_states,
        target_status: AgentTaskStatus,
    ):
        """Persist service-less Task state without weakening durable P1G safety.

        The production DurableAgentStore must use the atomic Task+ResumeClaim
        terminal helper. Lightweight protocol/test stores predate that method;
        they retain the legacy update_task adapter only so coordinator contract
        tests do not become a new production storage interface.
        """

        if self.durable_store is None:
            return None

        values = {
            "wait_reasons": task.wait_reasons,
            "output": task.output,
            "error": task.error,
        }
        if target_status is AgentTaskStatus.WAITING:
            await self.durable_store.update_task(
                task.task_id,
                {
                    "status": target_status.value,
                    **values,
                },
            )
            return None

        if isinstance(self.durable_store, DurableAgentStore):
            return (
                await self.durable_store
                .terminalize_legacy_task_and_reject_resume_claims(
                    task.task_id,
                    allowed_source_states=allowed_source_states,
                    target_state=target_status.value,
                    values=values,
                )
            )

        terminalize = getattr(
            self.durable_store,
            "terminalize_legacy_task_and_reject_resume_claims",
            None,
        )
        if callable(terminalize):
            return await terminalize(
                task.task_id,
                allowed_source_states=allowed_source_states,
                target_state=target_status.value,
                values=values,
            )

        # Compatibility adapter for non-production minimal durable-store test
        # doubles. Production wiring uses DurableAgentStore and can never take
        # this branch.
        await self.durable_store.update_task(
            task.task_id,
            {
                "status": target_status.value,
                **values,
            },
        )
        return None

    async def cancel_task_and_wait(
        self,
        task_id: str,
        identity: Identity,
    ) -> AgentTask:
        runner = self._running_tasks.get(task_id)

        if self.task_budget_service is not None:
            source = await self._load_owned_task_record(task_id, identity)
            task = self._tasks.get(task_id)
            if task is None:
                task = self._task_from_record(source)

            durable = await self.task_budget_service.cancel_task(
                task_id,
                owner_user_id=identity.user_id,
                values={
                    "wait_reasons": list(
                        getattr(source, "wait_reasons", None) or []
                    ),
                    "output": getattr(source, "output", None),
                    "error": getattr(source, "error", None),
                },
            )
            self._sync_task_from_record(task, durable)
            # COMPLETED/FAILED is an already-authoritative terminal winner.
            if task.status is not AgentTaskStatus.CANCELLED:
                return task
        else:
            task = self.get_task(task_id, identity)
            task.status = AgentTaskStatus.CANCELLED
            task.updated_at = time.time()

        if runner is not None and not runner.done():
            runner.cancel()

        supervisor = self.execution_supervisor
        if supervisor is not None:
            await supervisor.cancel_task(task_id)

        if runner is not None:
            await asyncio.gather(runner, return_exceptions=True)

        if self.durable_store and self.task_budget_service is None:
            durable = await self._persist_service_less_task_state(
                task,
                allowed_source_states=("ASSIGNED", "RUNNING", "WAITING"),
                target_status=AgentTaskStatus.CANCELLED,
            )
            if durable is not None:
                self._sync_task_from_record(task, durable)
        return task

    async def start_task(self, task_id: str, identity: Identity, executor) -> AgentTask:
        if self.task_budget_service is None and task_id in self._running_tasks and not self._running_tasks[task_id].done():
            raise ValueError(f"Agent task '{task_id}' is already running.")
        if self.task_budget_service is not None:
            task = await self._admit_task(task_id, identity)
            work = self._execute_admitted_task(task, identity, executor)
        else:
            task = self.get_task(task_id, identity)
            if task.status in {
                AgentTaskStatus.WAITING,
                AgentTaskStatus.COMPLETED,
                AgentTaskStatus.FAILED,
                AgentTaskStatus.CANCELLED,
            }:
                raise ValueError(
                    f"Agent task '{task_id}' cannot start from {task.status.value}."
                )

            work = self.execute_task(task_id, identity, executor)
        runner = asyncio.create_task(work, name=f"agent-task:{task_id}")
        self._running_tasks[task_id] = runner

        def cleanup(_completed):
            if self._running_tasks.get(task_id) is runner:
                self._running_tasks.pop(task_id, None)
            if not _completed.cancelled():
                try:
                    _completed.exception()
                except Exception:
                    pass

        runner.add_done_callback(cleanup)
        await asyncio.sleep(0)
        return task

    async def shutdown(self) -> None:
        runners = list(self._running_tasks.values())
        for runner in runners:
            if not runner.done():
                runner.cancel()
        if runners:
            await asyncio.gather(*runners, return_exceptions=True)
        self._running_tasks.clear()

    def close_session(self, session_id: str, identity: Identity) -> AgentSession:
        session = self._require_session(session_id, identity)
        session.status = AgentSessionStatus.CANCELLED
        session.updated_at = time.time()
        return session

    async def execute_task(
        self,
        task_id: str,
        identity: Identity,
        executor,
        limits=None,
        parent_execution_id: Optional[str] = None,
    ) -> AgentExecution:
        task = await self._admit_task(task_id, identity)
        return await self._execute_admitted_task(
            task, identity, executor, limits, parent_execution_id
        )

    async def _admit_task(self, task_id: str, identity: Identity) -> AgentTask:
        if self.task_budget_service is not None:
            source = await self._load_owned_task_record(task_id, identity)
            task = self._task_from_record(source)
            if task.status is AgentTaskStatus.RUNNING:
                raise ValueError("Agent task is already running.")
        else:
            task = self.get_task(task_id, identity)
        if task.status is AgentTaskStatus.WAITING:
            raise ValueError(
                f"Agent task '{task_id}' is WAITING and must resume its "
                "existing AgentExecution."
            )
        if task.status in {
            AgentTaskStatus.COMPLETED,
            AgentTaskStatus.FAILED,
            AgentTaskStatus.CANCELLED,
        }:
            raise ValueError(f"Agent task '{task_id}' is already terminal.")

        if self.task_budget_service is not None:
            admission_kwargs = {}
            if self.personal_agent_admission:
                from ...application.personal_agents import canonical_agent_values
                await self._restore_owned_session(task.session_id, identity)
                agent = self._require_agent(task.assigned_agent_id, identity)
                catalog = self.personal_agent_catalog
                required = bool(catalog is not None and catalog.contains_definition(task.assigned_agent_id)
                    and catalog.get_definition(task.assigned_agent_id).metadata.get("caller_owner_user_id"))
                admission_kwargs["admitted_agent"] = (
                    task.assigned_agent_id,
                    canonical_agent_values(agent, identity.user_id)["canonical_digest"],
                    required,
                )
            durable = await self.task_budget_service.transition_task(
                task_id,
                allowed_source_states=("ASSIGNED",),
                target_state="RUNNING",
                owner_user_id=identity.user_id,
                **admission_kwargs,
                values={
                    "wait_reasons": [],
                    "output": None,
                    "error": None,
                },
            )
            task = self._task_from_record(durable)
            if task.status is not AgentTaskStatus.RUNNING:
                raise ValueError(
                    f"Agent task '{task_id}' is already terminal."
                )
            cached = self._tasks.get(task_id)
            if cached is not None:
                for field in AgentTask.model_fields:
                    setattr(cached, field, getattr(task, field))
                task = cached
            self._tasks[task_id] = task
        else:
            task.status = AgentTaskStatus.RUNNING

        return task

    async def _execute_admitted_task(
        self,
        task: AgentTask,
        identity: Identity,
        executor,
        limits=None,
        parent_execution_id: Optional[str] = None,
    ) -> AgentExecution:
        task_id = task.task_id
        execution = AgentExecution(
            execution_id=self.execution_id_factory.new_id(),
            session_id=task.session_id,
            agent_id=task.assigned_agent_id,
            task_id=task.task_id,
            parent_execution_id=parent_execution_id,
            correlation_id=f"corr_{uuid.uuid4().hex}",
            request=task.input,
            created_at=time.time(),
            updated_at=time.time(),
        )
        self._executions[execution.execution_id] = execution
        execution_limits = limits or AgentExecutionLimits()
        target_status = AgentTaskStatus.RUNNING
        target_wait_reasons: list[str] = []
        try:
            execution.state = AgentExecutionStateMachine.transition(
                execution.state, AgentExecutionState.RUNNING
            )
            try:
                executor_signature = inspect.signature(executor)
                accepts_kwargs = any(
                        parameter.kind == inspect.Parameter.VAR_KEYWORD
                        for parameter in executor_signature.parameters.values()
                )
                accepts_identity = "identity" in executor_signature.parameters or accepts_kwargs
                runtime_owned = "execution_id" in executor_signature.parameters or accepts_kwargs
            except (TypeError, ValueError):
                accepts_identity = False
                runtime_owned = False
            if self.durable_store is not None and not runtime_owned:
                raise RuntimeError(
                    "Durable Agent execution requires an AgentRuntime-owned "
                    "executor accepting execution_id."
                )
            executor_kwargs = {}
            if accepts_identity:
                executor_kwargs["identity"] = identity
            if runtime_owned:
                executor_kwargs.update(
                    execution_id=execution.execution_id,
                    correlation_id=execution.correlation_id,
                    parent_execution_id=parent_execution_id,
                )
            result_value = executor(task, **executor_kwargs)
            if inspect.isawaitable(result_value):
                result = await asyncio.wait_for(
                    result_value, timeout=execution_limits.timeout_seconds
                )
            else:
                result = result_value
            execution.result = result if isinstance(result, dict) else {"value": result}
            if execution.result.get("error_code") == "WAITING_FOR_CONNECTION":
                target_status = AgentTaskStatus.WAITING
                target_wait_reasons = [
                    AgentExecutionWaitReason.CONNECTION.value
                ]
                AgentExecutionStateMachine.transition(
                    execution.state,
                    AgentExecutionState.WAITING,
                )
                execution = AgentExecution.model_validate({
                    **execution.model_dump(mode="python"),
                    "state": AgentExecutionState.WAITING,
                    "wait_reason": AgentExecutionWaitReason.CONNECTION,
                })
                self._executions[execution.execution_id] = execution
            elif str(execution.result.get("state", "")).upper() == "WAITING":
                wait_reason = execution.result.get("wait_reason")
                if wait_reason is None:
                    raise ValueError(
                        "Canonical WAITING result requires explicit wait_reason."
                    )
                wait_reason = AgentExecutionWaitReason(wait_reason).value
                target_status = AgentTaskStatus.WAITING
                target_wait_reasons = [wait_reason]
                AgentExecutionStateMachine.transition(
                    execution.state,
                    AgentExecutionState.WAITING,
                )
                execution = AgentExecution.model_validate({
                    **execution.model_dump(mode="python"),
                    "state": AgentExecutionState.WAITING,
                    "wait_reason": wait_reason,
                })
                self._executions[execution.execution_id] = execution
            elif (
                execution.result.get("error_code")
                or str(execution.result.get("state", "")).upper()
                in {"FAILED", "TIMEOUT", "CANCELLED"}
            ):
                execution.error = (
                    execution.result.get("error_message")
                    or execution.result.get("error_code")
                    or "Agent execution failed."
                )
                target_status = AgentTaskStatus.FAILED
                execution.state = AgentExecutionStateMachine.transition(
                    execution.state, AgentExecutionState.FAILED
                )
            else:
                target_status = AgentTaskStatus.COMPLETED
                execution.state = AgentExecutionStateMachine.transition(
                    execution.state, AgentExecutionState.COMPLETED
                )
        except asyncio.TimeoutError:
            execution.error = "Agent execution timed out."
            target_status = AgentTaskStatus.FAILED
            execution.state = AgentExecutionStateMachine.transition(
                execution.state, AgentExecutionState.TIMEOUT
            )
        except asyncio.CancelledError:
            execution.error = "Agent execution cancelled."
            target_status = AgentTaskStatus.CANCELLED
            execution.state = AgentExecutionStateMachine.transition(
                execution.state, AgentExecutionState.CANCELLED
            )
        except Exception as exc:
            if self.personal_agent_admission:
                logger.warning("Personal Agent task failed (%s), execution %s",
                               type(exc).__name__, execution.execution_id)
            else:
                execution.error = str(exc)
            target_status = AgentTaskStatus.FAILED
            execution.state = AgentExecutionStateMachine.transition(
                execution.state, AgentExecutionState.FAILED
            )
        execution.updated_at = time.time()
        if self.personal_agent_admission:
            execution.error, execution.result = project_personal_failure(
                execution.state, execution.result, execution.error,
            )
        target_values = {
            "wait_reasons": target_wait_reasons,
            "output": execution.result,
            "error": execution.error,
        }
        if self.task_budget_service is not None:
            if target_status is AgentTaskStatus.WAITING:
                durable = await self.task_budget_service.transition_task(
                    task_id,
                    allowed_source_states=("RUNNING",),
                    target_state=AgentTaskStatus.WAITING.value,
                    values=target_values,
                )
            else:
                durable = await self.task_budget_service.terminalize_task(
                    task_id,
                    allowed_source_states=("RUNNING",),
                    target_state=target_status.value,
                    values=target_values,
                )
            self._sync_task_from_record(task, durable)
        else:
            task.status = target_status
            task.wait_reasons = target_wait_reasons
            task.output = execution.result
            task.error = execution.error

        if self.durable_store and self.task_budget_service is None:
            durable = await self._persist_service_less_task_state(
                task,
                allowed_source_states=("ASSIGNED", "RUNNING", "WAITING"),
                target_status=target_status,
            )
            if durable is not None:
                self._sync_task_from_record(task, durable)
        return execution

    async def execute_parallel(self, task_ids: List[str], identity: Identity, executor, max_parallel: int = 4):
        semaphore = asyncio.Semaphore(max_parallel)

        async def run(task_id):
            async with semaphore:
                return await self.execute_task(task_id, identity, executor)

        return await asyncio.gather(*(run(task_id) for task_id in task_ids))

    async def execute_supervisor(self, task_ids: List[str], identity: Identity, executor):
        results = []
        for task_id in task_ids:
            results.append(await self.execute_task(task_id, identity, executor))
            if results[-1].state is not AgentExecutionState.COMPLETED:
                break
        return results

    def get_execution(self, execution_id: str, identity: Identity) -> AgentExecution:
        execution = self._executions.get(execution_id)
        if not execution:
            raise LookupError("Agent execution not found.")
        self._require_session(execution.session_id, identity)
        return execution


    async def get_execution_readback(self, execution_id: str, identity: Identity) -> AgentExecution:
        if not self.personal_agent_admission:
            return self.get_execution(execution_id, identity)
        self._require_owner_jwt(identity)
        if self.durable_store is None:
            raise RuntimeError("Durable execution readback unavailable.")
        row = await self.durable_store.load_owned_task_execution(execution_id, identity.user_id)
        if row is None:
            raise PermissionError("Agent execution access denied.")
        # Project only the public execution schema, never raw inference/context/transcript.
        values = {key: getattr(row, key) for key in AgentExecution.model_fields
                  if key not in ("execution_id", "created_at", "updated_at")}
        values["error"], values["result"] = project_personal_failure(
            row.state, row.result, row.error,
        )
        return AgentExecution.model_validate({
            **values, "execution_id": row.id,
            "created_at": self._record_timestamp(row.created_at, 0),
            "updated_at": self._record_timestamp(row.updated_at, 0),
        })
