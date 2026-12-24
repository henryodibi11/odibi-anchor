"""Read saved evidence links, never live files, provider state or caller claims."""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path, PurePosixPath

from odibi_anchor._dispatcher._workflow_admission import workflow_owner
from odibi_anchor._dispatcher._workflow_evidence import _accepted_task
from odibi_anchor._forensic_replay.journal import redact_payload
from odibi_anchor.codebase import _task_authority as tasks
from odibi_anchor.codebase import structured_learning_context as learning
from odibi_anchor.codebase._authority_relocation import load_relocations
from odibi_anchor.codebase._task_execution import inspect_terminal_records
from odibi_anchor.codebase._workflow import WorkflowError, digest, read_workflow


def _fields(record, *keys):
    return {key: record[key] for key in keys if key in record}


def _bound(record, state):
    binding = record["task"].get("workflow_binding") or {}
    return (binding.get("schema_version") == 1
            and binding.get("task_window_id") == record["identity"]["task_window_id"]
            and binding.get("workflow_id") == state["workflow_id"]
            and binding.get("owner_sha256") == digest(state["owner"])
            and binding.get("plan_sha256") == state["plan_sha256"]
            and binding.get("execution_mode") == record["task"]["profile"]["execution_mode"]
            and ("review_candidate_sha256" not in binding or (
                state["candidate"] is not None and binding["review_candidate_sha256"] == digest(state["candidate"]))))


def _workflow_tasks(connection, session_state, state):
    # Find even bindings made before admission. The JSON index predicate alone
    # cannot establish either ownership or the exact review subject.
    tasks._verify_schema(connection)
    owner = tasks._owner_identity(session_state)
    relocations = load_relocations(connection)
    for row in connection.execute(
        "SELECT * FROM accepted_task_records WHERE project_id=? "
        "AND json_extract(record_json,'$.task.workflow_binding.workflow_id')=? ORDER BY task_window_id",
        (owner["project_id"], state["workflow_id"]),
    ):
        record = tasks._load_verified_record(row)
        if tasks._matches_owner(record, owner, relocations) and _bound(record, state):
            yield record


def _observations(connection, project, task):
    # Obligation ownership, capture provenance and applicability are distinct.
    rows = connection.execute(
        "SELECT i.item_id,i.applicability_scope,i.project_refs,i.status,o.obligation_id,a.assessment_id "
        "FROM learning_obligations o JOIN learning_items i "
        "ON json_extract(i.provenance,'$.learning_obligation_id')=o.obligation_id "
        "AND json_extract(i.provenance,'$.task_window_id')=o.task_window_id "
        "AND json_extract(i.provenance,'$.session_id')=o.session_ref "
        "LEFT JOIN learning_assessment_observations ao ON ao.observation_id=i.item_id "
        "LEFT JOIN learning_assessments a ON a.assessment_id=ao.assessment_id AND a.obligation_id=o.obligation_id "
        "WHERE o.owner_state='owned' AND o.project_id=? AND o.task_window_id=? "
        "AND i.kind='observation' ORDER BY i.item_id", (project, task),
    )
    for row in rows:
        scope, refs = row["applicability_scope"], json.loads(row["project_refs"])
        if ((scope == "workbench" and refs == []) or (scope == "project_local" and refs == [project])
                or (scope == "cross_project" and isinstance(refs, list) and project in refs)):
            yield {"task_window_id": task, "observation_id": row["item_id"],
                   **_fields(dict(row), "status", "applicability_scope", "obligation_id", "assessment_id")}


def _artifact_path(name):
    if not isinstance(name, str) or name.startswith("[REDACTED") or any(c in name for c in "?#:"):
        return None
    path = PurePosixPath(name.replace("\\", "/"))
    if path.parts and not path.is_absolute() and ".." not in path.parts:
        return str(path)
    return None


def _add_task(trail, path, connection, record, has_learning):
    identity, task = record["identity"], record["task"]
    window = identity["task_window_id"]
    entry = {"task_window_id": window, "record_id": record["record_id"],
             "preset": task.get("preset"),
             "problem_id": task.get("linked_problem"), "spec_id": task.get("linked_spec"),
             "work_item_id": task.get("linked_work_item"), "terminal": None}
    trail["tasks"].append(entry)
    if has_learning:
        trail["learning_observations"].extend(_observations(connection, identity["project_id"], window))
    rows = inspect_terminal_records(path, project_id=identity["project_id"], task_window_id=window)["records"]
    if not rows:
        return
    row, terminal = rows[0], rows[0]["record"]
    if not tasks.verified_task_session(connection, accepted=record, session_id=row["session_id"], ended_at=row["ended_at"]):
        raise WorkflowError("wrong_authority", "terminal record lacks verified task-session lineage")
    assessment = (terminal.get("learning_assessment") or {}).get("value") or {}
    entry["terminal"] = {**_fields(row, "record_id", "record_sha256", "terminal_status", "problem_id",
                                   "spec_id", "work_item_id"),
                         **_fields(assessment, "assessment_id", "outcome")}
    for fact in terminal.get("managed_artifacts", []):
        artifact = fact["value"]
        name = _artifact_path(artifact.get("path"))
        # Terminal redaction can remove an absolute path. Keep its fact digest,
        # not a guessed path or a claim that this is the content digest.
        if name or fact.get("sha256"):
            trail["artifacts"].append({"task_window_id": window, "path": name, "kind": artifact.get("kind"),
                                       "fact_sha256": fact.get("sha256"), "sha256": fact.get("content_sha256")})


