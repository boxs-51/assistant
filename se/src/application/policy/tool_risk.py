from collections.abc import Iterator, Mapping
from typing import Any

import structlog
from pydantic import ValidationError
from sqlalchemy import select

from ...domain.schemas.event import BaseEvent
from ...domain.schemas.tool_risk import (
    TOOL_RISK_WARNING_EVENT,
    ToolRiskRule,
    ToolRiskSettings,
    ToolRiskWarning,
)
from ...infrastructure.storage.models.sql.chat_data.project import Project
from ...infrastructure.storage.models.sql.chat_data.session import Message, Session


logger = structlog.get_logger(__name__)
_PROMPT_PREFIX = "@warn "
_MAX_PROMPT_RULES = 8
_MAX_DIRECTIVE_LENGTH = 8192


def _prompt_rules(content: Any) -> Iterator[ToolRiskRule]:
    parts = content if isinstance(content, list) else [content]
    accepted = 0
    for part in parts:
        if isinstance(part, str):
            value = part
        elif isinstance(part, dict) and part.get("type") == "text":
            value = part.get("text", part.get("data"))
        else:
            continue
        if not isinstance(value, str):
            continue
        for line in value.splitlines():
            directive = line.strip()
            if (
                not directive.startswith(_PROMPT_PREFIX)
                or len(directive) > _MAX_DIRECTIVE_LENGTH
            ):
                continue
            try:
                rule = ToolRiskRule.model_validate_json(directive[len(_PROMPT_PREFIX):])
            except ValidationError:
                continue
            yield rule
            accepted += 1
            if accepted == _MAX_PROMPT_RULES:
                return


class ToolRiskWarningService:
    """Resolve advisory rules using persisted conversation ownership."""

    def __init__(self, settings: ToolRiskSettings, uow_factory, event_bus) -> None:
        self._settings = settings
        self._uow_factory = uow_factory
        self._event_bus = event_bus

    async def before_dispatch(
        self, invocation, arguments: Mapping[str, Any],
        *, chat_turn_id: str | None = None, task_execution_id: str | None = None,
    ) -> ToolRiskWarning | None:
        if not self._settings.enabled or not invocation.session_id or not invocation.owner_user_id:
            return
        task_prompt = (
            task_execution_id is not None and task_execution_id == invocation.execution_id
        )
        prompt_enabled = self._settings.prompt_rules_enabled and bool(chat_turn_id or task_prompt)
        session_rules = self._settings.session_rules.get(invocation.session_id, ())
        default_project_rules = self._settings.default_project_rules
        if not (
            prompt_enabled or session_rules or default_project_rules or self._settings.project_rules
        ):
            return

        async with self._uow_factory() as uow:
            session = await uow.sessions.get_by_id(invocation.session_id)
            if session is None or session.user_id != invocation.owner_user_id:
                return

            project_rules = self._settings.project_rules.get(session.project_id, ())
            if project_rules:
                project = await uow.projects.get_by_id(session.project_id)
                if (
                    project is None
                    or project.user_id != invocation.owner_user_id
                    or project.organization_id != session.organization_id
                ):
                    project_rules = ()

            prompt_rules = ()
            if prompt_enabled and chat_turn_id:
                query = (
                    select(Message.role, Message.content)
                    .where(
                        Message.session_id == session.id,
                        Message.turn_id == chat_turn_id,
                    )
                    .order_by(Message.sequence.desc())
                    .limit(1)
                )
                latest = (await uow.session.execute(query)).one_or_none()
                if latest is not None and latest.role == "user":
                    prompt_rules = tuple(_prompt_rules(latest.content))
            elif prompt_enabled and task_prompt:
                prompt = await uow.agents.get_owned_task_prompt(
                    task_execution_id, session.id, invocation.owner_user_id,
                )
                prompt_rules = tuple(_prompt_rules(prompt))

        sources = [
            scope
            for scope, rules in (
                ("project", (*default_project_rules, *project_rules)),
                ("session", session_rules),
                ("prompt", prompt_rules),
            )
            if any(rule.matches(invocation.capability_id, arguments) for rule in rules)
        ]
        if not sources:
            return

        warning = ToolRiskWarning(
            capability_id=invocation.capability_id, invocation_id=invocation.invocation_id,
            attempt=invocation.attempt, sources=sources,
        )
        payload = warning.model_dump(mode="json")
        logger.warning("Personal tool risk warning", **payload)
        if chat_turn_id:
            await self._event_bus.publish(
                BaseEvent(
                    event_name=TOOL_RISK_WARNING_EVENT,
                    session_id=invocation.session_id,
                    turn_id=chat_turn_id,
                    payload={"owner_user_id": invocation.owner_user_id, "warning": payload},
                )
            )
        return warning
