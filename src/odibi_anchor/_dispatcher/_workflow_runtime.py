"""Public workflow operations collect evidence; callers cannot submit attestations."""

from __future__ import annotations

import json

from odibi_anchor._dispatcher._workflow_admission import (
    bound_workflow,
    expands_scope,
    linked_plan,
    work_item_plan_approval,
    workflow_owner,
    workflow_packet,
)
from odibi_anchor.codebase._workflow import (
    WorkflowError,
    acceptance_check,
    create_workflow,
    digest,
    list_workflows,
    read_workflow,
    replay_public_request,
    require_acceptable,
    transition_workflow,
)

DEFAULT_APPROVAL_TIMEOUT_MINUTES = 30
MAX_APPROVAL_TIMEOUT_MINUTES = 240
OWNER_APPROVAL_COMMANDS = frozenset({"request_delivery_approval", "revoke_delivery"})
READ_COMMANDS = frozenset({"status", "list", "trail", "check_plan", "check_claim", "prepare_delivery", "prepare_revocation"})
WRITE_COMMANDS = frozenset({"create", "accept_plan", "implemented", "review", "qualify", "check_artifact",
                            "request_delivery_approval", "revoke_delivery", "verify_delivery", "block", "resume", "cancel", "replan"})


def workflow_action(path, *, session_state, command="status", workflow_id=None, assignment=None, _hosted=False,
                    request_id=None, expected_generation=None, plan=None, review=None, task_window_id=None,
                    reason=None, blocker_kind=None, resolution=None, criterion_id=None,
                    timeout_minutes=None, provider=None, in_session_approval=None,
                    wait_seconds=None, artifact_adoption_sha256=None, offset=None, limit=None,
                    output_format="dict"):
    """Operate on exact task-bound authority without performing destination mutations.

    check_plan reports every problem accept_plan would refuse, storing nothing.
    Create returns a draft ID to bind at a fresh task acceptance via workflow_id.
    All transitions require a caller-observed generation and idempotency key.
    No actor, approval, measurement, candidate, or receipt payload is accepted.
    For request_delivery_approval and revoke_delivery only: ``timeout_minutes``
    (integer 1-240, default 30) bounds the owner's response window; ``wait_seconds``
    (integer 0-120, default 0) bounds how long this call waits for a remote reply
    before returning ``status: "pending"``; ``provider="chat_in_session"`` (or
    ``"databricks_in_session"``) with ``in_session_approval`` completes the challenge
    with the exact reply the owner typed in this session. None of these grants authority.
    """
    from odibi_anchor._dispatcher._workflow_delivery import (
        DESTINATION_KEYS,
        observe_destination,
        prepare_delivery,
        prepare_revocation,
        request_delivery_approval,
        request_delivery_revocation,
    )
    from odibi_anchor._dispatcher._workflow_evidence import (
        _accepted_task,
        check_artifact_baseline,
        collect_artifact_baseline,
        collect_artifact_measurement,
        collect_candidate,
        collect_plan_baseline,
        collect_review,
        criterion_problems,
        qualify_recorded,
        task_closure_state,
        validate_producer_policy,
    )

    if command not in READ_COMMANDS | WRITE_COMMANDS:
        raise ValueError("unknown workflow command")
    if output_format not in {"dict", "markdown"}:
        raise ValueError("workflow output_format must be dict or markdown")
    if command in WRITE_COMMANDS and output_format != "dict":
        raise ValueError("workflow writes require dict output for durability checkpointing")
    if command != "list" and (offset is not None or limit is not None):
        raise ValueError("offset and limit apply only to workflow list")
    if artifact_adoption_sha256 is not None and command != "replan":
        raise ValueError("artifact_adoption_sha256 applies only to replan")
    if (review is not None) != (command == "review"):
        raise ValueError("workflow review requires review, the review record; no other command takes it")
    owner_options = {"timeout_minutes": timeout_minutes, "provider": provider,
                     "in_session_approval": in_session_approval, "wait_seconds": wait_seconds}
    for name, value in owner_options.items():
        if value is not None and command not in OWNER_APPROVAL_COMMANDS:
            raise ValueError(f"{name} applies only to request_delivery_approval and revoke_delivery")
    if timeout_minutes is not None and (
        type(timeout_minutes) is not int or not 1 <= timeout_minutes <= MAX_APPROVAL_TIMEOUT_MINUTES
    ):
        raise ValueError(
            f"timeout_minutes must be an integer from 1 to {MAX_APPROVAL_TIMEOUT_MINUTES} "
            f"(default {DEFAULT_APPROVAL_TIMEOUT_MINUTES})"
        )
    if provider not in (None, "chat_in_session", "databricks_in_session"):
        raise ValueError("provider must be omitted, 'chat_in_session' or 'databricks_in_session'")
    if in_session_approval is not None and (not isinstance(in_session_approval, str) or provider is None):
        raise ValueError("in_session_approval is the exact approval_response string and requires provider")
    if wait_seconds is not None and (type(wait_seconds) is not int or not 0 <= wait_seconds <= 120):
        raise ValueError("wait_seconds must be an integer from 0 to 120 (default 0)")
    public_request = {"command": command, "expected_generation": expected_generation,
                      "plan": plan, "review": review, "reason": reason,
                      "blocker_kind": blocker_kind, "resolution": resolution}
    if criterion_id is not None:
        public_request["criterion_id"] = criterion_id
    if artifact_adoption_sha256 is not None:
        public_request["artifact_adoption_sha256"] = artifact_adoption_sha256
    # The default stays out of the replay key so existing receipts and retries match.
    if timeout_minutes not in (None, DEFAULT_APPROVAL_TIMEOUT_MINUTES):
        public_request["timeout_minutes"] = timeout_minutes
    # wait_seconds only bounds this call's polling, so it never joins the replay key.
    for name in ("provider", "in_session_approval"):
        if owner_options[name] is not None:
            public_request[name] = owner_options[name]
    approval_timeout = timeout_minutes or DEFAULT_APPROVAL_TIMEOUT_MINUTES
    replayed = False
    if task_window_id is not None and command != "trail":
        raise ValueError("task_window_id applies only to trail")
    if command == "trail":
        from odibi_anchor._dispatcher._evidence_trail import evidence_trail
        if any(v is not None for v in (plan, request_id, expected_generation, reason, blocker_kind, resolution, criterion_id)):
            raise ValueError("trail takes only workflow_id or task_window_id")
        packet = evidence_trail(path, session_state=session_state, workflow_id=workflow_id, task_window_id=task_window_id)
    elif command == "list":
        if any(value is not None for value in (
            workflow_id, request_id, expected_generation, plan, review, reason,
            blocker_kind, resolution, criterion_id,
        )):
            raise ValueError("workflow list takes only offset, limit and output_format")
        packet = list_workflows(path, owner=workflow_owner(session_state),
                                offset=0 if offset is None else offset,
                                limit=100 if limit is None else limit)
    elif command == "check_claim":
        from odibi_anchor._dispatcher._workflow_evidence import check_claim

        if not workflow_id or any(v is not None for v in (plan, review, request_id, expected_generation,
                                                         reason, blocker_kind, resolution, criterion_id)):
            raise ValueError("check_claim takes only the exact workflow_id")
        packet = check_claim(path, session_state=session_state, workflow_id=workflow_id)
    elif command == "status":
        if workflow_id is None:
            packet = workflow_packet(path, session_state=session_state)
        else:
            state = read_workflow(path, owner=workflow_owner(session_state), workflow_id=workflow_id)
            packet = {"kind": "workflow_packet", "schema_version": 1, "authority": "projection", "state": state}
    elif command == "check_plan":
        if plan is None or workflow_id is not None or expected_generation is not None:
            raise ValueError("check_plan takes plan only; it stores nothing and needs no workflow_id")
        packet = {"kind": "workflow_plan_check", "schema_version": 1, "authority": "projection",
                  **acceptance_check(plan, DESTINATION_KEYS, criterion_problems), "state_changed": False}
    else:
        accepted = _accepted_task(path, session_state, session_state.task_window_id)
        if command == "create":
            if workflow_id is not None or expected_generation is not None:
                raise ValueError("create accepts plan and request_id, not existing workflow authority")
            plan = linked_plan(plan, linked_work_item=accepted["task"].get("linked_work_item"))
            state = create_workflow(
                path, owner=workflow_owner(session_state), request_id=request_id, plan=plan,
                artifact_baseline=collect_artifact_baseline(plan, session_state=session_state),
                destination_keys=DESTINATION_KEYS, criterion_problems=criterion_problems,
            )
        else:
            prior = None
            binding = accepted["task"].get("workflow_binding")
            if command in WRITE_COMMANDS:
                if type(expected_generation) is not int or expected_generation < 0:
                    raise ValueError("expected_generation must be a nonnegative integer")
                if not isinstance(request_id, str) or not request_id.strip():
                    raise ValueError(
                        "workflow transition requires request_id: a new unique string for each "
                        "transition; reuse one only to retry the identical request"
                    )
                if binding and binding == session_state.workflow_binding and (
                    workflow_id is None or workflow_id == binding["workflow_id"]
                ):
                    prior = replay_public_request(
                        path, owner=workflow_owner(session_state), workflow_id=binding["workflow_id"],
                        request_id=request_id, public_request=public_request,
                    )
            # A completed replan invalidates the old binding for *new* work, but
            # its exact receipt remains readable through the immutable old task.
            state = prior if prior is not None else bound_workflow(path, session_state=session_state)
            if state is None or (workflow_id is not None and workflow_id != state["workflow_id"]):
                raise _wrong_binding(path, session_state=session_state, workflow_id=workflow_id)
            workflow_id = state["workflow_id"]
            if command in {"prepare_delivery", "prepare_revocation"}:
                prepare = prepare_delivery if command == "prepare_delivery" else prepare_revocation
                packet = prepare(path, session_state=session_state, workflow_id=workflow_id)
                packet["next_operation"] = {
                    "status": "input_required", "kind": "owner_approval",
                    "required_context": ["exact owner approval"],
                    "reason": "Preparation is not approval. Obtain the owner's exact decision using the returned approval contract; do not repeat preparation or infer consent.",
                    "destination_mutation_authorized": False,
                }
                return packet if output_format == "dict" else "```json\n" + json.dumps(packet, indent=2) + "\n```"
            partial = None
            if prior is None and command == "verify_delivery":
                partial = replay_public_request(
                    path, owner=workflow_owner(session_state), workflow_id=workflow_id,
                    request_id=request_id + ":readback", public_request=public_request,
                )
                if partial is not None and partial["generation"] == state["generation"]:
                    expected_generation = state["generation"]
            if prior is None and expected_generation != state["generation"]:
                raise WorkflowError("conflict", "refresh workflow generation before acting")
            if prior is not None:
                state = prior
                replayed = True
            elif command == "qualify":
                state = qualify_recorded(path, session_state=session_state, workflow_id=workflow_id,
                                         expected_generation=expected_generation, request_id=request_id,
                                         public_request=public_request)
            elif command in OWNER_APPROVAL_COMMANDS:
                request_owner = (request_delivery_approval if command == "request_delivery_approval"
                                 else request_delivery_revocation)
                state = request_owner(path, session_state=session_state,
                                      workflow_id=workflow_id, request_id=request_id,
                                      timeout_minutes=approval_timeout, public_request=public_request,
                                      provider=provider, in_session_approval=in_session_approval,
                                      wait_seconds=wait_seconds, hosted=_hosted)
                if state.get("kind") == "workflow_owner_approval":
                    # Not approved yet: nothing was transitioned or stored for replay.
                    return {**state, "packet_sha256": digest(state)}
            else:
                operation = command
                if command == "accept_plan":
                    if state["progress"] == "draft":
                        require_acceptable(state["plan"], DESTINATION_KEYS)
                    record = _accepted_task(path, session_state, session_state.task_window_id, require_open=True)
                    validate_producer_policy(state["plan"], session_state.active_task_profile)
                    approval = work_item_plan_approval(
                        state, session_state=session_state,
                        linked_work_item=record["task"].get("linked_work_item"), accepting=True,
                    )
                    payload = {"baseline": collect_plan_baseline(path, session_state=session_state, record=record),
                               "authority_ref": "accepted_task:" + session_state.task_window_id}
                    if assignment:
                        payload["producer_principal"] = assignment.principal
                        payload["producer_assignment"] = assignment.provenance()
                    if approval is not None:
                        payload["work_item_plan_approval"] = approval
                elif command == "check_artifact":
                    operation = "record_check"
                    payload = collect_artifact_measurement(
                        path, session_state=session_state, workflow_id=workflow_id, criterion_id=criterion_id,
                    )
                elif command == "implemented":
                    _accepted_task(path, session_state, session_state.task_window_id, require_open=True)
                    prior_producer = (state.get("candidate") or {}).get("producer")
                    recapture = prior_producer not in (None, session_state.task_window_id)
                    closure = task_closure_state(path, prior_producer) if recapture else None
                    if closure in {"open", "frozen"}:
                        from odibi_anchor._recovery import attach_recovery, dispatcher_operation

                        # A gated producer can no longer produce; only closing it frees the candidate.
                        recovery = ("It has already gated, so it cannot produce again: rebind it, close it "
                                    "with learning assess, then run implemented from this fresh producer."
                                    if closure == "frozen" else
                                    "Rebind it and run workflow implemented there, or close it (review, gate, "
                                    "learning assess) and then run implemented from this fresh producer.")
                        raise attach_recovery(WorkflowError(
                            "wrong_authority",
                            f"only the producing task can establish its candidate: producer {prior_producer} "
                            f"is still open. {recovery}",
                        ), error_code="workflow_candidate_producer_open", context={
                            "workflow_id": workflow_id, "candidate_producer": prior_producer,
                            "candidate_producer_state": closure,
                        }, next_operations=[dispatcher_operation(
                            "task_rebind", kwargs={"task_window_id": prior_producer},
                            reason="rebind the open producer that owns the current candidate"
                                   + (" to close it" if closure == "frozen" else ""),
                        )])
                    # A fresh producer replaces a closed producer's candidate: the domain drops every
                    # measurement and review of the old candidate and the event chain keeps it.
                    candidate = collect_candidate(path, session_state=session_state, workflow_id=workflow_id,
                                                  recapture=recapture)
                    snapshot = candidate["snapshot"]
                    if candidate["kind"] in {"git", "databricks_git_folder"} and not (
                            snapshot.get("changed_paths") or snapshot.get("content_changes")):
                        # An empty candidate could never be reviewed, so refuse it before measurement.
                        raise WorkflowError(
                            "missing_evidence",
                            "candidate has no source changes since its baseline task "
                            f"{candidate.get('baseline_task') or candidate['producer']}; make the planned change "
                            "under this producer. Work committed before this workflow's admission is outside it",
                        )
                    payload = {"candidate": candidate}
                    if assignment:
                        payload["producer_principal"] = assignment.principal
                        payload["producer_assignment"] = assignment.provenance()
                        if assignment.contributors:
                            payload["producer_assignment"]["contributors"] = list(assignment.contributors)
                elif command == "review":
                    operation = "record_review"
                    payload = collect_review(path, session_state=session_state, workflow_id=workflow_id, review=review)
                    if assignment and assignment.role == "reviewer":
                        # Only a host that controls session permissions can enforce separation.
                        if (payload["method"] != "separate_session_declared"
                                or assignment.principal in state.get("producer_principals", ())
                                or assignment.principal == state["admission"].get("producer_principal")):
                            raise WorkflowError("review_required", "use a separate read-only reviewer for this candidate")
                        payload.update(method="separate_session_enforced", reviewer_principal=assignment.principal,
                                       **assignment.provenance())
                elif command == "verify_delivery":
                    payload = observe_destination(path, session_state=session_state, workflow_id=workflow_id)
                    if state["progress"] in {"approved_for_delivery", "qualified"} or state["status"] == "blocked":
                        state = transition_workflow(
                            path, owner=workflow_owner(session_state), workflow_id=workflow_id,
                            expected_generation=expected_generation, request_id=request_id + ":readback",
                            operation="reconcile_delivery", payload={**payload, "outcome": "delivered"},
                            public_request=public_request,
                        )
                        expected_generation = state["generation"]
                elif command == "replan":
                    require_acceptable(plan, DESTINATION_KEYS, stored=False, criterion_problems=criterion_problems)
                    if expands_scope(state, plan):
                        plan = {**plan, "risk": "high"}
                    plan = linked_plan(plan, linked_work_item=accepted["task"].get("linked_work_item"), prior=state)
                    if state["progress"] == "draft" and state["plan"]["execution_mode"] == "artifact_only":
                        check_artifact_baseline(state, session_state=session_state, path=path)
                    baseline = collect_artifact_baseline(plan, session_state=session_state)
                    payload = {"plan": plan, "reason": reason,
                               "artifact_baseline": baseline}
                    if (state["plan"]["execution_mode"] == "artifact_only" and state["candidate"] is None
                            and state.get("admission") and baseline
                            and state["admission"]["authority_ref"] != "accepted_task:" + session_state.task_window_id):
                        original = state["artifact_baseline"]["files"]
                        carried = {name: value for name, value in baseline["files"].items()
                                   if value != original.get(name)}
                        if carried:
                            from odibi_anchor._recovery import attach_recovery, dispatcher_operation

                            adoption = {"prior_admission_sha256": digest(state["admission"]),
                                        "prior_baseline_sha256": digest(state["artifact_baseline"]),
                                        "adopted_by_task": session_state.task_window_id,
                                        "files": carried, "plan_sha256": digest(plan)}
                            token = digest(adoption)
                            if artifact_adoption_sha256 != token:
                                raise attach_recovery(WorkflowError(
                                    "artifact_adoption_required", "replan requires explicit artifact adoption of "
                                    "the prior producer's output bytes; preserve them and inspect the files before retrying",
                                ), error_code="artifact_adoption_required", context={
                                    "artifact_adoption_sha256": token, "adoption": adoption,
                                }, next_operations=[dispatcher_operation(
                                    "workflow", "replan", kwargs={"plan": plan, "reason": reason,
                                        "expected_generation": expected_generation, "request_id": request_id,
                                        "artifact_adoption_sha256": token, "output_format": "dict"},
                                    reason="explicitly adopt these exact bytes for fresh measurement and review",
                                )])
                            payload["artifact_adoption"] = {**adoption, "reason": reason}
                elif command == "resume":
                    payload = {"resolution": resolution}
                elif command == "block":
                    payload = {"reason": reason, "kind": blocker_kind}
                else:
                    payload = {"reason": reason}
                state = transition_workflow(
                    path, owner=workflow_owner(session_state), workflow_id=workflow_id,
                    expected_generation=expected_generation, request_id=request_id,
                    operation=operation, payload=payload, public_request=public_request,
                )
        packet = {"kind": "workflow_packet", "schema_version": 1, "authority": "projection",
                  "state": state, "destination_mutation_performed": False,
                  "replayed": replayed,
                  "observation_semantics": "historical acknowledgement" if replayed else "current transition"}
    state = packet.get("state")
    if isinstance(state, dict) and state.get("progress") == "draft":
        packet["acceptance_check"] = acceptance_check(state["plan"], DESTINATION_KEYS, criterion_problems)
    if (command in {"check_plan", "create", "replan", "accept_plan", "status"}
            and packet.get("status") != "unphased_unsupported_collector"):
        from odibi_anchor.launch_diagnostics import workflow_requirements

        packet["launch_requirements"] = workflow_requirements()
    packet.pop("packet_sha256", None)
    packet = {**packet, "packet_sha256": digest(packet)}
    return packet if output_format == "dict" else "```json\n" + json.dumps(packet, indent=2) + "\n```"