def _add_workflow(trail, state):
    admission = state.get("admission") or {}
    approval = admission.get("work_item_plan_approval") or {}
    trail["workflow"] = {**_fields(state, "workflow_id", "generation", "phase", "progress", "status", "plan_sha256"),
                         "work_item_id": state["plan"].get("work_item"),
                         "accepted_task_record": admission.get("baseline", {}).get("accepted_task_record"),
                         "approval_id": approval.get("approval_id"),
                         "approved_spec": _fields(approval.get("spec") or {}, "name", "sha256") or None}
    candidate = state["candidate"]
    if not candidate:
        return
    subject = digest(candidate)
    trail["candidate"] = {"candidate_sha256": subject,
                          **_fields(candidate, "kind", "identity", "producer", "baseline_task")}
    if qualification := state["qualification"]:
        trail["qualification"] = _fields(qualification, "plan_sha256", "candidate_sha256", "review_minimum",
                                         "producer_terminal_record_sha256")
    if candidate["kind"] == "managed_artifacts":
        for name, fact in sorted(candidate["snapshot"].items()):
            relative = _artifact_path(name)
            if relative and relative in state["plan"].get("artifact_paths", []):
                trail["artifacts"].append({"candidate_sha256": subject, "path": relative, **_fields(fact, "sha256", "size")})
    fields = ("method", "status", "candidate_sha256", "plan_sha256", "evidence_ref")
    for key, check in sorted(state["measurements"].items()):
        trail["measurements"].append({"criterion_id": key, **_fields(check, *fields, "environment_sha256")})
    if review := state["review_result"]:
        trail["reviews"].append(_fields(review, *fields, "reviewer", "evidence_kind"))
    if state["approval"] or state["delivery"] or state["verification"]:
        trail["delivery"] = {"destination_kind": state["plan"]["destination"]["kind"],
                             "approval_recorded": bool(state["approval"]), "verified": state["completed"],
                             "receipt_sha256": digest(state["delivery"]) if state["delivery"] else None,
                             **_fields(state["verification"] or {}, *fields)}


def evidence_trail(path, *, session_state, workflow_id=None, task_window_id=None):
    """Return a metadata-only projection for one explicit durable selector."""
    selector = workflow_id if workflow_id is not None else task_window_id
    if (workflow_id is None) == (task_window_id is None) or not isinstance(selector, str) or not selector.strip():
        raise ValueError("provide exactly one nonempty workflow_id or task_window_id")
    owner = workflow_owner(session_state)
    if not Path(path).expanduser().is_file():
        raise WorkflowError("unavailable", "evidence store is unavailable")
    trail = {"kind": "evidence_trail", "schema_version": 1, "authority": "projection", "project_id": owner["project_id"],
             "workflow_id": workflow_id, "task_window_id": task_window_id, "workflow": None, "tasks": [],
             "candidate": None, "measurements": [], "reviews": [], "learning_observations": [],
             "artifacts": [], "qualification": None, "delivery": None}
    with closing(tasks._connect(path, read_only=True)) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        records = []
        if task_window_id is not None:
            if "accepted_task_records" not in tables:
                raise WorkflowError("unavailable", "accepted task is unavailable")
            record = _accepted_task(path, session_state, task_window_id)
            records.append(record)
            binding = record["task"].get("workflow_binding") or {}
            workflow_id = trail["workflow_id"] = binding.get("workflow_id")
        if workflow_id:
            state = read_workflow(path, owner=owner, workflow_id=workflow_id)
            if records and not _bound(records[0], state):
                trail["workflow"] = {"workflow_id": workflow_id, "binding_current": False}
            else:
                _add_workflow(trail, state)
                if not records and "accepted_task_records" in tables:
                    records.extend(_workflow_tasks(connection, session_state, state))
        has_learning = bool(records and "learning_obligations" in tables)
        if has_learning:
            learning._verify(connection)
        for record in records:
            _add_task(trail, path, connection, record, has_learning)
    # The journal limits apply per record, not across a workflow's entire history.
    groups = {key: [redact_payload(item) for item in values]
              for key, values in trail.items() if isinstance(values, list)}
    return {**redact_payload({key: value for key, value in trail.items() if key not in groups}), **groups}
