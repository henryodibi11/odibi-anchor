"""Host-side session assignments. Never deserialize an assignment from a tool request.

The embedding process authenticates the principal and keeps the issuer outside the
tool surface. This does not isolate arbitrary Python running as the same OS user.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from odibi_anchor.codebase._workflow import WorkflowError, digest


def scope(state: Any) -> str:
    return digest([state.anchor_home, state.active_project, state.target_root, state.artifact_root,
                   state.trust_domain, state.session_id, state.task_window_id, state.workflow_binding,
                   state.terminal_status])


@dataclass(frozen=True)
class Assignment:
    principal: str
    role: str
    scope_sha256: str
    assignment_id: str


class HostSession:
    """One trusted embedding per dispatcher. Only expose the dispatcher to model tools."""

    def __init__(self, state: Any):
        self._state = state
        self._assignment: Assignment | None = None

    def issue(self, *, principal: str, role: str) -> Assignment:
        if not isinstance(principal, str) or not principal.strip() or len(principal) > 128:
            raise ValueError("a bounded authenticated principal is required")
        if role not in {"owner", "coordinator", "planner", "reviewer"}:
            raise ValueError("unknown host role")
        if self._state.routing_stale or (self._state.terminal_status and role != "owner"):
            raise ValueError("issue only on a current, nonterminal session")
        if role != "owner" and not (self._state.active_project and self._state.trust_domain
                                    and self._state.active_task_profile):
            raise ValueError("agent assignment requires an accepted project task")
        self._assignment = Assignment(principal.strip(), role, scope(self._state), uuid4().hex)
        return self._assignment

    def revoke(self) -> None:
        self._assignment = None

    def current(self) -> Assignment | None:
        grant = self._assignment
        if grant and (self._state.routing_stale or grant.scope_sha256 != scope(self._state)):
            self.revoke()
        return self._assignment

    def authorize(self, action, args, kwargs, effects) -> Assignment | None:
        selector = str(args[0] if args else kwargs.get("command", kwargs.get("action", ""))).strip().lower()
        mutation = bool(set(effects) - {"read", "orient"})
        required = None
        if ((action == "work_item" and selector in {"review", "review_batch"})
                or (action == "workflow" and selector == "review")):
            required = "reviewer"
        elif (action in {"db_migrate", "register_tool", "save_snap", "archive", "import_md"}
              or kwargs.get("db_path") is not None
              or (action == "save" and kwargs.get("project") is not None)
              or (action in {"project", "config", "concurrency", "memory_hygiene"} and mutation)
              or (action == "work_item" and selector == "approve")
              or (action == "memory" and selector in {"promotion", "seed"} and mutation)
              or kwargs.get("in_session_approval") is not None):
            required = "owner"
        assignment = self.current()
        if required and self._state.terminal_status and (action != "workflow" or selector not in {
                "request_delivery_approval", "revoke_delivery"}):
            raise WorkflowError("closed_task", "a closed producer cannot perform new privileged work")
        if required and (not assignment or assignment.role != required):
            error = WorkflowError("role_required", f"{action} {selector} requires a host-assigned {required}; "
                                  "preserve progress and hand off this operation")
            error.context = {"required_role": required, "project_id": self._state.active_project,
                             "task_window_id": self._state.task_window_id}
            error.next_operation = {"status": "external_required", "kind": "host_assignment",
                                    "required_context": [required], "reason": str(error),
                                    "requires_owner": required == "owner"}
            raise error
        return assignment