def _wrong_binding(path, *, session_state, workflow_id):
    """Refuse an unbound transition and name the open task that holds the binding, if any."""
    from odibi_anchor._recovery import attach_recovery, dispatcher_operation
    from odibi_anchor.codebase._task_authority import open_task_summaries

    message = "operation requires this exact accepted task workflow binding"
    if workflow_id is None:
        return WorkflowError("wrong_authority", message + "; pass the workflow_id this operation targets")
    holders = [item for item in open_task_summaries(path, session_state=session_state)
               if item["workflow_id"] == workflow_id]
    if holders:
        named = ", ".join(item["task_window_id"] for item in holders)
        message += (f": workflow {workflow_id} is bound to open task {named}. Rebind it with "
                    "anchor('task_rebind', task_window_id=...) and retry from that task.")
    else:
        message += (f": no open task is bound to workflow {workflow_id}. Accept a fresh task with "
                    f"workflow_id={workflow_id!r} at the workflow's risk, then retry.")
    return attach_recovery(WorkflowError("wrong_authority", message), error_code="workflow_binding_mismatch",
                           context={"workflow_id": workflow_id,
                                    "bound_open_tasks": [item["task_window_id"] for item in holders],
                                    "current_task_window_id": getattr(session_state, "task_window_id", None)},
                           next_operations=[dispatcher_operation(
                               "task_rebind", kwargs={"task_window_id": item["task_window_id"]},
                               reason="rebind the open task bound to this workflow",
                           ) for item in holders])


