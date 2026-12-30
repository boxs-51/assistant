from dataclasses import replace
from hashlib import sha256
from datetime import datetime, timedelta, timezone
import math
from typing import Any, Dict, List, Optional, Mapping

from pydantic import ValidationError
from sqlalchemy import and_, case, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError

from ....domain.schemas.renewable_task_lease import RenewableTaskLease
from ....domain.schemas.task_budget import (
    TaskBudgetReservationKind,
    renewable_resume_reservation_fingerprint,
    task_budget_reservation_fingerprint,
)
from ....domain.schemas.tool_risk import TOOL_RISK_ATTEMPT_SOURCES, ToolRiskWarning
from ..interfaces.repository import BaseRepository
from ..transcript_representation import (
    HARD_MAX_DELTA_DEPTH,
    canonical_json_bytes,
    canonical_transcript_messages,
    logical_transcript_fingerprint,
    transcript_chunk_id,
    transcript_payload_root_ref,
    transcript_representation_ref,
)
from ..models.sql.agent import (
    PersonalAgentDefinitionRecord,
    PersonalAgentSelectionRecord,
    AgentCheckpointPendingInvocationRecord,
    AgentExecutionCheckpointRecord,
    AgentExecutionRecord,
    AgentIterationRecord,
    AgentMessageRecord,
    AgentResumeClaimRecord,
    AgentSessionMemberRecord,
    AgentSessionRecord,
    AgentTaskRecord,
    AgentTaskBranchContextRecord,
    AgentTaskBranchRecord,
    AgentTaskForkAdmissionRecord,
    AgentTaskRetryAdmissionRecord,
    AgentTaskAggregateAdmissionRecord,
    AgentTranscriptChunkRecord,
    AgentTranscriptPayloadNodeRecord,
    AgentTranscriptRepresentationRecord,
    TaskBudgetIncarnationAllocatorRecord,
    TaskBudgetRecord,
    TaskBudgetReservationRecord,
    AgentToolCallRecord,
    AgentToolResultRecord,
)
from ..models.sql.capability.invocation import (
    CapabilityInvocationAttemptRecord,
    CapabilityInvocationRecord,
)


MAX_EXPIRED_EXECUTION_LEASE_SCAN_LIMIT = 100


_TASK_BRANCH_MUTABLE_FIELDS = frozenset({
    "current_execution_id",
    "resolution_state",
})


def _require_lease_utc_datetime(value: datetime, *, field: str) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() != timedelta(0)
    ):
        raise ValueError(f"{field} must be a timezone-aware UTC datetime")
    return value


