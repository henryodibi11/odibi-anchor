"""Host-side session assignments. Never deserialize an assignment from a tool request.

The embedding process authenticates the principal and keeps the issuer outside the
tool surface. This does not isolate arbitrary Python running as the same OS user.
"""

from __future__ import annotations

from contextvars import ContextVar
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
    receipt_sha256: str | None = None
    contributors: tuple[str, ...] = ()

    def provenance(self) -> dict[str, str]:
        return {"assignment_id": self.assignment_id,
                "assurance": "same_account_child_session" if self.receipt_sha256 else "trusted_embedding",
                **({"receipt_sha256": self.receipt_sha256} if self.receipt_sha256 else {})}


class HostSession:
    """One trusted embedding per dispatcher. Only expose the dispatcher to model tools."""

    def __init__(self, state: Any):
        self._state = state
        self._assignment: Assignment | None = None
        self._child: ContextVar[Assignment | None] = ContextVar("anchor_child", default=None)

    @property
    def task_window_id(self):
        return self._state.task_window_id

    def dispatch_child(self, *, consume, call_id: str):
        """Host process only. The host consumes a verified, single-use ledger event.

        The verifier, not a tool request, supplies both the child identity and the
        exact invocation. No grant escapes to the next call on a shared dispatcher.
        """
        state = self._state
        if (self.current() or state.routing_stale or state.terminal_status or not state.active_task_profile
                or not state.active_project or not state.trust_domain or not state.task_window_id):
            raise ValueError("child dispatch requires an unassigned open project task")
        if not isinstance(call_id, str) or not call_id.strip():
            raise ValueError("host call ID required")
        bound = scope(state)
        event = consume(call_id)
        if (not isinstance(event, dict) or event.get("call_id") != call_id
                or event.get("project_id") != state.active_project
                or event.get("task_window_id") != state.task_window_id or scope(state) != bound):
            raise ValueError("missing or foreign child receipt")
        child, parent = event.get("child"), event.get("parent")
        if child == parent or not all(isinstance(v, str) and 0 < len(v) <= 128 and v.strip() == v
                                      for v in (child, parent)):
            raise ValueError("distinct host parent and child required")
        action, command = event.get("action"), event.get("command")
        role = {("workflow", "implemented"): "producer",
                ("workflow", "review"): "reviewer", ("work_item", "review"): "reviewer",
                ("work_item", "review_batch"): "reviewer"}.get((action, command))
        if not role or event.get("kind") != ("review" if role == "reviewer" else "production"):
            raise ValueError("child receipt does not authorize this operation")
        children = event.get("children", [child])
        if (not isinstance(children, list) or children[:1] != [child] or parent in children
                or (role == "reviewer" and len(children) != 1)
                or not all(isinstance(v, str) and 0 < len(v) <= 128 and v.strip() == v for v in children)):
            raise ValueError("invalid child identities")
        kwargs = event.get("kwargs")
        if not isinstance(kwargs, dict) or any(k.startswith("_") or k in {"assignment", "command", "action"}
                                               for k in kwargs):
            raise ValueError("invalid child invocation")
        token = self._child.set(Assignment(child, role, bound, uuid4().hex, digest(event), tuple(children)))
        try:
            return self._dispatch(action, command, **kwargs)
        finally:
            self._child.reset(token)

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
        child = self._child.get()
        if child:
            return child if not self._state.routing_stale and child.scope_sha256 == scope(self._state) else None
        grant = self._assignment
        if grant and (self._state.routing_stale or grant.scope_sha256 != scope(self._state)):
            self.revoke()
        return self._assignment

    def authorize(self, action, args, kwargs, effects) -> Assignment | None:
        selector = str(args[0] if args else kwargs.get("command", kwargs.get("action", ""))).strip().lower()
        mutation = bool(set(effects) - {"read", "orient"})
        required = None
        # Reviews need no host role: Anchor records the task that wrote each review and
        # readiness reports its observed independence; the owner decides on any shortfall.
        # An owner_approval chat reply needs no host role either: any client may relay it, and
        # the decision keeps its lower-assurance chat label. Memory keeps its own rule.
        chat_approval = ((action == "work_item" and selector == "request_plan_approval")
                         or (action == "workflow" and selector in {"request_delivery_approval", "revoke_delivery"}))
        if (action in {"db_migrate", "register_tool", "save_snap", "archive", "import_md"}
              or kwargs.get("db_path") is not None
              or (action == "save" and kwargs.get("project") is not None)
              or (action in {"project", "config", "concurrency", "memory_hygiene"} and mutation)
              or (action == "work_item" and selector == "approve")
              or (action == "memory" and selector in {"promotion", "seed"} and mutation)
              or (kwargs.get("in_session_approval") is not None and not chat_approval)):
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