def producer_before_candidate(path, *, session_state) -> bool:
    """Whether this task produces an active workflow that has no implemented candidate yet."""
    binding = getattr(session_state, "workflow_binding", None)
    if not binding or "review_candidate_sha256" in binding:
        return False
    try:
        state = bound_workflow(path, session_state=session_state)
    except WorkflowError:
        return False  # a stale or mismatched binding is recovered by closing this task
    return state is not None and state["status"] == "active" and state["candidate"] is None


def refuse_learning_before_candidate(path, *, session_state, command):
    """Refuse learning that would open an obligation on a producer before workflow implemented.

    A learning obligation freezes the task: accept_plan and implemented require an open
    task, so creating one first strands the workflow without a candidate.
    """
    if not producer_before_candidate(path, session_state=session_state):
        return
    raise WorkflowError(
        "learning_before_candidate",
        f"learning {command} now would freeze this producer task before workflow implemented: it "
        "creates a learning obligation, and accept_plan and implemented refuse a task that has one. "
        "Nothing was stored. Run workflow implemented first (after accept_plan if the plan is still a "
        "draft), measure each criterion, review, gate, then learning assess; qualify follows the closed "
        "producer. To stop without delivering, use learning safe_stop.",
    )


def bind_task_workflow(path, *, session_state, workflow_id, task_call=None):
    """Prepare binding before immutable task persistence; never alter an old record.

    ``task_call`` is the caller's ``(args, kwargs)`` and only shapes the copy-ready
    correction in a rejection; it never contributes authority.
    """
    from odibi_anchor._dispatcher._workflow_admission import bind_workflow
    from odibi_anchor._dispatcher._workflow_evidence import bind_review, validate_producer_policy

    profile = session_state.active_task_profile
    if profile.execution_mode == "read_only" and profile.work_type == "verify":
        return bind_review(path, session_state=session_state, workflow_id=workflow_id)
    state = read_workflow(path, owner=workflow_owner(session_state), workflow_id=workflow_id)
    validate_producer_policy(state["plan"], profile)
    ranks = {"low": 0, "medium": 1, "high": 2}
    required = state["plan"]["risk"]
    if ranks[profile.risk] < ranks[required]:
        from odibi_anchor._recovery import attach_recovery, dispatcher_operation

        call_args, call_kwargs = task_call if task_call is not None else ((), {})
        corrected = {key: value for key, value in dict(call_kwargs).items()
                     if not str(key).startswith("_")}
        corrected.update(risk=required, workflow_id=workflow_id)
        raise attach_recovery(WorkflowError(
            "wrong_authority",
            f"accepted task cannot downgrade workflow risk: workflow {workflow_id} requires "
            f"risk={required!r}, but the task was accepted with risk={profile.risk!r}. "
            f"Restate risk={required!r} explicitly on the producer task.",
        ), error_code="workflow_risk_downgrade", context={
            "workflow_id": workflow_id, "required_risk": required, "requested_risk": profile.risk,
            "execution_mode": state["plan"]["execution_mode"],
        }, next_operations=[dispatcher_operation(
            "task", *call_args, kwargs=corrected,
            reason=f"accept the producer at the workflow's exact risk ({required})",
            retry_safety="not_idempotent",
        )])
    return bind_workflow(path, session_state=session_state, workflow_id=workflow_id)


