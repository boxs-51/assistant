"""Internal renewable Task lease identity; no request-derived authority."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RenewableTaskLease:
    owner_instance_id: str
    lease_generation: int
    task_id: str
    branch_id: str
    task_budget_incarnation_generation: int

    def __post_init__(self):
        for value in (self.owner_instance_id, self.task_id, self.branch_id):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("Task lease identity must be non-empty.")
        for value in (self.lease_generation, self.task_budget_incarnation_generation):
            if type(value) is not int or value <= 0:
                raise ValueError("Task lease generation must be positive.")

    def fence(self) -> dict:
        return {"owner_instance_id": self.owner_instance_id,
                "lease_generation": self.lease_generation}

    def marker(self) -> dict:
        return {**self.fence(), "task_id": self.task_id, "branch_id": self.branch_id,
                "task_budget_incarnation_generation": self.task_budget_incarnation_generation}
