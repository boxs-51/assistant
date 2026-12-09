"""Public top-level failure fields for Personal Agent Tasks and executions."""
from typing import Any

from ...application.messages.response import failed_detail
from ...provider.exceptions import provider_failure_message


FAILURE_STATES = frozenset({"FAILED", "TIMEOUT", "CANCELLED"})
_RENEWABLE_LEASE_EXPIRY_ERRORS = frozenset({
    "R12_STALE_RECOVERY_UNRECOVERABLE:FRESH_TASK_LEASE_EXPIRED",
    "R12_STALE_RECOVERY_UNRECOVERABLE:FRESH_TASKLESS_LEASE_EXPIRED",
})


def project_personal_failure(
    state: str, result: dict[str, Any] | None, error: str | None,
) -> tuple[str | None, dict[str, Any] | None]:
    if state not in FAILURE_STATES:
        return error, result

    if state == "FAILED" and error in _RENEWABLE_LEASE_EXPIRY_ERRORS:
        message = "Agent execution stopped after its lease expired."
        return message, {
            "error_code": "AGENT_EXECUTION_LEASE_EXPIRED",
            "error_message": message,
            "failure_domain": "AGENT",
            "retryable": False,
        }

    fields = result or {}
    if state == "CANCELLED" and error is None and not any(
        fields.get(key) for key in ("error_code", "error_message", "error")
    ):
        return error, result

    detail = failed_detail(fields.get("error_code"))
    message = detail["error"]
    if state == "CANCELLED":
        message = "Agent execution cancelled."
    elif fields.get("failure_domain") == "PROVIDER":
        message = provider_failure_message(detail["error_code"], status_code=503)
    elif state == "TIMEOUT" or fields.get("state") == "TIMEOUT":
        message = "Agent execution timed out."

    if result is None:
        return message, None
    public = {**result, "error_code": detail["error_code"], "error_message": message}
    if "error" in public:
        public["error"] = message
    return message, public
