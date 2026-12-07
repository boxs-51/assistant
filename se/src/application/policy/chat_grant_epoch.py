"""CR-02 canonical SQL Auth/Capability grant-epoch reader.

Authoritative grant records remain Member -> member_roles -> Role ->
role_permissions -> Permission. This module never creates a second grant
ledger, caches signed token claims or makes a policy decision from a client
provided role name.

The Postgres 32d row-level grant-epoch triggers serialize revocation COMMIT
with Member FOR UPDATE held through the same Chat output SQL UoW.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select

from ...infrastructure.storage.models.sql.user_data.member import Member
from ...infrastructure.storage.models.sql.user_data.user import User
from ...transport.gateway.authentication.permission import PermissionHelper
from .authorization import AuthorizationService
from ...domain.schemas.identity import Identity


@dataclass(frozen=True)
class GrantEpochWitness:
    user_id: str
    organization_id: str
    agent_id: str
    epoch: int


class ChatGrantEpochAuthority:
    """Explicit adapter over the existing Auth membership/permission source.

    Catalog is the already bound CapabilityRuntime.catalog. Locking a Member
    row before Session/Receipt is the canonical lock order for CR-02.
    """

    def __init__(self, *, catalog, authorization_service=None):
        self.catalog = catalog
        self.authorization_service = (
            authorization_service
            if authorization_service is not None else AuthorizationService()
        )

    async def lock_current(
        self, *, uow, user_id: str, organization_id: str, agent_id: str,
    ) -> GrantEpochWitness:
        if not all(
            isinstance(value, str) and 0 < len(value) <= 255
            for value in (user_id, organization_id, agent_id)
        ):
            raise PermissionError("Canonical membership is unavailable.")
        if not hasattr(uow, "session"):
            raise PermissionError("SQL grant authority is unavailable.")
        if uow.session.get_bind().dialect.name != "postgresql":
            # SQLite has neither the membership revocation triggers nor
            # PostgreSQL row locks; never silently certify CR-02 on SQLite.
            raise PermissionError("PostgreSQL grant authority is required.")

        # Lock the persisted account first. A user disable/delete then
        # cannot commit while a durable output is committing.
        # Match the exclusive Owner fence used by Task/Session writers.
        # A shared User lock followed by Member FOR UPDATE can deadlock
        # when the Task path later upgrades User and Chat holds a shared
        # User lock while waiting for that same Member.
        # Fetch only the status column, not password/contact fields.
        user_status = (await uow.session.execute(
            select(User.status).where(
                User.id == user_id
            ).with_for_update()
        )).scalar_one_or_none()
        if user_status != "active":
            raise PermissionError("Canonical user is unavailable.")

        # Real SQL row lock on the existing membership; update/delete of
        # grants must increment this row through the 32d trigger contract.
        member = (await uow.session.execute(
            select(Member).where(
                Member.user_id == user_id,
                Member.organization_id == organization_id,
            ).with_for_update()
        )).scalar_one_or_none()
        if member is None:
            raise PermissionError("Canonical membership is unavailable.")
        if not self.catalog.contains_definition(agent_id):
            raise PermissionError("Agent capability is not available.")
        definition = self.catalog.get_definition(agent_id)

        # A token's scopes may be revoked outside the DB membership graph.
        # Do not incorrectly certify a scope-sensitive grant epoch.
        if getattr(definition, "required_scopes", None):
            raise PermissionError("Scope-backed grant epoch is unavailable.")
        helper = getattr(uow, "permissions", None)
        if helper is None:
            helper = PermissionHelper(uow.session)
        permissions, org = await helper.get_permissions_for_member_role_ids(
            user_id=user_id, organization_id=organization_id,
        )
        if org != organization_id:
            raise PermissionError("Canonical membership is unavailable.")
        current_identity = Identity(
            auth_type="jwt", user_id=user_id, organization_id=organization_id,
            permissions=sorted(permissions), scopes=set(),
        )
        if not self.authorization_service.is_allowed(
            current_identity, definition,
        ):
            raise PermissionError("Agent capability grant has been revoked.")
        return GrantEpochWitness(
            user_id=user_id, organization_id=organization_id,
            agent_id=agent_id, epoch=int(member.auth_grant_epoch),
        )