def bound_criterion_method(path, *, session_state, criterion_id):
    """Name the bound plan's method for ``criterion_id``; None when unreadable or absent."""
    try:
        state = bound_workflow(path, session_state=session_state)
    except (WorkflowError, ValueError):
        return None
    return next((c.get("method") for c in (state or {}).get("plan", {}).get("criteria", [])
                 if c.get("id") == criterion_id), None)


def measured_test(path, *, session_state, runner, criterion_id, args, kwargs):
    """Retain actual runner output with exact before/after candidate and environment."""
    from odibi_anchor._dispatcher._session_tools import finish_test_steps

    if bound_criterion_method(path, session_state=session_state, criterion_id=criterion_id) == "command":
        return measured_command(path, session_state=session_state, criterion_id=criterion_id,
                                args=args, kwargs=kwargs)
    steps = measured_test_steps(path, session_state=session_state, criterion_id=criterion_id,
                                args=args, kwargs=kwargs)
    options = next(steps)
    try:
        return finish_test_steps(steps, runner(**options))
    finally:
        steps.close()


def measured_test_steps(path, *, session_state, criterion_id, args, kwargs):
    """Suspend after capturing admission, candidate and environment; resume in the caller."""
    from pathlib import Path

    from odibi_anchor._dispatcher._session_tools import _format_test_result
    from odibi_anchor._dispatcher._workflow_evidence import (
        collect_candidate,
        collect_test_measurement,
        criterion_problems,
        runtime_environment,
    )
    from odibi_anchor._recovery import attach_recovery, dispatcher_operation

    def rejected(exc, *operations):
        # Nothing ran, so the call is neither passing nor failing evidence.
        return attach_recovery(exc, error_code="workflow_measurement_rejected", context={
            "executed": False, "criterion_id": criterion_id,
            "reason_code": getattr(exc, "code", "invalid_request"),
        }, next_operations=operations)

    state = bound_workflow(path, session_state=session_state)
    if state is None or state["progress"] != "implemented" or state["status"] != "active":
        raise rejected(WorkflowError("missing_evidence", "measurement requires a bound implemented candidate"))
    criteria = [c for c in state["plan"]["criteria"] if c["id"] == criterion_id]
    if len(criteria) == 1 and criteria[0]["method"] == "command":
        raise rejected(ValueError("a command criterion runs synchronously: omit wait_seconds and poll"),
                       dispatcher_operation("test", kwargs={"workflow_criterion": criterion_id,
                                                            "output_format": "dict"},
                                            reason="run the criterion's planned argv",
                                            retry_safety="not_idempotent"))
    exact = []
    if len(criteria) == 1 and criteria[0]["method"] == "pytest":
        exact = [dispatcher_operation(
            "test", kwargs={"target": criteria[0].get("test_targets"), "workflow_criterion": criterion_id,
                            "timeout": kwargs.get("timeout", 600), "output_format": "dict"},
            reason="measure with the criterion's exact test_targets", retry_safety="not_idempotent",
        )]
    if args or kwargs.get("mark"):
        raise rejected(ValueError(
            "workflow measurement requires exact keyword target list without marker filters"), *exact)
    targets = kwargs.get("target")
    if (len(criteria) != 1 or criteria[0]["method"] != "pytest"
            or not isinstance(targets, list) or targets != criteria[0].get("test_targets")):
        raise rejected(WorkflowError(
            "missing_evidence", "test target must exactly match the workflow criterion"), *exact)
    output_format = kwargs.get("output_format", "dict")
    if output_format != "dict":
        raise rejected(ValueError("workflow measurements require dict output for durability checkpointing"),
                       *exact)
    root = Path(session_state.target_root).resolve()
    if (criterion_problems({**state["plan"], "criteria": criteria})
            or any(not (root / target.split("::", 1)[0]).resolve().is_relative_to(root) for target in targets)):
        raise rejected(WorkflowError("out_of_scope", "pytest test_targets must resolve under the target root"))
    before = collect_candidate(path, session_state=session_state, workflow_id=state["workflow_id"])
    name = criteria[0].get("environment")
    try:
        environment = runtime_environment(name)
    except ValueError as exc:
        raise rejected(exc, *exact) from exc
    result = yield {**kwargs, "output_format": "dict", **({"environment": name} if name else {})}
    comparison = None
    if criteria[0].get("baseline"):
        from odibi_anchor._dispatcher._workflow_baseline import compare_baseline
        comparison = compare_baseline(root, state, criteria[0], environment, kwargs.get("timeout") or 600)
    after = collect_candidate(path, session_state=session_state, workflow_id=state["workflow_id"])
    measurement = collect_test_measurement(state=state, before=before, after=after,
                                          criterion_id=criterion_id, targets=targets,
                                          environment_before=environment, result=result)
    if comparison:
        measurement["baseline"] = comparison
        result["baseline"] = comparison
        if not comparison["satisfied"] or measurement["counts"]["passed"] != 1:
            measurement["status"] = "failed"
    updated = transition_workflow(
        path, owner=workflow_owner(session_state), workflow_id=state["workflow_id"],
        expected_generation=state["generation"], request_id="test:" + digest(measurement),
        operation="record_check", payload=measurement,
    )
    result["workflow_measurement"] = {"workflow_id": state["workflow_id"], "criterion_id": criterion_id,
                                      "status": measurement["status"], "generation": updated["generation"]}
    if measurement["status"] == "failed" and measurement["counts"]["skipped"]:
        from odibi_anchor._dispatcher._workflow_evidence import missing_optional_dependencies

        missing = missing_optional_dependencies((result.get("samples") or {}).get("skip_reasons"))
        result["workflow_measurement"]["skipped"] = measurement["counts"]["skipped"]
        result["workflow_measurement"]["missing_dependencies"] = missing
        result.setdefault("findings", []).append(
            f"Criterion {criterion_id!r} requires zero skipped tests; "
            f"{measurement['counts']['skipped']} skipped."
            + (f" Install the missing optional dependencies in the qualification environment and "
               f"re-measure: {', '.join(missing)}." if missing
               else " Inspect samples.skip_reasons for the skip causes.")
        )
    return _format_test_result(result, output_format)


