"""S-FREEZE-03: fail-closed public SQL exception classification.

Do not inspect exception text, SQL parameters, SQL query or DSN. Only a
five-character pgcode/sqlstate on a real SQLAlchemy DBAPIError origin may
change the generic 503 response. Never permit automatic Agent/Tool retries.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from sqlalchemy.exc import DBAPIError


@dataclass(frozen=True)
class PublicSqlFailure:
    status_code: int
    error_code: str
    public_message: str
    failure_domain: str = "MESSAGE_PERSISTENCE"
    retry_agent: bool = False
    retry_tool: bool = False

    def transport_payload(self) -> dict:
        return {
            "error": self.public_message,
            "error_code": self.error_code,
            "failure_domain": self.failure_domain,
            "retryable": False,
            "status_code": self.status_code,
        }


_FENCE_ERRORS = {
    "PZ201": "DURABLE_MIXED_WRITER_CONFLICT",
    "PZ202": "DURABLE_ORIGIN_INVALID",
    "PZ203": "DURABLE_ORIGIN_IMMUTABLE",
    "PZ204": "GRANT_REASSIGNMENT_BLOCKED",
}
_RETRYABLE_SQL_STATES = frozenset({"40001", "40P01", "55P03", "57014"})
_GENERIC = PublicSqlFailure(
    503, "SQL_AUTHORITY_UNAVAILABLE",
    "Durable storage authority is unavailable.",
)


def _trusted_sqlstate(error: BaseException) -> str | None:
    # At least one actual DBAPI wrapper is mandatory. Arbitrary
    # RuntimeError("PZ201") or attacker-controlled text is NOT SQLSTATE.
    queue = [error]
    seen: set[int] = set()
    for _ in range(16):
        if not queue:
            break
        current = queue.pop(0)
        if not isinstance(current, BaseException) or id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, DBAPIError):
            driver = current.orig
            for target in (driver, getattr(driver, "__cause__", None)):
                if target is None:
                    continue
                for attr in ("sqlstate", "pgcode"):
                    candidate = getattr(target, attr, None)
                    if isinstance(candidate, str) and re.fullmatch(
                        r"[A-Z0-9]{5}", candidate
                    ):
                        return candidate
            # SQLAlchemy may expose the DBAPI code itself (e.g. asyncpg
            # wrapper orig). Restrict extraction to this trusted context.
        for related in (
            getattr(current, "orig", None) if isinstance(current, DBAPIError)
            else None,
            current.__cause__,
            current.__context__,
        ):
            if isinstance(related, BaseException):
                queue.append(related)
    return None


def classify_sql_failure(error: BaseException) -> PublicSqlFailure:
    state = _trusted_sqlstate(error)
    if state in _FENCE_ERRORS:
        return PublicSqlFailure(
            409, _FENCE_ERRORS[state],
            "Durable write violates a canonical SQL ownership constraint.",
        )
    if state == "42501":
        return PublicSqlFailure(
            503, "SQL_ROLE_PRIVILEGE_UNAVAILABLE",
            "Durable storage role lacks required SQL permissions.",
        )
    if state in _RETRYABLE_SQL_STATES:
        return PublicSqlFailure(
            503, "SQL_TRANSACTION_CONFLICT",
            "Durable storage transaction could not complete.",
        )
    return _GENERIC
