"""S-FREEZE-03: reviewed, opt-in PostgreSQL privilege manifest.

Source-only GRANT plan generator; never executes SQL. No role names inferred
from DSN, environment, token or DB. Real grants need owner review and PG Test.
All functions remain SECURITY INVOKER; never GRANT to PUBLIC.
"""
from __future__ import annotations
import re

_RUNTIME = (
    "GRANT USAGE ON SCHEMA public TO {runtime}",
    "GRANT SELECT (id, status) ON public.users TO {runtime}",
    "GRANT SELECT ON public.members, public.member_roles, "
    "public.roles, public.role_permissions, public.permissions TO {runtime}",
    "GRANT SELECT ON public.sessions, public.messages, "
    "public.chat_turn_receipts, public.chat_turn_outputs, "
    "public.chat_turn_outbox, public.chat_request_idempotency TO {runtime}",
    "GRANT SELECT ON public.agent_executions, "
    "public.agent_resume_claims TO {runtime}",
    "GRANT UPDATE (auth_grant_epoch) ON public.members TO {runtime}",
    "GRANT UPDATE (next_message_sequence) ON public.sessions TO {runtime}",
    "GRANT UPDATE (lease_generation) ON public.agent_executions TO {runtime}",
    "GRANT UPDATE (delivered_at, attempt_count) ON "
    "public.chat_turn_outbox TO {runtime}",
    "GRANT UPDATE (tombstoned_at) ON "
    "public.chat_request_idempotency TO {runtime}",
    "GRANT INSERT ON public.sessions, public.messages, public.chat_turn_receipts, "
    "public.chat_turn_outputs, public.chat_turn_outbox, "
    "public.chat_request_idempotency TO {runtime}",
    "GRANT UPDATE (state, active_execution_epoch, active_execution_id, "
    "active_agent_id, active_grant_epoch, active_grant_organization_id, "
    "recovery_claim_id, recovery_lease_generation, recovery_owner_instance_id) "
    "ON public.chat_turn_receipts TO {runtime}",
)
_MUTATOR = (
    "GRANT USAGE ON SCHEMA public TO {mutation}",
    "GRANT SELECT ON public.members, public.member_roles, "
    "public.role_permissions, public.roles, public.permissions TO {mutation}",
    "GRANT UPDATE (auth_grant_epoch) ON public.members TO {mutation}",
    # Membership changes trigger member epoch bumps, but reassignments by
    # UPDATE are deliberately forbidden (PZ204). No broad table UPDATE.
    "GRANT INSERT, DELETE ON public.member_roles, "
    "public.role_permissions TO {mutation}",
    "GRANT UPDATE (name, organization_id) ON public.roles TO {mutation}",
    "GRANT UPDATE (name) ON public.permissions TO {mutation}",
)
_RUNTIME_PROBES = (
    ("members", "SELECT"), ("member_roles", "SELECT"),
    ("role_permissions", "SELECT"), ("roles", "SELECT"),
    ("permissions", "SELECT"), ("sessions", "SELECT"),
    ("chat_turn_receipts", "SELECT"), ("chat_turn_outbox", "SELECT"),
    ("agent_executions", "SELECT"), ("agent_resume_claims", "SELECT"),
    ("sessions", "INSERT"), ("messages", "INSERT"),
    ("chat_turn_receipts", "INSERT"), ("chat_turn_outputs", "INSERT"),
    ("chat_turn_outbox", "INSERT"),
    ("chat_request_idempotency", "INSERT"),
)
_COLUMN_PROBES = (
    ("users", "id", "SELECT"), ("users", "status", "SELECT"),
    ("members", "auth_grant_epoch", "UPDATE"),
    ("sessions", "next_message_sequence", "UPDATE"),
    ("agent_executions", "lease_generation", "UPDATE"),
    ("chat_turn_receipts", "state", "UPDATE"),
    ("chat_turn_outbox", "delivered_at", "UPDATE"),
    ("chat_turn_outbox", "attempt_count", "UPDATE"),
    ("chat_request_idempotency", "tombstoned_at", "UPDATE"),
)

def _role(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"[a-z][a-z0-9_]{2,62}", value
    ) or value in {"public", "postgres", "pg_catalog", "pg_read_all_data",
                   "pg_signal_backend", "pg_write_all_data"} or value.startswith("pg_"):
        raise ValueError("A dedicated, non-superuser SQL role is required.")
    return '"' + value + '"'

def build_reviewed_grant_plan(
    *, runtime_role: str, mutation_role: str,
) -> tuple[str, ...]:
    runtime = _role(runtime_role)
    mutation = _role(mutation_role)
    if runtime == mutation:
        raise ValueError("Chat runtime and Auth mutation SQL roles must differ.")
    return tuple(
        cmd.format(runtime=runtime, mutation=mutation) + ";"
        for cmd in (*_RUNTIME, *_MUTATOR)
    )