def _require_lease_owner(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("owner_instance_id must be a non-empty string")
    return value


def _require_lease_generation(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError("lease_generation must be a positive integer")
    return value


class LeaseAuthorityConflictError(RuntimeError):
    """An atomic durable execution lease authority predicate lost a race."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


class AgentRepository(BaseRepository):
    """Transactional persistence boundary for multi-agent state."""

    def __init__(self, session):
        self.session = session
        self._staged_task_checkpoints = {}
        self._task_publication_proofs = {}
        self._expired_task_recovery_proofs = {}
        self._orphan_grant_proofs = {}
        self._child_terminal_proof = None

    async def _insert_immutable_do_nothing(
        self,
        model,
        values: Dict[str, Any],
        *,
        conflict_columns: tuple[str, ...],
    ) -> bool:
        """Insert one immutable identity without poisoning replay races.

        SQLite/PostgreSQL use native ON CONFLICT DO NOTHING so a concurrent
        duplicate does not invalidate the outer UoW. Other dialects fall back
        to an isolated savepoint; the caller always re-reads and validates the
        immutable winner after a no-op/conflict.
        """

        dialect = self.session.get_bind().dialect.name
        if dialect == "sqlite":
            statement = (
                sqlite_insert(model)
                .values(**values)
                .on_conflict_do_nothing(
                    index_elements=list(conflict_columns)
                )
            )
            result = await self.session.execute(statement)
            return result.rowcount == 1

        if dialect == "postgresql":
            statement = (
                postgresql_insert(model)
                .values(**values)
                .on_conflict_do_nothing(
                    index_elements=list(conflict_columns)
                )
            )
            result = await self.session.execute(statement)
            return result.rowcount == 1

        try:
            async with self.session.begin_nested():
                self.session.add(model(**values))
                await self.session.flush()
            return True
        except IntegrityError:
            return False

    async def admit_personal_agent(self, values: dict):
        """Immutable, Owner-scoped CREATE; SQL uniqueness decides replay."""
        from ..models.sql.user_data.user import User
        owner = await self.session.scalar(select(User.id).where(
            User.id == values["owner_user_id"], User.status == "active"
        ))
        if owner is None:
            raise PermissionError("Owner is unavailable.")
        await self._insert_immutable_do_nothing(
            PersonalAgentDefinitionRecord, values, conflict_columns=("agent_id",)
        )
        row = await self.session.get(PersonalAgentDefinitionRecord, values["agent_id"])
        if row is None or any(getattr(row, key) != value for key, value in values.items()):
            raise ValueError("Agent namespace or immutable definition conflicts.")
        return row

    async def get_personal_agent_configuration(self, agent_id: str, owner_user_id: str):
        """Owner-scoped durable read, including inactive configuration records."""
        from ..models.sql.user_data.user import User
        model = PersonalAgentDefinitionRecord
        return (await self.session.execute(
            select(model).join(User, User.id == model.owner_user_id).where(
                model.agent_id == agent_id,
                model.owner_user_id == owner_user_id,
                User.status == "active",
            )
        )).scalar_one_or_none()

    async def get_personal_agent_selection(self, owner_user_id: str, selection_id: str, *, for_update: bool = False):
        """Selection read requires current Owner and matching physical target."""
        from ..models.sql.user_data.user import User
        model = PersonalAgentSelectionRecord
        target = PersonalAgentDefinitionRecord
        statement = (
            select(model, target)
            .join(User, User.id == model.owner_user_id)
            .join(target, and_(target.agent_id == model.agent_id,
                               target.owner_user_id == model.owner_user_id))
            .where(model.owner_user_id == owner_user_id,
                   model.selection_id == selection_id,
                   User.status == "active", target.state == "ACTIVE")
        )
        if for_update:
            statement = statement.with_for_update()
        return (await self.session.execute(statement)).one_or_none()

    async def lock_personal_agent_owner(self, owner_user_id: str):
        from ..models.sql.user_data.user import User
        owner_filter = and_(User.id == owner_user_id, User.status == "active")
        if self.session.get_bind().dialect.name == "sqlite":
            # Acquire the SQLite writer before reading authority or revision.
            result = await self.session.execute(
                update(User).where(owner_filter).values(status=User.status)
            )
            active = result.rowcount == 1
        else:
            active = (await self.session.scalar(
                select(User.id).where(owner_filter).with_for_update()
            )) is not None
        if not active:
            raise PermissionError("Owner is unavailable.")

    async def lock_new_personal_agent(self, owner_user_id: str, agent_id: str):
        """Owner fence shared with selection and disable; trusted non-personal IDs unchanged."""
        await self.lock_personal_agent_owner(owner_user_id)
        row = await self.lock_admitted_personal_agent(owner_user_id, agent_id)
        if row is not None and not row.admission_enabled:
            raise PermissionError("Agent unavailable for new admission.")
        return row

    async def lock_admitted_personal_agent(self, owner_user_id: str, agent_id: str):
        """Caller already holds the current Owner/Task fence; disable is not revoke."""
        model = PersonalAgentDefinitionRecord
        row = (await self.session.execute(select(model).where(
            model.agent_id == agent_id).with_for_update())).scalar_one_or_none()
        if row is not None and (row.owner_user_id != owner_user_id
                                or row.state != "ACTIVE"):
            raise PermissionError("Agent unavailable for new admission.")
        return row

    async def set_personal_agent_admission(self, owner_user_id: str, agent_id: str,
                                           *, enabled: bool, expected_revision: int):
        await self.lock_personal_agent_owner(owner_user_id)
        model = PersonalAgentDefinitionRecord
        row = (await self.session.execute(select(model).where(
            model.agent_id == agent_id, model.owner_user_id == owner_user_id,
            model.state == "ACTIVE").with_for_update())).scalar_one_or_none()
        if row is None:
            raise PermissionError("Owner Agent unavailable.")
        result = await self.session.execute(update(model).where(
            model.agent_id == agent_id, model.owner_user_id == owner_user_id,
            model.state == "ACTIVE", model.admission_revision == expected_revision
        ).values(admission_enabled=enabled, admission_revision=expected_revision + 1))
        if result.rowcount != 1:
            raise ValueError("Agent admission revision conflict.")
        await self.session.refresh(row)
        return row

    async def lock_selection_for_task(self, owner_user_id: str, selection_id: str,
                                      session_id: str, agent_id: str):
        """Share the selection writer fence, and verify durable Session membership."""
        await self.lock_personal_agent_owner(owner_user_id)
        record = await self.get_personal_agent_selection(
            owner_user_id, selection_id, for_update=True)
        if record is None:
            raise PermissionError("Agent selection unavailable.")
        if not record[1].admission_enabled:
            raise PermissionError("Agent unavailable for new admission.")
        await self.require_personal_session_member(owner_user_id, session_id, agent_id)
        return record

    async def add_owned_session_member(self, owner_user_id: str, session_id: str, agent_id: str):
        session = await self.session.scalar(select(AgentSessionRecord.id).where(
            AgentSessionRecord.id == session_id,
            AgentSessionRecord.owner_user_id == owner_user_id,
            AgentSessionRecord.status == "ACTIVE").with_for_update())
        if session is None:
            raise PermissionError("Agent session access denied.")
        await self._insert_immutable_do_nothing(
            AgentSessionMemberRecord, dict(session_id=session_id, agent_id=agent_id),
            conflict_columns=("session_id", "agent_id"))

    async def require_personal_session_member(self, owner_user_id: str, session_id: str, agent_id: str):
        session = await self.session.scalar(
            select(AgentSessionRecord.id).join(
                AgentSessionMemberRecord, AgentSessionMemberRecord.session_id == AgentSessionRecord.id
            ).where(AgentSessionRecord.id == session_id,
                    AgentSessionRecord.owner_user_id == owner_user_id,
                    AgentSessionRecord.status == "ACTIVE",
                    AgentSessionMemberRecord.agent_id == agent_id).with_for_update()
        )
        if session is None:
            raise PermissionError("Agent session access denied.")

    async def put_personal_agent_selection(
        self, owner_user_id: str, selection_id: str, *,
        agent_id: str, expected_revision: int, enabled: bool,
    ):
        """Owner-fenced CAS; callers commit only after validating the target."""
        model = PersonalAgentSelectionRecord
        await self.lock_personal_agent_owner(owner_user_id)
        target_model = PersonalAgentDefinitionRecord
        target = (await self.session.execute(
            select(target_model).where(target_model.agent_id == agent_id,
                target_model.owner_user_id == owner_user_id,
                target_model.state == "ACTIVE").with_for_update()
        )).scalar_one_or_none()
        if target is None:
            raise PermissionError("Agent selection target unavailable.")
        if expected_revision == 0:
            changed = await self._insert_immutable_do_nothing(
                model, dict(owner_user_id=owner_user_id, selection_id=selection_id,
                            agent_id=agent_id, enabled=enabled, revision=1),
                conflict_columns=("owner_user_id", "selection_id"),
            )
        else:
            result = await self.session.execute(
                update(model).where(model.owner_user_id == owner_user_id,
                    model.selection_id == selection_id,
                    model.revision == expected_revision)
                .values(agent_id=agent_id, enabled=enabled,
                        revision=expected_revision + 1, updated_at=func.now())
            )
            changed = result.rowcount == 1
        if not changed:
            raise ValueError("Agent selection revision conflict.")
        row = await self.get_personal_agent_selection(owner_user_id, selection_id)
        if row is None:
            raise RuntimeError("Agent selection readback unavailable.")
        return row

    async def list_personal_agent_definitions(self, *, limit: int = 1000):
        """Bounded bootstrap snapshot, never silently truncate or hydrate revoked rows."""
        from ..models.sql.user_data.user import User
        model = PersonalAgentDefinitionRecord
        result = await self.session.execute(
            select(model, User.id, User.status).outerjoin(User, User.id == model.owner_user_id)
            .where(model.state == "ACTIVE").order_by(model.agent_id).limit(limit + 1)
        )
        rows = result.all()
        if len(rows) > limit:
            raise RuntimeError("Owner Agent definition limit exceeded.")
        if any(owner_id is None or status != "active" for _, owner_id, status in rows):
            raise RuntimeError("Owner Agent definition has no active Owner.")
        return [row for row, _, _ in rows]

    async def create_session(self, session_id: str, owner_user_id: str, agent_ids: List[str]):
        session = AgentSessionRecord(id=session_id, owner_user_id=owner_user_id)
        self.session.add(session)
        for agent_id in agent_ids:
            self.session.add(AgentSessionMemberRecord(session_id=session_id, agent_id=agent_id))
        await self.session.flush()
        return session

    async def get_session(self, session_id: str) -> Optional[AgentSessionRecord]:
        result = await self.session.execute(
            select(AgentSessionRecord).where(AgentSessionRecord.id == session_id)
        )
        return result.scalar_one_or_none()

    async def get_owned_session(self, session_id: str, owner_user_id: str, *, for_update: bool = False):
        from ..models.sql.user_data.user import User
        statement = (select(AgentSessionRecord)
            .join(User, User.id == AgentSessionRecord.owner_user_id)
            .where(AgentSessionRecord.id == session_id,
                   AgentSessionRecord.owner_user_id == owner_user_id,
                   User.status == "active"))
        if for_update:
            statement = statement.with_for_update()
        return (await self.session.execute(statement)).scalar_one_or_none()

    async def lock_owned_session(self, session_id: str, owner_user_id: str):
        await self.lock_personal_agent_owner(owner_user_id)
        row = await self.get_owned_session(session_id, owner_user_id, for_update=True)
        if row is None:
            raise PermissionError("Agent session access denied.")
        return row

    async def close_owned_session(self, session_id: str, owner_user_id: str):
        row = await self.lock_owned_session(session_id, owner_user_id)
        if row.status == "ACTIVE":
            row.status = "CANCELLED"
            await self.session.flush()
            await self.session.refresh(row)
        return row

    async def add_member(self, session_id: str, agent_id: str):
        self.session.add(AgentSessionMemberRecord(session_id=session_id, agent_id=agent_id))
        await self.session.flush()

    async def list_members(self, session_id: str) -> List[str]:
        result = await self.session.execute(
            select(AgentSessionMemberRecord.agent_id).where(
                AgentSessionMemberRecord.session_id == session_id
            )
        )
        return list(result.scalars().all())

    async def save_message(self, values: Dict[str, Any]):
        record = AgentMessageRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def list_messages(self, session_id: str) -> List[AgentMessageRecord]:
        result = await self.session.execute(
            select(AgentMessageRecord)
            .where(AgentMessageRecord.session_id == session_id)
            .order_by(AgentMessageRecord.created_at.asc())
        )
        return list(result.scalars().all())

    async def list_owned_session_messages(self, session_id: str, owner_user_id: str):
        from ..models.sql.user_data.user import User
        message = AgentMessageRecord
        return list((await self.session.execute(select(message)
            .join(AgentSessionRecord, AgentSessionRecord.id == message.session_id)
            .join(User, User.id == AgentSessionRecord.owner_user_id)
            .where(message.session_id == session_id,
                   AgentSessionRecord.owner_user_id == owner_user_id,
                   User.status == "active")
            .order_by(message.created_at.asc(), message.id.asc()))).scalars().all())

    async def save_task(self, values: Dict[str, Any]):
        record = AgentTaskRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_task(self, task_id: str) -> Optional[AgentTaskRecord]:
        result = await self.session.execute(
            select(AgentTaskRecord).where(AgentTaskRecord.id == task_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    def _owned_task_query(statement, owner_user_id: str):
        from ..models.sql.user_data.user import User
        task = AgentTaskRecord
        return (statement
                .join(AgentSessionRecord, AgentSessionRecord.id == task.session_id)
                .join(User, User.id == AgentSessionRecord.owner_user_id)
                .where(task.created_by == owner_user_id,
                       AgentSessionRecord.owner_user_id == owner_user_id,
                       User.status == "active"))

    async def get_owned_task(self, task_id: str, owner_user_id: str):
        """Read a Task only with matching current Owner and Session authority."""
        result = await self.session.execute(
            self._owned_task_query(select(AgentTaskRecord), owner_user_id)
            .where(AgentTaskRecord.id == task_id)
        )
        return result.scalar_one_or_none()

    async def get_owned_task_prompt(
        self, execution_id: str, session_id: str, owner_user_id: str,
    ) -> str | None:
        """Read the original Task input through a persisted, owned execution."""
        task, execution = AgentTaskRecord, AgentExecutionRecord
        query = (
            select(task.input)
            .select_from(task)
            .join(execution, and_(execution.task_id == task.id, execution.session_id == task.session_id))
            .where(execution.id == execution_id, task.session_id == session_id)
        )
        task_input = await self.session.scalar(self._owned_task_query(query, owner_user_id))
        prompt = task_input.get("prompt") if isinstance(task_input, dict) else None
        return prompt if isinstance(prompt, str) else None

    async def get_owned_task_for_update(self, task_id: str, owner_user_id: str):
        """Revalidate and lock Owner/Session after the canonical Task writer fence."""
        result = await self.session.execute(
            self._owned_task_query(select(AgentTaskRecord), owner_user_id)
            .where(AgentTaskRecord.id == task_id).with_for_update()
        )
        return result.scalar_one_or_none()

    async def list_owned_task_risk_warnings(
        self, task_id: str, owner_user_id: str
    ) -> list[ToolRiskWarning]:
        task = AgentTaskRecord
        execution = AgentExecutionRecord
        invocation = CapabilityInvocationRecord
        attempt = CapabilityInvocationAttemptRecord
        sources = attempt.metadata_json[TOOL_RISK_ATTEMPT_SOURCES]
        query = (
            select(invocation.capability_id, invocation.invocation_id,
                   attempt.attempt_number, sources.label("sources"))
            .select_from(task)
            .join(execution, and_(execution.task_id == task.id, execution.session_id == task.session_id))
            .join(invocation, and_(invocation.execution_id == execution.id,
                                   invocation.session_id == execution.session_id))
            .join(attempt, attempt.invocation_id == invocation.invocation_id)
            .where(task.id == task_id, invocation.owner_user_id == owner_user_id,
                   sources.as_string().is_not(None))
            .order_by(attempt.started_at.desc(), invocation.invocation_id.desc(),
                      attempt.attempt_number.desc())
            .limit(64)
        )
        rows = (await self.session.execute(self._owned_task_query(query, owner_user_id))).all()
        warnings = []
        for row in reversed(rows):
            try:
                warning = ToolRiskWarning(
                    capability_id=row.capability_id, invocation_id=row.invocation_id,
                    attempt=row.attempt_number, sources=row.sources,
                )
            except ValidationError:
                continue
            warnings.append(warning)
        return warnings

    async def list_owned_task_summaries(self, owner_user_id: str):
        """Recent bounded metadata only; require matching active Owner and Session."""
        task = AgentTaskRecord
        result = await self.session.execute(
            self._owned_task_query(
                select(task.id.label("task_id"), task.session_id, task.assigned_agent_id,
                       task.status, task.updated_at), owner_user_id
            ).order_by(task.updated_at.desc(), task.id.desc()).limit(50)
        )
        return [dict(row) for row in result.mappings().all()]

    async def count_legacy_waiting_residue(self) -> Dict[str, int]:
        """Read-only R13 rollout evidence for legacy durable WAITING values."""

        task_result = await self.session.execute(
            select(func.count())
            .select_from(AgentTaskRecord)
            .where(AgentTaskRecord.status == "WAITING_FOR_CONNECTION")
        )
        execution_connection_result = await self.session.execute(
            select(func.count())
            .select_from(AgentExecutionRecord)
            .where(AgentExecutionRecord.state == "WAITING_FOR_CONNECTION")
        )
        execution_agent_result = await self.session.execute(
            select(func.count())
            .select_from(AgentExecutionRecord)
            .where(AgentExecutionRecord.state == "WAITING_AGENT")
        )
        return {
            "task_waiting_for_connection": int(task_result.scalar_one()),
            "execution_waiting_for_connection": int(
                execution_connection_result.scalar_one()
            ),
            "execution_waiting_agent": int(execution_agent_result.scalar_one()),
        }

    async def get_task_for_update(
        self,
        task_id: str,
    ) -> Optional[AgentTaskRecord]:
        """Lock one AgentTask revision for an atomic multi-row admission.

        PostgreSQL/MySQL honor FOR UPDATE. SQLite safely compiles this as its
        dialect permits while the existing CAS/transaction fences remain the
        test/runtime backstop.
        """
        result = await self.session.execute(
            select(AgentTaskRecord)
            .where(AgentTaskRecord.id == task_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def lock_task_gc_serialization_fence(
        self,
        task_id: str,
    ) -> Optional[AgentTaskRecord]:
        """Serialize semantic Task writers with task-scoped GC.

        Row-locking dialects use the canonical Task FOR UPDATE row lock.
        SQLite ignores FOR UPDATE, so acquire its real write lock with a
        semantic no-op UPDATE while preserving revision/timestamp values.
        """

        dialect = self.session.get_bind().dialect.name
        if dialect == "sqlite":
            result = await self.session.execute(
                update(AgentTaskRecord)
                .where(AgentTaskRecord.id == task_id)
                .values(
                    revision=AgentTaskRecord.revision,
                    updated_at=AgentTaskRecord.updated_at,
                )
            )
            if result.rowcount != 1:
                return None
            return await self.get_task(task_id)

        return await self.get_task_for_update(task_id)

    async def compare_and_set_task(
        self,
        task_id: str,
        expected_revision: int,
        values: Dict[str, Any],
    ):
        next_values = dict(values)
        next_values["revision"] = expected_revision + 1
        result = await self.session.execute(
            update(AgentTaskRecord)
            .where(
                AgentTaskRecord.id == task_id,
                AgentTaskRecord.revision == expected_revision,
            )
            .values(**next_values)
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_task(task_id)

    async def compare_and_set_task_activity(
        self,
        task_id: str,
        expected_revision: int,
        *,
        target_state: str,
        wait_reasons: List[str],
    ):
        """CAS derived R8 Task activity against the live branch-head graph.

        Task row locks serialize row-locking databases. These EXISTS predicates
        are the SQLite/dialect backstop so a FORK/resume that commits a RUNNING
        current branch between snapshot and UPDATE makes a stale WAITING write
        lose instead of committing split-brain state.
        """

        target = str(target_state)
        if target not in {"RUNNING", "WAITING"}:
            raise ValueError(
                "Task activity target must be RUNNING or WAITING."
            )

        active_heads = (
            select(AgentTaskBranchRecord.branch_id)
            .join(
                AgentExecutionRecord,
                AgentExecutionRecord.id
                == AgentTaskBranchRecord.current_execution_id,
            )
            .where(
                AgentTaskBranchRecord.task_id == task_id,
                AgentTaskBranchRecord.resolution_state == "OPEN",
                AgentExecutionRecord.state.in_(("CREATED", "RUNNING")),
            )
        )
        waiting_heads = (
            select(AgentTaskBranchRecord.branch_id)
            .join(
                AgentExecutionRecord,
                AgentExecutionRecord.id
                == AgentTaskBranchRecord.current_execution_id,
            )
            .where(
                AgentTaskBranchRecord.task_id == task_id,
                AgentTaskBranchRecord.resolution_state == "OPEN",
                AgentExecutionRecord.state.in_(
                    ("WAITING", "WAITING_FOR_CONNECTION")
                ),
            )
        )

        statement = update(AgentTaskRecord).where(
            AgentTaskRecord.id == task_id,
            AgentTaskRecord.revision == expected_revision,
        )
        if target == "RUNNING":
            statement = statement.where(active_heads.exists())
        else:
            expected_reasons = tuple(sorted({str(item) for item in wait_reasons}))
            if not expected_reasons:
                raise ValueError(
                    "WAITING Task activity requires at least one wait reason."
                )

            normalized_reason = case(
                (
                    and_(
                        AgentExecutionRecord.wait_reason.is_not(None),
                        AgentExecutionRecord.wait_reason != "",
                    ),
                    AgentExecutionRecord.wait_reason,
                ),
                (
                    AgentExecutionRecord.state == "WAITING_FOR_CONNECTION",
                    "CONNECTION",
                ),
                else_=None,
            )
            live_waiting_reason_rows = (
                select(normalized_reason.label("normalized_wait_reason"))
                .select_from(AgentTaskBranchRecord)
                .join(
                    AgentExecutionRecord,
                    AgentExecutionRecord.id
                    == AgentTaskBranchRecord.current_execution_id,
                )
                .where(
                    AgentTaskBranchRecord.task_id == task_id,
                    AgentTaskBranchRecord.resolution_state == "OPEN",
                    AgentExecutionRecord.state.in_(
                        ("WAITING", "WAITING_FOR_CONNECTION")
                    ),
                    normalized_reason.is_not(None),
                )
            )

            # Exact-set proof: no live normalized reason may fall outside the
            # derived snapshot, and every expected reason must still be
            # represented by at least one current OPEN WAITING branch head.
            unexpected_reason = live_waiting_reason_rows.where(
                ~normalized_reason.in_(expected_reasons)
            )
            statement = statement.where(
                ~active_heads.exists(),
                waiting_heads.exists(),
                ~unexpected_reason.exists(),
            )
            for reason in expected_reasons:
                expected_reason_exists = live_waiting_reason_rows.where(
                    normalized_reason == reason
                )
                statement = statement.where(
                    expected_reason_exists.exists()
                )

        result = await self.session.execute(
            statement.values(
                status=target,
                wait_reasons=list(wait_reasons),
                revision=expected_revision + 1,
            )
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_task(task_id)

    async def save_task_branch(self, values: Dict[str, Any]):
        record = AgentTaskBranchRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_task_branch(self, branch_id: str):
        result = await self.session.execute(
            select(AgentTaskBranchRecord).where(
                AgentTaskBranchRecord.branch_id == branch_id
            )
        )
        return result.scalar_one_or_none()

    async def get_task_branch_for_update(self, branch_id: str):
        result = await self.session.execute(
            select(AgentTaskBranchRecord)
            .where(AgentTaskBranchRecord.branch_id == branch_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def list_task_branches(self, task_id: str):
        result = await self.session.execute(
            select(AgentTaskBranchRecord)
            .where(AgentTaskBranchRecord.task_id == task_id)
            .order_by(
                AgentTaskBranchRecord.created_at.asc(),
                AgentTaskBranchRecord.branch_id.asc(),
            )
        )
        return list(result.scalars().all())

    async def compare_and_set_task_branch(
        self,
        branch_id: str,
        expected_revision: int,
        values: Dict[str, Any],
    ):
        unexpected = set(values) - _TASK_BRANCH_MUTABLE_FIELDS
        if unexpected:
            raise ValueError(
                "TaskBranch immutable fields cannot be changed by CAS: "
                + ", ".join(sorted(unexpected))
            )
        next_values = dict(values)
        next_values["revision"] = expected_revision + 1
        result = await self.session.execute(
            update(AgentTaskBranchRecord)
            .where(
                AgentTaskBranchRecord.branch_id == branch_id,
                AgentTaskBranchRecord.revision == expected_revision,
            )
            .values(**next_values)
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_task_branch(branch_id)

    async def save_task_branch_context(self, values: Dict[str, Any]):
        record = AgentTaskBranchContextRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_task_branch_context(self, branch_id: str):
        result = await self.session.execute(
            select(AgentTaskBranchContextRecord).where(
                AgentTaskBranchContextRecord.branch_id == branch_id
            )
        )
        return result.scalar_one_or_none()

    async def get_task_branch_context_for_update(self, branch_id: str):
        result = await self.session.execute(
            select(AgentTaskBranchContextRecord)
            .where(AgentTaskBranchContextRecord.branch_id == branch_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def compare_and_set_task_branch_context(
        self,
        branch_id: str,
        expected_revision: int,
        overlay_messages: List[Dict[str, Any]],
    ):
        result = await self.session.execute(
            update(AgentTaskBranchContextRecord)
            .where(
                AgentTaskBranchContextRecord.branch_id == branch_id,
                AgentTaskBranchContextRecord.revision == expected_revision,
            )
            .values(
                overlay_messages=overlay_messages,
                revision=expected_revision + 1,
            )
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_task_branch_context(branch_id)

    async def save_task_fork_admission(
        self,
        values: Dict[str, Any],
    ):
        record = AgentTaskForkAdmissionRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_task_fork_admission(
        self,
        task_id: str,
        fork_request_id: str,
    ):
        result = await self.session.execute(
            select(AgentTaskForkAdmissionRecord).where(
                AgentTaskForkAdmissionRecord.task_id == task_id,
                AgentTaskForkAdmissionRecord.fork_request_id
                == fork_request_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_task_fork_admission_by_execution(
        self,
        execution_id: str,
    ):
        result = await self.session.execute(
            select(AgentTaskForkAdmissionRecord).where(
                AgentTaskForkAdmissionRecord.execution_id == execution_id
            )
        )
        return result.scalar_one_or_none()

    async def list_task_fork_admissions(self, task_id: str):
        result = await self.session.execute(
            select(AgentTaskForkAdmissionRecord)
            .where(AgentTaskForkAdmissionRecord.task_id == task_id)
            .order_by(
                AgentTaskForkAdmissionRecord.created_at.asc(),
                AgentTaskForkAdmissionRecord.fork_request_id.asc(),
            )
        )
        return list(result.scalars().all())

    async def save_task_retry_admission(
        self,
        values: Dict[str, Any],
    ):
        record = AgentTaskRetryAdmissionRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_task_retry_admission(
        self,
        task_id: str,
        retry_request_id: str,
    ):
        result = await self.session.execute(
            select(AgentTaskRetryAdmissionRecord).where(
                AgentTaskRetryAdmissionRecord.task_id == task_id,
                AgentTaskRetryAdmissionRecord.retry_request_id
                == retry_request_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_task_retry_admission_for_update(
        self,
        task_id: str,
        retry_request_id: str,
    ):
        result = await self.session.execute(
            select(AgentTaskRetryAdmissionRecord)
            .where(
                AgentTaskRetryAdmissionRecord.task_id == task_id,
                AgentTaskRetryAdmissionRecord.retry_request_id
                == retry_request_id,
            )
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def get_task_retry_admission_by_execution(
        self,
        execution_id: str,
    ):
        result = await self.session.execute(
            select(AgentTaskRetryAdmissionRecord).where(
                AgentTaskRetryAdmissionRecord.execution_id == execution_id
            )
        )
        return result.scalar_one_or_none()

    async def list_task_retry_admissions(self, task_id: str):
        result = await self.session.execute(
            select(AgentTaskRetryAdmissionRecord)
            .where(AgentTaskRetryAdmissionRecord.task_id == task_id)
            .order_by(
                AgentTaskRetryAdmissionRecord.created_at.asc(),
                AgentTaskRetryAdmissionRecord.retry_request_id.asc(),
            )
        )
        return list(result.scalars().all())

    async def save_task_aggregate_admission(self, values: Dict[str, Any]):
        record = AgentTaskAggregateAdmissionRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_task_aggregate_admission(
        self, task_id: str, aggregate_request_id: str
    ):
        result = await self.session.execute(
            select(AgentTaskAggregateAdmissionRecord).where(
                AgentTaskAggregateAdmissionRecord.task_id == task_id,
                AgentTaskAggregateAdmissionRecord.aggregate_request_id
                == aggregate_request_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_task_aggregate_admission_by_execution(
        self, execution_id: str
    ):
        result = await self.session.execute(
            select(AgentTaskAggregateAdmissionRecord).where(
                AgentTaskAggregateAdmissionRecord.execution_id == execution_id
            )
        )
        return result.scalar_one_or_none()

    async def list_task_aggregate_admissions(self, task_id: str):
        result = await self.session.execute(
            select(AgentTaskAggregateAdmissionRecord)
            .where(AgentTaskAggregateAdmissionRecord.task_id == task_id)
            .order_by(
                AgentTaskAggregateAdmissionRecord.created_at.asc(),
                AgentTaskAggregateAdmissionRecord.aggregate_request_id.asc(),
            )
        )
        return list(result.scalars().all())

    async def list_task_branches_for_update(self, task_id: str):
        """Lock all Task branches in the frozen deterministic branch_id order."""

        result = await self.session.execute(
            select(AgentTaskBranchRecord)
            .where(AgentTaskBranchRecord.task_id == task_id)
            .order_by(AgentTaskBranchRecord.branch_id.asc())
            .with_for_update()
        )
        return list(result.scalars().all())

    async def get_task_budget_incarnation_allocator(
        self,
        *,
        for_update: bool = False,
    ):
        statement = select(TaskBudgetIncarnationAllocatorRecord).where(
            TaskBudgetIncarnationAllocatorRecord.allocator_id == 1
        )
        if for_update and self.session.get_bind().dialect.name != "sqlite":
            statement = statement.with_for_update()
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def _ensure_task_budget_incarnation_allocator(self):
        allocator = await self.get_task_budget_incarnation_allocator(
            for_update=True
        )
        if allocator is not None:
            return allocator

        # Production databases receive the singleton from migration 26a.
        # This fallback keeps metadata.create_all test databases compatible
        # while preserving the same singleton authority.
        try:
            async with self.session.begin_nested():
                self.session.add(
                    TaskBudgetIncarnationAllocatorRecord(
                        allocator_id=1,
                        next_generation=1,
                    )
                )
                await self.session.flush()
        except IntegrityError:
            pass

        allocator = await self.get_task_budget_incarnation_allocator(
            for_update=True
        )
        if allocator is None:
            raise RuntimeError(
                "TaskBudget incarnation allocator is unavailable"
            )
        return allocator

    async def save_task_budget(self, values: Dict[str, Any]):
        if "incarnation_generation" in values:
            raise ValueError(
                "TaskBudget incarnation_generation is repository-owned"
            )

        allocator = await self._ensure_task_budget_incarnation_allocator()
        generation = int(allocator.next_generation)
        if generation >= 9223372036854775807:
            raise RuntimeError("TASK_BUDGET_INCARNATION_EXHAUSTED")

        record = TaskBudgetRecord(
            **values,
            incarnation_generation=generation,
        )
        self.session.add(record)
        await self.session.flush()

        # Migration 26a DB triggers consume the allocator atomically.  Test
        # databases created directly from ORM metadata have no triggers, so
        # advance the singleton here only when the DB did not already do so.
        await self.session.refresh(allocator)
        if int(allocator.next_generation) == generation:
            allocator.next_generation = generation + 1
            await self.session.flush()
        elif int(allocator.next_generation) != generation + 1:
            raise RuntimeError(
                "TaskBudget incarnation allocator advanced unexpectedly"
            )
        return record

    async def get_task_budget(self, task_id: str):
        result = await self.session.execute(
            select(TaskBudgetRecord).where(
                TaskBudgetRecord.task_id == task_id
            )
        )
        return result.scalar_one_or_none()

    async def get_task_budget_for_update(self, task_id: str):
        result = await self.session.execute(
            select(TaskBudgetRecord)
            .where(TaskBudgetRecord.task_id == task_id)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def compare_and_set_task_budget(
        self,
        task_id: str,
        expected_revision: int,
        values: Dict[str, Any],
        *,
        expected_incarnation_generation: int | None = None,
    ):
        if "incarnation_generation" in values:
            raise ValueError(
                "TaskBudget incarnation_generation is immutable"
            )

        next_values = dict(values)
        next_values["revision"] = expected_revision + 1
        statement = update(TaskBudgetRecord).where(
            TaskBudgetRecord.task_id == task_id,
            TaskBudgetRecord.revision == expected_revision,
        )
        if expected_incarnation_generation is not None:
            statement = statement.where(
                TaskBudgetRecord.incarnation_generation
                == int(expected_incarnation_generation)
            )
        result = await self.session.execute(
            statement.values(**next_values)
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_task_budget(task_id)

    async def save_task_budget_reservation(
        self,
        values: Dict[str, Any],
    ):
        task_id = str(values.get("task_id") or "")
        budget = await self.get_task_budget(task_id)
        if budget is None:
            raise ValueError(
                "TaskBudget reservation requires an existing TaskBudget"
            )

        supplied_generation = values.get(
            "task_budget_incarnation_generation"
        )
        if (
            supplied_generation is not None
            and int(supplied_generation)
            != int(budget.incarnation_generation)
        ):
            raise ValueError(
                "TaskBudget reservation incarnation does not match source budget"
            )

        reservation_values = dict(values)
        reservation_values["task_budget_incarnation_generation"] = int(
            budget.incarnation_generation
        )
        record = TaskBudgetReservationRecord(**reservation_values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_task_budget_reservation(
        self,
        task_id: str,
        kind: str,
        reservation_key: str,
        *,
        expected_incarnation_generation: int | None = None,
    ):
        statement = select(TaskBudgetReservationRecord).where(
            TaskBudgetReservationRecord.task_id == task_id,
            TaskBudgetReservationRecord.kind == kind,
            TaskBudgetReservationRecord.reservation_key == reservation_key,
        )
        if expected_incarnation_generation is not None:
            statement = statement.where(
                TaskBudgetReservationRecord.task_budget_incarnation_generation
                == int(expected_incarnation_generation)
            )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def has_execution_for_task(self, task_id: str) -> bool:
        result = await self.session.execute(
            select(AgentExecutionRecord.id)
            .where(AgentExecutionRecord.task_id == task_id)
            .limit(1)
        )
        return result.scalar_one_or_none() is not None

    @staticmethod
    def _fresh_marker(state):
        return isinstance(state, Mapping) and "_uar_fresh_lease" in state

    @staticmethod
    def _fresh_conflict(message):
        raise LeaseAuthorityConflictError("FRESH_LEASE_FENCE_REQUIRED", message)

    async def _guard_execution_write(self, execution_id, fresh_lease=None):
        """Lock the actual durable parent; no ambient or caller-metadata authority."""
        row = await self.lock_execution_mutation(execution_id)
        marked = row is not None and self._fresh_marker(row.context_state)
        if fresh_lease is None:
            if marked:
                self._fresh_conflict("Raw writer requires the owning fresh lease.")
            return row
        if set(fresh_lease) != {"owner_instance_id", "lease_generation"}:
            self._fresh_conflict("Invalid fresh fence.")
        owner = _require_lease_owner(fresh_lease["owner_instance_id"])
        generation = _require_lease_generation(fresh_lease["lease_generation"])
        expiry = getattr(row, "lease_expires_at", None)
        if expiry is not None and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if (not marked or row.state != "RUNNING" or row.task_id is not None
                or row.branch_id is not None or row.parent_execution_id is not None
                or generation != 1 or row.lease_generation != generation
                or row.owner_instance_id != owner
                or row.context_state["_uar_fresh_lease"] != dict(fresh_lease)
                or expiry is None or expiry <= datetime.now(timezone.utc)):
            self._fresh_conflict("Raw writer lost fresh lease authority.")
        return row

    async def lock_task_projection_lease(self, execution_id, fresh_lease):
        """Validate full scoped lease before locking Task -> budget -> branch -> execution."""
        if (not isinstance(fresh_lease, Mapping)
                or set(fresh_lease) != {"execution_id", "task_lease"}
                or fresh_lease["execution_id"] != execution_id
                or not isinstance(fresh_lease["task_lease"], Mapping)):
            self._fresh_conflict("Invalid Task projection fence.")
        try:
            lease = RenewableTaskLease(**fresh_lease["task_lease"])
            canonical = lease.projection_fence(execution_id)
        except (TypeError, ValueError):
            self._fresh_conflict("Invalid Task projection lease identity.")
        if canonical != dict(fresh_lease):
            self._fresh_conflict("Task projection marker is not canonical.")
        row = await self.lock_renewable_task_execution_lease(execution_id, **lease.fence())
        if self._require_task_lease_identity(row) != lease:
            self._fresh_conflict("Task projection scope changed.")
        return row

    async def require_unmarked_inference_accounting(self, task_id, request_id):
        """Legacy accounting cannot claim a known renewable runner request."""
        await self.lock_task_gc_serialization_fence(task_id)
        states = (await self.session.execute(
            select(AgentExecutionRecord.context_state)
            .join(AgentIterationRecord, AgentIterationRecord.execution_id == AgentExecutionRecord.id)
            .where(AgentExecutionRecord.task_id == task_id,
                   AgentIterationRecord.inference_request_id == request_id)
        )).scalars().all()
        if any(self._fresh_marker(state) for state in states):
            self._fresh_conflict("Task inference accounting requires its runner fence.")

    async def _lock_task_accounting_iteration(self, task_id, fresh_lease, iteration_id):
        if not isinstance(fresh_lease, Mapping) or not isinstance(fresh_lease.get("execution_id"), str):
            self._fresh_conflict("Invalid Task accounting fence.")
        row = await self.lock_task_projection_lease(fresh_lease["execution_id"], fresh_lease)
        claim = row.context_state.get("_uar_runner_claim")
        iteration = await self.get_iteration(iteration_id)
        if (row.task_id != task_id or claim != {
                "lease_generation": row.lease_generation, "execution_revision": row.revision}
                or iteration is None or iteration.execution_id != row.id
                or iteration.id != f"{row.id}:iteration:{iteration.iteration}"):
            self._fresh_conflict("Task accounting runner/iteration authority changed.")
        return row, iteration

    async def lock_task_inference_accounting(self, task_id, fresh_lease, iteration_id, request_id):
        """Bind accounting to the active runner and its durable request slot."""
        row, iteration = await self._lock_task_accounting_iteration(task_id, fresh_lease, iteration_id)
        if not isinstance(request_id, str) or not request_id or iteration.inference_request_id != request_id:
            self._fresh_conflict("Task inference runner/request authority changed.")
        self._require_task_lease_row(row, row.owner_instance_id, row.lease_generation)
        return row

    async def require_unmarked_tool_accounting(self, task_id, calls):
        """Keep the legacy reservation path outside known renewable ToolCalls."""
        await self.lock_task_gc_serialization_fence(task_id)
        executions = AgentExecutionRecord
        tool_calls = AgentToolCallRecord
        execution_ids = {call.get("execution_id") for call in calls
                         if isinstance(call.get("execution_id"), str) and call["execution_id"]}
        tool_ids = [str(call["tool_call_id"]) for call in calls]
        matching_call = select(tool_calls.id).where(
            tool_calls.execution_id == executions.id,
            tool_calls.tool_call_id.in_(tool_ids),
        ).exists()
        states = (await self.session.execute(
            select(executions.context_state).where(
                executions.task_id == task_id,
                or_(executions.id.in_(execution_ids), matching_call),
            )
        )).scalars().all()
        if any(self._fresh_marker(state) for state in states):
            self._fresh_conflict("Task ToolCall accounting requires its runner fence.")

    async def lock_task_tool_accounting(self, task_id, fresh_lease, iteration_id, calls):
        """Check the current runner and every member of the persisted ToolCall batch."""
        row, iteration = await self._lock_task_accounting_iteration(task_id, fresh_lease, iteration_id)
        keys = [str(call["tool_call_id"]) for call in calls]
        if iteration.state != "WAITING_TOOL" or keys != list(iteration.tool_call_ids or ()):
            self._fresh_conflict("Task ToolCall accounting requires the exact pending iteration batch.")
        records = (await self.session.execute(
            select(AgentToolCallRecord).where(
                AgentToolCallRecord.execution_id == row.id,
                AgentToolCallRecord.iteration_id == iteration_id,
                AgentToolCallRecord.tool_call_id.in_(keys),
            )
        )).scalars().all()
        by_id = {record.tool_call_id: record for record in records}
        kind = TaskBudgetReservationKind.TOOL_CALL
        for key, call in zip(keys, calls):
            stored = by_id.get(key)
            if stored is None:
                self._fresh_conflict("Task ToolCall accounting requires a saved ToolCall.")
            expected = {
                "execution_id": row.id,
                "tool_call_id": key,
                "capability_id": stored.capability_id,
                "arguments": dict(stored.arguments or {}),
            }
            if task_budget_reservation_fingerprint(kind, key, call) != task_budget_reservation_fingerprint(kind, key, expected):
                self._fresh_conflict("Task ToolCall accounting payload changed.")
        self._require_task_lease_row(row, row.owner_instance_id, row.lease_generation)
        return row

    @staticmethod
    def _task_runner_seed_receipt(row, lease, revision, *, principal_fingerprint=None, **overrides):
        def get(key):
            return overrides[key] if key in overrides else (
                row.get(key) if isinstance(row, Mapping) else getattr(row, key))
        state = dict(get("context_state") or {})
        for key in ("_uar_fresh_lease", "_uar_runner_claim", "_uar_runner_seed"):
            state.pop(key, None)
        payload = {key: get(key) for key in (
            "id", "task_id", "branch_id", "session_id", "agent_id", "correlation_id",
            "request", "transcript", "remaining_active_budget_seconds",
            "current_checkpoint_id", "bound_client_id", "bound_connection_id")}
        payload["remaining_active_budget_seconds"] = (
            float(payload["remaining_active_budget_seconds"])
            if payload["remaining_active_budget_seconds"] is not None else None)
        if principal_fingerprint is not None and (
                not isinstance(principal_fingerprint, str) or len(principal_fingerprint) != 64
                or any(c not in "0123456789abcdef" for c in principal_fingerprint)):
            raise ValueError("Invalid runner principal fingerprint.")
        publication_mode = "RUNTIME" if principal_fingerprint is not None else "SQL_ONLY"
        payload.update(context_state=state, lease=lease.marker(), execution_revision=revision,
                       principal_fingerprint=principal_fingerprint, publication_mode=publication_mode)
        return {"lease_generation": lease.lease_generation, "execution_revision": revision,
                "fingerprint": sha256(canonical_json_bytes(payload)).hexdigest(),
                "principal_fingerprint": principal_fingerprint, "publication_mode": publication_mode}

    def require_task_runner_seed(self, row, lease, revision):
        receipt = row.context_state.get("_uar_runner_seed")
        if (not isinstance(receipt, Mapping) or receipt
                != self._task_runner_seed_receipt(row, lease, revision,
                    principal_fingerprint=receipt.get("principal_fingerprint"))):
            self._fresh_conflict("Task runner seed receipt changed or missing.")

    async def consume_task_runner_claim(self, row, fresh_lease, revision, *, principal_fingerprint, compensation_only=False):
        """Single-use claim under the existing Task/branch/execution writer locks."""
        row = await self.lock_task_projection_lease(row.id, fresh_lease)
        if row.revision != revision or "_uar_runner_claim" in row.context_state:
            self._fresh_conflict("Task runner handoff already consumed or stale.")
        self.require_task_runner_seed(row, self._require_task_lease_identity(row), revision)
        if (not principal_fingerprint or row.context_state["_uar_runner_seed"].get("principal_fingerprint")
                != principal_fingerprint):
            self._fresh_conflict("Task runner principal snapshot changed or missing.")
        claim = {"lease_generation": row.lease_generation, "execution_revision": revision}
        if compensation_only:
            claim["purpose"] = "COMPENSATION"
        row.context_state = {**row.context_state, "_uar_runner_claim": claim}
        await self.session.flush()

    async def _guard_projection_write(self, execution_id, fresh_lease=None):
        if isinstance(fresh_lease, Mapping) and (
                "task_lease" in fresh_lease or "execution_id" in fresh_lease):
            return await self.lock_task_projection_lease(execution_id, fresh_lease)
        return await self._guard_execution_write(execution_id, fresh_lease)

    async def save_execution(self, values: Dict[str, Any], *, fresh_lease=None):
        state = values.get("context_state")
        if isinstance(state, Mapping) and any(k in state for k in ("_uar_runner_claim", "_uar_runner_seed")):
            self._fresh_conflict("Task runner claim is server-owned.")
        if fresh_lease is None:
            if self._fresh_marker(state):
                self._fresh_conflict("Fresh provenance is server-owned.")
        elif (not self._fresh_marker(state) or state["_uar_fresh_lease"] != dict(fresh_lease)
                or set(fresh_lease) != {"owner_instance_id", "lease_generation"}
                or not fresh_lease.get("owner_instance_id")
                or type(fresh_lease.get("lease_generation")) is not int
                or fresh_lease["lease_generation"] != 1
                or values.get("owner_instance_id") != fresh_lease["owner_instance_id"]
                or values.get("lease_generation") != 1
                or values.get("state") != "RUNNING" or values.get("revision") != 1
                or any(values.get(k) is not None for k in (
                    "task_id", "branch_id", "parent_execution_id", "retry_of_execution_id",
                    "base_execution_id", "base_checkpoint_id", "current_checkpoint_id"))
                or not isinstance(values.get("lease_expires_at"), datetime)
                or _require_lease_utc_datetime(values["lease_expires_at"], field="lease_expires_at")
                    <= datetime.now(timezone.utc)):
            self._fresh_conflict("Invalid initial fresh execution authority.")
        return await self._insert_execution(values)

    async def _insert_execution(self, values):
        record = AgentExecutionRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    @classmethod
    def _marked_task_lease(cls, row):
        return row is not None and row.task_id is not None and cls._fresh_marker(row.context_state)

    async def arm_expired_marked_task_recovery(
        self, execution_id, *, observed_owner_instance_id, observed_lease_generation,
        observed_lease_expires_at, takeover_now_utc,
    ):
        """Prove the expired Task lease under canonical locks, in this UoW only."""
        candidate = await self.get_execution(execution_id)
        if not self._marked_task_lease(candidate):
            return None
        lease = self._require_task_lease_identity(candidate)
        task = await self.lock_task_gc_serialization_fence(lease.task_id)
        budget = await self.get_task_budget_for_update(lease.task_id)
        branch = await self.get_task_branch_for_update(lease.branch_id)
        row = await self.lock_execution_mutation(execution_id)
        expiry = row.lease_expires_at
        if expiry is not None and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        expected = _require_lease_utc_datetime(
            observed_lease_expires_at, field="observed_lease_expires_at",
        )
        cutoff = _require_lease_utc_datetime(takeover_now_utc, field="takeover_now_utc")
        now = datetime.now(timezone.utc)
        if (
            self._require_task_lease_identity(row) != lease
            or row.state != "RUNNING"
            or row.owner_instance_id != observed_owner_instance_id
            or row.lease_generation != observed_lease_generation
            or expiry != expected or expiry is None
            or expiry > cutoff or expiry > now or cutoff > now + timedelta(seconds=2)
            or task is None or task.status != "RUNNING" or task.session_id != row.session_id
            or (not lease.delegated and task.assigned_agent_id != row.agent_id)
            or budget is None or budget.state != "OPEN"
            or budget.incarnation_generation != lease.task_budget_incarnation_generation
            or budget.active_executions <= 0 or budget.active_branches <= 0
            or (lease.delegated and budget.active_parallel_agents <= 0)
            or branch is None or branch.task_id != lease.task_id
            or branch.resolution_state != "OPEN"
            or branch.current_execution_id != self._renewable_branch_head(row, lease)
            or branch.parent_branch_id != lease.parent_branch_id
        ):
            self._fresh_conflict("Expired marked Task takeover scope changed.")
        for kind, key in (("NEW_EXECUTION", row.id), ("BRANCH", lease.branch_id)):
            if await self.get_task_budget_reservation(
                lease.task_id, kind, key,
                expected_incarnation_generation=lease.task_budget_incarnation_generation,
            ) is None:
                self._fresh_conflict("Expired Task admission receipt missing.")
        if lease.activation_kind != "ROOT":
            await self._require_descendant_lease_admission(row, lease, task, branch)
        if lease.lease_generation > 1:
            await self._require_consumed_resume_proof(row, lease, task)
        self._expired_task_recovery_proofs[execution_id] = {
            "transaction": self.session.sync_session.get_transaction(),
            "source_revision": row.revision,
            "source_marker": lease.marker(),
            "owner_instance_id": observed_owner_instance_id,
            "lease_generation": observed_lease_generation,
            "lease_expires_at": expected,
        }
        return lease

    def _expired_marked_takeover_proof(self, row):
        proof = self._expired_task_recovery_proofs.get(row.id) if row is not None else None
        expiry = getattr(row, "lease_expires_at", None)
        if expiry is not None and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if (
            proof is None
            or proof["transaction"] is not self.session.sync_session.get_transaction()
            or row.state != "RUNNING"
            or row.revision != proof["source_revision"]
            or row.owner_instance_id != proof["owner_instance_id"]
            or row.lease_generation != proof["lease_generation"]
            or expiry != proof["lease_expires_at"]
            or expiry is None or expiry > datetime.now(timezone.utc)
            or not self._marked_task_lease(row)
            or row.context_state["_uar_fresh_lease"] != proof["source_marker"]
        ):
            return None
        return proof

    def validated_marked_recovery_source(self, row, checkpoint, *, activated=False):
        """Validate the R12-E receipt-bound old lease; no new authority minted."""
        metadata = dict(getattr(checkpoint, "metadata_json", None) or {})
        receipt = metadata.get("r12_recovery_receipt") or {}
        # Re-prove the entire immutable R12-E receipt on every F1/F2/F3
        # readback, including before a physical Tool send. A matching SQL
        # lease/marker alone cannot authorize a tampered receipt.
        from ....runtimes.agent.safe_point_reconstruction import (
            recovery_safe_point_fingerprint,
        )
        if (
            not isinstance(receipt, dict)
            or recovery_safe_point_fingerprint(dict(receipt))
            != metadata.get("r12_recovery_fingerprint")
        ):
            self._fresh_conflict("Marked recovery receipt fingerprint changed.")
        marker = receipt.get("marked_source_lease")
        state = dict(getattr(row, "context_state", None) or {})
        source = state.get("_uar_recovery_source")
        if marker is None and source is None:
            return None
        try:
            lease = RenewableTaskLease(**marker)
            canonical = lease.marker()
            source_revision = int(source["source_revision"])
        except (TypeError, KeyError, ValueError, AttributeError) as exc:
            self._fresh_conflict("Marked recovery source receipt is malformed.")
        expected_revision = source_revision + (2 if activated else 1)
        expected_generation = lease.lease_generation + (2 if activated else 1)
        if (
            canonical != marker
            or not lease.matches_execution(row)
            or row.task_id != lease.task_id or row.branch_id != lease.branch_id
            or row.revision != expected_revision
            or row.lease_generation != expected_generation
            or checkpoint.execution_revision != source_revision + 1
            or checkpoint.execution_id != row.id
            or source.get("version") != 1
            or source.get("source_lease") != marker
            or source.get("recovery_fingerprint")
            != metadata.get("r12_recovery_fingerprint")
            or receipt.get("source_revision") != source_revision
            or receipt.get("observed_owner_instance_id") != lease.owner_instance_id
            or receipt.get("observed_lease_generation") != lease.lease_generation
            or (not activated and (row.state != "WAITING" or "_uar_fresh_lease" in state))
            or (activated and row.state != "RUNNING")
        ):
            self._fresh_conflict("Marked recovery source lineage or lease changed.")
        if activated:
            expected = {**canonical, "owner_instance_id": row.owner_instance_id,
                        "lease_generation": row.lease_generation}
            if not row.owner_instance_id or state.get("_uar_fresh_lease") != expected:
                self._fresh_conflict("Activated recovery runner marker changed.")
        return lease

    def _stage_orphan_grant(self, row, invocation_id, lease, witness):
        """Retain the store's CR-02 proof only for this SQL transaction and slot."""
        transaction = self.session.sync_session.get_transaction()
        if (transaction is None or not transaction.is_active
                or lease.grant_epoch is None or witness.epoch != lease.grant_epoch
                or witness.organization_id != lease.grant_organization_id
                or witness.agent_id != row.agent_id):
            self._fresh_conflict("Orphan grant does not cover this execution.")
        self._orphan_grant_proofs[row.id, invocation_id] = (
            transaction, row.revision, row.session_id, row.agent_id, witness.user_id,
            lease, row.context_state["_uar_recovery_source"]["recovery_fingerprint"],
        )

    async def lock_marked_orphan_recovery_scope(
        self, execution_id, invocation_id, *, allow_committed_result=False,
    ):
        """Lock R12-E source and exact frozen R6 pending slot before an orphan CAS.

        Callers own the transaction. A PID or client-provided receipt cannot
        replace this independently validated SQL checkpoint + budget proof.
        """
        candidate = await self.get_execution(execution_id)
        if candidate is None or not candidate.task_id:
            self._fresh_conflict("Orphan recovery requires a Task execution.")
        task = await self.lock_task_gc_serialization_fence(candidate.task_id)
        budget = await self.get_task_budget_for_update(candidate.task_id)
        branch = await self.get_task_branch_for_update(candidate.branch_id)
        row = await self.lock_execution_mutation(execution_id)
        if (
            row is None or row.state != "WAITING" or row.wait_reason != "RECOVERY"
            or row.owner_instance_id is not None or row.lease_expires_at is not None
            or row.current_checkpoint_id != f"{execution_id}:checkpoint:{row.revision}"
            or task is None or task.status != "RUNNING"
            or budget is None or budget.state != "OPEN"
            or branch is None or branch.task_id != row.task_id
            or branch.current_execution_id != row.id
            or branch.resolution_state != "OPEN"
        ):
            self._fresh_conflict("R12-E orphan source lost Task/branch authority.")
        checkpoint = await self.get_execution_checkpoint(row.current_checkpoint_id)
        if checkpoint is None:
            self._fresh_conflict("R12-E orphan checkpoint missing.")
        lease = self.validated_marked_recovery_source(row, checkpoint)
        if lease is None:
            self._fresh_conflict("Orphan recovery lacks a marked lease.")
        if lease.grant_epoch is not None and self._orphan_grant_proofs.get(
            (execution_id, invocation_id)
        ) != (
            self.session.sync_session.get_transaction(), row.revision, row.session_id,
            row.agent_id, task.created_by, lease,
            checkpoint.metadata_json["r12_recovery_fingerprint"],
        ):
            self._fresh_conflict("Orphan recovery lacks current grant epoch proof.")
        if budget.incarnation_generation != lease.task_budget_incarnation_generation:
            self._fresh_conflict("R12-E orphan TaskBudget incarnation changed.")
        metadata = dict(checkpoint.metadata_json or {})
        receipt = metadata["r12_recovery_receipt"]
        key = f"{execution_id}:{row.revision}"
        release = await self.get_task_budget_reservation(
            row.task_id, TaskBudgetReservationKind.RELEASE_EXECUTION.value, key,
            expected_incarnation_generation=lease.task_budget_incarnation_generation,
        )
        expected_fingerprint = task_budget_reservation_fingerprint(
            TaskBudgetReservationKind.RELEASE_EXECUTION, key,
            {**receipt, "delegated": row.parent_execution_id is not None},
        )
        if release is None or release.payload_fingerprint != expected_fingerprint:
            self._fresh_conflict("R12-E orphan RELEASE_EXECUTION receipt missing.")
        pending = await self.list_checkpoint_pending_invocations(checkpoint.checkpoint_id)
        matches = [item for item in pending if item.invocation_id == invocation_id]
        if len(matches) != 1:
            self._fresh_conflict("Orphan invocation is not one frozen pending slot.")
        slot = matches[0]
        call = await self.get_tool_call(execution_id, slot.tool_call_id)
        if (
            call is None or call.invocation_id != invocation_id
            or call.capability_id != slot.capability_id
            or (not allow_committed_result and
                await self.get_tool_result(execution_id, slot.tool_call_id) is not None)
        ):
            self._fresh_conflict("Orphan ToolCall/result projection changed.")
        return row, checkpoint, slot, call, lease

    async def cas_marked_recovery_r6_orphan(
        self, execution_id, invocation_id, *, expected_invocation_revision,
        expected_attempt_id,
    ):
        """Fence a RUNNING R6 invocation and its attempt under exact R12-E SQL proof."""
        from .capability_invocations import CapabilityInvocationRepository
        from ....runtimes.capability.fingerprint import capability_request_fingerprint
        row, checkpoint, slot, call, lease = (
            await self.lock_marked_orphan_recovery_scope(execution_id, invocation_id)
        )
        r6 = CapabilityInvocationRepository(self.session)
        invocation = await r6.lock_invocation_gc_serialization_fence(invocation_id)
        if invocation is None:
            self._fresh_conflict("Orphan R6 invocation vanished.")
        proof = (checkpoint.metadata_json or {})["r12_recovery_fingerprint"]
        attempts = (await self.session.execute(
            select(CapabilityInvocationAttemptRecord).where(
                CapabilityInvocationAttemptRecord.invocation_id == invocation_id,
            ).order_by(CapabilityInvocationAttemptRecord.attempt_number.asc())
            .with_for_update()
        )).scalars().all()
        if (
            not attempts
            or [a.attempt_number for a in attempts] != list(range(1, invocation.attempt + 1))
            or attempts[-1].attempt_id != expected_attempt_id
            or attempts[-1].attempt_number != invocation.attempt
            or invocation.execution_id != execution_id
            or invocation.session_id != row.session_id
            or invocation.tool_call_id != slot.tool_call_id
            or invocation.capability_id != slot.capability_id
            or invocation.capability_version != slot.capability_version
            or invocation.owner_user_id != getattr(await self.get_task(row.task_id), "created_by", None)
            or invocation.origin_client_id != slot.origin_client_id
            or invocation.request_fingerprint != slot.request_fingerprint
            or invocation.kind != "TOOL" or invocation.driver_kind != "REMOTE_CLIENT"
            or invocation.connection_id != attempts[-1].connection_id
            or invocation.implementation_id != attempts[-1].implementation_id
            or invocation.request_fingerprint != capability_request_fingerprint(
                capability_id=invocation.capability_id,
                capability_version=invocation.capability_version,
                arguments=dict(invocation.arguments or {}), target=invocation.target_json,
            )
            or slot.invocation_revision > invocation.revision
        ):
            self._fresh_conflict("Orphan R6 attempt/identity changed.")
        attempt = attempts[-1]
        marker = dict(attempt.metadata_json or {}).get("r12_orphan_recovery_fingerprint")
        if (
            invocation.state == "WAITING"
            and invocation.wait_reason == "CONNECTION"
            and invocation.remote_outcome_state == "OUTCOME_UNKNOWN"
            and marker == proof
            and dict(attempt.error or {}).get("code") == "R12_ORPHANED_GATEWAY"
            and invocation.revision == expected_invocation_revision + 1
            and attempt.state == "FAILED"
        ):
            return True
        if (
            invocation.revision != expected_invocation_revision
            or invocation.state != "RUNNING"
            or invocation.remote_outcome_state != "IN_FLIGHT"
            or attempt.state != "RUNNING" or marker is not None
        ):
            self._fresh_conflict("Orphan R6 attempt changed before CAS.")
        result = await self.session.execute(
            update(CapabilityInvocationRecord).where(
                CapabilityInvocationRecord.invocation_id == invocation_id,
                CapabilityInvocationRecord.revision == expected_invocation_revision,
                CapabilityInvocationRecord.state == "RUNNING",
                CapabilityInvocationRecord.remote_outcome_state == "IN_FLIGHT",
                CapabilityInvocationRecord.attempt == attempt.attempt_number,
            ).values(
                state="WAITING", wait_reason="CONNECTION",
                remote_outcome_state="OUTCOME_UNKNOWN",
                revision=expected_invocation_revision + 1,
            )
        )
        if result.rowcount != 1:
            self._fresh_conflict("Orphan R6 invocation CAS lost.")
        result = await self.session.execute(
            update(CapabilityInvocationAttemptRecord).where(
                CapabilityInvocationAttemptRecord.attempt_id == expected_attempt_id,
                CapabilityInvocationAttemptRecord.invocation_id == invocation_id,
                CapabilityInvocationAttemptRecord.attempt_number == attempt.attempt_number,
                CapabilityInvocationAttemptRecord.state == "RUNNING",
            ).values(
                state="FAILED", completed_at=datetime.now(timezone.utc),
                error={"code": "R12_ORPHANED_GATEWAY"},
                metadata_json={
                    **dict(attempt.metadata_json or {}),
                    "r12_orphan_recovery_fingerprint": proof,
                    "r12_orphan_source_invocation_revision": expected_invocation_revision,
                },
            )
        )
        if result.rowcount != 1:
            self._fresh_conflict("Orphan R6 attempt CAS lost.")
        await self.session.flush()
        return True

    async def cas_marked_recovery_r6_terminal(
        self, execution_id, invocation_id, *, expected_invocation_revision,
        expected_attempt_id, terminal,
    ):
        """Atomic R6 terminal + AgentToolResult under R12-E and orphan attempt proof.

        The remote terminal must be obtained by the trusted R6 originating-client
        read-only probe before this UoW; never infer success from dead PID.
        """
        from fastapi.encoders import jsonable_encoder
        from ....runtimes.capability.fingerprint import capability_request_fingerprint
        from .capability_invocations import (
            CapabilityInvocationRepository, terminal_tool_projection,
        )
        from ....runtimes.capability.contracts.reconciliation import (
            RemoteReconciliationResult, RemoteReconciliationStatus,
            RemoteTerminalType,
        )
        if (
            not isinstance(terminal, RemoteReconciliationResult)
            or terminal.status is not RemoteReconciliationStatus.TERMINAL
            or terminal.terminal_type is None
            or not isinstance(terminal.terminal_payload, dict)
            or terminal.ledger_state not in (None, "TERMINAL")
        ):
            self._fresh_conflict("Orphan terminal requires originating client ledger proof.")
        row, checkpoint, slot, call, lease = (
            await self.lock_marked_orphan_recovery_scope(
                execution_id, invocation_id, allow_committed_result=True,
            )
        )
        repo = CapabilityInvocationRepository(self.session)
        invocation = await repo.lock_invocation_gc_serialization_fence(invocation_id)
        if invocation is None:
            self._fresh_conflict("Orphan R6 invocation missing.")
        attempts = (await self.session.execute(
            select(CapabilityInvocationAttemptRecord).where(
                CapabilityInvocationAttemptRecord.invocation_id == invocation_id,
            ).order_by(CapabilityInvocationAttemptRecord.attempt_number.asc())
            .with_for_update()
        )).scalars().all()
        if (
            not attempts or attempts[-1].attempt_id != expected_attempt_id
            or attempts[-1].attempt_number != invocation.attempt
            or invocation.execution_id != execution_id
            or invocation.session_id != row.session_id
            or invocation.tool_call_id != slot.tool_call_id
            or invocation.capability_id != slot.capability_id
            or invocation.capability_version != slot.capability_version
            or invocation.request_fingerprint != slot.request_fingerprint
            or invocation.kind != "TOOL"
            or invocation.driver_kind != "REMOTE_CLIENT"
            or invocation.connection_id != attempts[-1].connection_id
            or invocation.implementation_id != attempts[-1].implementation_id
            or [a.attempt_number for a in attempts]
            != list(range(1, invocation.attempt + 1))
            or slot.invocation_revision > invocation.revision
            or invocation.request_fingerprint != capability_request_fingerprint(
                capability_id=invocation.capability_id,
                capability_version=invocation.capability_version,
                arguments=dict(invocation.arguments or {}),
                target=invocation.target_json,
            )
            or invocation.capability_id != terminal.capability_id
            or invocation.capability_version != terminal.capability_version
            or invocation.request_fingerprint != terminal.request_fingerprint
            or invocation.invocation_id != terminal.invocation_id
            or invocation.origin_client_id != slot.origin_client_id
            or invocation.owner_user_id != getattr(await self.get_task(row.task_id), "created_by", None)
            or attempts[-1].state != "FAILED"
            or dict(attempts[-1].error or {}).get("code") != "R12_ORPHANED_GATEWAY"
            or dict(attempts[-1].metadata_json or {}).get("r12_orphan_recovery_fingerprint")
            != (checkpoint.metadata_json or {}).get("r12_recovery_fingerprint")
            or dict(attempts[-1].metadata_json or {}).get("r12_orphan_source_invocation_revision")
            != expected_invocation_revision - 1
        ):
            self._fresh_conflict("Orphan terminal lost exact attempt/receipt binding.")
        kind = terminal.terminal_type
        if kind is RemoteTerminalType.RESULT:
            target, output, error = (
                "COMPLETED", jsonable_encoder(terminal.terminal_payload.get("output")), None,
            )
        elif kind is RemoteTerminalType.ERROR:
            target, output, error = "FAILED", None, jsonable_encoder(terminal.terminal_payload)
        else:
            target, output, error = "CANCELLED", None, {
                "code": "CAPABILITY_CANCELLED",
                "message": "Remote capability reported cancellation.",
                "details": jsonable_encoder(terminal.terminal_payload),
            }
        existing = await self.get_tool_result(execution_id, slot.tool_call_id)
        if (
            invocation.state == target
            and invocation.remote_outcome_state == "TERMINAL_COMMITTED"
            and invocation.revision == expected_invocation_revision + 1
            and existing is not None and existing.commit_state == "COMMITTED"
            and existing.output == output and existing.error_code == (
                None if target == "COMPLETED" else error.get("error_code") or error.get("code")
            )
        ):
            return True
        if (
            existing is not None or invocation.revision != expected_invocation_revision
            or invocation.state != "WAITING" or invocation.wait_reason != "CONNECTION"
            or invocation.remote_outcome_state != "OUTCOME_UNKNOWN"
        ):
            self._fresh_conflict("Orphan R6 terminal CAS stale or already committed.")
        changed = await self.session.execute(
            update(CapabilityInvocationRecord).where(
                CapabilityInvocationRecord.invocation_id == invocation_id,
                CapabilityInvocationRecord.revision == expected_invocation_revision,
                CapabilityInvocationRecord.state == "WAITING",
                CapabilityInvocationRecord.wait_reason == "CONNECTION",
                CapabilityInvocationRecord.remote_outcome_state == "OUTCOME_UNKNOWN",
                CapabilityInvocationRecord.attempt == attempts[-1].attempt_number,
            ).values(
                state=target, wait_reason=None,
                remote_outcome_state="TERMINAL_COMMITTED",
                revision=expected_invocation_revision + 1,
                output=output, error=error,
                completed_at=datetime.now(timezone.utc),
            )
        )
        if changed.rowcount != 1:
            self._fresh_conflict("Orphan R6 terminal CAS lost.")
        await self.session.flush()
        await self.session.refresh(invocation)
        values = terminal_tool_projection({
            "id": f"{execution_id}:orphan-tool-result:{slot.tool_call_id}",
            "execution_id": execution_id,
            "iteration_id": call.iteration_id,
            "invocation_id": invocation_id,
            "tool_call_id": slot.tool_call_id,
            "capability_id": slot.capability_id,
            "attempt": attempts[-1].attempt_number,
            "extra_metadata": {},
        }, invocation)
        if values["commit_state"] != "COMMITTED":
            self._fresh_conflict("Orphan result must be a canonical terminal projection.")
        await self.save_tool_result(values)
        return True

    async def bind_recovered_marked_task_runner(
        self, execution_id, *, lease: RenewableTaskLease, claim_id: str,
        recovery_fingerprint: str,
    ):
        """F2 only: issue a new scoped runner after the recovery claim commits in this UoW."""
        row = await self.lock_execution_mutation(execution_id)
        if row is None:
            self._fresh_conflict("Recovered Task execution missing.")
        source = (row.context_state or {}).get("_uar_recovery_source")
        checkpoint = await self.get_execution_checkpoint(row.current_checkpoint_id)
        receipt = dict(getattr(checkpoint, "metadata_json", None) or {}).get("r12_recovery_receipt")
        claim = await self.get_resume_claim(claim_id)
        task = await self.get_task(row.task_id)
        expiry = row.lease_expires_at
        if expiry is not None and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        try:
            old_lease = RenewableTaskLease(**source["source_lease"])
        except (TypeError, KeyError, ValueError):
            self._fresh_conflict("Recovered Task lacks original marked lease.")
        if (
            not isinstance(lease, RenewableTaskLease)
            or row.state != "RUNNING" or row.owner_instance_id != lease.owner_instance_id
            or row.lease_generation != lease.lease_generation
            or expiry is None
            or expiry <= datetime.now(timezone.utc)
            or row.revision != source.get("source_revision", -99) + 2
            or lease.marker() != {
                **old_lease.marker(),
                "owner_instance_id": row.owner_instance_id,
                "lease_generation": row.lease_generation,
            }
            or not lease.matches_execution(row)
            or checkpoint is None or checkpoint.execution_revision != row.revision - 1
            or not isinstance(receipt, dict)
            or receipt.get("marked_source_lease") != old_lease.marker()
            or source.get("recovery_fingerprint") != recovery_fingerprint
            or (checkpoint.metadata_json or {}).get("r12_recovery_fingerprint")
            != recovery_fingerprint
            or claim is None or claim.state != "CONSUMED"
            or claim.trigger_type != "SERVER_RECOVERY"
            or claim.checkpoint_id != checkpoint.checkpoint_id
            or claim.expected_execution_revision != row.revision - 1
            or claim.consumed_execution_revision != row.revision
            or task is None or claim.user_id != task.created_by
            or "_uar_fresh_lease" in row.context_state
            or "_uar_runner_claim" in row.context_state
        ):
            self._fresh_conflict("Recovered runner lease/claim source changed.")
        await self._require_resume_receipt(row.id, row.revision - 1, lease, claim_id)
        row.context_state = {**row.context_state, "_uar_fresh_lease": lease.marker()}
        row.context_state = {
            **row.context_state,
            "_uar_runner_seed": self._task_runner_seed_receipt(row, lease, row.revision),
        }
        await self.session.flush()
        return row

    async def save_renewable_root_execution(self, values, *, lease: RenewableTaskLease, lease_seconds: float, principal_fingerprint=None):
        """Internal R8 admission insert, after capacity and reservations are staged."""
        if (not isinstance(lease, RenewableTaskLease) or lease.activation_kind != "ROOT"
                or lease.lease_generation != 1 or values.get("task_id") != lease.task_id or values.get("branch_id") != lease.branch_id
                or values.get("state") != "RUNNING" or values.get("revision") != 1
                or any(values.get(k) is not None for k in (
                    "owner_instance_id", "lease_expires_at", "parent_execution_id",
                    "retry_of_execution_id", "base_execution_id", "base_checkpoint_id",
                    "current_checkpoint_id"))
                or values.get("lease_generation", 0) != 0
                or self._fresh_marker(values.get("context_state"))
                or any(k in (values.get("context_state") or {}) for k in ("_uar_runner_claim", "_uar_runner_seed"))
                or isinstance(lease_seconds, bool) or not isinstance(lease_seconds, (int, float))
                or not math.isfinite(lease_seconds) or lease_seconds <= 0):
            self._fresh_conflict("Invalid renewable root admission.")
        task = await self.lock_task_gc_serialization_fence(lease.task_id)
        budget = await self.get_task_budget_for_update(lease.task_id)
        if (task is None or task.status != "RUNNING" or task.session_id != values.get("session_id")
                or task.assigned_agent_id != values.get("agent_id")
                or budget is None or budget.state != "OPEN"
                or budget.incarnation_generation != lease.task_budget_incarnation_generation
                or budget.active_executions <= 0 or budget.active_branches <= 0):
            self._fresh_conflict("Root admission capacity or assignment lost.")
        for kind, key in (("NEW_EXECUTION", values["id"]), ("BRANCH", lease.branch_id)):
            if await self.get_task_budget_reservation(lease.task_id, kind, key,
                    expected_incarnation_generation=lease.task_budget_incarnation_generation) is None:
                self._fresh_conflict("Root admission reservation missing.")
        if await self.has_execution_for_task(lease.task_id) or await self.list_task_branches(lease.task_id):
            self._fresh_conflict("Renewable root admission requires pristine lineage.")
        now = datetime.now(timezone.utc)
        row = await self._insert_execution({
            **values, **lease.fence(), "lease_expires_at": now + timedelta(seconds=lease_seconds),
            "context_state": {**(values.get("context_state") or {}), "_uar_fresh_lease": lease.marker()},
        })
        row.context_state = {**row.context_state, "_uar_runner_seed": self._task_runner_seed_receipt(row, lease, 1, principal_fingerprint=principal_fingerprint)}
        await self.session.flush()
        return row

    async def get_execution(self, execution_id: str):
        result = await self.session.execute(
            select(AgentExecutionRecord).where(AgentExecutionRecord.id == execution_id)
        )
        return result.scalar_one_or_none()

    async def get_owned_task_execution(self, execution_id: str, owner_user_id: str):
        """Task-backed execution readback shares the current Task/Session Owner gate."""
        execution = AgentExecutionRecord
        task = AgentTaskRecord
        statement = select(execution).join(task, and_(
            execution.task_id == task.id, execution.session_id == task.session_id))
        result = await self.session.execute(
            self._owned_task_query(statement, owner_user_id).where(execution.id == execution_id))
        return result.scalar_one_or_none()

    async def get_execution_for_update(self, execution_id: str, *, refresh=False):
        result = await self.session.execute(
            select(AgentExecutionRecord)
            .where(AgentExecutionRecord.id == execution_id)
            .with_for_update()
            .execution_options(populate_existing=refresh)
        )
        return result.scalar_one_or_none()

    async def lock_execution_mutation(self, execution_id: str):
        """Lock execution before checking provenance in a mutation transaction."""
        model = AgentExecutionRecord
        result = await self.session.execute(
            update(model).where(model.id == execution_id)
            .values(lease_generation=model.lease_generation, updated_at=model.updated_at)
        )
        if result.rowcount != 1:
            return None
        row = await self.session.execute(
            select(model).where(model.id == execution_id)
            .execution_options(populate_existing=True)
        )
        return row.scalar_one_or_none()

    async def lock_fresh_taskless_execution_lease(
        self, execution_id: str, *, owner_instance_id: str, lease_generation: int,
    ):
        """Serialize renewable taskless mutations on both SQLite and PostgreSQL.

        A no-op UPDATE takes the actual writer lock even on SQLite, where
        SELECT FOR UPDATE is ineffective. The caller checks expiry AFTER lock.
        """
        owner_instance_id = _require_lease_owner(owner_instance_id)
        lease_generation = _require_lease_generation(lease_generation)
        model = AgentExecutionRecord
        result = await self.session.execute(
            update(model).where(
                model.id == execution_id,
                model.state == "RUNNING",
                model.task_id.is_(None),
                model.branch_id.is_(None),
                model.parent_execution_id.is_(None),
                model.owner_instance_id == owner_instance_id,
                model.lease_generation == lease_generation,
                model.lease_expires_at.is_not(None),
            ).values(lease_generation=model.lease_generation, updated_at=model.updated_at)
        )
        if result.rowcount != 1:
            return None
        row = await self.session.execute(
            select(model).where(model.id == execution_id)
            .execution_options(populate_existing=True)
        )
        return row.scalar_one_or_none()

    def _require_task_lease_identity(self, row):
        if not self._marked_task_lease(row):
            self._fresh_conflict("Renewable Task lease is missing.")
        marker = row.context_state["_uar_fresh_lease"]
        try:
            lease = RenewableTaskLease(**marker)
        except (TypeError, ValueError):
            self._fresh_conflict("Invalid Task lease provenance.")
        if (marker != lease.marker() or not lease.matches_execution(row)
                or row.task_id != lease.task_id or row.branch_id != lease.branch_id
                or row.lease_generation != lease.lease_generation):
            self._fresh_conflict("Task lease identity changed.")
        return lease

    def _require_task_lease_row(self, row, owner, generation):
        lease = self._require_task_lease_identity(row)
        if (lease.owner_instance_id != owner or lease.lease_generation != generation
                or type(generation) is not int or generation <= 0
                or row.owner_instance_id != owner or row.state != "RUNNING"
                or row.lease_expires_at is None or row.lease_expires_at <= datetime.now(timezone.utc)):
            self._fresh_conflict("Renewable Task lease fence lost.")
        return lease

    async def _require_task_lease_scope(self, row, lease, task, budget, branch):
        if (task is None or task.status != "RUNNING" or task.session_id != row.session_id
                or (not lease.delegated and task.assigned_agent_id != row.agent_id)
                or budget is None or budget.state != "OPEN"
                or budget.incarnation_generation != lease.task_budget_incarnation_generation
                or budget.active_executions <= 0 or budget.active_branches <= 0
                or (lease.delegated and budget.active_parallel_agents <= 0)
                or branch is None or branch.task_id != lease.task_id
                or branch.resolution_state != "OPEN"
                or branch.current_execution_id != self._renewable_branch_head(row, lease)
                or branch.parent_branch_id != lease.parent_branch_id):
            self._fresh_conflict("Task lease scope or capacity lost.")
        for kind, key in (("NEW_EXECUTION", row.id), ("BRANCH", lease.branch_id)):
            if await self.get_task_budget_reservation(lease.task_id, kind, key,
                    expected_incarnation_generation=lease.task_budget_incarnation_generation) is None:
                self._fresh_conflict("Task lease reservation missing.")

        if lease.activation_kind != "ROOT":
            await self._require_descendant_lease_admission(row, lease, task, branch)
        if lease.lease_generation > 1:
            await self._require_consumed_resume_proof(row, lease, task)

    async def _require_consumed_resume_proof(self, row, lease, task, *, released=False):
        """Reprove the latest generation without requiring a historical branch head."""
        consumed_revision = row.revision - int(released)
        source_revision = consumed_revision - 1
        claims = (await self.session.execute(
            select(AgentResumeClaimRecord).where(
                AgentResumeClaimRecord.execution_id == row.id,
                AgentResumeClaimRecord.expected_execution_revision == source_revision,
                AgentResumeClaimRecord.consumed_execution_revision == consumed_revision,
                AgentResumeClaimRecord.state == "CONSUMED",
            ))).scalars().all()
        if task is None or len(claims) != 1 or claims[0].user_id != task.created_by:
            self._fresh_conflict("Renewable continuation claim identity changed.")
        claim = claims[0]
        checkpoint_id = row.current_checkpoint_id
        if released and row.state == "WAITING":
            current = await self.get_execution_checkpoint(checkpoint_id)
            if (current is None or current.execution_id != row.id
                    or current.execution_revision != row.revision
                    or current.task_id != row.task_id or current.branch_id != row.branch_id
                    or current.session_id != row.session_id):
                self._fresh_conflict("Released continuation checkpoint identity changed.")
            checkpoint_id = current.parent_checkpoint_id
        if claim.checkpoint_id != checkpoint_id:
            self._fresh_conflict("Renewable continuation checkpoint changed.")
        if released:
            checkpoint = await self.get_execution_checkpoint(checkpoint_id)
            if (checkpoint is None or checkpoint.execution_id != row.id
                    or checkpoint.execution_revision != source_revision
                    or checkpoint.task_id != row.task_id or checkpoint.branch_id != row.branch_id
                    or checkpoint.session_id != row.session_id
                    or checkpoint.origin_client_id != claim.client_id):
                self._fresh_conflict("Released continuation source checkpoint changed.")
        elif claim.client_id != row.bound_client_id or claim.connection_id != row.bound_connection_id:
            self._fresh_conflict("Renewable continuation binding changed.")
        await self._require_resume_receipt(row.id, source_revision, lease, claim.claim_id)

    async def _require_resume_receipt(self, execution_id, source_revision, lease, claim_id):
        receipt = await self.get_task_budget_reservation(
            lease.task_id, "RESUME_EXECUTION", f"{execution_id}:{source_revision}",
            expected_incarnation_generation=lease.task_budget_incarnation_generation)
        expected = renewable_resume_reservation_fingerprint(
            execution_id, source_revision, lease, claim_id)
        if receipt is None or receipt.payload_fingerprint != expected:
            self._fresh_conflict("Renewable continuation receipt fingerprint changed.")

    async def insert_renewable_child(self, values, *, lease, proof, lease_seconds, principal_fingerprint):
        """Called under the parent projection lock after charging execution capacity."""
        if (lease.activation_kind != "CHILD" or lease.lease_generation != 1
                or values["id"] != lease.execution_id or values["parent_execution_id"] != lease.parent_execution_id
                or values["task_id"] != lease.task_id or values["branch_id"] != lease.branch_id
                or values["state"] != "RUNNING" or values["revision"] != 1
                or not principal_fingerprint or not math.isfinite(lease_seconds) or lease_seconds <= 0):
            self._fresh_conflict("Invalid child activation.")
        # A retry with another process-generated child ID cannot launch a second
        # execution for a ToolCall that has already crossed this boundary.
        model = AgentExecutionRecord
        prior = (await self.session.execute(select(model.id).where(
            model.parent_execution_id == lease.parent_execution_id,
            model.context_state["causation_id"].as_string() == proof["invocation_id"],
        ).limit(1))).first()
        if prior is not None or await self.get_execution(lease.execution_id) is not None:
            self._fresh_conflict("Child invocation already admitted.")
        now = datetime.now(timezone.utc)
        row = await self._insert_execution({
            **values, **lease.fence(), "lease_expires_at": now + timedelta(seconds=lease_seconds),
            "context_state": {**values["context_state"], "_uar_fresh_lease": lease.marker(),
                              "_uar_child_admission": proof},
        })
        seed = self._task_runner_seed_receipt(row, lease, 1, principal_fingerprint=principal_fingerprint)
        row.context_state = {**row.context_state, "_uar_runner_seed": seed}
        await self.session.flush()
        return row

    @staticmethod
    def _renewable_branch_head(row, lease):
        if lease.activation_kind == "CHILD":
            return (row.context_state.get("_uar_child_admission") or {}).get("branch_head")
        return row.id

    async def _require_child_receipt(self, row, lease):
        proof = row.context_state.get("_uar_child_admission")
        kind = TaskBudgetReservationKind.NEW_EXECUTION
        receipt = await self.get_task_budget_reservation(
            lease.task_id, kind.value, row.id,
            expected_incarnation_generation=lease.task_budget_incarnation_generation,
        )
        if (not isinstance(proof, dict) or not proof.get("branch_head")
                or receipt is None or receipt.payload_fingerprint != lease.admission_fingerprint
                or task_budget_reservation_fingerprint(kind, row.id, proof) != lease.admission_fingerprint
                or proof["parent_fence"]["execution_id"] != row.parent_execution_id
                or proof["invocation_id"] != row.context_state.get("causation_id")
                or proof["child_agent_id"] != row.agent_id):
            self._fresh_conflict("Child delegation receipt changed.")
        parent = await self.get_execution(row.parent_execution_id)
        call = await self.get_tool_call(row.parent_execution_id, proof["tool_call_id"])
        if (parent is None or parent.task_id != row.task_id or parent.session_id != row.session_id
                or parent.branch_id != row.branch_id or call is None
                or call.invocation_id != proof["invocation_id"] or call.iteration_id != proof["iteration_id"]
                or call.capability_id != row.agent_id or call.arguments != row.request):
            self._fresh_conflict("Child ToolCall lineage changed.")

    async def _require_descendant_lease_admission(self, row, lease, task, branch):
        if lease.activation_kind == "CHILD":
            await self._require_child_receipt(row, lease)
            return
        kind = lease.activation_kind
        receipt = await getattr(self, f"get_task_{kind.lower()}_admission_by_execution")(row.id)
        if (receipt is None or receipt.execution_id != row.id
                or receipt.task_id != lease.task_id or receipt.created_by != task.created_by
                or receipt.plan_fingerprint != lease.admission_fingerprint
                or getattr(receipt, "target_branch_id", getattr(receipt, "branch_id", None)) != lease.branch_id):
            self._fresh_conflict("Descendant admission receipt changed.")
        source_id = lease.retry_of_execution_id if kind == "RETRY" else lease.base_execution_id
        source = await self.get_execution(source_id)
        if (source is None or source.task_id != row.task_id or source.session_id != row.session_id
                or source.agent_id != row.agent_id or source.parent_execution_id != row.parent_execution_id):
            self._fresh_conflict("Descendant source lineage changed.")
        if kind == "RETRY":
            if (receipt.source_execution_id != source_id or source.branch_id != row.branch_id
                    or source.state not in {"FAILED", "TIMEOUT"}):
                self._fresh_conflict("Retry source receipt changed.")
        elif kind == "FORK":
            if (receipt.source_execution_id != source_id
                    or receipt.source_checkpoint_id != row.base_checkpoint_id
                    or receipt.source_branch_id != branch.parent_branch_id
                    or source.branch_id != branch.parent_branch_id):
                self._fresh_conflict("Fork source receipt changed.")
        elif kind == "AGGREGATE":
            if (source.branch_id != row.branch_id or source.state != "COMPLETED"
                    or source.current_checkpoint_id != row.base_checkpoint_id):
                self._fresh_conflict("Aggregate target source changed.")

    async def _descendant_activation_values(self, execution_id, task_id, branch_id,
                                            kind, owner, lease_seconds, principal_fingerprint=None, grant_epoch=None, grant_organization_id=None):
        """Build server-owned lease values inside the validated activation UoW."""
        if owner is None and lease_seconds is None:
            return {}
        if (not isinstance(owner, str) or not owner.strip()
                or isinstance(lease_seconds, bool) or not isinstance(lease_seconds, (int, float))
                or not math.isfinite(lease_seconds) or lease_seconds <= 0):
            self._fresh_conflict("Invalid descendant activation lease.")
        task = await self.lock_task_gc_serialization_fence(task_id)
        budget = await self.get_task_budget_for_update(task_id)
        branch = await self.get_task_branch_for_update(branch_id)
        row = await self.lock_execution_mutation(execution_id)
        receipt = await getattr(self, f"get_task_{kind.lower()}_admission_by_execution")(execution_id)
        if (row is None or row.revision != 1 or row.state != "RUNNING"
                or row.task_id != task_id or row.branch_id != branch_id
                or row.owner_instance_id is not None or row.lease_expires_at is not None
                or row.lease_generation != 0 or self._fresh_marker(row.context_state)
                or budget is None or branch is None or receipt is None):
            self._fresh_conflict("Descendant activation source changed.")
        lease = RenewableTaskLease(
            owner, 1, task_id, branch_id, budget.incarnation_generation,
            activation_kind=kind, execution_id=execution_id,
            parent_execution_id=row.parent_execution_id,
            retry_of_execution_id=row.retry_of_execution_id,
            base_execution_id=row.base_execution_id, base_checkpoint_id=row.base_checkpoint_id,
            admission_fingerprint=receipt.plan_fingerprint, parent_branch_id=branch.parent_branch_id,
            grant_epoch=grant_epoch, grant_organization_id=grant_organization_id)
        await self._require_task_lease_scope(row, lease, task, budget, branch)
        now = datetime.now(timezone.utc)
        return {**lease.fence(), "lease_expires_at": now + timedelta(seconds=lease_seconds),
                "context_state": {**(row.context_state or {}), "_uar_fresh_lease": lease.marker(),
                    "_uar_runner_seed": self._task_runner_seed_receipt(row, lease, 2, principal_fingerprint=principal_fingerprint)}}

    async def require_released_task_source(self, row):
        """Validate durable source authority before deriving a new admission seed.

        Caller owns existing admission transaction and source lineage checks.
        Source may no longer be branch head; never acquire or transfer its lease.
        """
        lease = self._require_task_lease_identity(row)
        if (row.state not in {"WAITING", "COMPLETED", "FAILED", "TIMEOUT", "CANCELLED"}
                or row.owner_instance_id is not None or row.lease_expires_at is not None):
            self._fresh_conflict("Released Task source provenance changed.")
        task = await self.get_task(lease.task_id)
        budget = await self.get_task_budget(lease.task_id)
        branch = await self.get_task_branch(lease.branch_id)
        if (task is None or task.session_id != row.session_id
                or (not lease.delegated and task.assigned_agent_id != row.agent_id)
                or budget is None or budget.incarnation_generation != lease.task_budget_incarnation_generation
                or branch is None or branch.task_id != lease.task_id
                or branch.parent_branch_id != lease.parent_branch_id):
            self._fresh_conflict("Released Task source scope changed.")
        for kind, key in (("NEW_EXECUTION", row.id), ("BRANCH", lease.branch_id),
                          ("RELEASE_EXECUTION", f"{row.id}:{row.revision}")):
            if await self.get_task_budget_reservation(lease.task_id, kind, key,
                    expected_incarnation_generation=lease.task_budget_incarnation_generation) is None:
                self._fresh_conflict("Released Task source reservation missing.")
        if lease.activation_kind != "ROOT":
            await self._require_descendant_lease_admission(row, lease, task, branch)
        if lease.lease_generation > 1:
            await self._require_consumed_resume_proof(row, lease, task, released=True)
        return lease

    async def require_retry_replay_lease(self, row, receipt, budget):
        """Identity-only readback, including an expired RUNNING lease; no runner grant."""
        lease = self._require_task_lease_identity(row)
        if (lease.activation_kind != "RETRY" or row.revision < 2
                or receipt.execution_id != row.id or receipt.plan_fingerprint != lease.admission_fingerprint
                or budget.incarnation_generation != lease.task_budget_incarnation_generation):
            self._fresh_conflict("Retry replay lease provenance changed.")
        if row.state == "RUNNING":
            if row.owner_instance_id != lease.owner_instance_id or row.lease_expires_at is None:
                self._fresh_conflict("Retry replay owner identity changed.")
        elif row.state in {"WAITING", "COMPLETED", "FAILED", "TIMEOUT", "CANCELLED"}:
            await self.require_released_task_source(row)
        else:
            self._fresh_conflict("Invalid marked Retry replay lifecycle.")
        return lease

    async def lock_renewable_task_execution_lease(self, execution_id, *, owner_instance_id, lease_generation):
        """Task -> budget -> branch -> execution lock order; recheck scope after lock."""
        row = await self.get_execution(execution_id)
        lease = self._require_task_lease_row(row, owner_instance_id, lease_generation)
        task = await self.lock_task_gc_serialization_fence(lease.task_id)
        budget = await self.get_task_budget_for_update(lease.task_id)
        branch = await self.get_task_branch_for_update(lease.branch_id)
        row = await self.lock_execution_mutation(execution_id)
        if self._require_task_lease_row(row, owner_instance_id, lease_generation) != lease:
            self._fresh_conflict("Task lease scope changed during locking.")
        await self._require_task_lease_scope(row, lease, task, budget, branch)
        self._require_task_lease_row(row, owner_instance_id, lease_generation)
        return row

    async def _lock_renewable_task_release_scope(self, execution_id, lease):
        task = await self.lock_task_gc_serialization_fence(lease.task_id)
        budget = await self.get_task_budget_for_update(lease.task_id)
        branch = await self.get_task_branch_for_update(lease.branch_id)
        row = await self.lock_execution_mutation(execution_id)
        if (self._require_task_lease_identity(row) != lease
                or budget is None
                or budget.incarnation_generation != lease.task_budget_incarnation_generation):
            self._fresh_conflict("Task finish authority or incarnation lost.")
        return row, task, budget, branch

    async def lock_renewable_task_finish(self, execution_id, lease):
        """Lock original scope, also allowing exact released-state receipt lookup."""
        row, task, budget, branch = await self._lock_renewable_task_release_scope(
            execution_id, lease,
        )
        if row.state == "RUNNING":
            self._require_task_lease_row(row, lease.owner_instance_id, lease.lease_generation)
            await self._require_task_lease_scope(row, lease, task, budget, branch)
        elif row.owner_instance_id is not None or row.lease_expires_at is not None:
            self._fresh_conflict("Released Task execution still has a lease.")
        elif lease.lease_generation > 1:
            await self.require_released_task_source(row)
        return row, budget

    @staticmethod
    def _task_publication_fingerprint(operation, values):
        """Bind exact normalized writer payload, including SQL timestamps."""
        dates = sorted(key for key, value in values.items() if isinstance(value, datetime))
        payload = {key: value.isoformat() if key in dates else value
                   for key, value in values.items()}
        return sha256(canonical_json_bytes(
            {"operation": operation, "datetime_fields": dates, "values": payload})).hexdigest()

    def _stage_task_publication_proof(self, row, fingerprint):
        """Internal, transaction-local proof after canonical live grant validation."""
        claim = (row.context_state or {}).get("_uar_runner_claim")
        if claim != {"lease_generation": row.lease_generation, "execution_revision": row.revision}:
            self._fresh_conflict("Normal runner claim required for publication.")
        self._task_publication_proofs[row.id] = (
            self.session.sync_session.get_transaction(), row.lease_generation, row.revision, fingerprint)

    def _require_task_publication_proof(self, row, operation, values):
        """A consumed runner cannot publish with only its renewable lease."""
        if not self._marked_task_lease(row):
            return
        claim = (row.context_state or {}).get("_uar_runner_claim")
        if claim is None:
            seed = (row.context_state or {}).get("_uar_runner_seed")
            if (not isinstance(seed, Mapping) or seed.get("publication_mode") != "SQL_ONLY"
                    or seed.get("principal_fingerprint") is not None
                    or seed.get("lease_generation") != row.lease_generation
                    or seed.get("execution_revision") != row.revision):
                self._fresh_conflict("Runtime or unclassified publication requires a consumed runner claim.")
            return
        expected = (self.session.sync_session.get_transaction(), row.lease_generation, row.revision,
                    self._task_publication_fingerprint(operation, values))
        if (claim != {"lease_generation": row.lease_generation, "execution_revision": row.revision}
                or self._task_publication_proofs.pop(row.id, None) != expected):
            self._fresh_conflict("Current transaction runner publication proof required.")

    async def finish_renewable_task_execution(self, execution_id, source_revision, values, *,
                                              lease: RenewableTaskLease, fingerprint: str):
        """Release capacity and lease together with one durable receipt."""
        row, budget = await self.lock_renewable_task_finish(execution_id, lease)
        if row.state != "RUNNING" or row.revision != source_revision:
            self._fresh_conflict("Task finish source changed.")
        allowed = {"state", "wait_reason", "wait_expires_at", "result", "error",
                   "completed_at", "remaining_active_budget_seconds",
                   "current_checkpoint_id", "bound_connection_id", "bound_client_id"}
        if set(values) - allowed or values.get("state") not in {
            "COMPLETED", "FAILED", "CANCELLED", "TIMEOUT", "WAITING"
        }:
            self._fresh_conflict("Invalid renewable Task finish fields.")
        if values["state"] == "COMPLETED" or values.get("result") is not None:
            self._require_task_publication_proof(row, "finish", values)
        if values["state"] == "WAITING":
            checkpoint = await self.get_execution_checkpoint(values.get("current_checkpoint_id"))
            if (checkpoint is None or checkpoint.execution_id != row.id
                    or checkpoint.task_id != row.task_id or checkpoint.branch_id != row.branch_id
                    or checkpoint.session_id != row.session_id
                    or checkpoint.execution_revision != source_revision + 1
                    or checkpoint.wait_reason != values.get("wait_reason")
                    or self._staged_task_checkpoints.get(checkpoint.checkpoint_id) is not self.session.sync_session.get_transaction()
                    or checkpoint.transcript_ref is None or values.get("completed_at") is not None):
                self._fresh_conflict("Task WAITING requires normalized staged checkpoint.")
        elif "current_checkpoint_id" in values or values.get("wait_reason") is not None:
            self._fresh_conflict("Terminal Task finish cannot install WAITING.")
        key = f"{execution_id}:{source_revision + 1}"
        if await self.get_task_budget_reservation(lease.task_id, "RELEASE_EXECUTION", key,
                expected_incarnation_generation=lease.task_budget_incarnation_generation) is not None:
            self._fresh_conflict("Task release receipt already exists before finish.")
        return await self._persist_renewable_task_release(
            row, budget, lease, values, fingerprint,
        )

    async def fail_expired_renewable_task_execution(
        self, execution_id: str, *, task_id: str, source_revision: int,
        observed_owner_instance_id: str, observed_lease_generation: int,
        observed_lease_expires_at: datetime, takeover_now_utc: datetime,
        reason_code: str,
    ):
        """Record an exact expired owner as FAILED without granting a runner lease."""
        _require_lease_owner(observed_owner_instance_id)
        _require_lease_generation(observed_lease_generation)
        _require_lease_utc_datetime(observed_lease_expires_at, field="observed_lease_expires_at")
        _require_lease_utc_datetime(takeover_now_utc, field="takeover_now_utc")
        if type(source_revision) is not int or source_revision < 0:
            raise ValueError("source_revision must be a non-negative integer")

        row = await self.get_execution(execution_id)
        lease = self._require_task_lease_identity(row)
        if (
            lease.task_id != task_id
            or lease.owner_instance_id != observed_owner_instance_id
            or lease.lease_generation != observed_lease_generation
            or observed_lease_expires_at > min(takeover_now_utc, datetime.now(timezone.utc))
        ):
            self._fresh_conflict("Renewable Task expiry observation does not match.")

        row, task, budget, branch = await self._lock_renewable_task_release_scope(
            execution_id, lease,
        )
        key = f"{execution_id}:{source_revision + 1}"
        error = f"R12_STALE_RECOVERY_UNRECOVERABLE:{reason_code}"
        receipt = {
            "execution_id": execution_id,
            "source_revision": source_revision,
            "target_revision": source_revision + 1,
            "target_state": "FAILED",
            "reason_code": reason_code,
            "observed_owner_instance_id": observed_owner_instance_id,
            "observed_lease_generation": observed_lease_generation,
            "observed_lease_expires_at": observed_lease_expires_at.isoformat(),
            "takeover_now_utc": takeover_now_utc.isoformat(),
            "renewable_lease": lease.marker(),
        }
        fingerprint = task_budget_reservation_fingerprint(
            TaskBudgetReservationKind.RELEASE_EXECUTION, key, receipt,
        )
        existing = await self.get_task_budget_reservation(
            lease.task_id, "RELEASE_EXECUTION", key,
            expected_incarnation_generation=lease.task_budget_incarnation_generation,
        )
        if existing is not None:
            if (existing.payload_fingerprint != fingerprint or row.revision != source_revision + 1
                    or row.state != "FAILED" or row.error != error
                    or row.owner_instance_id is not None or row.lease_expires_at is not None
                    or row.context_state.get("r12_h1a_terminal_receipt_v1") != receipt):
                self._fresh_conflict("Renewable Task expiry receipt no longer matches.")
            return row
        if (row.state != "RUNNING" or row.revision != source_revision
                or row.owner_instance_id != observed_owner_instance_id
                or row.lease_expires_at != observed_lease_expires_at):
            self._fresh_conflict("Renewable Task expiry source changed.")
        await self._require_task_lease_scope(row, lease, task, budget, branch)
        return await self._persist_renewable_task_release(
            row, budget, lease,
            {"state": "FAILED", "error": error, "completed_at": takeover_now_utc,
             "wait_reason": None, "wait_expires_at": None},
            fingerprint, expired_at=observed_lease_expires_at, terminal_receipt=receipt,
        )

    async def _persist_renewable_task_release(
        self, row, budget, lease, values, fingerprint, *, expired_at=None, terminal_receipt=None,
    ):
        execution_id = row.id
        source_revision = row.revision
        updated_budget = await self.compare_and_set_task_budget(
            lease.task_id, budget.revision,
            {"active_executions": budget.active_executions - 1,
             "active_parallel_agents": budget.active_parallel_agents - int(lease.delegated)},
            expected_incarnation_generation=lease.task_budget_incarnation_generation)
        if updated_budget is None:
            self._fresh_conflict("Task release budget CAS lost.")
        if expired_at is None:
            self._require_task_lease_row(row, lease.owner_instance_id, lease.lease_generation)
        elif row.lease_expires_at != expired_at or expired_at > datetime.now(timezone.utc):
            self._fresh_conflict("Renewable Task expiry changed during release.")
        state = dict(row.context_state)
        state.pop("_uar_runner_claim", None)
        # WAITING retains historical admission mode, never an active claim.
        # Missing mode must not be interpreted as SQL-only authority.
        if values["state"] != "WAITING":
            state.pop("_uar_runner_seed", None)
        if terminal_receipt is not None:
            state["r12_h1a_terminal_receipt_v1"] = terminal_receipt
        updated = await self._compare_and_set_execution(execution_id, source_revision,
            {**values, "owner_instance_id": None, "lease_expires_at": None,
             "context_state": state})
        if updated is None:
            self._fresh_conflict("Task release execution CAS lost.")
        await self.save_task_budget_reservation({
            "task_id": lease.task_id, "kind": "RELEASE_EXECUTION",
            "reservation_key": f"{execution_id}:{source_revision + 1}",
            "payload_fingerprint": fingerprint,
            "task_budget_incarnation_generation": lease.task_budget_incarnation_generation,
        })
        return updated

    async def resume_renewable_task_execution(self, execution_id, source_revision, checkpoint_id,
                                              values, *, previous, lease, lease_seconds,
                                              claim_id, claim_revision, principal_fingerprint=None):
        """R7 transaction primitive after claim validation and capacity staging."""
        row, budget = await self.lock_renewable_task_finish(execution_id, previous)
        prior_seed = (row.context_state or {}).get("_uar_runner_seed")
        if principal_fingerprint is None and (
                not isinstance(prior_seed, Mapping)
                or prior_seed.get("publication_mode") != "SQL_ONLY"
                or "principal_fingerprint" not in prior_seed
                or prior_seed["principal_fingerprint"] is not None
                or prior_seed.get("lease_generation") != previous.lease_generation
                or prior_seed.get("execution_revision") != source_revision - 1
                or not isinstance(prior_seed.get("fingerprint"), str)
                or len(prior_seed["fingerprint"]) != 64
                or any(c not in "0123456789abcdef" for c in prior_seed["fingerprint"])):
            self._fresh_conflict("Runtime or unclassified WAITING requires a prepared principal.")
        if (lease != replace(previous, owner_instance_id=lease.owner_instance_id,
                             lease_generation=previous.lease_generation + 1)
                or row.state != "WAITING" or row.revision != source_revision
                or row.current_checkpoint_id != checkpoint_id or row.wait_reason != "CONNECTION"
                or row.owner_instance_id is not None or row.lease_expires_at is not None
                or lease.task_id != previous.task_id or lease.branch_id != previous.branch_id
                or lease.task_budget_incarnation_generation != previous.task_budget_incarnation_generation
                or lease.lease_generation != previous.lease_generation + 1
                or budget.state != "OPEN" or budget.active_executions <= 0
                or (lease.delegated and budget.active_parallel_agents <= 0)
                or isinstance(lease_seconds, bool) or not isinstance(lease_seconds, (int, float))
                or not math.isfinite(lease_seconds) or lease_seconds <= 0):
            self._fresh_conflict("Renewable resume source or capacity changed.")
        claim = await self.get_resume_claim(claim_id)
        now = datetime.now(timezone.utc)
        expiry = getattr(claim, "claim_expires_at", None)
        if expiry is not None and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if (claim is None or claim.state != "CREATED" or claim.revision != claim_revision
                or claim.execution_id != execution_id or claim.checkpoint_id != checkpoint_id
                or claim.expected_execution_revision != source_revision
                or expiry is None or expiry <= now):
            self._fresh_conflict("Renewable resume claim lost.")
        task = await self.get_task(lease.task_id)
        branch = await self.get_task_branch(lease.branch_id)
        checkpoint = await self.get_execution_checkpoint(checkpoint_id)
        if (task is None or task.status not in {"RUNNING", "WAITING"}
                or task.created_by != claim.user_id or task.session_id != row.session_id
                or (not lease.delegated and task.assigned_agent_id != row.agent_id)
                or branch is None or branch.task_id != lease.task_id
                or branch.current_execution_id != row.id or branch.resolution_state != "OPEN"
                or branch.parent_branch_id != lease.parent_branch_id
                or checkpoint is None or checkpoint.execution_id != row.id
                or checkpoint.execution_revision != source_revision
                or checkpoint.task_id != row.task_id or checkpoint.branch_id != row.branch_id
                or checkpoint.origin_client_id != claim.client_id
                or values.get("bound_client_id") != claim.client_id
                or values.get("bound_connection_id") != claim.connection_id
                or values.get("wait_expires_at") is not None):
            self._fresh_conflict("Renewable resume claim/branch identity changed.")
        if row.wait_expires_at is not None:
            expiry = row.wait_expires_at
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            if expiry <= now:
                self._fresh_conflict("Renewable resume WAIT expired.")
        await self.require_released_task_source(row)
        await self._require_resume_receipt(execution_id, source_revision, lease, claim_id)
        allowed = {"state", "wait_reason", "wait_expires_at", "bound_client_id", "bound_connection_id", "started_at"}
        if set(values) - allowed or values.get("state") != "RUNNING" or values.get("wait_reason") is not None:
            self._fresh_conflict("Invalid renewable resume transition.")
        updated = await self._compare_and_set_waiting_execution(
            execution_id, source_revision, checkpoint_id, "CONNECTION",
            {**values, **lease.fence(), "lease_expires_at": now + timedelta(seconds=lease_seconds),
             "context_state": {**row.context_state, "_uar_fresh_lease": lease.marker(),
                 "_uar_runner_seed": self._task_runner_seed_receipt(row, lease, source_revision + 1,
                     principal_fingerprint=principal_fingerprint, bound_client_id=values["bound_client_id"], bound_connection_id=values["bound_connection_id"])}})
        if updated is None:
            self._fresh_conflict("Renewable resume execution CAS lost.")
        consumed = await self.compare_and_set_resume_claim(
            claim_id, claim_revision, "CREATED",
            {"state": "CONSUMED", "consumed_at": now,
             "consumed_execution_revision": source_revision + 1})
        if consumed is None:
            self._fresh_conflict("Renewable resume claim CAS lost.")
        return updated, consumed

    async def has_active_renewable_task_execution_lease(self, execution_id, *, owner_instance_id, lease_generation):
        """Read-only advisory check, never a dispatch transaction."""
        try:
            row = await self.get_execution(execution_id)
            lease = self._require_task_lease_row(row, owner_instance_id, lease_generation)
            await self._require_task_lease_scope(
                row, lease, await self.get_task(lease.task_id),
                await self.get_task_budget(lease.task_id), await self.get_task_branch(lease.branch_id))
            self._require_task_lease_row(row, owner_instance_id, lease_generation)
        except LeaseAuthorityConflictError:
            return False
        return True

    async def renew_renewable_task_execution_lease(self, execution_id, *, owner_instance_id,
                                                   lease_generation, lease_seconds):
        if (isinstance(lease_seconds, bool) or not isinstance(lease_seconds, (int, float))
                or not math.isfinite(lease_seconds) or lease_seconds <= 0):
            raise ValueError("Task lease duration must be positive and finite.")
        await self.lock_renewable_task_execution_lease(execution_id,
            owner_instance_id=owner_instance_id, lease_generation=lease_generation)
        now = datetime.now(timezone.utc)
        return await self._renew_execution_lease(
            execution_id, owner_instance_id=owner_instance_id, lease_generation=lease_generation,
            now_utc=now, new_lease_expires_at=now + timedelta(seconds=lease_seconds))

    async def acquire_execution_lease(
        self,
        execution_id: str,
        *,
        owner_instance_id: str,
        now_utc: datetime,
        lease_expires_at: datetime,
    ):
        """Atomically acquire one unowned RUNNING execution lease.

        R12-C lease-only mutations deliberately do not touch the semantic
        AgentExecution revision. Expired-owner takeover is not authority of
        this primitive; any non-null owner/expiry pair makes acquisition lose.
        """

        owner_instance_id = _require_lease_owner(owner_instance_id)
        now_utc = _require_lease_utc_datetime(now_utc, field="now_utc")
        lease_expires_at = _require_lease_utc_datetime(
            lease_expires_at,
            field="lease_expires_at",
        )
        if lease_expires_at <= now_utc:
            raise ValueError("lease_expires_at must be later than now_utc")

        row = await self.lock_execution_mutation(execution_id)
        if row is None or self._marked_task_lease(row):
            return None
        result = await self.session.execute(
            update(AgentExecutionRecord)
            .where(
                AgentExecutionRecord.id == execution_id,
                AgentExecutionRecord.state == "RUNNING",
                AgentExecutionRecord.owner_instance_id.is_(None),
                AgentExecutionRecord.lease_expires_at.is_(None),
            )
            .values(
                owner_instance_id=owner_instance_id,
                lease_expires_at=lease_expires_at,
                lease_generation=AgentExecutionRecord.lease_generation + 1,
            )
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_execution(execution_id)

    async def renew_execution_lease(
        self,
        execution_id: str,
        *,
        owner_instance_id: str,
        lease_generation: int,
        now_utc: datetime,
        new_lease_expires_at: datetime,
    ):
        """Extend a legacy lease; scoped renewable Task leases use the trusted path."""
        row = await self.lock_execution_mutation(execution_id)
        if row is None or self._marked_task_lease(row):
            return None
        return await self._renew_execution_lease(
            execution_id, owner_instance_id=owner_instance_id, lease_generation=lease_generation,
            now_utc=now_utc, new_lease_expires_at=new_lease_expires_at)

    async def _renew_execution_lease(self, execution_id, *, owner_instance_id,
                                     lease_generation, now_utc, new_lease_expires_at):
        """Shared exact-owner SQL renewal primitive, after caller authority checks."""
        owner_instance_id = _require_lease_owner(owner_instance_id)
        lease_generation = _require_lease_generation(lease_generation)
        now_utc = _require_lease_utc_datetime(now_utc, field="now_utc")
        new_lease_expires_at = _require_lease_utc_datetime(
            new_lease_expires_at,
            field="new_lease_expires_at",
        )
        if new_lease_expires_at <= now_utc:
            raise ValueError(
                "new_lease_expires_at must be later than now_utc"
            )

        result = await self.session.execute(
            update(AgentExecutionRecord)
            .where(
                AgentExecutionRecord.id == execution_id,
                AgentExecutionRecord.state == "RUNNING",
                AgentExecutionRecord.owner_instance_id == owner_instance_id,
                AgentExecutionRecord.lease_generation == lease_generation,
                AgentExecutionRecord.lease_expires_at.is_not(None),
                AgentExecutionRecord.lease_expires_at > now_utc,
                AgentExecutionRecord.lease_expires_at < new_lease_expires_at,
            )
            .values(lease_expires_at=new_lease_expires_at)
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_execution(execution_id)

    async def release_execution_lease(
        self,
        execution_id: str,
        *,
        owner_instance_id: str,
        lease_generation: int,
    ):
        """Release an exact-owner lease while retaining its fencing generation."""

        owner_instance_id = _require_lease_owner(owner_instance_id)
        lease_generation = _require_lease_generation(lease_generation)

        row = await self.lock_execution_mutation(execution_id)
        if row is None or self._marked_task_lease(row):
            return None
        result = await self.session.execute(
            update(AgentExecutionRecord)
            .where(
                AgentExecutionRecord.id == execution_id,
                AgentExecutionRecord.state == "RUNNING",
                AgentExecutionRecord.owner_instance_id == owner_instance_id,
                AgentExecutionRecord.lease_generation == lease_generation,
                AgentExecutionRecord.lease_expires_at.is_not(None),
            )
            .values(
                owner_instance_id=None,
                lease_expires_at=None,
            )
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_execution(execution_id)

    async def compare_and_set_recovery_waiting_execution(
        self,
        execution_id: str,
        expected_revision: int,
        *,
        observed_owner_instance_id: str,
        observed_lease_generation: int,
        observed_lease_expires_at: datetime,
        takeover_now_utc: datetime,
        values: Dict[str, Any],
    ):
        """Atomically fence one exact expired owner into WAITING(RECOVERY)."""

        observed_owner_instance_id = _require_lease_owner(
            observed_owner_instance_id
        )
        observed_lease_generation = _require_lease_generation(
            observed_lease_generation
        )
        observed_lease_expires_at = _require_lease_utc_datetime(
            observed_lease_expires_at,
            field="observed_lease_expires_at",
        )
        takeover_now_utc = _require_lease_utc_datetime(
            takeover_now_utc,
            field="takeover_now_utc",
        )
        if isinstance(expected_revision, bool) or not isinstance(
            expected_revision,
            int,
        ) or expected_revision < 0:
            raise ValueError("expected_revision must be a non-negative integer")

        forbidden = {
            "revision",
            "owner_instance_id",
            "lease_expires_at",
            "lease_generation",
        }
        overlap = forbidden.intersection(values)
        if overlap:
            raise ValueError(
                "recovery transition values may not override fenced fields: "
                + ", ".join(sorted(overlap))
            )
        if "state" in values and str(values["state"]) != "WAITING":
            raise ValueError("recovery state is fixed to WAITING")
        if "wait_reason" in values and str(values["wait_reason"]) != "RECOVERY":
            raise ValueError("recovery wait_reason is fixed to RECOVERY")
        checkpoint_id = str(values.get("current_checkpoint_id") or "")
        if not checkpoint_id:
            raise ValueError(
                "recovery transition requires current_checkpoint_id"
            )
        expected_checkpoint_id = (
            f"{execution_id}:checkpoint:{expected_revision + 1}"
        )
        if checkpoint_id != expected_checkpoint_id:
            raise ValueError(
                "recovery current_checkpoint_id must equal deterministic "
                f"checkpoint identity {expected_checkpoint_id!r}"
            )

        next_values = {
            key: value
            for key, value in values.items()
            if key not in {"state", "wait_reason"}
        }
        next_values.update(
            {
                "revision": expected_revision + 1,
                "state": "WAITING",
                "wait_reason": "RECOVERY",
                "owner_instance_id": None,
                "lease_expires_at": None,
                "lease_generation": observed_lease_generation + 1,
            }
        )
        row = await self.lock_execution_mutation(execution_id)
        if row is None:
            return None
        if self._marked_task_lease(row):
            proof = self._expired_marked_takeover_proof(row)
            if (
                proof is None
                or proof["source_revision"] != expected_revision
                or proof["owner_instance_id"] != observed_owner_instance_id
                or proof["lease_generation"] != observed_lease_generation
                or proof["lease_expires_at"] != observed_lease_expires_at
            ):
                return None
            checkpoint = await self.get_execution_checkpoint(checkpoint_id)
            metadata = dict(getattr(checkpoint, "metadata_json", None) or {})
            fingerprint = metadata.get("r12_recovery_fingerprint")
            if (
                checkpoint is None
                or checkpoint.execution_id != row.id
                or checkpoint.execution_revision != expected_revision + 1
                or not isinstance(fingerprint, str)
                or len(fingerprint) != 64
                or metadata.get("r12_recovery_receipt", {}).get("source_revision")
                != expected_revision
                or metadata.get("r12_recovery_receipt", {}).get("marked_source_lease")
                != proof["source_marker"]
            ):
                return None
            previous_context = dict(row.context_state or {})
            for key in ("_uar_fresh_lease", "_uar_runner_seed", "_uar_runner_claim"):
                previous_context.pop(key, None)
            previous_context["_uar_recovery_source"] = {
                "version": 1,
                "source_lease": proof["source_marker"],
                "source_revision": expected_revision,
                "recovery_fingerprint": fingerprint,
            }
            next_values["context_state"] = previous_context
        elif self._fresh_marker(row.context_state):
            return None
        result = await self.session.execute(
            update(AgentExecutionRecord)
            .where(
                AgentExecutionRecord.id == execution_id,
                AgentExecutionRecord.revision == expected_revision,
                AgentExecutionRecord.state == "RUNNING",
                AgentExecutionRecord.owner_instance_id
                == observed_owner_instance_id,
                AgentExecutionRecord.lease_generation
                == observed_lease_generation,
                AgentExecutionRecord.lease_expires_at
                == observed_lease_expires_at,
                AgentExecutionRecord.lease_expires_at <= takeover_now_utc,
            )
            .values(**next_values)
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_execution(execution_id)

    async def compare_and_set_expired_execution_terminal(
        self,
        execution_id: str,
        expected_revision: int,
        *,
        observed_owner_instance_id: str,
        observed_lease_generation: int,
        observed_lease_expires_at: datetime,
        takeover_now_utc: datetime,
        reason_code: str,
        terminal_context_state: dict | None = None,
    ):
        """Atomically terminalize one exact expired owner as FAILED."""

        observed_owner_instance_id = _require_lease_owner(
            observed_owner_instance_id
        )
        observed_lease_generation = _require_lease_generation(
            observed_lease_generation
        )
        observed_lease_expires_at = _require_lease_utc_datetime(
            observed_lease_expires_at,
            field="observed_lease_expires_at",
        )
        takeover_now_utc = _require_lease_utc_datetime(
            takeover_now_utc,
            field="takeover_now_utc",
        )
        if isinstance(expected_revision, bool) or not isinstance(
            expected_revision,
            int,
        ) or expected_revision < 0:
            raise ValueError("expected_revision must be a non-negative integer")
        if (
            not isinstance(reason_code, str)
            or not reason_code
            or not reason_code.replace("_", "").isalnum()
        ):
            raise ValueError("reason_code must be a non-empty token")

        next_values = {
            "revision": expected_revision + 1,
            "state": "FAILED",
            "wait_reason": None,
            "wait_expires_at": None,
            "owner_instance_id": None,
            "lease_expires_at": None,
            "lease_generation": observed_lease_generation + 1,
            "completed_at": takeover_now_utc,
            "error": (
                "R12_STALE_RECOVERY_UNRECOVERABLE:"
                f"{reason_code}"
            ),
        }
        if terminal_context_state is not None:
            if any(k in terminal_context_state for k in ("_uar_runner_claim", "_uar_runner_seed")):
                self._fresh_conflict("Task runner claim is server-owned.")
            next_values["context_state"] = dict(terminal_context_state)

        row = await self.lock_execution_mutation(execution_id)
        if row is None or self._marked_task_lease(row):
            return None
        result = await self.session.execute(
            update(AgentExecutionRecord)
            .where(
                AgentExecutionRecord.id == execution_id,
                AgentExecutionRecord.revision == expected_revision,
                AgentExecutionRecord.state == "RUNNING",
                AgentExecutionRecord.owner_instance_id
                == observed_owner_instance_id,
                AgentExecutionRecord.lease_generation
                == observed_lease_generation,
                AgentExecutionRecord.lease_expires_at
                == observed_lease_expires_at,
                AgentExecutionRecord.lease_expires_at <= takeover_now_utc,
            )
            .values(**next_values)
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_execution(execution_id)


    async def has_active_execution_lease_fence(
        self,
        execution_id: str,
        *,
        owner_instance_id: str,
        lease_generation: int,
        now_utc: datetime,
        expected_lease_expires_at: datetime | None = None,
    ) -> bool:
        """Validate one active durable execution fence without mutating state.

        R12-F3 may additionally bind the exact F2 activation expiry. Existing
        callers that omit expected_lease_expires_at preserve the R12-C
        owner/generation/unexpired predicate.
        """

        owner_instance_id = _require_lease_owner(owner_instance_id)
        lease_generation = _require_lease_generation(lease_generation)
        now_utc = _require_lease_utc_datetime(now_utc, field="now_utc")
        if expected_lease_expires_at is not None:
            expected_lease_expires_at = _require_lease_utc_datetime(
                expected_lease_expires_at,
                field="expected_lease_expires_at",
            )

        predicates = [
            AgentExecutionRecord.id == execution_id,
            AgentExecutionRecord.state == "RUNNING",
            AgentExecutionRecord.owner_instance_id == owner_instance_id,
            AgentExecutionRecord.lease_generation == lease_generation,
            AgentExecutionRecord.lease_expires_at.is_not(None),
            AgentExecutionRecord.lease_expires_at > now_utc,
        ]
        if expected_lease_expires_at is not None:
            predicates.append(
                AgentExecutionRecord.lease_expires_at
                == expected_lease_expires_at
            )

        result = await self.session.execute(
            select(AgentExecutionRecord.id)
            .where(*predicates)
            .limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def list_waiting_recovery_r6_orphan_observations(
        self, *, limit: int = 16, after_execution_id: str | None = None,
        after_invocation_id: str | None = None,
    ) -> list[dict]:
        """Bounded read-only observations; R12-E/R6 CAS is the ONLY authority."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 32:
            raise ValueError("Orphan observation limit must be 1..32.")
        if (after_execution_id is None) != (after_invocation_id is None):
            raise ValueError("Orphan cursor requires execution and invocation IDs.")
        execution = AgentExecutionRecord
        invocation = CapabilityInvocationRecord
        attempt = CapabilityInvocationAttemptRecord
        pending = AgentCheckpointPendingInvocationRecord
        statement = (
            select(execution, invocation, attempt)
            .join(invocation, invocation.execution_id == execution.id)
            .join(
                pending,
                and_(
                    pending.checkpoint_id == execution.current_checkpoint_id,
                    pending.invocation_id == invocation.invocation_id,
                ),
            )
            .join(
                attempt,
                and_(
                    attempt.invocation_id == invocation.invocation_id,
                    attempt.attempt_number == invocation.attempt,
                ),
            )
            .where(
                execution.state == "WAITING",
                execution.wait_reason == "RECOVERY",
                execution.owner_instance_id.is_(None),
                execution.lease_expires_at.is_(None),
                invocation.state == "RUNNING",
                invocation.remote_outcome_state == "IN_FLIGHT",
                attempt.state == "RUNNING",
            )
        )
        if after_execution_id is not None:
            statement = statement.where(or_(
                execution.id > after_execution_id,
                and_(
                    execution.id == after_execution_id,
                    invocation.invocation_id > after_invocation_id,
                ),
            ))
        result = await self.session.execute(
            statement.order_by(execution.id.asc(), invocation.invocation_id.asc())
            .limit(limit)
        )
        return [
            {
                "execution_id": row.id,
                "invocation_id": r6.invocation_id,
                "expected_invocation_revision": r6.revision,
                "expected_attempt_id": active_attempt.attempt_id,
                "marked_source": (
                    isinstance(row.context_state, dict)
                    and isinstance(row.context_state.get("_uar_recovery_source"), dict)
                ),
            }
            for row, r6, active_attempt in result.all()
        ]

    async def lock_waiting_child_chain(
        self, execution_id, invocation_id, *, owner_user_id, session_id, client_id,
        expected_invocation_revision, expected_attempt_id, expected_leases,
    ):
        """Prove a released remote leaf and each waiting parent under the Task lock."""
        from .capability_invocations import CapabilityInvocationRepository, pending_invocation_snapshot
        from ....runtimes.capability.fingerprint import capability_request_fingerprint

        candidate = await self.get_execution(execution_id)
        if not self._marked_task_lease(candidate):
            self._fresh_conflict("Missing delegated Task.")
        task = await self.lock_task_gc_serialization_fence(candidate.task_id)
        session = await self.get_owned_session(session_id, owner_user_id, for_update=True)
        if session is None or session.status != "ACTIVE":
            self._fresh_conflict("Delegation requires an active Owner session.")
        budget = await self.get_task_budget_for_update(candidate.task_id)
        branch = await self.get_task_branch_for_update(candidate.branch_id)
        if (not owner_user_id or not client_id or not session_id
                or task is None or task.status != "RUNNING" or task.created_by != owner_user_id
                or task.session_id != session_id or budget is None or budget.state != "OPEN"
                or branch is None or branch.resolution_state != "OPEN" or branch.task_id != task.id):
            self._fresh_conflict("Delegated Task is no longer open.")
        repo = CapabilityInvocationRepository(self.session)
        chain = []
        current, pending_id, child_proof = execution_id, invocation_id, None
        visited = set()
        while current not in visited:
            visited.add(current)
            row = await self.lock_execution_mutation(current)
            leaf = current == execution_id
            if (row is None or row.state != "WAITING" or row.task_id != task.id
                    or row.branch_id != branch.branch_id or row.session_id != session_id
                    or row.wait_reason not in (("CONNECTION", "AGENT") if leaf else ("AGENT",))
                    or row.current_checkpoint_id != f"{current}:checkpoint:{row.revision}"):
                self._fresh_conflict("Delegated WAITING checkpoint changed.")
            lease = await self.require_released_task_source(row)
            if (expected_leases.get(current) != lease
                    or self._renewable_branch_head(row, lease) != branch.current_execution_id
                    or (leaf and lease.activation_kind != "CHILD")
                    or (child_proof and (
                        child_proof["parent_fence"] != lease.projection_fence(current)
                        or child_proof["parent_revision"] + 1 != row.revision))):
                self._fresh_conflict("Delegation chain changed.")
            cp = await self.get_execution_checkpoint(row.current_checkpoint_id)
            if (cp is None or cp.execution_id != current or cp.execution_revision != row.revision
                    or cp.task_id != row.task_id or cp.session_id != session_id or cp.branch_id != row.branch_id
                    or cp.wait_reason != row.wait_reason or cp.origin_client_id not in (None, client_id)):
                self._fresh_conflict("Delegation checkpoint scope changed.")
            slots = await self.list_checkpoint_pending_invocations(cp.checkpoint_id)
            matches = [item for item in slots if item.invocation_id == pending_id]
            inv = await repo.lock_invocation_gc_serialization_fence(pending_id)
            if (len(matches) != 1 or inv is None or inv.state != "WAITING"
                    or inv.owner_user_id != owner_user_id or inv.session_id != session_id
                    or inv.execution_id != current or inv.kind != ("TOOL" if leaf else "AGENT")
                    or inv.wait_reason != ("CONNECTION" if leaf else "DEPENDENCY")):
                self._fresh_conflict("Delegated invocation changed.")
            slot = matches[0]
            snapshot = pending_invocation_snapshot(cp.checkpoint_id, slot.ordinal, inv)
            call = await self.get_tool_call(current, inv.tool_call_id)
            result = await self.get_tool_result(current, inv.tool_call_id)
            if (any(getattr(slot, key) != value for key, value in snapshot.items())
                    or call is None or call.invocation_id != pending_id or call.capability_id != inv.capability_id
                    or call.arguments != inv.arguments or result is None or result.commit_state != "PROVISIONAL"
                    or result.invocation_id != pending_id or result.iteration_id != call.iteration_id
                    or result.capability_id != inv.capability_id
                    or capability_request_fingerprint(capability_id=inv.capability_id,
                        capability_version=inv.capability_version, arguments=inv.arguments,
                        target=inv.target_json) != inv.request_fingerprint):
                self._fresh_conflict("Delegated invocation snapshot changed.")
            kind = TaskBudgetReservationKind.TOOL_CALL
            charge = await self.get_task_budget_reservation(
                task.id, kind.value, call.tool_call_id,
                expected_incarnation_generation=lease.task_budget_incarnation_generation,
            )
            fingerprint = task_budget_reservation_fingerprint(kind, call.tool_call_id, {
                "execution_id": current, "tool_call_id": call.tool_call_id,
                "capability_id": call.capability_id, "arguments": call.arguments,
            })
            if charge is None or charge.payload_fingerprint != fingerprint:
                self._fresh_conflict("Delegated Tool charge changed.")
            if leaf:
                attempt = (await self.session.execute(select(CapabilityInvocationAttemptRecord).where(
                    CapabilityInvocationAttemptRecord.invocation_id == invocation_id,
                    CapabilityInvocationAttemptRecord.attempt_number == inv.attempt,
                ).with_for_update())).scalar_one_or_none()
                if (inv.revision != expected_invocation_revision or inv.driver_kind != "REMOTE_CLIENT"
                        or inv.origin_client_id != client_id or inv.remote_outcome_state != "OUTCOME_UNKNOWN"
                        or not inv.connection_id or cp.origin_connection_id != inv.connection_id
                        or attempt is None or attempt.attempt_id != expected_attempt_id or attempt.state != "FAILED"
                        or attempt.connection_id != inv.connection_id or attempt.implementation_id != inv.implementation_id
                        or (attempt.metadata_json or {}).get("r12_orphan_recovery_fingerprint")):
                    self._fresh_conflict("Delegated remote attempt changed.")
                remote = inv
            chain.append((lease, cp.checkpoint_id, snapshot))
            if lease.activation_kind != "CHILD":
                if set(expected_leases) != visited:
                    self._fresh_conflict("Delegated lease chain changed.")
                return remote, chain
            child_proof = row.context_state["_uar_child_admission"]
            current, pending_id = row.parent_execution_id, child_proof["invocation_id"]
        self._fresh_conflict("Delegation cycle.")

    def _stage_child_terminal_proof(self, execution_id, invocation_id, terminal, leases):
        """Only the originating-client probe followed by live grant locks may stage this fact."""
        self._child_terminal_proof = (
            self.session.sync_session.get_transaction(), execution_id, invocation_id, terminal, dict(leases),
        )

    async def cas_waiting_child_terminal(
        self, execution_id, invocation_id, *, prior_chain, terminal, **scope,
    ):
        """Commit the R6 fact only. Agent projections still require a live runner."""
        from .capability_invocations import SqlCapabilityInvocationStore
        from ....runtimes.capability.invocation import transition_invocation
        from ....runtimes.capability.reconciliation import RemoteInvocationReconciliationService
        from ....runtimes.capability.contracts.invocation import RemoteOutcomeState
        from ....runtimes.capability.contracts.reconciliation import (
            RemoteReconciliationResult, RemoteReconciliationStatus,
        )

        proof, self._child_terminal_proof = self._child_terminal_proof, None
        transaction = self.session.sync_session.get_transaction()
        if (transaction is None or proof is None or proof[0] is not transaction
                or proof[1:3] != (execution_id, invocation_id) or proof[3] is not terminal
                or proof[4] != scope["expected_leases"]):
            self._fresh_conflict("Delegated terminal requires a current transaction probe.")
        invocation, confirmed = await self.lock_waiting_child_chain(execution_id, invocation_id, **scope)
        if (prior_chain != confirmed or not isinstance(terminal, RemoteReconciliationResult)
                or terminal.status is not RemoteReconciliationStatus.TERMINAL
                or terminal.ledger_state != "TERMINAL"):
            self._fresh_conflict("Delegation or terminal changed during reconciliation.")
        current = SqlCapabilityInvocationStore._from_record(invocation)
        RemoteInvocationReconciliationService._validate_response_identity(current, terminal)
        if terminal.invocation_id != current.invocation_id:
            self._fresh_conflict("Delegated response invocation changed.")
        target, changes = RemoteInvocationReconciliationService.terminal_changes(current, terminal)
        transition_invocation(current, target, remote_outcome_state=RemoteOutcomeState.TERMINAL_COMMITTED, **changes)
        values = SqlCapabilityInvocationStore._values(current)
        model = CapabilityInvocationRecord
        updated = await self.session.execute(update(model).where(
            model.invocation_id == current.invocation_id, model.revision == current.revision - 1,
            model.state == "WAITING", model.wait_reason == "CONNECTION",
            model.remote_outcome_state == "OUTCOME_UNKNOWN", model.attempt == current.attempt,
            model.request_fingerprint == current.request_fingerprint,
        ).values({key: values[key] for key in (
            "state", "wait_reason", "remote_outcome_state", "output", "error", "revision",
            "updated_at", "completed_at",
        )}))
        if updated.rowcount != 1:
            self._fresh_conflict("Delegated terminal CAS lost.")

    async def list_client_ready_marked_r6_orphan_observations(
        self, *, owner_user_id: str, client_id: str,
        limit: int = 16, after_execution_id: str | None = None,
        after_invocation_id: str | None = None, child_session_id: str | None = None,
        task_id: str | None = None,
    ) -> list[dict]:
        """Read-only bounded client-ready scan; projection authority remains SQL CAS."""
        if not owner_user_id or not client_id:
            raise ValueError("Authenticated Owner and installation are required.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 32:
            raise ValueError("Orphan scan limit must be 1..32.")
        if (after_execution_id is None) != (after_invocation_id is None):
            raise ValueError("Orphan scan cursor must be complete.")
        execution = AgentExecutionRecord
        invocation = CapabilityInvocationRecord
        attempt = CapabilityInvocationAttemptRecord
        pending = AgentCheckpointPendingInvocationRecord
        eligible = execution.wait_reason == "RECOVERY"
        if child_session_id:
            eligible = or_(eligible, and_(
                # A child can have both a pending Agent dependency and an
                # independent Desktop Tool in its current checkpoint.
                execution.wait_reason.in_(("CONNECTION", "AGENT")),
                execution.session_id == child_session_id,
                execution.context_state["_uar_fresh_lease"]["activation_kind"].as_string() == "CHILD",
            ))
        query = (
            select(execution, invocation, attempt)
            .join(invocation, invocation.execution_id == execution.id)
            .join(
                pending, and_(
                    pending.checkpoint_id == execution.current_checkpoint_id,
                    pending.invocation_id == invocation.invocation_id,
                ),
            )
            .join(
                attempt, and_(
                    attempt.invocation_id == invocation.invocation_id,
                    attempt.attempt_number == invocation.attempt,
                ),
            )
            .where(
                execution.state == "WAITING",
                eligible,
                execution.owner_instance_id.is_(None),
                execution.lease_expires_at.is_(None),
                invocation.owner_user_id == owner_user_id,
                invocation.origin_client_id == client_id,
                invocation.state == "WAITING",
                invocation.wait_reason == "CONNECTION",
                invocation.remote_outcome_state == "OUTCOME_UNKNOWN",
                attempt.state == "FAILED",
            )
        )
        if task_id is not None:
            # A delegated root commit cannot schedule unrelated R12 recovery.
            query = query.where(execution.task_id == task_id, execution.wait_reason != "RECOVERY")
        if after_execution_id is not None:
            query = query.where(or_(
                execution.id > after_execution_id,
                and_(execution.id == after_execution_id,
                     invocation.invocation_id > after_invocation_id),
            ))
        rows = (await self.session.execute(
            query.order_by(execution.id, invocation.invocation_id).limit(limit)
        )).all()
        return [{
            "execution_id": row.id,
            "invocation_id": r6.invocation_id,
            "expected_invocation_revision": r6.revision,
            "expected_attempt_id": active.attempt_id,
            **({"waiting_child": True} if row.wait_reason in ("CONNECTION", "AGENT") else {}),
            "receipt_marked": bool(
                isinstance(row.context_state, dict)
                and row.context_state.get("_uar_recovery_source")
                and isinstance(active.metadata_json, dict)
                and active.metadata_json.get("r12_orphan_recovery_fingerprint")
                and (active.error or {}).get("code") == "R12_ORPHANED_GATEWAY"
            ),
        } for row, r6, active in rows]

    async def list_expired_execution_leases(
        self,
        *,
        cutoff_utc: datetime,
        limit: int,
        after_expiry: Optional[datetime] = None,
        after_execution_id: Optional[str] = None,
    ):
        """List a bounded page of expired owned RUNNING lease observations.

        R12-D1 is read-only observation authority only. The returned records are
        snapshots for later revalidation; they are never takeover authority.
        """

        cutoff_utc = _require_lease_utc_datetime(
            cutoff_utc,
            field="cutoff_utc",
        )
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or limit <= 0
            or limit > MAX_EXPIRED_EXECUTION_LEASE_SCAN_LIMIT
        ):
            raise ValueError(
                "limit must be an integer between 1 and "
                f"{MAX_EXPIRED_EXECUTION_LEASE_SCAN_LIMIT}"
            )

        cursor_has_expiry = after_expiry is not None
        cursor_has_id = after_execution_id is not None
        if cursor_has_expiry != cursor_has_id:
            raise ValueError(
                "after_expiry and after_execution_id must be provided together"
            )

        statement = select(AgentExecutionRecord).where(
            AgentExecutionRecord.state == "RUNNING",
            AgentExecutionRecord.owner_instance_id.is_not(None),
            AgentExecutionRecord.lease_expires_at.is_not(None),
            AgentExecutionRecord.lease_expires_at <= cutoff_utc,
        )

        if cursor_has_expiry:
            after_expiry = _require_lease_utc_datetime(
                after_expiry,
                field="after_expiry",
            )
            if (
                not isinstance(after_execution_id, str)
                or not after_execution_id
            ):
                raise ValueError(
                    "after_execution_id must be a non-empty string"
                )
            statement = statement.where(
                or_(
                    AgentExecutionRecord.lease_expires_at > after_expiry,
                    and_(
                        AgentExecutionRecord.lease_expires_at == after_expiry,
                        AgentExecutionRecord.id > after_execution_id,
                    ),
                )
            )

        result = await self.session.execute(
            statement.order_by(
                AgentExecutionRecord.lease_expires_at.asc(),
                AgentExecutionRecord.id.asc(),
            ).limit(limit)
        )
        return list(result.scalars().all())

    async def compare_and_set_fork_activation(
        self,
        execution_id: str,
        *,
        task_id: str,
        branch_id: str,
        base_execution_id: str,
        base_checkpoint_id: str,
        started_at: datetime,
        lease_owner_instance_id: str | None = None,
        lease_seconds: float | None = None,
        principal_fingerprint: str | None = None,
        grant_epoch: int | None = None,
        grant_organization_id: str | None = None,
    ):
        """Specialized R8-F RUNNING@1 -> RUNNING@2 activation CAS.

        Callers may supply an activation timestamp and internal renewable
        owner/duration opt-in. Durable lineage, reservations and admission
        derive the lease; callers cannot rewrite state/lineage/budget/affinity.
        """

        renewable_values = await self._descendant_activation_values(
            execution_id, task_id, branch_id, "FORK", lease_owner_instance_id, lease_seconds, principal_fingerprint, grant_epoch, grant_organization_id)
        result = await self.session.execute(
            update(AgentExecutionRecord)
            .where(
                AgentExecutionRecord.id == execution_id,
                AgentExecutionRecord.revision == 1,
                AgentExecutionRecord.state == "RUNNING",
                AgentExecutionRecord.owner_instance_id.is_(None),
                AgentExecutionRecord.lease_expires_at.is_(None),
                AgentExecutionRecord.current_checkpoint_id.is_(None),
                AgentExecutionRecord.task_id == task_id,
                AgentExecutionRecord.branch_id == branch_id,
                AgentExecutionRecord.base_execution_id == base_execution_id,
                AgentExecutionRecord.base_checkpoint_id == base_checkpoint_id,
                AgentExecutionRecord.retry_of_execution_id.is_(None),
                AgentExecutionRecord.bound_client_id.is_(None),
                AgentExecutionRecord.bound_connection_id.is_(None),
            )
            .values(
                revision=2,
                state="RUNNING",
                started_at=started_at,
                **renewable_values,
            )
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_execution(execution_id)

    async def compare_and_set_aggregate_activation(
        self,
        execution_id: str,
        *,
        task_id: str,
        branch_id: str,
        base_execution_id: str,
        base_checkpoint_id: str | None,
        started_at: datetime,
        lease_owner_instance_id: str | None = None,
        lease_seconds: float | None = None,
        principal_fingerprint: str | None = None,
        grant_epoch: int | None = None,
        grant_organization_id: str | None = None,
    ):
        """Specialized R9-F RUNNING@1 -> RUNNING@2 aggregate activation CAS."""

        renewable_values = await self._descendant_activation_values(
            execution_id, task_id, branch_id, "AGGREGATE", lease_owner_instance_id, lease_seconds, principal_fingerprint, grant_epoch, grant_organization_id)
        result = await self.session.execute(
            update(AgentExecutionRecord)
            .where(
                AgentExecutionRecord.id == execution_id,
                AgentExecutionRecord.revision == 1,
                AgentExecutionRecord.state == "RUNNING",
                AgentExecutionRecord.owner_instance_id.is_(None),
                AgentExecutionRecord.lease_expires_at.is_(None),
                AgentExecutionRecord.current_checkpoint_id.is_(None),
                AgentExecutionRecord.task_id == task_id,
                AgentExecutionRecord.branch_id == branch_id,
                AgentExecutionRecord.base_execution_id == base_execution_id,
                AgentExecutionRecord.base_checkpoint_id == base_checkpoint_id,
                AgentExecutionRecord.retry_of_execution_id.is_(None),
                AgentExecutionRecord.bound_client_id.is_(None),
                AgentExecutionRecord.bound_connection_id.is_(None),
            )
            .values(
                revision=2,
                state="RUNNING",
                started_at=started_at,
                **renewable_values,
            )
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_execution(execution_id)

    async def compare_and_set_retry_activation(
        self,
        execution_id: str,
        *,
        task_id: str,
        branch_id: str,
        source_execution_id: str,
        started_at: datetime,
        lease_owner_instance_id: str | None = None,
        lease_seconds: float | None = None,
        principal_fingerprint: str | None = None,
        grant_epoch: int | None = None,
        grant_organization_id: str | None = None,
    ):
        """Specialized R9-C RUNNING@1 -> RUNNING@2 retry activation CAS."""

        renewable_values = await self._descendant_activation_values(
            execution_id, task_id, branch_id, "RETRY", lease_owner_instance_id, lease_seconds, principal_fingerprint, grant_epoch, grant_organization_id)
        result = await self.session.execute(
            update(AgentExecutionRecord)
            .where(
                AgentExecutionRecord.id == execution_id,
                AgentExecutionRecord.revision == 1,
                AgentExecutionRecord.state == "RUNNING",
                AgentExecutionRecord.owner_instance_id.is_(None),
                AgentExecutionRecord.lease_expires_at.is_(None),
                AgentExecutionRecord.current_checkpoint_id.is_(None),
                AgentExecutionRecord.task_id == task_id,
                AgentExecutionRecord.branch_id == branch_id,
                AgentExecutionRecord.retry_of_execution_id
                == source_execution_id,
                AgentExecutionRecord.bound_client_id.is_(None),
                AgentExecutionRecord.bound_connection_id.is_(None),
            )
            .values(
                revision=2,
                state="RUNNING",
                started_at=started_at,
                **renewable_values,
            )
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_execution(execution_id)

    async def compare_and_set_retry_preactivation_cancel(
        self,
        execution_id: str,
        *,
        task_id: str,
        branch_id: str,
        source_execution_id: str,
        completed_at: datetime,
        error: str = "TASK_CANCELLED_BEFORE_RETRY_ACTIVATION",
    ):
        """Race Task cancellation against R9-C activation on revision 1."""

        result = await self.session.execute(
            update(AgentExecutionRecord)
            .where(
                AgentExecutionRecord.id == execution_id,
                AgentExecutionRecord.revision == 1,
                AgentExecutionRecord.state == "RUNNING",
                AgentExecutionRecord.owner_instance_id.is_(None),
                AgentExecutionRecord.lease_expires_at.is_(None),
                AgentExecutionRecord.current_checkpoint_id.is_(None),
                AgentExecutionRecord.task_id == task_id,
                AgentExecutionRecord.branch_id == branch_id,
                AgentExecutionRecord.retry_of_execution_id
                == source_execution_id,
                AgentExecutionRecord.bound_client_id.is_(None),
                AgentExecutionRecord.bound_connection_id.is_(None),
            )
            .values(
                revision=2,
                state="CANCELLED",
                wait_reason=None,
                wait_expires_at=None,
                error=error,
                completed_at=completed_at,
            )
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_execution(execution_id)

    async def compare_and_set_fork_preactivation_cancel(
        self,
        execution_id: str,
        *,
        task_id: str,
        branch_id: str,
        base_execution_id: str,
        base_checkpoint_id: str,
        completed_at: datetime,
        error: str = "TASK_CANCELLED_BEFORE_FORK_ACTIVATION",
    ):
        """Race Task cancellation against R8-F activation on revision 1."""

        result = await self.session.execute(
            update(AgentExecutionRecord)
            .where(
                AgentExecutionRecord.id == execution_id,
                AgentExecutionRecord.revision == 1,
                AgentExecutionRecord.state == "RUNNING",
                AgentExecutionRecord.owner_instance_id.is_(None),
                AgentExecutionRecord.lease_expires_at.is_(None),
                AgentExecutionRecord.current_checkpoint_id.is_(None),
                AgentExecutionRecord.task_id == task_id,
                AgentExecutionRecord.branch_id == branch_id,
                AgentExecutionRecord.base_execution_id == base_execution_id,
                AgentExecutionRecord.base_checkpoint_id == base_checkpoint_id,
                AgentExecutionRecord.retry_of_execution_id.is_(None),
                AgentExecutionRecord.bound_client_id.is_(None),
                AgentExecutionRecord.bound_connection_id.is_(None),
            )
            .values(
                revision=2,
                state="CANCELLED",
                wait_reason=None,
                wait_expires_at=None,
                error=error,
                completed_at=completed_at,
            )
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_execution(execution_id)

    async def list_waiting_executions_for_client(
        self,
        *,
        owner_user_id: str,
        client_id: str,
    ):
        """Read current normalized WAITING executions owned by one principal/client."""

        # Keep the conversation ORM import local to this R7-H-only query.
        # Importing it at repository module load time registers the sessions
        # table (and its users FK) into shared Base.metadata, breaking isolated
        # legacy/Phase 5.9 model tests that intentionally load only agent tables.
        from ..models.sql.chat_data.session import Session as ChatSessionRecord

        result = await self.session.execute(
            select(AgentExecutionRecord)
            .join(
                ChatSessionRecord,
                ChatSessionRecord.id == AgentExecutionRecord.session_id,
            )
            .where(
                ChatSessionRecord.user_id == owner_user_id,
                AgentExecutionRecord.state == "WAITING",
                AgentExecutionRecord.bound_client_id == client_id,
                AgentExecutionRecord.current_checkpoint_id.is_not(None),
            )
            .order_by(
                AgentExecutionRecord.updated_at.asc(),
                AgentExecutionRecord.id.asc(),
            )
        )
        return list(result.scalars().all())

    async def get_iteration(self, iteration_id: str):
        result = await self.session.execute(
            select(AgentIterationRecord).where(AgentIterationRecord.id == iteration_id)
        )
        return result.scalar_one_or_none()

    async def save_iteration(self, values: Dict[str, Any], *, fresh_lease=None):
        await self._guard_projection_write(values["execution_id"], fresh_lease)
        record = AgentIterationRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def list_iterations(self, execution_id: str):
        result = await self.session.execute(
            select(AgentIterationRecord)
            .where(AgentIterationRecord.execution_id == execution_id)
            .order_by(AgentIterationRecord.iteration.asc())
        )
        return list(result.scalars().all())

    async def save_tool_call(self, values: Dict[str, Any], *, fresh_lease=None):
        row = await self._guard_projection_write(values["execution_id"], fresh_lease)
        iteration = await self.get_iteration(values["iteration_id"])
        if (iteration is None and fresh_lease is not None) or (
            iteration is not None and iteration.execution_id != values["execution_id"]
        ):
            self._fresh_conflict("Tool projection parent does not match execution.")
        if self._marked_task_lease(row):
            from .capability_invocations import CapabilityInvocationRepository
            repository = CapabilityInvocationRepository(self.session)
            invocation_id = values["invocation_id"]
            if not isinstance(invocation_id, str) or not invocation_id.strip():
                self._fresh_conflict("Task ToolCall invocation identity required.")
            if (await repository.lock_invocation_gc_serialization_fence(invocation_id) is not None
                    or await repository.list_agent_tool_call_bindings(invocation_id)):
                self._fresh_conflict("Task ToolCall invocation identity already bound.")
            self._require_task_lease_row(row, row.owner_instance_id, row.lease_generation)
        record = AgentToolCallRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def _require_task_tool_result_parent(self, values):
        call = await self.get_tool_call(values["execution_id"], values["tool_call_id"])
        if call is None or any(values.get(k) != getattr(call, k) for k in (
                "execution_id", "iteration_id", "tool_call_id", "invocation_id", "capability_id")):
            self._fresh_conflict("Task result does not match its durable ToolCall.")

    async def _require_task_tool_result_outcome(self, row, values):
        from .capability_invocations import CapabilityInvocationRepository, terminal_tool_projection
        from ....runtimes.capability.contracts.invocation import TERMINAL_INVOCATION_STATES

        repository = CapabilityInvocationRepository(self.session)
        invocation = await repository.lock_invocation_gc_serialization_fence(values["invocation_id"])
        bindings = await repository.list_agent_tool_call_bindings(values["invocation_id"])
        identity = ("execution_id", "tool_call_id", "capability_id")
        if len(bindings) != 1 or any(values.get(k) != getattr(bindings[0], k) for k in identity):
            self._fresh_conflict("Task result invocation binding is ambiguous.")
        metadata = values.get("extra_metadata") or {}
        committed = values.get("commit_state", "PROVISIONAL") == "COMMITTED"
        if invocation is None:
            if committed and (metadata.get("r7_commit_authority") != "AGENT_PRE_DISPATCH"
                    or values.get("success", True) is not False or values.get("output") is not None
                    or not values.get("error_code")):
                self._fresh_conflict("Absent invocation cannot prove committed Task outcome.")
        else:
            await self.session.refresh(invocation)
            if any(values.get(k) != getattr(invocation, k) for k in identity):
                self._fresh_conflict("Task result does not match R6 invocation identity.")
            if committed:
                if (invocation.state not in TERMINAL_INVOCATION_STATES
                        or invocation.remote_outcome_state not in (None, "TERMINAL_COMMITTED")):
                    self._fresh_conflict("Task result requires terminal R6 outcome.")
                expected = terminal_tool_projection(values, invocation)
                if any(values.get(k, False if k == "retryable" else None) != expected[k]
                       for k in ("success", "output", "error_code", "error_message", "retryable", "extra_metadata")):
                    self._fresh_conflict("Task result differs from canonical R6 outcome.")
        self._require_task_lease_row(row, row.owner_instance_id, row.lease_generation)

    async def save_tool_result(self, values: Dict[str, Any], *, fresh_lease=None):
        row = await self._guard_projection_write(values["execution_id"], fresh_lease)
        iteration = await self.get_iteration(values["iteration_id"])
        if (iteration is None and fresh_lease is not None) or (
            iteration is not None and iteration.execution_id != values["execution_id"]
        ):
            self._fresh_conflict("Tool projection parent does not match execution.")
        if self._marked_task_lease(row):
            await self._require_task_tool_result_parent(values)
            await self._require_task_tool_result_outcome(row, values)
        record = AgentToolResultRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def list_tool_calls(self, execution_id: str, iteration_id: str | None = None):
        query = select(AgentToolCallRecord).where(AgentToolCallRecord.execution_id == execution_id)
        if iteration_id is not None:
            query = query.where(AgentToolCallRecord.iteration_id == iteration_id)
        query = query.order_by(AgentToolCallRecord.created_at.asc())
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_tool_result(self, execution_id: str, tool_call_id: str):
        result = await self.session.execute(
            select(AgentToolResultRecord).where(
                AgentToolResultRecord.execution_id == execution_id,
                AgentToolResultRecord.tool_call_id == tool_call_id
            )
        )
        return result.scalar_one_or_none()

    async def update_tool_result(
        self,
        execution_id: str,
        tool_call_id: str,
        values: Dict[str, Any],
        *, fresh_lease=None,
    ):
        record = await self.get_tool_result(execution_id, tool_call_id)
        if record is None:
            return None
        row = await self._guard_projection_write(record.execution_id, fresh_lease)
        if any(k in values and values[k] != getattr(record, k) for k in ("id", "execution_id", "iteration_id", "invocation_id", "tool_call_id", "capability_id")):
            self._fresh_conflict("Projection identity is immutable.")
        if self._marked_task_lease(row):
            await self._require_task_tool_result_parent({k: getattr(record, k) for k in (
                "execution_id", "iteration_id", "tool_call_id", "invocation_id", "capability_id")})
            if record.commit_state == "COMMITTED" and any(
                    value != getattr(record, k, None) for k, value in values.items()):
                self._fresh_conflict("Committed Task result is immutable.")
            candidate = {k: getattr(record, k) for k in (
                "execution_id", "iteration_id", "tool_call_id", "invocation_id", "capability_id",
                "success", "output", "error_code", "error_message", "retryable", "commit_state", "extra_metadata")}
            candidate.update(values)
            await self._require_task_tool_result_outcome(row, candidate)
        for key, value in values.items():
            setattr(record, key, value)
        await self.session.flush()
        return record

    async def get_tool_call(self, execution_id: str, tool_call_id: str):
        result = await self.session.execute(
            select(AgentToolCallRecord).where(
                AgentToolCallRecord.execution_id == execution_id,
                AgentToolCallRecord.tool_call_id == tool_call_id
            )
        )
        return result.scalar_one_or_none()

    async def update_iteration(self, iteration_id: str, values: Dict[str, Any], *, fresh_lease=None):
        record = await self.get_iteration(iteration_id)
        if record is None:
            return None
        row = await self._guard_projection_write(record.execution_id, fresh_lease)
        if any(k in values and values[k] != getattr(record, k) for k in ("id", "execution_id", "iteration")):
            self._fresh_conflict("Projection identity is immutable.")
        if (self._marked_task_lease(row) and record.inference_request_id is not None
                and "inference_request_id" in values
                and values["inference_request_id"] != record.inference_request_id):
            self._fresh_conflict("Task inference request identity is immutable.")
        for key, value in values.items():
            setattr(record, key, value)
        await self.session.flush()
        return record

    async def get_tool_call_by_id(self, tool_call_id: str):
        return await self.session.get(AgentToolCallRecord, tool_call_id)

    async def update_tool_call(self, tool_call_id: str, values: Dict[str, Any], *, fresh_lease=None):
        record = await self.get_tool_call_by_id(tool_call_id)
        if record is None:
            return None
        row = await self._guard_projection_write(record.execution_id, fresh_lease)
        if any(k in values and values[k] != getattr(record, k) for k in ("id", "execution_id", "iteration_id", "invocation_id", "tool_call_id", "capability_id")):
            self._fresh_conflict("Projection identity is immutable.")
        if (self._marked_task_lease(row) and "arguments" in values
                and values["arguments"] != record.arguments):
            self._fresh_conflict("Task ToolCall arguments are immutable.")
        for key, value in values.items():
            setattr(record, key, value)
        await self.session.flush()
        return record

    async def update_execution(self, execution_id: str, values: Dict[str, Any], *, fresh_lease=None):
        record = await self._guard_projection_write(execution_id, fresh_lease)
        if record is None:
            return None
        if fresh_lease is None and self._fresh_marker(values.get("context_state")):
            self._fresh_conflict("Fresh provenance is server-owned.")
        if "context_state" in values:
            incoming = values["context_state"]
            current = record.context_state or {}
            for key in ("_uar_runner_claim", "_uar_runner_seed"):
                if ((key in (incoming or {})) != (key in current)
                        or (incoming or {}).get(key) != current.get(key)):
                    self._fresh_conflict("Task runner authority cannot be replaced.")
        if fresh_lease is not None:
            if set(values) - {"context_state", "transcript", "inference_request", "inference_response"}:
                self._fresh_conflict("Fresh checkpoint cannot change lifecycle authority.")
            if "context_state" in values and (
                not self._fresh_marker(values["context_state"])
                or values["context_state"]["_uar_fresh_lease"] != record.context_state["_uar_fresh_lease"]
            ):
                self._fresh_conflict("Fresh provenance cannot be replaced.")
            if ("context_state" in values and self._marked_task_lease(record)
                    and values["context_state"].get("continuation") != record.context_state.get("continuation")):
                self._fresh_conflict("Legacy continuation projection is read-only.")
        if self._marked_task_lease(record) and ("inference_response" in values or "transcript" in values):
            self._require_task_publication_proof(record, "checkpoint", values)
        for key, value in values.items():
            setattr(record, key, value)
        await self.session.flush()
        return record

    async def update_task(self, task_id: str, values: Dict[str, Any]):
        record = await self.get_task(task_id)
        if record is None:
            return None
        for key, value in values.items():
            setattr(record, key, value)
        await self.session.flush()
        return record

    async def compare_and_set_execution(
        self,
        execution_id: str,
        expected_revision: int,
        values: Dict[str, Any],
        *, fresh_lease=None,
    ):
        """Atomically mutate one execution when its revision still matches."""
        row = await self._guard_execution_write(execution_id, fresh_lease)
        if fresh_lease is None and self._fresh_marker(values.get("context_state")):
            self._fresh_conflict("Fresh provenance is server-owned.")
        if isinstance(values.get("context_state"), Mapping) and any(k in values["context_state"] for k in ("_uar_runner_claim", "_uar_runner_seed")):
            self._fresh_conflict("Task runner claim is server-owned.")
        if fresh_lease is not None:
            allowed = {"state", "wait_reason", "wait_expires_at", "result", "error",
                       "completed_at", "remaining_active_budget_seconds", "owner_instance_id",
                       "lease_expires_at", "current_checkpoint_id", "bound_connection_id", "bound_client_id"}
            if (set(values) - allowed or values.get("state") not in {
                "COMPLETED", "FAILED", "CANCELLED", "TIMEOUT", "WAITING"
            } or values.get("owner_instance_id") is not None
                or values.get("lease_expires_at") is not None):
                self._fresh_conflict("Fresh lifecycle mutation has invalid fields.")
            if values["state"] == "WAITING":
                checkpoint = await self.get_execution_checkpoint(values.get("current_checkpoint_id"))
                if (checkpoint is None or checkpoint.execution_id != execution_id
                        or checkpoint.execution_revision != expected_revision + 1
                        or checkpoint.wait_reason != values.get("wait_reason")):
                    self._fresh_conflict("Fresh WAITING requires staged normalized checkpoint.")
            elif "current_checkpoint_id" in values or values.get("wait_reason") is not None:
                self._fresh_conflict("Fresh terminal transition cannot install a wait.")
            values = {**values, "owner_instance_id": None, "lease_expires_at": None}
        return await self._compare_and_set_execution(execution_id, expected_revision, values)

    async def _compare_and_set_execution(self, execution_id, expected_revision, values):
        next_values = dict(values)
        next_values["revision"] = expected_revision + 1
        result = await self.session.execute(
            update(AgentExecutionRecord)
            .where(
                AgentExecutionRecord.id == execution_id,
                AgentExecutionRecord.revision == expected_revision,
            )
            .values(**next_values)
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_execution(execution_id)

    async def compare_and_set_waiting_execution(
        self,
        execution_id: str,
        expected_revision: int,
        expected_checkpoint_id: str,
        expected_wait_reason: str,
        values: Dict[str, Any],
    ):
        """CAS one normalized WAITING execution using the full R7 fence."""

        row = await self.lock_execution_mutation(execution_id)
        if row is None or self._fresh_marker(row.context_state):
            # Renewable continuation must use a dedicated claim/handoff;
            # never silently convert it to an unowned R7 RUNNING attempt.
            return None
        if self._fresh_marker(values.get("context_state")):
            self._fresh_conflict("Fresh provenance is server-owned.")
        if isinstance(values.get("context_state"), Mapping) and any(k in values["context_state"] for k in ("_uar_runner_claim", "_uar_runner_seed")):
            self._fresh_conflict("Task runner claim is server-owned.")
        return await self._compare_and_set_waiting_execution(
            execution_id, expected_revision, expected_checkpoint_id, expected_wait_reason, values)

    async def _compare_and_set_waiting_execution(self, execution_id, expected_revision,
                                                expected_checkpoint_id, expected_wait_reason, values):
        next_values = dict(values)
        next_values["revision"] = expected_revision + 1
        result = await self.session.execute(
            update(AgentExecutionRecord)
            .where(
                AgentExecutionRecord.id == execution_id,
                AgentExecutionRecord.revision == expected_revision,
                AgentExecutionRecord.state == "WAITING",
                AgentExecutionRecord.current_checkpoint_id
                == expected_checkpoint_id,
                AgentExecutionRecord.wait_reason == expected_wait_reason,
            )
            .values(**next_values)
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_execution(execution_id)

    async def get_transcript_chunk(self, chunk_id: str):
        result = await self.session.execute(
            select(AgentTranscriptChunkRecord).where(
                AgentTranscriptChunkRecord.chunk_id == chunk_id
            )
        )
        return result.scalar_one_or_none()

    async def save_transcript_chunk(self, values: Dict[str, Any]):
        payload = canonical_transcript_messages(
            list(values.get("payload") or [])
        )
        expected_chunk_id = transcript_chunk_id(payload)
        chunk_id = str(values.get("chunk_id") or "")
        if chunk_id != expected_chunk_id:
            raise ValueError("Transcript chunk identity does not match payload.")

        expected_count = len(payload)
        expected_bytes = len(canonical_json_bytes(payload))
        if int(values.get("message_count", -1)) != expected_count:
            raise ValueError("Transcript chunk message_count mismatch.")
        if int(values.get("canonical_bytes", -1)) != expected_bytes:
            raise ValueError("Transcript chunk canonical_bytes mismatch.")

        await self._insert_immutable_do_nothing(
            AgentTranscriptChunkRecord,
            {
                "chunk_id": chunk_id,
                "payload": payload,
                "message_count": expected_count,
                "canonical_bytes": expected_bytes,
            },
            conflict_columns=("chunk_id",),
        )
        existing = await self.get_transcript_chunk(chunk_id)
        if existing is None:
            raise ValueError(
                "Transcript chunk insert did not produce a readable row."
            )
        if (
            list(existing.payload) != payload
            or int(existing.message_count) != expected_count
            or int(existing.canonical_bytes) != expected_bytes
        ):
            raise ValueError(
                "Transcript chunk identity is already bound to "
                "different immutable content."
            )
        return existing

    async def get_transcript_payload_node(self, payload_root_ref: str):
        result = await self.session.execute(
            select(AgentTranscriptPayloadNodeRecord).where(
                AgentTranscriptPayloadNodeRecord.payload_root_ref
                == payload_root_ref
            )
        )
        return result.scalar_one_or_none()

    async def save_transcript_payload_node(self, values: Dict[str, Any]):
        chunk_id = str(values.get("chunk_id") or "")
        chunk = await self.get_transcript_chunk(chunk_id)
        if chunk is None:
            raise ValueError("Transcript payload node references missing chunk.")

        parent_ref = values.get("parent_payload_root_ref")
        parent = None
        parent_count = 0
        if parent_ref is not None:
            parent_ref = str(parent_ref)
            parent = await self.get_transcript_payload_node(parent_ref)
            if parent is None:
                raise ValueError(
                    "Transcript payload node references missing parent root."
                )
            parent_count = int(parent.logical_message_count)

        expected_count = parent_count + int(chunk.message_count)
        logical_count = int(values.get("logical_message_count", -1))
        if logical_count != expected_count:
            raise ValueError(
                "Transcript payload root logical_message_count mismatch."
            )

        expected_ref = transcript_payload_root_ref(
            parent_payload_root_ref=parent_ref,
            chunk_id=chunk_id,
            logical_message_count=logical_count,
        )
        payload_root_ref = str(values.get("payload_root_ref") or "")
        if payload_root_ref != expected_ref:
            raise ValueError("Transcript payload root identity mismatch.")

        await self._insert_immutable_do_nothing(
            AgentTranscriptPayloadNodeRecord,
            {
                "payload_root_ref": payload_root_ref,
                "parent_payload_root_ref": parent_ref,
                "chunk_id": chunk_id,
                "logical_message_count": logical_count,
            },
            conflict_columns=("payload_root_ref",),
        )
        existing = await self.get_transcript_payload_node(payload_root_ref)
        if existing is None:
            raise ValueError(
                "Transcript payload-root insert did not produce a readable row."
            )
        if (
            existing.parent_payload_root_ref != parent_ref
            or existing.chunk_id != chunk_id
            or int(existing.logical_message_count) != logical_count
        ):
            raise ValueError(
                "Transcript payload root is already bound to "
                "different immutable content."
            )
        return existing

    async def _materialize_transcript_payload_root(
        self,
        payload_root_ref: str,
    ) -> list[dict[str, Any]]:
        chain = []
        seen: set[str] = set()
        current_ref: str | None = payload_root_ref

        while current_ref is not None:
            if current_ref in seen:
                raise ValueError("Transcript payload-root ancestry cycle detected.")
            seen.add(current_ref)

            node = await self.get_transcript_payload_node(current_ref)
            if node is None:
                raise ValueError("Missing transcript payload-root node.")

            chunk = await self.get_transcript_chunk(node.chunk_id)
            if chunk is None:
                raise ValueError("Transcript payload-root references missing chunk.")

            payload = list(chunk.payload)
            if transcript_chunk_id(payload) != chunk.chunk_id:
                raise ValueError("Transcript chunk content is corrupt.")
            if int(chunk.message_count) != len(payload):
                raise ValueError("Transcript chunk message_count is corrupt.")
            if int(chunk.canonical_bytes) != len(canonical_json_bytes(payload)):
                raise ValueError("Transcript chunk canonical_bytes is corrupt.")

            expected_ref = transcript_payload_root_ref(
                parent_payload_root_ref=node.parent_payload_root_ref,
                chunk_id=node.chunk_id,
                logical_message_count=int(node.logical_message_count),
            )
            if expected_ref != node.payload_root_ref:
                raise ValueError("Transcript payload-root identity is corrupt.")

            chain.append((node, payload))
            current_ref = node.parent_payload_root_ref

        materialized: list[dict[str, Any]] = []
        for node, payload in reversed(chain):
            materialized.extend(payload)
            if int(node.logical_message_count) != len(materialized):
                raise ValueError(
                    "Transcript payload-root logical_message_count is corrupt."
                )
        return materialized

    async def _materialize_transcript_representation(
        self,
        transcript_ref: str,
        transcript_version: int,
        *,
        seen: set[tuple[str, int]] | None = None,
    ) -> list[dict[str, Any]]:
        identity = (transcript_ref, transcript_version)
        active = set() if seen is None else seen
        if identity in active:
            raise ValueError("Transcript representation ancestry cycle detected.")
        active.add(identity)
        try:
            record = await self.get_transcript_representation(
                transcript_ref,
                transcript_version,
            )
            if record is None:
                raise ValueError("Missing transcript representation.")

            kind = str(record.kind).upper()
            version = int(record.transcript_version)
            depth = int(record.delta_depth)
            parent_ref = record.parent_transcript_ref
            parent_version = record.parent_transcript_version

            if kind == "DELTA" and depth > HARD_MAX_DELTA_DEPTH:
                raise ValueError(
                    "Stored DELTA representation depth exceeds R11-B safety envelope."
                )

            expected_ref = transcript_representation_ref(
                transcript_version=version,
                kind=kind,
                parent_transcript_ref=parent_ref,
                parent_transcript_version=parent_version,
                delta_depth=depth,
                logical_message_count=int(record.logical_message_count),
                logical_transcript_fingerprint=(
                    record.logical_transcript_fingerprint
                ),
                payload_root_ref=record.payload_root_ref,
            )
            if expected_ref != record.transcript_ref:
                raise ValueError("Transcript representation identity is corrupt.")

            payload = await self._materialize_transcript_payload_root(
                record.payload_root_ref
            )
            if kind == "FULL":
                if (
                    version != 0
                    or depth != 0
                    or parent_ref is not None
                    or parent_version is not None
                ):
                    raise ValueError("Stored FULL representation shape is invalid.")
                materialized = payload
            elif kind == "DELTA":
                if (
                    parent_ref is None
                    or parent_version is None
                    or not 1 <= depth <= HARD_MAX_DELTA_DEPTH
                ):
                    raise ValueError("Stored DELTA representation shape is invalid.")
                parent = await self.get_transcript_representation(
                    parent_ref,
                    int(parent_version),
                )
                if parent is None:
                    raise ValueError(
                        "Stored DELTA representation parent is missing."
                    )
                if version != int(parent.transcript_version) + 1:
                    raise ValueError(
                        "Stored DELTA representation version ancestry is invalid."
                    )
                if depth != int(parent.delta_depth) + 1:
                    raise ValueError(
                        "Stored DELTA representation depth ancestry is invalid."
                    )
                if not payload:
                    raise ValueError("Stored DELTA representation suffix is empty.")
                parent_messages = await self._materialize_transcript_representation(
                    parent_ref,
                    int(parent_version),
                    seen=active,
                )
                materialized = parent_messages + payload
            else:
                raise ValueError("Stored transcript representation kind is invalid.")

            if int(record.logical_message_count) != len(materialized):
                raise ValueError(
                    "Transcript representation logical_message_count is corrupt."
                )
            if (
                logical_transcript_fingerprint(materialized)
                != record.logical_transcript_fingerprint
            ):
                raise ValueError(
                    "Transcript representation logical fingerprint is corrupt."
                )
            return materialized
        finally:
            active.remove(identity)

    async def get_transcript_representation(
        self,
        transcript_ref: str,
        transcript_version: int,
    ):
        result = await self.session.execute(
            select(AgentTranscriptRepresentationRecord).where(
                AgentTranscriptRepresentationRecord.transcript_ref
                == transcript_ref,
                AgentTranscriptRepresentationRecord.transcript_version
                == transcript_version,
            )
        )
        return result.scalar_one_or_none()

    async def list_transcript_representation_versions(
        self,
        transcript_ref: str,
    ) -> tuple[int, ...]:
        result = await self.session.execute(
            select(AgentTranscriptRepresentationRecord.transcript_version)
            .where(
                AgentTranscriptRepresentationRecord.transcript_ref
                == transcript_ref
            )
            .order_by(
                AgentTranscriptRepresentationRecord.transcript_version.asc()
            )
        )
        return tuple(int(item) for item in result.scalars().all())

    async def materialize_transcript_payload_root(
        self,
        payload_root_ref: str,
    ) -> list[dict[str, Any]]:
        return await self._materialize_transcript_payload_root(payload_root_ref)

    async def materialize_transcript_representation(
        self,
        transcript_ref: str,
        transcript_version: int,
    ) -> list[dict[str, Any]]:
        return await self._materialize_transcript_representation(
            transcript_ref,
            transcript_version,
        )

    async def save_transcript_representation(self, values: Dict[str, Any]):
        kind = str(values.get("kind") or "").upper()
        version = int(values.get("transcript_version", -1))
        delta_depth = int(values.get("delta_depth", -1))
        logical_count = int(values.get("logical_message_count", -1))
        logical_fingerprint = str(
            values.get("logical_transcript_fingerprint") or ""
        )
        payload_root_ref = str(values.get("payload_root_ref") or "")
        parent_ref = values.get("parent_transcript_ref")
        parent_version = values.get("parent_transcript_version")

        if len(logical_fingerprint) != 64:
            raise ValueError(
                "Transcript logical fingerprint must be a SHA-256 hex digest."
            )
        try:
            int(logical_fingerprint, 16)
        except ValueError as exc:
            raise ValueError(
                "Transcript logical fingerprint must be hexadecimal."
            ) from exc

        payload_root = await self.get_transcript_payload_node(payload_root_ref)
        if payload_root is None:
            raise ValueError(
                "Transcript representation references missing payload root."
            )

        parent = None
        if kind == "FULL":
            if (
                version != 0
                or delta_depth != 0
                or parent_ref is not None
                or parent_version is not None
            ):
                raise ValueError("Invalid FULL transcript representation shape.")
            if int(payload_root.logical_message_count) != logical_count:
                raise ValueError(
                    "FULL payload root must materialize the full logical count."
                )
            materialized = await self._materialize_transcript_payload_root(
                payload_root_ref
            )
        elif kind == "DELTA":
            if parent_ref is None or parent_version is None:
                raise ValueError(
                    "DELTA transcript representation requires exact parent pair."
                )
            parent_ref = str(parent_ref)
            parent_version = int(parent_version)
            parent = await self.get_transcript_representation(
                parent_ref,
                parent_version,
            )
            if parent is None:
                raise ValueError(
                    "DELTA transcript representation references missing parent."
                )
            if version != int(parent.transcript_version) + 1:
                raise ValueError("DELTA transcript_version must be parent + 1.")
            if delta_depth != int(parent.delta_depth) + 1:
                raise ValueError("DELTA depth must be parent depth + 1.")
            if not 1 <= delta_depth <= HARD_MAX_DELTA_DEPTH:
                raise ValueError("DELTA depth exceeds R11-B safety envelope.")
            suffix_count = logical_count - int(parent.logical_message_count)
            if suffix_count <= 0:
                raise ValueError("DELTA must append at least one message.")
            if int(payload_root.logical_message_count) != suffix_count:
                raise ValueError(
                    "DELTA payload root must contain only the append suffix."
                )
            parent_messages = await self._materialize_transcript_representation(
                parent_ref,
                parent_version,
            )
            suffix_messages = await self._materialize_transcript_payload_root(
                payload_root_ref
            )
            materialized = parent_messages + suffix_messages
        else:
            raise ValueError("Transcript representation kind must be FULL or DELTA.")

        if len(materialized) != logical_count:
            raise ValueError(
                "Transcript representation materialized message count mismatch."
            )
        if logical_transcript_fingerprint(materialized) != logical_fingerprint:
            raise ValueError(
                "Transcript representation logical fingerprint mismatch."
            )

        expected_ref = transcript_representation_ref(
            transcript_version=version,
            kind=kind,
            parent_transcript_ref=parent_ref,
            parent_transcript_version=parent_version,
            delta_depth=delta_depth,
            logical_message_count=logical_count,
            logical_transcript_fingerprint=logical_fingerprint,
            payload_root_ref=payload_root_ref,
        )
        transcript_ref = str(values.get("transcript_ref") or "")
        if transcript_ref != expected_ref:
            raise ValueError("Transcript representation identity mismatch.")

        await self._insert_immutable_do_nothing(
            AgentTranscriptRepresentationRecord,
            {
                "transcript_ref": transcript_ref,
                "transcript_version": version,
                "kind": kind,
                "parent_transcript_ref": parent_ref,
                "parent_transcript_version": parent_version,
                "delta_depth": delta_depth,
                "logical_message_count": logical_count,
                "logical_transcript_fingerprint": logical_fingerprint,
                "payload_root_ref": payload_root_ref,
            },
            conflict_columns=("transcript_ref", "transcript_version"),
        )
        existing = await self.get_transcript_representation(
            transcript_ref,
            version,
        )
        if existing is None:
            raise ValueError(
                "Transcript representation insert did not produce a readable row."
            )
        immutable_values = (
            ("kind", kind),
            ("parent_transcript_ref", parent_ref),
            ("parent_transcript_version", parent_version),
            ("delta_depth", delta_depth),
            ("logical_message_count", logical_count),
            ("logical_transcript_fingerprint", logical_fingerprint),
            ("payload_root_ref", payload_root_ref),
        )
        for field_name, expected in immutable_values:
            if getattr(existing, field_name) != expected:
                raise ValueError(
                    "Transcript representation identity is already bound "
                    "to different immutable content."
                )
        await self._materialize_transcript_representation(
            transcript_ref,
            version,
        )
        return existing

    async def _guard_checkpoint_write(self, execution_id, fresh_lease):
        if fresh_lease is None and execution_id in self._expired_task_recovery_proofs:
            row = await self.lock_execution_mutation(execution_id)
            if self._expired_marked_takeover_proof(row) is None:
                self._fresh_conflict("Expired Task recovery transaction lost its proof.")
            return row
        return await self._guard_projection_write(execution_id, fresh_lease)

    async def save_execution_checkpoint(self, values: Dict[str, Any], *, fresh_lease=None):
        row = await self._guard_checkpoint_write(values["execution_id"], fresh_lease)
        if self._marked_task_lease(row) and (
            values.get("task_id") != row.task_id or values.get("branch_id") != row.branch_id
            or values.get("session_id") != row.session_id
            or values.get("execution_revision") != row.revision + 1
            or values.get("parent_checkpoint_id") != row.current_checkpoint_id
            or values.get("transcript_ref") is None or values.get("transcript_version") is None
            or values.get("transcript_snapshot") is not None or values.get("legacy_source_key") is not None
        ):
            self._fresh_conflict("Task checkpoint identity does not match lease scope.")
        if self._marked_task_lease(row):
            await self.materialize_transcript_representation(values["transcript_ref"], values["transcript_version"])
        record = AgentExecutionCheckpointRecord(**values)
        self.session.add(record)
        await self.session.flush()
        if self._marked_task_lease(row):
            self._staged_task_checkpoints[record.checkpoint_id] = self.session.sync_session.get_transaction()
        return record

    async def get_execution_checkpoint(self, checkpoint_id: str):
        result = await self.session.execute(
            select(AgentExecutionCheckpointRecord).where(
                AgentExecutionCheckpointRecord.checkpoint_id == checkpoint_id
            )
        )
        return result.scalar_one_or_none()

    async def list_execution_checkpoints(self, execution_id: str):
        result = await self.session.execute(
            select(AgentExecutionCheckpointRecord)
            .where(AgentExecutionCheckpointRecord.execution_id == execution_id)
            .order_by(AgentExecutionCheckpointRecord.created_at.asc())
        )
        return list(result.scalars().all())

    async def list_legacy_inline_checkpoint_backfill_candidates(
        self,
        *,
        limit: int | None = None,
        after_created_at=None,
        after_checkpoint_id: str | None = None,
    ):
        statement = select(AgentExecutionCheckpointRecord).where(
            AgentExecutionCheckpointRecord.transcript_snapshot.is_not(None),
            AgentExecutionCheckpointRecord.transcript_ref.is_(None),
            AgentExecutionCheckpointRecord.transcript_version.is_(None),
        )
        if after_created_at is not None and after_checkpoint_id is not None:
            statement = statement.where(
                or_(
                    AgentExecutionCheckpointRecord.created_at > after_created_at,
                    and_(
                        AgentExecutionCheckpointRecord.created_at
                        == after_created_at,
                        AgentExecutionCheckpointRecord.checkpoint_id
                        > after_checkpoint_id,
                    ),
                )
            )
        statement = statement.order_by(
            AgentExecutionCheckpointRecord.created_at.asc(),
            AgentExecutionCheckpointRecord.checkpoint_id.asc(),
        )
        if limit is not None:
            statement = statement.limit(limit)
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def has_legacy_inline_checkpoints(self) -> bool:
        result = await self.session.execute(
            select(AgentExecutionCheckpointRecord.checkpoint_id)
            .where(
                AgentExecutionCheckpointRecord.transcript_snapshot.is_not(None),
                AgentExecutionCheckpointRecord.transcript_ref.is_(None),
                AgentExecutionCheckpointRecord.transcript_version.is_(None),
            )
            .limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def list_ref_backed_checkpoint_validation_candidates(
        self,
        *,
        limit: int | None = None,
        after_created_at=None,
        after_checkpoint_id: str | None = None,
    ):
        statement = select(AgentExecutionCheckpointRecord).where(
            AgentExecutionCheckpointRecord.transcript_ref.is_not(None),
            AgentExecutionCheckpointRecord.transcript_version.is_not(None),
        )
        if after_created_at is not None and after_checkpoint_id is not None:
            statement = statement.where(
                or_(
                    AgentExecutionCheckpointRecord.created_at > after_created_at,
                    and_(
                        AgentExecutionCheckpointRecord.created_at
                        == after_created_at,
                        AgentExecutionCheckpointRecord.checkpoint_id
                        > after_checkpoint_id,
                    ),
                )
            )
        statement = statement.order_by(
            AgentExecutionCheckpointRecord.created_at.asc(),
            AgentExecutionCheckpointRecord.checkpoint_id.asc(),
        )
        if limit is not None:
            statement = statement.limit(limit)
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def bind_checkpoint_transcript_representation_if_legacy(
        self,
        checkpoint_id: str,
        *,
        transcript_ref: str,
        transcript_version: int,
    ):
        checkpoint = await self.get_execution_checkpoint(checkpoint_id)
        if checkpoint is not None and checkpoint.transcript_ref is None:
            row = await self.lock_execution_mutation(checkpoint.execution_id)
            if self._marked_task_lease(row):
                self._fresh_conflict("Marked Task checkpoint cannot use legacy transcript binding.")
        result = await self.session.execute(
            update(AgentExecutionCheckpointRecord)
            .where(
                AgentExecutionCheckpointRecord.checkpoint_id == checkpoint_id,
                AgentExecutionCheckpointRecord.transcript_snapshot.is_not(None),
                AgentExecutionCheckpointRecord.transcript_ref.is_(None),
                AgentExecutionCheckpointRecord.transcript_version.is_(None),
            )
            .values(
                transcript_ref=transcript_ref,
                transcript_version=transcript_version,
            )
        )
        await self.session.flush()
        if result.rowcount != 1:
            return None
        return await self.get_execution_checkpoint(checkpoint_id)

    async def _guard_pending_snapshot(self, values, fresh_lease):
        from .capability_invocations import CapabilityInvocationRepository, pending_invocation_snapshot

        checkpoint = await self.get_execution_checkpoint(values["checkpoint_id"])
        if checkpoint is None:
            if fresh_lease is not None:
                self._fresh_conflict("Pending snapshot checkpoint is missing.")
            return
        row = await self._guard_checkpoint_write(checkpoint.execution_id, fresh_lease)
        if not self._marked_task_lease(row):
            return
        if (checkpoint.execution_revision != row.revision + 1
                or checkpoint.parent_checkpoint_id != row.current_checkpoint_id
                or checkpoint.task_id != row.task_id or checkpoint.branch_id != row.branch_id
                or checkpoint.session_id != row.session_id
                or self._staged_task_checkpoints.get(checkpoint.checkpoint_id) is not self.session.sync_session.get_transaction()):
            self._fresh_conflict("Task pending snapshot is not staged in this transaction.")
        repository = CapabilityInvocationRepository(self.session)
        invocation = await repository.lock_invocation_gc_serialization_fence(values["invocation_id"])
        if invocation is None:
            self._fresh_conflict("Task pending invocation is missing.")
        await self.session.refresh(invocation)
        bindings = await repository.list_agent_tool_call_bindings(invocation.invocation_id)
        if (invocation.execution_id != row.id or len(bindings) != 1
                or bindings[0].execution_id != row.id
                or bindings[0].tool_call_id != invocation.tool_call_id
                or bindings[0].capability_id != invocation.capability_id
                or (checkpoint.origin_client_id and invocation.origin_client_id
                    and checkpoint.origin_client_id != invocation.origin_client_id)):
            self._fresh_conflict("Task pending invocation identity changed.")
        ordinal = values.get("ordinal")
        if type(ordinal) is not int or ordinal < 0:
            self._fresh_conflict("Task pending invocation ordinal is invalid.")
        expected = pending_invocation_snapshot(checkpoint.checkpoint_id, ordinal, invocation)
        if set(values) - set(expected) or any(values.get(k) != v for k, v in expected.items()):
            self._fresh_conflict("Task pending snapshot differs from locked R6 revision.")
        self._require_task_lease_row(row, row.owner_instance_id, row.lease_generation)

    async def save_checkpoint_pending_invocation(
        self,
        values: Dict[str, Any],
        *, fresh_lease=None,
    ):
        await self._guard_pending_snapshot(values, fresh_lease)
        record = AgentCheckpointPendingInvocationRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def save_checkpoint_pending_invocations(
        self,
        values: List[Dict[str, Any]],
        *, fresh_lease=None,
    ) -> None:
        """Persist one checkpoint's frozen pending rows as one DB batch.

        The caller owns the surrounding transaction.  This helper deliberately
        does not flush/commit an ORM row at a time; AsyncSession.execute with a
        parameter sequence uses one executemany operation while preserving the
        table's unique/FK/check constraints atomically.
        """
        if not values:
            return
        if isinstance(fresh_lease, Mapping) and "task_lease" in fresh_lease:
            for item in sorted(values, key=lambda v: (v["checkpoint_id"], v["invocation_id"])):
                await self._guard_pending_snapshot(item, fresh_lease)
        else:
            for checkpoint_id in {item["checkpoint_id"] for item in values}:
                checkpoint = await self.get_execution_checkpoint(checkpoint_id)
                if checkpoint is not None:
                    await self._guard_checkpoint_write(checkpoint.execution_id, fresh_lease)
                elif fresh_lease is not None:
                    self._fresh_conflict("Pending snapshot checkpoint is missing.")
        await self.session.execute(
            insert(AgentCheckpointPendingInvocationRecord),
            [dict(item) for item in values],
        )

    async def list_checkpoint_pending_invocations(self, checkpoint_id: str):
        result = await self.session.execute(
            select(AgentCheckpointPendingInvocationRecord)
            .where(
                AgentCheckpointPendingInvocationRecord.checkpoint_id
                == checkpoint_id
            )
            .order_by(AgentCheckpointPendingInvocationRecord.ordinal.asc())
        )
        return list(result.scalars().all())

    async def save_resume_claim(self, values: Dict[str, Any]):
        record = AgentResumeClaimRecord(**values)
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_resume_claim(self, claim_id: str):
        result = await self.session.execute(
            select(AgentResumeClaimRecord).where(
                AgentResumeClaimRecord.claim_id == claim_id
            )
        )
        return result.scalar_one_or_none()

    async def get_resume_claim_by_request_id(self, resume_request_id: str):
        result = await self.session.execute(
            select(AgentResumeClaimRecord).where(
                AgentResumeClaimRecord.resume_request_id == resume_request_id
            )
        )
        return result.scalar_one_or_none()

    async def list_created_resume_claims_for_task_for_update(
        self,
        task_id: str,
    ):
        """Lock CREATED ResumeClaims whose executions belong to one Task."""

        result = await self.session.execute(
            select(AgentResumeClaimRecord)
            .join(
                AgentExecutionRecord,
                AgentExecutionRecord.id == AgentResumeClaimRecord.execution_id,
            )
            .where(
                AgentExecutionRecord.task_id == task_id,
                AgentResumeClaimRecord.state == "CREATED",
            )
            .order_by(
                AgentResumeClaimRecord.claim_id.asc(),
            )
            .with_for_update()
        )
        return list(result.scalars().all())

    async def compare_and_set_resume_claim(
        self,
        claim_id: str,
        expected_revision: int,
        expected_state: str,
        values: Dict[str, Any],
    ):
        """CAS one ResumeClaim without opening a second transaction.

        R7-D composes this primitive with AgentExecution and TaskBudget CAS in
        the same UnitOfWork.  R7-A intentionally does not expose a high-level
        DurableAgentStore method that would commit the claim independently.
        """

        next_values = dict(values)
        next_values["revision"] = expected_revision + 1
        result = await self.session.execute(
            update(AgentResumeClaimRecord)
            .where(
                AgentResumeClaimRecord.claim_id == claim_id,
                AgentResumeClaimRecord.revision == expected_revision,
                AgentResumeClaimRecord.state == expected_state,
            )
            .values(**next_values)
        )
        if result.rowcount != 1:
            return None
        await self.session.flush()
        return await self.get_resume_claim(claim_id)
