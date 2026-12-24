"""Internal renewable Task lease identity; no request-derived authority."""
from dataclasses import dataclass
from hashlib import sha256
import json


@dataclass(frozen=True, slots=True)
class RenewableTaskLease:
    owner_instance_id: str
    lease_generation: int
    task_id: str
    branch_id: str
    task_budget_incarnation_generation: int
    activation_kind: str = "ROOT"
    execution_id: str | None = None
    parent_execution_id: str | None = None
    retry_of_execution_id: str | None = None
    base_execution_id: str | None = None
    base_checkpoint_id: str | None = None
    admission_fingerprint: str | None = None
    parent_branch_id: str | None = None
    grant_epoch: int | None = None
    grant_organization_id: str | None = None

    def __post_init__(self):
        for value in (self.owner_instance_id, self.task_id, self.branch_id):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("Task lease identity must be non-empty.")
        for value in (self.lease_generation, self.task_budget_incarnation_generation):
            if type(value) is not int or value <= 0:
                raise ValueError("Task lease generation must be positive.")

        if self.grant_epoch is not None and (type(self.grant_epoch) is not int or self.grant_epoch < 0):
            raise ValueError("Invalid Task grant epoch.")
        if self.grant_organization_id is not None and (self.grant_epoch is None
                or not isinstance(self.grant_organization_id, str) or not self.grant_organization_id.strip()):
            raise ValueError("Invalid Task grant organization.")

        lineage = (self.execution_id, self.parent_execution_id, self.retry_of_execution_id,
                   self.base_execution_id, self.base_checkpoint_id,
                   self.admission_fingerprint, self.parent_branch_id)
        if self.activation_kind == "ROOT":
            if any(value is not None for value in lineage):
                raise ValueError("Root Task lease cannot carry descendant lineage.")
        elif self.activation_kind in {"RETRY", "FORK", "AGGREGATE", "CHILD"}:
            if any(value is not None and (not isinstance(value, str) or not value.strip())
                   for value in lineage):
                raise ValueError("Invalid descendant Task lease lineage.")
            if not self.execution_id or not self.admission_fingerprint:
                raise ValueError("Descendant lease must bind execution and admission.")
            if self.activation_kind == "CHILD":
                if (not self.parent_execution_id or self.parent_execution_id == self.execution_id
                        or self.retry_of_execution_id or self.base_execution_id or self.base_checkpoint_id):
                    raise ValueError("Child lease must bind a distinct parent on the same branch.")
            elif self.activation_kind == "RETRY":
                if not self.retry_of_execution_id:
                    raise ValueError("Retry lease must bind source execution.")
            elif (self.retry_of_execution_id is not None or not self.base_execution_id
                    or (self.activation_kind == "FORK"
                        and (not self.base_checkpoint_id or not self.parent_branch_id))):
                raise ValueError("Invalid fork/aggregate lease lineage.")
        else:
            raise ValueError("Unknown Task lease activation kind.")

    @property
    def delegated(self) -> bool:
        return self.parent_execution_id is not None

    def matches_execution(self, row) -> bool:
        if self.activation_kind != "ROOT" and row.id != self.execution_id:
            return False
        return all(getattr(row, name) == getattr(self, name) for name in (
            "parent_execution_id", "retry_of_execution_id", "base_execution_id",
            "base_checkpoint_id"))

    def fence(self) -> dict:
        return {"owner_instance_id": self.owner_instance_id,
                "lease_generation": self.lease_generation}

    def projection_fence(self, execution_id: str) -> dict:
        """Execution-bound projection authority, not a lifecycle CAS fence."""
        if (not isinstance(execution_id, str) or not execution_id.strip()
                or (self.execution_id is not None and self.execution_id != execution_id)):
            raise ValueError("Task projection execution identity changed.")
        return {"execution_id": execution_id, "task_lease": self.marker()}

    def marker(self) -> dict:
        marker = {**self.fence(), "task_id": self.task_id, "branch_id": self.branch_id,
                  "task_budget_incarnation_generation": self.task_budget_incarnation_generation}
        if self.grant_epoch is not None:
            marker["grant_epoch"] = self.grant_epoch
        if self.grant_organization_id is not None:
            marker["grant_organization_id"] = self.grant_organization_id
        if self.activation_kind != "ROOT":
            marker.update({name: getattr(self, name) for name in (
                "activation_kind", "execution_id", "parent_execution_id",
                "retry_of_execution_id", "base_execution_id", "base_checkpoint_id",
                "admission_fingerprint", "parent_branch_id")})
        return marker


def runner_principal_fingerprint(agent, identity) -> str:
    """Bind the admitted definition and authenticated identity without storing their contents."""
    if agent is None or identity is None or not identity.user_id:
        raise ValueError("Runner principal and AgentDefinition are required.")
    principal = identity.model_dump(mode="json")
    principal["scopes"] = sorted(principal["scopes"])
    payload = {"agent": agent.model_dump(mode="json"), "identity": principal}
    return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
        separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
