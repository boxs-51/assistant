from __future__ import annotations

import asyncio
import math
from time import monotonic
from typing import Any

from ..contracts.context import AgentExecutionContext
from ..contracts.inference import (
    InferenceMessage,
    InferencePort,
    InferenceRequest,
    InferenceResponse,
    InferenceToolCall,
    InferenceToolDefinition,
    InferenceUsage,
)
from ..tool_execution.errors import ToolArgumentParseError
from .messages import inference_message_to_provider, jsonable


class ProviderInferenceAdapter(InferencePort):
    """Provider-neutral bridge over the existing ProviderRuntime."""

    def __init__(
        self,
        provider_runtime: Any,
        http_client: Any,
        *,
        inference_quota: Any = None,
    ):
        self._provider_runtime = provider_runtime
        self._http_client = http_client
        self._inference_quota = inference_quota

    @staticmethod
    def _serialize_tool(tool: InferenceToolDefinition | dict[str, Any]) -> dict[str, Any]:
        normalized = (
            tool
            if isinstance(tool, InferenceToolDefinition)
            else InferenceToolDefinition.model_validate(tool)
        )

        return {
            "name": normalized.name,
            "description": normalized.description,
            "parameters": jsonable(normalized.parameters),
        }
    @staticmethod
    def serialize_request(request: InferenceRequest) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": request.model or "",
            "messages": [
                inference_message_to_provider(message)
                for message in request.messages
            ],
            "tools": [
                ProviderInferenceAdapter._serialize_tool(tool)
                for tool in request.tools
            ],
            "metadata": jsonable(request.metadata),
        }
        config: dict[str, Any] = {}
        if request.temperature is not None:
            config["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            config["max_tokens"] = request.max_output_tokens
        if config:
            body["config"] = config
        return body

    async def complete(self, request: InferenceRequest) -> InferenceResponse:
        handler = getattr(self._provider_runtime, "chat_handler", None)
        if handler is None:
            raise RuntimeError("ProviderRuntime chat handler is not initialized.")

        body = self.serialize_request(request)

        caller_deadline = request.deadline_monotonic
        if caller_deadline is None and request.timeout_seconds is not None:
            timeout_value = float(request.timeout_seconds)
            if not math.isfinite(timeout_value) or timeout_value <= 0:
                raise asyncio.TimeoutError(
                    "Inference execution exceeded its timeout."
                )
            caller_deadline = monotonic() + timeout_value

        wait_timeout = None
        if caller_deadline is not None:
            deadline_value = float(caller_deadline)
            if not math.isfinite(deadline_value):
                raise asyncio.TimeoutError(
                    "Inference execution exceeded its timeout."
                )
            wait_timeout = deadline_value - monotonic()
            if wait_timeout <= 0:
                raise asyncio.TimeoutError(
                    "Inference execution exceeded its timeout."
                )
            caller_deadline = deadline_value

        provider_call_kwargs = {
            "deadline_monotonic": caller_deadline,
        }
        if request.recovery_pre_attempt_guard is not None:
            provider_call_kwargs["recovery_pre_attempt_guard"] = (
                request.recovery_pre_attempt_guard
            )
        if request.context_pre_attempt_guard is not None:
            provider_call_kwargs["context_pre_attempt_guard"] = request.context_pre_attempt_guard
        if request.owner_user_id:
            provider_call_kwargs["owner_user_id"] = request.owner_user_id
        quota = self._inference_quota
        if quota is not None and getattr(quota, "enabled", False):
            metadata = dict(request.metadata)
            quota_context = quota.build_context(
                budget_identity=request.budget_identity,
                logical_request_id=request.request_id,
                source_surface=str(
                    metadata.get("quota_source_surface")
                    or "PROVIDER_INFERENCE_ADAPTER"
                ),
                owner_user_id=request.owner_user_id,
                session_id=metadata.get("session_id"),
                task_id=metadata.get("task_id"),
                execution_id=request.execution_id,
                workflow_id=metadata.get("workflow_id"),
                iteration=request.iteration,
                agent_iteration_id=metadata.get("agent_iteration_id"),
                outer_request_id=metadata.get("outer_request_id"),
                capability_invocation_id=metadata.get("invocation_id"),
            )
            provider_call_kwargs["quota_context"] = quota_context

        provider_task = asyncio.create_task(
            handler.execute_with_fallback(
                self._http_client,
                body,
                **provider_call_kwargs,
            ),
            name=f"inference:{request.execution_id}:{request.request_id}",
        )
        cancellation_task = None
        try:
            if request.cancellation_event is not None:
                if request.cancellation_event.is_set():
                    provider_task.cancel()
                    await asyncio.gather(provider_task, return_exceptions=True)
                    raise asyncio.CancelledError()
                cancellation_task = asyncio.create_task(
                    request.cancellation_event.wait(),
                    name=f"inference-cancel:{request.request_id}",
                )

            wait_set = {provider_task}
            if cancellation_task is not None:
                wait_set.add(cancellation_task)

            if caller_deadline is not None:
                wait_timeout = caller_deadline - monotonic()
                if wait_timeout <= 0:
                    provider_task.cancel()
                    await asyncio.gather(
                        provider_task,
                        return_exceptions=True,
                    )
                    raise asyncio.TimeoutError(
                        "Inference execution exceeded its timeout."
                    )

            done, _ = await asyncio.wait(
                wait_set,
                timeout=wait_timeout,
                return_when=asyncio.FIRST_COMPLETED,
            )

            if provider_task in done:
                response = await provider_task
            elif cancellation_task is not None and cancellation_task in done:
                provider_task.cancel()
                await asyncio.gather(provider_task, return_exceptions=True)
                raise asyncio.CancelledError()
            else:
                provider_task.cancel()
                await asyncio.gather(provider_task, return_exceptions=True)
                raise asyncio.TimeoutError(
                    "Inference execution exceeded its timeout."
                )
        except BaseException:
            if not provider_task.done():
                provider_task.cancel()
            await asyncio.gather(
                provider_task,
                return_exceptions=True,
            )
            raise
        finally:
            if cancellation_task is not None:
                cancellation_task.cancel()
                await asyncio.gather(
                    cancellation_task,
                    return_exceptions=True,
                )

        if not response.choices:
            raise ValueError("Provider returned an empty choice list.")

        choice = response.choices[0]
        gateway_message = choice.message
        inference_tool_calls = []
        for call in gateway_message.tool_calls or []:
            inference_tool_calls.append(
                InferenceToolCall(
                    id=call.id,
                    name=call.function.name,
                    arguments=self._parse_arguments(call.function.arguments),
                )
            )

        usage = getattr(response, "usage", None)
        inference_usage = InferenceUsage(
            prompt_tokens=getattr(usage, "prompt_tokens", 0),
            completion_tokens=getattr(usage, "completion_tokens", 0),
            total_tokens=getattr(usage, "total_tokens", 0),
            tool_invocations=len(inference_tool_calls),
        )
        finish_reason = choice.finish_reason
        finish_reason = getattr(finish_reason, "value", finish_reason)
        response_metadata = getattr(response, "metadata", {}) or {}
        provider = (
            getattr(response_metadata, "provider", None)
            or response_metadata.get("provider")
            if isinstance(response_metadata, dict)
            else getattr(response_metadata, "provider", None)
        )

        return InferenceResponse(
            request_id=request.request_id,
            execution_id=request.execution_id,
            iteration=request.iteration,
            message=InferenceMessage(
                role=gateway_message.role,
                content=jsonable(gateway_message.content),
                tool_calls=inference_tool_calls,
                metadata=jsonable(
                    getattr(gateway_message, "metadata", {}) or {}
                ),
            ),
            finish_reason=finish_reason,
            usage=inference_usage,
            provider=provider or "unknown",
            model=response.model,
            metadata=jsonable(response_metadata),
        )

    @staticmethod
    def _parse_arguments(value: Any) -> dict[str, Any]:
        import json
        if value in (None, ""):
            return {}
        if isinstance(value, dict):
            return value
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError) as exc:
            raise ToolArgumentParseError(
                "Tool call arguments must contain valid JSON."
            ) from exc
        if not isinstance(parsed, dict):
            raise ToolArgumentParseError(
                "Tool call arguments must decode to a JSON object."
            )
        return parsed
