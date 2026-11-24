from enum import Enum
from typing import Any

from ...domain.schemas.identity import Identity
from ...runtimes.capability.drivers.base import BaseCapabilityDriver, CapabilityDefinition


class AuthorizationDecision(str, Enum):
    ALLOW = "allow"
    DENY = "deny"


class AuthorizationService:
    """Small policy boundary for capability access and execution."""

    def authorize(
        self,
        identity: Identity | dict | None,
        capability: BaseCapabilityDriver | CapabilityDefinition,
    ) -> AuthorizationDecision:
        definition = capability.definition if isinstance(capability, BaseCapabilityDriver) else capability
        # HTTP caller Agents keep their original user principal, even if
        # the capability has no additional scopes. Never mistake USER data
        # for a server-managed SYSTEM manifest.
        metadata = getattr(definition, "metadata", {}) or {}
        if "caller_owner_user_id" in metadata:
            owner = metadata["caller_owner_user_id"]
            subject = (
                identity.user_id if isinstance(identity, Identity)
                else identity.get("user_id") if isinstance(identity, dict)
                else None
            )
            if not isinstance(owner, str) or not owner or subject != owner:
                return AuthorizationDecision.DENY
        required_scopes = set(getattr(definition, "required_scopes", []))
        required_permissions = set(
            getattr(definition, "metadata", {}).get("required_permissions", [])
        )
        # Terminal capabilities execute host commands. Metadata V2 currently
        # declares no permissions, so enforce this server-side security floor
        # before the permissive no-requirements shortcut.
        if definition.capability_id in {"terminal.run", "terminal.launch"}:
            required_permissions.add("terminal:execute")
        if not definition.require_auth and not required_scopes and not required_permissions:
            return AuthorizationDecision.ALLOW
        if identity is None:
            return AuthorizationDecision.DENY

        identity_scopes = identity.scopes if isinstance(identity, Identity) else set(identity.get("scopes", set()))
        if required_scopes and not required_scopes.issubset(identity_scopes):
            return AuthorizationDecision.DENY
        identity_permissions = set(
            identity.permissions
            if isinstance(identity, Identity)
            else identity.get("permissions", [])
        )
        if required_permissions and not required_permissions.issubset(identity_permissions):
            return AuthorizationDecision.DENY
        return AuthorizationDecision.ALLOW

    def is_allowed(
        self,
        identity: Identity | dict | None,
        capability: BaseCapabilityDriver | CapabilityDefinition,
    ) -> bool:
        return self.authorize(identity, capability) is AuthorizationDecision.ALLOW