def measured_command(path, *, session_state, criterion_id, args, kwargs):
    """Run a command criterion's accepted argv once, with the candidate stable before and after."""
    from pathlib import Path

    from odibi_anchor._dispatcher._session_tools import run_command
    from odibi_anchor._dispatcher._workflow_evidence import (
        DEFAULT_COMMAND_TIMEOUT_S,
        collect_candidate,
        collect_command_measurement,
        runtime_environment,
    )
    from odibi_anchor._recovery import attach_recovery, dispatcher_operation
    from odibi_anchor.pytest_runner import named_environment

    exact = dispatcher_operation(
        "test", kwargs={"workflow_criterion": criterion_id, "output_format": "dict"},
        reason="run the criterion's planned argv", retry_safety="not_idempotent",
    )

    def rejected(exc):
        # Nothing ran, so the call is neither passing nor failing evidence.
        return attach_recovery(exc, error_code="workflow_measurement_rejected", context={
            "executed": False, "criterion_id": criterion_id,
            "reason_code": getattr(exc, "code", "invalid_request"),
        }, next_operations=[exact])

    state = bound_workflow(path, session_state=session_state)
    if state is None or state["progress"] != "implemented" or state["status"] != "active":
        raise rejected(WorkflowError("missing_evidence", "measurement requires a bound implemented candidate"))
    criteria = [c for c in state["plan"]["criteria"] if c["id"] == criterion_id]
    if len(criteria) != 1 or criteria[0]["method"] != "command":
        raise rejected(WorkflowError("missing_evidence", "measurement must match an exact command criterion"))
    if args or set(kwargs) - {"output_format"} or kwargs.get("output_format", "dict") != "dict":
        raise rejected(ValueError("a command criterion runs its planned argv: pass only workflow_criterion "
                                  "and output_format='dict', no target, mark or timeout"))
    criterion = criteria[0]
    root = Path(session_state.target_root).resolve()
    cwd = root / criterion.get("cwd", "")
    if (any(part.is_symlink() for part in (cwd, *cwd.parents) if part.is_relative_to(root))
            or not cwd.resolve().is_relative_to(root) or not cwd.is_dir()):
        raise rejected(WorkflowError("missing_evidence", "command cwd must be an existing directory under the target root"))
    name = criterion.get("environment")
    try:
        environment = runtime_environment(name)
        launch = named_environment(name) if name is not None else {
            "kind": "local", "python": environment["executable"], "env": {}}
    except ValueError as exc:
        raise rejected(exc) from exc
    before = collect_candidate(path, session_state=session_state, workflow_id=state["workflow_id"])
    try:
        run = run_command(criterion["argv"], cwd=cwd, environment=launch,
                          timeout=criterion.get("timeout_seconds", DEFAULT_COMMAND_TIMEOUT_S))
    except ValueError as exc:
        raise rejected(exc) from exc
    after = collect_candidate(path, session_state=session_state, workflow_id=state["workflow_id"])
    measurement = collect_command_measurement(state=state, before=before, after=after,
                                              criterion_id=criterion_id, environment_before=environment,
                                              run=run)
    updated = transition_workflow(
        path, owner=workflow_owner(session_state), workflow_id=state["workflow_id"],
        expected_generation=state["generation"], request_id="command:" + digest(measurement),
        operation="record_check", payload=measurement,
    )
    status = measurement["status"]
    outcome = "TIMEOUT" if run["timed_out"] else f"exit code {run['exit_code']}"
    return {
        "kind": "command_run", "subject": criterion_id,
        "summary": f"{'PASS' if status == 'satisfied' else 'FAIL'}: {outcome} "
                   f"(expected {measurement['result']['expected_exit_code']}, {run['duration_s']:.1f}s)",
        "metrics": {"exit_code": run["exit_code"], "timed_out": run["timed_out"],
                    "duration_s": run["duration_s"]},
        "findings": [] if status == "satisfied" else [
            f"Criterion {criterion_id!r} failed: {outcome}; see samples.output_tail."],
        "risks": [],
        "samples": {"argv": criterion["argv"], "launched": run["launched"], "output_tail": run["output_tail"]},
        "suggested_next_actions": [],
        "workflow_measurement": {"workflow_id": state["workflow_id"], "criterion_id": criterion_id,
                                 "status": status, "generation": updated["generation"]},
    }