def validate_privilege_contract(commands: tuple[str, ...]) -> bool:
    """Accept exactly the pinned SQL template, never additional grants."""
    if not isinstance(commands, (tuple, list)):
        return False
    if len(commands) != len(_RUNTIME) + len(_MUTATOR):
        return False
    p = re.compile(r' TO "([a-z][a-z0-9_]{2,62})";$')
    first = p.search(commands[0]) if isinstance(commands[0], str) else None
    second = (
        p.search(commands[len(_RUNTIME)])
        if isinstance(commands[len(_RUNTIME)], str) else None
    )
    if first is None or second is None:
        return False
    try:
        pinned = build_reviewed_grant_plan(
            runtime_role=first.group(1), mutation_role=second.group(1),
        )
    except ValueError:
        return False
    return tuple(commands) == pinned

def privilege_readback_sql(role_kind: str = "runtime") -> str:
    """Read-only ACL probes executed separately AS the actual SQL role."""
    if role_kind == "runtime":
        tables = _RUNTIME_PROBES
        columns = _COLUMN_PROBES
    elif role_kind == "mutation":
        tables = (
            ("members", "SELECT"), ("member_roles", "SELECT"),
            ("role_permissions", "SELECT"), ("roles", "SELECT"),
            ("permissions", "SELECT"),
            ("member_roles", "INSERT"), ("member_roles", "DELETE"),
            ("role_permissions", "INSERT"), ("role_permissions", "DELETE"),
        )
        columns = (
            ("members", "auth_grant_epoch", "UPDATE"),
            ("roles", "name", "UPDATE"),
            ("roles", "organization_id", "UPDATE"),
            ("permissions", "name", "UPDATE"),
        )
    else:
        raise ValueError("Only dedicated runtime and mutation roles are valid.")
    probes = [
        "SELECT 'table:" + table + ":" + priv +
        "' AS requirement, has_table_privilege(current_user, 'public." +
        table + "', '" + priv + "') AS allowed"
        for table, priv in tables
    ]
    probes.extend(
        "SELECT 'column:" + table + "." + col + ":" + priv +
        "' AS requirement, has_column_privilege(current_user, 'public." +
        table + "', '" + col + "', '" + priv + "') AS allowed"
        for table, col, priv in columns
    )
    probes.extend((
        "SELECT 'role:not_superuser' AS requirement, "
        "COALESCE((SELECT NOT r.rolsuper FROM pg_catalog.pg_roles r "
        "WHERE r.rolname = current_user), FALSE) AS allowed",
        "SELECT 'role:not_bypassrls' AS requirement, "
        "COALESCE((SELECT NOT r.rolbypassrls FROM pg_catalog.pg_roles r "
        "WHERE r.rolname = current_user), FALSE) AS allowed",
    ))
    return "\nUNION ALL\n".join(probes) + ";"


def expected_privilege_keys(role_kind: str = "runtime") -> tuple[str, ...]:
    if role_kind == "runtime":
        tables, columns = _RUNTIME_PROBES, _COLUMN_PROBES
    elif role_kind == "mutation":
        tables = (
            ("members", "SELECT"), ("member_roles", "SELECT"),
            ("role_permissions", "SELECT"), ("roles", "SELECT"),
            ("permissions", "SELECT"),
            ("member_roles", "INSERT"), ("member_roles", "DELETE"),
            ("role_permissions", "INSERT"), ("role_permissions", "DELETE"),
        )
        columns = (
            ("members", "auth_grant_epoch", "UPDATE"),
            ("roles", "name", "UPDATE"),
            ("roles", "organization_id", "UPDATE"),
            ("permissions", "name", "UPDATE"),
        )
    else:
        raise ValueError("Unknown SQL role type.")
    return (
        *(f"table:{table}:{permission}" for table, permission in tables),
        *(f"column:{table}.{column}:{permission}"
          for table, column, permission in columns),
        "role:not_superuser",
        "role:not_bypassrls",
    )


def validate_privilege_readback(
    rows: list[tuple[str, bool]] | tuple[tuple[str, bool], ...],
    role_kind: str = "runtime",
) -> bool:
    """Fail closed on absent, duplicate, foreign or non-boolean PG probes."""
    expected = expected_privilege_keys(role_kind)
    if not isinstance(rows, (list, tuple)) or len(rows) != len(expected):
        return False
    seen = set()
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            return False
        key, allowed = row
        if not isinstance(key, str) or key in seen or key not in expected:
            return False
        if type(allowed) is not bool or not allowed:
            return False
        seen.add(key)
    return seen == set(expected)
