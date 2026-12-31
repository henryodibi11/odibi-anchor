"""Runtime-derived workflow candidates and review provenance.

These collectors are internal. They do not authenticate an agent principal,
perform external effects, or treat caller-authored findings as measurements.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Any

from odibi_anchor._dispatcher._workflow_admission import work_item_plan_approval, workflow_owner
from odibi_anchor.codebase._workflow import (
    REVIEW_METHODS,
    WorkflowError,
    canonical,
    digest,
    read_workflow,
    review_floor,
    review_meets,
)


def _accepted_task(path, session_state, task_window_id, *, require_open=False):
    from odibi_anchor.codebase._authority_relocation import load_relocations
    from odibi_anchor.codebase._task_authority import (
        _connect,
        _load_verified_record,
        _matches_owner,
        _owner_identity,
        _verify_schema,
    )

    connection = _connect(path, read_only=True)
    try:
        _verify_schema(connection)
        row = connection.execute(
            "SELECT * FROM accepted_task_records WHERE task_window_id=?", (task_window_id,),
        ).fetchone()
        if row is None:
            raise WorkflowError("unavailable", "accepted workflow task is unavailable")
        record = _load_verified_record(row)
        if not _matches_owner(record, _owner_identity(session_state), load_relocations(connection)):
            raise WorkflowError("wrong_authority", "workflow task belongs to another exact authority")
        if require_open:
            causes = _closure_causes(connection, task_window_id)
            if causes:
                raise WorkflowError(
                    "wrong_authority",
                    "this task can no longer accept a plan or produce a candidate: " + "; ".join(causes)
                    + ". Recovery: if accept_plan already succeeded, send workflow replan with the same plan "
                    "and a reason; close this task (learning assess, or learning safe_stop); then with a "
                    "clean worktree open a fresh producer with the same workflow_id and risk, accept_plan, "
                    "and run workflow implemented before any gate or learning capture; see help('workflow').",
                )
        return record
    finally:
        connection.close()


_CLOSED_CAUSES = ("the task is closed",
                  "the task has a terminal record (learning assess or safe_stop finished it)")


def _closure_causes(connection, task_window_id):
    """Name why a task can no longer produce: closed, terminal, or frozen by learning."""
    tables = {item[0] for item in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    causes = []
    if connection.execute(
        "SELECT 1 FROM accepted_task_events WHERE task_window_id=? AND event_type='closed'",
        (task_window_id,),
    ).fetchone():
        causes.append(_CLOSED_CAUSES[0])
    for table, cause in (
        ("terminal_task_records", _CLOSED_CAUSES[1]),
        ("learning_obligations", "a successful gate, learning capture or learning assess on this task "
                                 "created a learning obligation"),
    ):
        if table in tables and connection.execute(
            f"SELECT 1 FROM {table} WHERE task_window_id=?", (task_window_id,),
        ).fetchone():
            causes.append(cause)
    return causes


def task_closure_state(path, task_window_id):
    """Return ``closed``, ``frozen`` (learning obligation, not closed) or ``open``; read-only."""
    from odibi_anchor.codebase._task_authority import _connect, _verify_schema

    connection = _connect(path, read_only=True)
    try:
        _verify_schema(connection)
        causes = _closure_causes(connection, task_window_id)
    finally:
        connection.close()
    if any(cause in _CLOSED_CAUSES for cause in causes):
        return "closed"
    return "frozen" if causes else "open"


def collect_artifact_baseline(plan, *, session_state):
    """Observe planned outputs before implementation, including explicit absence.

    Metadata detects same-byte rewrites; this is a bounded observation, not a
    filesystem lock. Ancillary planning/evidence artifacts are not output paths.
    """
    from odibi_anchor._utils._session_state import is_managed_artifact_path

    if not isinstance(plan, dict) or plan.get("execution_mode") != "artifact_only":
        return None
    root = Path(session_state.artifact_root).resolve()
    files = {}
    for name in _paths(plan, "artifact_paths"):
        item = root / name
        if (any(part.is_symlink() for part in (item, *item.parents) if part.is_relative_to(root))
                or not item.resolve().is_relative_to(root)
                or not is_managed_artifact_path(str(item), artifact_root=str(root),
                                                target_root=session_state.target_root)):
            raise WorkflowError("out_of_scope", "pre-plan artifact requires a managed non-link path")
        try:
            if not item.exists():
                files[name] = None
                continue
            if not item.is_file():
                raise WorkflowError("unavailable", "pre-plan artifact must be a regular file or absent")
            before = item.stat()
            data = item.read_bytes()
            after = item.stat()
            if any(getattr(before, key) != getattr(after, key) for key in (
                "st_dev", "st_ino", "st_mode", "st_size", "st_mtime_ns", "st_ctime_ns",
            )):
                raise WorkflowError("stale_evidence", "pre-plan artifact changed during observation")
            files[name] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
                           "mtime_ns": after.st_mtime_ns, "ctime_ns": after.st_ctime_ns}
        except OSError as exc:
            raise WorkflowError("unavailable", "pre-plan artifact observation unavailable") from exc
    return {"plan_sha256": digest(plan), "files": files}


def check_artifact_baseline(state, *, session_state, path):
    """Never replace unavailable historical evidence with a current snapshot."""
    from odibi_anchor.codebase._workflow_artifact_restore import matches_restored_baseline

    baseline = state.get("artifact_baseline")
    if not baseline or baseline.get("plan_sha256") != state["plan_sha256"]:
        raise WorkflowError("missing_evidence", "pre-plan artifact baseline unavailable; preserve work and recover authority")
    observed = collect_artifact_baseline(state["plan"], session_state=session_state)
    if not matches_restored_baseline(path, state=state, owner=workflow_owner(session_state), observed=observed):
        raise WorkflowError("stale_evidence", "pre-plan artifact changed; preserve work and recover authority")
    return observed


_DELTA_COMMIT = re.compile(r"\d{20}\.json")


def _file_fact(item):
    with item.open("rb") as handle:
        sha256 = hashlib.file_digest(handle, "sha256").hexdigest()
    return {"sha256": sha256, "size": item.stat().st_size}


def collect_data_observation(plan, *, session_state, required):
    """Observe each declared data output under the target root: file bytes or a Delta commit.

    A Delta table is identified by its latest ``_delta_log`` commit version and that
    commit's bytes, not by reading the table. ``required=False`` records absence, for
    the pre-write observation taken at plan admission.
    """
    root = Path(session_state.target_root).resolve()
    observed = {}
    for name in _paths(plan, "data_paths"):
        item = root / name
        if (any(part.is_symlink() for part in (item, *item.parents) if part.is_relative_to(root))
                or not item.resolve().is_relative_to(root)):
            raise WorkflowError("out_of_scope", f"data output {name} requires a non-link path under the target root")
        try:
            if item.is_file():
                observed[name] = {"type": "file", **_file_fact(item)}
                continue
            log = item / "_delta_log"
            commits = ([entry for entry in log.iterdir() if _DELTA_COMMIT.fullmatch(entry.name)]
                       if item.is_dir() and log.is_dir() and not log.is_symlink() else [])
            if commits:
                latest = max(commits, key=lambda entry: entry.name)
                if latest.is_symlink() or not latest.is_file():
                    raise WorkflowError("out_of_scope", f"data output {name} has a linked or irregular Delta commit")
                fact = _file_fact(latest)
                observed[name] = {"type": "delta", "version": int(latest.name[:20]),
                                  "commit_sha256": fact["sha256"], "commit_size": fact["size"]}
                continue
            if not required and not item.exists():
                observed[name] = None
                continue
        except OSError as exc:
            raise WorkflowError("unavailable", f"data output {name} observation unavailable") from exc
        raise WorkflowError("unavailable", f"data output {name} must be a regular file or a Delta table "
                            "directory with _delta_log commits" + ("" if required else " (or absent)"))
    return observed


def collect_plan_baseline(path, *, session_state, record):
    """Observe admission without laundering pre-plan edits or adoption."""
    baseline_ref = {"accepted_task_record": record["record_id"]}
    mode = record["task"]["profile"]["execution_mode"]
    if mode in {"artifact_only", "data_change"}:
        state = read_workflow(path, owner=workflow_owner(session_state),
                              workflow_id=record["task"]["workflow_binding"]["workflow_id"])
        if mode == "data_change":
            # Before-write state of every declared output: the rollback point and the diff base.
            return {**baseline_ref, "data_observation": collect_data_observation(
                state["plan"], session_state=session_state, required=False)}
        return {**baseline_ref, "artifact_observation": check_artifact_baseline(state, session_state=session_state, path=path)}
    if mode != "source_change":
        return baseline_ref
    from odibi_anchor._repository_snapshot import capture_task_change_scope
    from odibi_anchor.codebase._task_authority import _restore_baseline

    baseline = _restore_baseline(record.get("repository_baseline"), session_state.repository_provider)
    if baseline is None:
        raise WorkflowError("unavailable", "source admission requires accepted repository evidence")
    scope = capture_task_change_scope(baseline, session_state.task_repository_write_fingerprints)
    provenance = scope.provenance
    adoption = getattr(baseline, "adoption_provenance", None)
    if adoption:
        from odibi_anchor.codebase._adopted_dirty import (
            _connect,
            _verify_approval_row,
            adoption_status,
        )

        if adoption_status(path, adoption_id=adoption["adoption_id"])["status"] != "active":
            raise WorkflowError("wrong_authority", "source adoption withdrawn before plan acceptance")
        connection = _connect(path, read_only=True)
        try:
            row = connection.execute(
                "SELECT * FROM dirty_adoption_approvals WHERE approval_id=?",
                (adoption["approval_id"],),
            ).fetchone()
            if row is None:
                raise WorkflowError("unavailable", "source adoption approval is unavailable")
            approval = _verify_approval_row(row)
        finally:
            connection.close()
        observed = {key: getattr(scope, key) for key in (
            "branch", "head_sha", "configured_target_ref", "target_sha", "merge_base_sha",
        )}
        observed.update({key: list(getattr(scope, key)) for key in (
            "staged_paths", "unstaged_paths", "untracked_paths", "changed_paths",
        )})
        observed.update({key: provenance[key] for key in ("index_fingerprint", "worktree_fingerprint")})
        if (observed != approval["subject"]["repository"]
                or provenance.get("target_drift") or scope.local_conflict_result != "clear"):
            raise WorkflowError("stale_evidence", "adopted source changed before plan acceptance")
        observation = {"basis": "adopted_pre_plan_source", "adoption_id": adoption["adoption_id"],
                       "approval_id": adoption["approval_id"], "repository": observed}
    else:
        head = getattr(scope, "head_sha", None)
        if (scope.changed_paths or provenance.get("target_drift") or provenance.get("target_birth")
                or head != getattr(baseline, "task_start_head_sha", head)
                or getattr(scope, "local_conflict_result", "clear") != "clear"):
            raise WorkflowError("stale_evidence", "source changed before plan acceptance; preserve work and recover authority")
        observation = {"basis": "unchanged_task_source", "head_sha": head,
                       "evidence_kind": getattr(scope, "evidence_kind", "local_git"),
                       "changed_paths": []}
    return {**baseline_ref, "source_observation": observation}


def producer_completion(path, *, session_state, producer):
    """Verify existing task closure; never synthesize a gate or learning receipt."""
    from odibi_anchor.codebase._task_authority import (
        _canonical,
        _connect,
        _verify_schema,
        verified_task_session,
    )
    from odibi_anchor.codebase._task_execution import inspect_terminal_records

    accepted = _accepted_task(path, session_state, producer)
    identity = accepted["identity"]
    result = inspect_terminal_records(path, task_window_id=producer, project_id=identity["project_id"])
    records = result["records"]
    if result["schema_status"] != "ready" or len(records) != 1:
        raise WorkflowError("missing_evidence", "qualification requires the producer's completed gate-and-learning closure")
    terminal = records[0]
    record = terminal["record"]
    if (record["terminal"]["status"] != "completed"
            or record["identities"]["task_window_id"] != producer
            or record["identities"]["project_id"] != identity["project_id"]
            or not record.get("learning_assessment")):
        raise WorkflowError("missing_evidence", "producer terminal record lacks completed gate-and-learning proof")
    connection = _connect(path, read_only=True)
    try:
        _verify_schema(connection)
        if not verified_task_session(connection, accepted=accepted,
                                     session_id=record["identities"]["session_id"], ended_at=record["ended_at"]):
            raise WorkflowError("missing_evidence", "producer terminal record lacks verified task-session lineage")
        closure = connection.execute(
            "SELECT event_id,event_json,event_sha256,created_at FROM accepted_task_events "
            "WHERE task_window_id=? AND event_type='closed'", (producer,),
        ).fetchone()
        if closure is None:
            raise WorkflowError("missing_evidence", "producer terminal record has no committed task closure")
        event = json.loads(closure["event_json"])
        if (_canonical(event) != closure["event_json"]
                or hashlib.sha256(closure["event_json"].encode()).hexdigest() != closure["event_sha256"]
                or event != {"event_id": closure["event_id"], "task_window_id": producer,
                             "event_type": "closed", "details": {"terminal_status": "completed"},
                             "created_at": closure["created_at"]}):
            raise WorkflowError("integrity", "producer completed closure integrity check failed")
    finally:
        connection.close()
    return terminal["record_sha256"]


def _paths(plan, key):
    paths = plan.get(key)
    if not isinstance(paths, list) or not paths:
        raise WorkflowError("scope_required", f"plan requires unique exact {key}")
    for item in paths:
        if (not isinstance(item, str) or not item or "\\" in item
                or any(char in item for char in "*?[") or PurePosixPath(item).is_absolute()
                or ".." in PurePosixPath(item).parts or PurePosixPath(item).as_posix() != item
                or item == "."):
            raise WorkflowError("scope_required", f"{key} must contain canonical relative files")
    if len(paths) != len(set(paths)):
        raise WorkflowError("scope_required", f"plan requires unique exact {key}")
    return paths


def planned_source_paths(path: str | Path, *, session_state: Any) -> frozenset[str]:
    """Return accepted-plan source paths that count as planned producer work.

    Only an active, accepted (planned or implemented) source_change producer binding
    qualifies. Any other or unreadable state returns no paths, so the ordinary
    checkpoint and ungated-edit caps apply unchanged. The plan only bounds counting;
    candidate collection still rejects every changed path outside the plan.
    """
    import sqlite3

    from odibi_anchor._dispatcher._workflow_admission import bound_workflow

    binding = getattr(session_state, "workflow_binding", None)
    profile = getattr(session_state, "active_task_profile", None)
    if (not isinstance(binding, dict) or "review_candidate_sha256" in binding
            or getattr(profile, "execution_mode", None) != "source_change"):
        return frozenset()
    try:
        state = bound_workflow(path, session_state=session_state)
        if (state is None or state["status"] != "active"
                or state["phase"] != "implement_and_qualify"
                or state["progress"] not in {"planned", "implemented"}
                or state["plan"].get("execution_mode") != "source_change"):
            return frozenset()
        return frozenset(_paths(state["plan"], "source_paths"))
    except (WorkflowError, sqlite3.Error, OSError, KeyError, TypeError, ValueError):
        return frozenset()


def collect_candidate(path: str | Path, *, session_state: Any,
                      workflow_id: str, recapture: bool = False) -> dict[str, Any]:
    """Read exact current bytes under the persisted producing task's authority.

    ``recapture`` re-establishes the candidate for the current (fresh) producer after
    the prior producer closed. Its scope is still measured from the prior candidate's
    baseline task, so every change since plan admission must stay inside the plan.
    """
    from odibi_anchor.planning._task_profile import TaskProfile

    state = read_workflow(path, owner=workflow_owner(session_state), workflow_id=workflow_id)
    prior = state.get("candidate") or {}
    producer = prior.get("producer") or session_state.task_window_id
    carried = state.get("source_baseline") if state["plan"]["execution_mode"] == "source_change" else None
    baseline_task = prior.get("baseline_task") or (carried or {}).get("task") or producer
    if recapture:
        if not prior:
            raise WorkflowError("missing_evidence", "candidate recapture requires a prior candidate")
        producer = session_state.task_window_id
    record = _accepted_task(path, session_state, producer)
    base_record = record if baseline_task == producer else _accepted_task(path, session_state, baseline_task)
    binding = record["task"].get("workflow_binding") or {}
    if (binding.get("workflow_id") != workflow_id
            or binding.get("plan_sha256") != state["plan_sha256"]):
        raise WorkflowError("stale_plan", "producing task is not bound to this exact plan")
    work_item_plan_approval(state, session_state=session_state,
                            linked_work_item=record["task"].get("linked_work_item"))
    plan = state["plan"]
    validate_producer_policy(plan, TaskProfile.from_dict(record["task"]["profile"]))
    mode = plan["execution_mode"]
    if record["task"]["profile"]["execution_mode"] != mode:
        raise WorkflowError("wrong_mode", "candidate producer execution mode differs from plan")
    if mode == "source_change":
        from odibi_anchor._repository_snapshot import capture_task_change_scope
        from odibi_anchor.codebase._task_authority import _restore_baseline

        baseline = _restore_baseline(base_record.get("repository_baseline"), session_state.repository_provider)
        if baseline is None:
            raise WorkflowError("unavailable", "source candidate requires accepted repository evidence")
        acknowledgements = session_state.task_repository_write_fingerprints
        current = producer == session_state.task_window_id
        if (not current or baseline_task != producer) and prior.get("kind") == "databricks_git_folder":
            # Writes acknowledged by the prior candidate, plus this producer's own writes.
            acknowledgements = {
                name: "absent" if entry["final_sha256"] is None
                else f"file:{entry['final_sha256']}:{entry['final_size']}"
                for name, entry in prior["snapshot"]["content_changes"].items()
            }
            if current:
                acknowledgements.update(session_state.task_repository_write_fingerprints)
        scope = capture_task_change_scope(baseline, acknowledgements)
        allowed = _paths(plan, "source_paths")
        extra = sorted(set(scope.changed_paths) - set(allowed))
        if extra:
            shown = ", ".join(extra[:10]) + (f" and {len(extra) - 10} more" if len(extra) > 10 else "")
            raise WorkflowError(
                "out_of_scope",
                f"observed source changes exceed the accepted plan: {shown} not in source_paths; "
                "preserve the work separately and restore scope, or replan at high risk for owner approval",
            )
        root = Path(session_state.target_root).resolve()
        for name in scope.changed_paths:
            if (root / name).is_symlink() or not (root / name).resolve().is_relative_to(root):
                raise WorkflowError("out_of_scope", "source candidate contains an unsupported link")
        provenance = scope.provenance
        if getattr(scope, "evidence_kind", None) == "databricks_git_folder":
            kind = "databricks_git_folder"
            snapshot = {"repository_id": scope.identity.repository_id,
                        "workspace_path": scope.identity.workspace_path,
                        "head_sha": scope.identity.head_sha, "branch": scope.identity.branch,
                        "content_changes": {key: dict(value) for key, value in provenance["content_changes"].items()}}
        else:
            if getattr(scope, "local_conflict_result", "unknown") != "clear":
                raise WorkflowError("unavailable", "candidate requires verified conflict-free Git state")
            kind = "git"
            snapshot = {"head_sha": scope.head_sha, "branch": scope.branch,
                        "target_sha": scope.target_sha,
                        "clean_head": not (scope.staged_paths or scope.unstaged_paths or scope.untracked_paths),
                        "index_fingerprint": provenance["index_fingerprint"],
                        "worktree_fingerprint": provenance["worktree_fingerprint"],
                        "changed_paths": list(scope.changed_paths)}
    elif mode == "artifact_only":
        from odibi_anchor._utils._session_state import is_managed_artifact_path
        from odibi_anchor.codebase._workflow_artifact_restore import matches_restored_baseline

        baseline = state.get("artifact_baseline")
        admission = state.get("admission") or {}
        admitted = admission.get("baseline", {}).get("artifact_observation")
        if (not baseline or baseline.get("plan_sha256") != state["plan_sha256"]
                or admission.get("authority_ref") != "accepted_task:" + baseline_task
                or admission.get("baseline", {}).get("accepted_task_record") != base_record["record_id"]
                or not matches_restored_baseline(path, state=state, owner=workflow_owner(session_state),
                                                observed=admitted, historical=True)):
            raise WorkflowError("missing_evidence", "candidate lacks exact pre-plan artifact admission evidence")
        kind = "managed_artifacts"
        root = Path(session_state.artifact_root).resolve()
        snapshot = {}
        for name in _paths(plan, "artifact_paths"):
            item = root / name
            if (not item.is_file() or item.is_symlink() or not item.resolve().is_relative_to(root)
                    or not is_managed_artifact_path(str(item), artifact_root=str(root),
                                                    target_root=session_state.target_root)):
                raise WorkflowError("unavailable", "candidate requires existing managed regular artifacts")
            data = item.read_bytes()
            snapshot[name] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
    elif mode == "data_change":
        admission = state.get("admission") or {}
        before = admission.get("baseline", {}).get("data_observation")
        if (not isinstance(before, dict) or admission.get("authority_ref") != "accepted_task:" + baseline_task
                or admission.get("baseline", {}).get("accepted_task_record") != base_record["record_id"]):
            raise WorkflowError("missing_evidence", "data candidate lacks the pre-write data observation from plan "
                                "admission; cancel this workflow and create a new data_change plan, then accept_plan")
        kind = "data"
        snapshot = {"data_before": before,
                    "data_after": collect_data_observation(plan, session_state=session_state, required=True)}
        if "source_paths" in plan:
            root = Path(session_state.target_root).resolve()
            snapshot["source_files"] = {}
            for name in _paths(plan, "source_paths"):
                item = root / name
                if (not item.is_file() or not item.resolve().is_relative_to(root)
                        or any(part.is_symlink() for part in (item, *item.parents) if part.is_relative_to(root))):
                    raise WorkflowError("unavailable", "data candidate requires each source_paths entry to be an "
                                        "existing regular non-link file under the target root")
                snapshot["source_files"][name] = _file_fact(item)
    else:
        raise WorkflowError("unavailable", "this candidate kind has no supported content collector")
    candidate = {"kind": kind, "identity": digest(snapshot), "producer": producer, "snapshot": snapshot}
    if baseline_task != producer:
        candidate["baseline_task"] = baseline_task
    return candidate


COMMAND_MODES = frozenset({"source_change", "artifact_only", "data_change"})
COMMAND_KEYS = frozenset({"id", "method", "expected", "argv", "environment", "cwd",
                          "timeout_seconds", "expected_exit_code"})
DEFAULT_COMMAND_TIMEOUT_S = 600
MAX_COMMAND_TIMEOUT_S = 3600
_ENVIRONMENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")


def _criterion_problems(plan: dict[str, Any]):
    """Yield (code, message) for every criterion that no trusted collector can measure."""
    mode = plan.get("execution_mode")
    criteria = plan.get("criteria")
    artifact_checks = set()
    # pytest and command criteria run against the files, so planned artifacts they do not
    # name in an artifact_sha256 digest are still examined; a review is judgment only.
    file_evidence = False
    if mode == "data_change":
        # Refuse at plan time, before any data is written, what implemented could not collect.
        for key in ("data_paths", "source_paths"):
            if key == "data_paths" or key in plan:
                try:
                    _paths(plan, key)
                except WorkflowError as error:
                    yield error.code, (f"data_change {error}: list the target-root-relative "
                                       + ("data outputs, each a file or a Delta table directory" if key == "data_paths"
                                          else "report or source files the candidate includes"))
        if (plan.get("destination") or {}).get("kind") != "data_outputs":
            yield "unavailable", 'data_change plans require destination {"kind": "data_outputs"}'
    for index, criterion in enumerate(criteria if isinstance(criteria, list) else []):
        if not isinstance(criterion, dict):
            continue
        method = criterion.get("method")
        label = f"criteria[{index}]"
        if "baseline" in criterion and method != "pytest":
            yield "missing_evidence", f"{label}: baseline comparison requires a pytest criterion"
        if (method in {"pytest", "command"} and "environment" in criterion
                and not (isinstance(criterion["environment"], str)
                         and _ENVIRONMENT_NAME.fullmatch(criterion["environment"]))):
            yield "missing_evidence", (f"{label}.environment must name a portfolio test environment "
                                       "(letters, digits, '.', '_' or '-')")
        if method == "pytest":
            targets = criterion.get("test_targets")
            if "baseline" in criterion and (
                criterion["baseline"] not in ("regression", "preserved") or mode != "source_change"
                or not isinstance(targets, list) or len(targets) != 1 or not isinstance(targets[0], str)
                or not re.fullmatch(r"(?:[^:/\\]+/)*(?:test_[^:/\\]+|[^:/\\]+_test)\.py::[^/\\]+", targets[0])
                or criterion.get("expected_xfailed", 0) != 0
            ):
                yield "missing_evidence", f"{label}: baseline requires regression or preserved and one exact source pytest node"
            if (not isinstance(targets, list) or not targets
                    or any(not isinstance(t, str) or not t.strip() for t in targets)):
                yield "missing_evidence", f"{label}: pytest criterion requires explicit test_targets"
            elif any(
                target.startswith("-") or "\\" in target
                or ":" in target.split("::", 1)[0]
                or PurePosixPath(target.split("::", 1)[0]).is_absolute()
                or ".." in PurePosixPath(target.split("::", 1)[0]).parts
                for target in targets
            ):
                yield "out_of_scope", f"{label}: pytest test_targets must be relative paths under the target root, not options"
            expected_xfailed = criterion.get("expected_xfailed", 0)
            if type(expected_xfailed) is not int or expected_xfailed < 0:
                yield "missing_evidence", f"{label}: pytest criterion expected_xfailed must be a nonnegative integer"
            file_evidence = True
        elif method == "artifact_sha256" and mode == "artifact_only":
            expected = criterion.get("expected_sha256")
            try:
                planned = set(_paths(plan, "artifact_paths"))
            except WorkflowError as error:
                yield error.code, f"{label}: {error}"
                continue
            if (not isinstance(expected, dict) or not expected or set(expected) - planned
                    or any(not isinstance(value, str) or len(value) != 64
                           or any(char not in "0123456789abcdef" for char in value)
                           for value in expected.values())):
                yield "missing_evidence", f"{label}: artifact criterion requires exact planned paths and SHA256 digests"
            else:
                artifact_checks.update(expected)
        elif method == "command" and mode in COMMAND_MODES:
            file_evidence = True
            unknown = sorted(set(criterion) - COMMAND_KEYS)
            if unknown:
                yield "missing_evidence", f"{label}: command criterion has unknown key(s): {', '.join(unknown)}"
            argv = criterion.get("argv")
            if (not isinstance(argv, list) or not argv
                    or any(not isinstance(item, str) or not item or "\x00" in item for item in argv)):
                yield "missing_evidence", (f"{label}: command criterion requires argv, a nonempty array of "
                                           "nonempty strings run without a shell")
            cwd = criterion.get("cwd")
            if cwd is not None and (
                not isinstance(cwd, str) or not cwd or "\\" in cwd or PurePosixPath(cwd).is_absolute()
                or ".." in PurePosixPath(cwd).parts or PurePosixPath(cwd).as_posix() != cwd or cwd == "."
            ):
                yield "missing_evidence", (f"{label}: command cwd must be a canonical relative directory "
                                           "under the target root (omit it for the root)")
            timeout = criterion.get("timeout_seconds", DEFAULT_COMMAND_TIMEOUT_S)
            if type(timeout) is not int or not 1 <= timeout <= MAX_COMMAND_TIMEOUT_S:
                yield "missing_evidence", (f"{label}: command timeout_seconds must be an integer from 1 to "
                                           f"{MAX_COMMAND_TIMEOUT_S} (default {DEFAULT_COMMAND_TIMEOUT_S})")
            if type(criterion.get("expected_exit_code", 0)) is not int:
                yield "missing_evidence", f"{label}: command expected_exit_code must be an integer (default 0)"
        elif method == "review":
            unknown = sorted(set(criterion) - {"id", "method", "expected"})
            if unknown:
                yield "missing_evidence", f"{label}: review criterion has unknown key(s): {', '.join(unknown)}"
        else:
            yield "unavailable", (
                f"{label}: criterion method has no supported trusted collector in a {mode} plan: use pytest, "
                "review, command (source_change, artifact_only, data_change) or artifact_sha256 (artifact_only)"
            )
    if artifact_checks and not file_evidence and artifact_checks != set(_paths(plan, "artifact_paths")):
        yield "missing_evidence", "artifact checks must cover all planned artifact paths"


def criterion_problems(plan: dict[str, Any]) -> list[str]:
    """List every method-specific criterion problem, for check_plan, create and replan."""
    return [message for _, message in _criterion_problems(plan)]


def validate_producer_policy(plan: dict[str, Any], profile: Any) -> None:
    """Enforce declared producer risk and supported checks, not semantic certainty."""
    from odibi_anchor.assurance.evaluator import build_assurance_plan

    ranks = {"low": 0, "medium": 1, "high": 2}
    floor = "high" if build_assurance_plan(profile).tier == "T3" else profile.risk
    if ranks[plan["risk"]] < ranks[floor]:
        raise WorkflowError("risk_downgrade", "workflow plan cannot downgrade accepted producer risk")
    for code, message in _criterion_problems(plan):
        raise WorkflowError(code, message)


def collect_artifact_measurement(path: str | Path, *, session_state: Any,
                                 workflow_id: str, criterion_id: str) -> dict[str, Any]:
    """Compare observed bytes with independently planned digests, without pytest."""
    state = read_workflow(path, owner=workflow_owner(session_state), workflow_id=workflow_id)
    criteria = [c for c in state["plan"].get("criteria", []) if c["id"] == criterion_id]
    if (state["progress"] != "implemented" or state["status"] != "active"
            or len(criteria) != 1 or criteria[0]["method"] != "artifact_sha256"):
        raise WorkflowError("missing_evidence", "artifact measurement requires an implemented artifact criterion")
    before = collect_candidate(path, session_state=session_state, workflow_id=workflow_id)
    if before != state["candidate"] or before["kind"] != "managed_artifacts":
        raise WorkflowError("stale_evidence", "artifact candidate changed before measurement")
    expected = criteria[0]["expected_sha256"]
    observed = {name: before["snapshot"][name]["sha256"] for name in expected}
    if collect_candidate(path, session_state=session_state, workflow_id=workflow_id) != before:
        raise WorkflowError("stale_evidence", "artifact candidate changed across measurement")
    result = {"expected_sha256": expected, "observed_sha256": observed}
    return {"plan_sha256": state["plan_sha256"], "candidate_sha256": digest(before),
            "criterion_id": criterion_id, "method": "artifact_sha256",
            "collector": "anchor.managed_artifact_sha256",
            "status": "satisfied" if observed == expected else "failed",
            "evidence_ref": digest(result), "result": result}


def bind_review(path: str | Path, *, session_state: Any, workflow_id: str) -> dict[str, Any]:
    """Prepare exact review subject for persistence with a read-only task."""
    owner = workflow_owner(session_state)
    state = read_workflow(path, owner=owner, workflow_id=workflow_id)
    profile = session_state.active_task_profile
    if profile is None or profile.execution_mode != "read_only" or profile.work_type != "verify":
        raise WorkflowError("review_required", "review binding requires read-only verification task")
    if state["progress"] != "implemented" or state["status"] != "active":
        raise WorkflowError("missing_evidence", "review binding requires an active implemented candidate")
    return {"schema_version": 1, "workflow_id": workflow_id,
            "task_window_id": session_state.task_window_id, "owner_sha256": digest(state["owner"]),
            "plan_sha256": state["plan_sha256"], "execution_mode": "read_only",
            "review_candidate_sha256": digest(state["candidate"])}


REVIEW_MINIMUM_ENV = "ANCHOR_REVIEW_MINIMUM"
DEFAULT_REVIEW_MINIMUM = {"low": "separate_session_declared", "medium": "separate_session_declared",
                          "high": "separate_session_enforced"}
REVIEW_RECORD_KEYS = {"verdict", "files_read", "criteria", "findings"}


def review_minimum(plan: dict[str, Any]) -> str:
    """The project's minimum review method for this plan's risk, never below the plan's floor.

    The portfolio's ``projects.<id>.review_minimum`` table reaches Anchor as
    ANCHOR_REVIEW_MINIMUM; bootstrap refuses a launch environment that disagrees with it.
    """
    configured = os.environ.get(REVIEW_MINIMUM_ENV)
    table = dict(DEFAULT_REVIEW_MINIMUM)
    if configured:
        try:
            table.update(json.loads(configured))
        except (TypeError, ValueError):
            raise WorkflowError("unavailable", f"{REVIEW_MINIMUM_ENV} is not a JSON object") from None
    minimum = table.get(plan.get("risk"))
    if minimum not in REVIEW_METHODS:
        raise WorkflowError("unavailable", f"{REVIEW_MINIMUM_ENV} names no valid method for {plan.get('risk')} risk")
    floor = review_floor(plan)
    return minimum if review_meets(minimum, floor) else floor


def _text_field(item: dict[str, Any], key: str, label: str) -> str:
    value = item.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} requires nonempty {key}")
    return value


def review_record(review: Any, *, state: dict[str, Any], candidate: dict[str, Any],
                  session_state: Any) -> dict[str, Any]:
    """Check what a review can prove mechanically: coverage, citations and a consistent verdict.

    Every plan criterion is addressed once, every cited file exists in the candidate's
    workspace, at least one cited file is a changed candidate file, and an approving
    verdict has no open finding or failed criterion.
    """
    if not isinstance(review, dict) or set(review) != REVIEW_RECORD_KEYS:
        raise ValueError("review must be an object with exactly: " + ", ".join(sorted(REVIEW_RECORD_KEYS)))
    record = json.loads(canonical(review))
    if record["verdict"] not in {"approve", "reject"}:
        raise ValueError("review verdict must be approve or reject")
    files = record["files_read"]
    if (not isinstance(files, list) or not files or len(files) != len(set(map(str, files)))
            or not all(isinstance(name, str) and name.strip() for name in files)):
        raise ValueError("review files_read must list each file the review read, at least one, without repeats")
    snapshot = candidate["snapshot"]
    if candidate["kind"] == "git":
        changed, root = set(snapshot["changed_paths"]), Path(session_state.target_root).resolve()
    elif candidate["kind"] == "databricks_git_folder":
        changed, root = set(snapshot["content_changes"]), None
    elif candidate["kind"] == "data":
        changed = set(snapshot["data_after"]) | set(snapshot.get("source_files", {}))
        root = Path(session_state.target_root).resolve()
    else:
        changed, root = set(snapshot), Path(session_state.artifact_root).resolve()
    for name in files:
        if name in changed:
            continue
        resolved = (root / name).resolve() if root is not None else None
        if resolved is None or not resolved.is_relative_to(root) or not resolved.is_file():
            raise ValueError(f"review cites {name}, which is not a file in the candidate")
    if not changed & set(files):
        raise ValueError("review must cite at least one changed candidate file: " + ", ".join(sorted(changed)[:10]))
    expected = [criterion["id"] for criterion in state["plan"]["criteria"]]
    criteria = record["criteria"]
    if not isinstance(criteria, list) or not all(isinstance(item, dict) for item in criteria):
        raise ValueError("review criteria must be a list of objects")
    for item in criteria:
        if set(item) != {"criterion_id", "checked", "result", "reasoning"}:
            raise ValueError("each review criterion has exactly criterion_id, checked, result and reasoning")
        _text_field(item, "checked", "review criterion")
        _text_field(item, "reasoning", "review criterion")
        if item["result"] not in {"pass", "fail"}:
            raise ValueError("review criterion result must be pass or fail")
    if sorted(item["criterion_id"] for item in criteria) != sorted(expected):
        raise ValueError("review must address each plan criterion exactly once: " + ", ".join(expected))
    findings = record["findings"]
    if not isinstance(findings, list) or not all(isinstance(item, dict) for item in findings):
        raise ValueError("review findings must be a list of objects; [] records none")
    for item in findings:
        if set(item) != {"summary", "status", "reasoning"}:
            raise ValueError("each review finding has exactly summary, status and reasoning")
        _text_field(item, "summary", "review finding")
        _text_field(item, "reasoning", "review finding")
        if item["status"] not in {"open", "resolved"}:
            raise ValueError("review finding status must be open or resolved")
    if record["verdict"] == "approve" and (
            any(item["status"] == "open" for item in findings) or any(item["result"] == "fail" for item in criteria)):
        raise ValueError("an approving review cannot have open findings or failed criteria")
    return record


def collect_review(path: str | Path, *, session_state: Any, workflow_id: str, review: Any) -> dict[str, Any]:
    """Record a review bound to the exact candidate, labeled with the method Anchor observed."""
    state = read_workflow(path, owner=workflow_owner(session_state), workflow_id=workflow_id)
    if state["progress"] != "implemented" or state["candidate"] is None:
        raise WorkflowError("missing_evidence", "review requires an implemented candidate")
    candidate = collect_candidate(path, session_state=session_state, workflow_id=workflow_id)
    if candidate != state["candidate"]:
        raise WorkflowError("stale_evidence", "candidate changed before review collection")
    reviewer = _accepted_task(path, session_state, session_state.task_window_id)
    producer = _accepted_task(path, session_state, candidate["producer"])
    distinct = session_state.task_window_id != candidate["producer"]
    profile = reviewer["task"]["profile"]
    if distinct and (profile["execution_mode"] != "read_only" or profile["work_type"] != "verify"):
        raise WorkflowError("review_required", "independent critique requires an accepted read-only verification task")
    if distinct:
        expected = bind_review(path, session_state=session_state, workflow_id=workflow_id)
        if reviewer["task"].get("workflow_binding") != expected:
            raise WorkflowError("stale_evidence", "review task is not bound to this exact plan and candidate")
    separate = distinct and reviewer["identity"]["session_id"] != producer["identity"]["session_id"]
    method = "separate_session_declared" if separate else "same_session"
    if not review_meets(method, review_floor(state["plan"])):
        raise WorkflowError("review_required", "high-risk or full-rigor work needs a review from a separate session")
    record = review_record(review, state=state, candidate=candidate, session_state=session_state)
    return {"plan_sha256": state["plan_sha256"], "candidate_sha256": digest(candidate),
            "subject_type": "implementation",
            "subject": {"schema_version": "anchor.review_subject/v2", "subject_type": "implementation",
                        "workflow_id": workflow_id, "owner_sha256": digest(state["owner"]),
                        "plan_sha256": state["plan_sha256"], "candidate_sha256": digest(candidate),
                        "work_item_plan_approval": state.get("admission", {}).get("work_item_plan_approval")},
            "method": method, "reviewer": session_state.task_window_id,
            "status": "satisfied" if record["verdict"] == "approve" else "failed",
            "record": record, "evidence_ref": digest(record), "evidence_kind": "agent_judgment"}


def runtime_environment(name: str | None = None) -> dict[str, Any]:
    """Observe the test interpreter's distribution metadata, not unobservable host history.

    With an owner-configured test interpreter, that interpreter is run to describe itself.
    A named test environment is described the same way and also records its name, kind,
    variables and (for WSL) distro; ``runtime`` describes Anchor's own interpreter.
    """
    from odibi_anchor.pytest_runner import configured_environment, named_environment, probe_test_python

    selected = named_environment(name) if name is not None else None
    test_python = probe_test_python() if selected is None else None
    if selected is not None and selected["kind"] != "runtime":
        observed = configured_environment(selected["python"], selected)
    elif test_python is not None:
        return configured_environment(test_python["executable"])
    else:
        observed = {"python": sys.version, "executable": str(Path(sys.executable).resolve()),
                    "distributions": sorted(
                        [[d.metadata["Name"], d.version] for d in importlib.metadata.distributions()],
                        key=lambda item: (item[0] or "", item[1]),
                    )}
    if selected is None:
        return observed
    return {**observed, **{key: value for key, value in selected.items() if key != "python"}}


def missing_optional_dependencies(skip_reasons: Any) -> list[str]:
    """Name top-level modules that pytest skip reasons report as not importable.

    Recognizes ``pytest.importorskip`` ("could not import 'x'") and
    ``ModuleNotFoundError`` ("No module named 'x'") text. Diagnostic only.
    """
    import re

    if not isinstance(skip_reasons, list):
        return []
    pattern = re.compile(r"(?:could not import|No module named) '([A-Za-z_][\w.]*)'")
    found = {match.group(1).split(".")[0]
             for reason in skip_reasons if isinstance(reason, str)
             for match in pattern.finditer(reason)}
    return sorted(found)


def collect_test_measurement(*, state: dict[str, Any], before: dict[str, Any],
                             after: dict[str, Any], criterion_id: str, targets: list[str],
                             environment_before: dict[str, Any],
                             result: dict[str, Any]) -> dict[str, Any]:
    """Convert a trusted runner result, never a transport-provided pass claim."""
    from odibi_anchor._forensic_replay.journal import redact_payload

    if state["candidate"] != before or before != after:
        raise WorkflowError("stale_evidence", "candidate changed across the measurement")
    criteria = [c for c in state["plan"]["criteria"] if c["id"] == criterion_id]
    if len(criteria) != 1 or criteria[0]["method"] != "pytest":
        raise WorkflowError("missing_evidence", "measurement must match an exact pytest criterion")
    if not targets or criteria[0].get("test_targets") != targets:
        raise WorkflowError("missing_evidence", "executed test targets differ from the accepted criterion")
    environment = runtime_environment(criteria[0].get("environment"))
    if environment_before != environment:
        raise WorkflowError("stale_evidence", "qualification environment changed during measurement")
    metrics = result.get("metrics")
    if result.get("kind") != "test_run" or not isinstance(metrics, dict):
        raise WorkflowError("unavailable", "trusted pytest measurement is unavailable")
    counts = {name: metrics.get(name)
              for name in ("passed", "failed", "errors", "skipped", "xfailed", "xpassed")}
    if any(type(value) is not int or value < 0 for value in counts.values()):
        raise WorkflowError("unavailable", "test measurement lacks complete exact counts")
    # Expected failures qualify only when the accepted criterion declares their exact count.
    passed = (type(metrics.get("exit_code")) is int and metrics["exit_code"] == 0
              and metrics.get("timed_out") is False and counts["passed"] > 0
              and counts["failed"] == counts["errors"] == counts["skipped"] == counts["xpassed"] == 0
              and counts["xfailed"] == criteria[0].get("expected_xfailed", 0))
    retained = json.loads(canonical(redact_payload(result)))
    return {"plan_sha256": state["plan_sha256"], "candidate_sha256": digest(before),
            "criterion_id": criterion_id, "method": "pytest", "collector": "anchor.pytest_runner",
            "status": "satisfied" if passed else "failed", "counts": counts,
            "targets": targets, "environment": environment, "environment_sha256": digest(environment),
            "evidence_ref": digest(retained), "result": retained}


def collect_command_measurement(*, state: dict[str, Any], before: dict[str, Any],
                                after: dict[str, Any], criterion_id: str,
                                environment_before: dict[str, Any],
                                run: dict[str, Any]) -> dict[str, Any]:
    """Convert one trusted command run of the accepted argv, never a caller pass claim."""
    if state["candidate"] != before or before != after:
        raise WorkflowError("stale_evidence", "candidate changed across the measurement")
    criteria = [c for c in state["plan"]["criteria"] if c["id"] == criterion_id]
    if len(criteria) != 1 or criteria[0]["method"] != "command":
        raise WorkflowError("missing_evidence", "measurement must match an exact command criterion")
    criterion = criteria[0]
    environment = runtime_environment(criterion.get("environment"))
    if environment_before != environment:
        raise WorkflowError("stale_evidence", "qualification environment changed during measurement")
    expected_exit_code = criterion.get("expected_exit_code", 0)
    result = {"argv": criterion["argv"], "cwd": criterion.get("cwd", "."),
              "timeout_seconds": criterion.get("timeout_seconds", DEFAULT_COMMAND_TIMEOUT_S),
              "expected_exit_code": expected_exit_code,
              **{key: run[key] for key in ("exit_code", "timed_out", "duration_s", "stdout_sha256",
                                           "stderr_sha256", "output_tail")}}
    satisfied = run["timed_out"] is False and run["exit_code"] == expected_exit_code
    return {"plan_sha256": state["plan_sha256"], "candidate_sha256": digest(before),
            "criterion_id": criterion_id, "method": "command", "collector": "anchor.command_runner",
            "status": "satisfied" if satisfied else "failed", "environment": environment,
            "environment_sha256": digest(environment), "evidence_ref": digest(result), "result": result}


def check_claim(path, *, session_state, workflow_id):
    """Observe the current subject and receipts without requesting approval or advancing work."""
    owner = workflow_owner(session_state)
    state = read_workflow(path, owner=owner, workflow_id=workflow_id)
    candidate = state.get("candidate")
    qualification = state.get("qualification") or {}
    review = state.get("review_result") or {}
    current = False
    terminal = None
    if candidate:
        try:
            current = candidate == collect_candidate(path, session_state=session_state, workflow_id=workflow_id)
        except WorkflowError as exc:
            if exc.code not in {"stale_evidence", "out_of_scope", "unavailable"}:
                raise
        try:
            terminal = producer_completion(path, session_state=session_state, producer=candidate["producer"])
        except WorkflowError as exc:
            if exc.code != "missing_evidence":
                raise
    subject = digest(candidate) if candidate else None
    tests = [c for c in state["plan"]["criteria"] if c["method"] in {"pytest", "command"}]
    checks = state.get("measurements", {})

    def matches(receipt):
        return (current and receipt.get("status") == "satisfied" and receipt.get("candidate_sha256") == subject
                and receipt.get("plan_sha256") == state["plan_sha256"] and bool(receipt.get("evidence_ref")))

    passed = bool(tests) and all(
        matches(check := checks.get(c["id"], {})) and check["method"] == c["method"]
        and check.get("environment_sha256") == digest(runtime_environment(c.get("environment")))
        and check.get("evidence_ref") == digest(check.get("result")) for c in tests
    )
    minimum = review_minimum(state["plan"])
    reviewed = bool(matches(review) and review_meets(review.get("method"), minimum)
                    and review.get("evidence_ref") == digest(review.get("record")))
    qualified = bool(terminal and qualification.get("producer_terminal_record_sha256") == terminal
                     and qualification.get("candidate_sha256") == subject and qualification.get("review") == review)
    needs_tests = state["plan"]["execution_mode"] == "source_change" or bool(tests)
    required = {"candidate": current, "tests": passed or not needs_tests, "producer_closure": bool(terminal),
                "independent_review": reviewed, "qualification": qualified}
    if candidate and candidate["kind"] == "git":
        required["clean_head"] = candidate["snapshot"].get("clean_head") is True
    pending = [key for key, satisfied in required.items() if not satisfied]
    done = not pending and state["status"] in {"active", "completed"}
    local = (state["plan"].get("destination") or {}).get("kind") == "local_git_ref"
    if not state.get("approval") and not local:
        pending.append("owner_approval")
    if read_workflow(path, owner=owner, workflow_id=workflow_id)["generation"] != state["generation"]:
        raise WorkflowError("conflict", "workflow changed during claim verification; refresh")
    return {"kind": "workflow_claim", "authority": "projection", "project_id": owner["project_id"],
            "workflow_id": workflow_id, "generation": state["generation"], "candidate_sha256": subject,
            "head": (candidate or {}).get("snapshot", {}).get("head_sha"), "candidate_current": current,
            "tests_passed": passed, "producer_closed": bool(terminal), "independent_review": reviewed,
            "review_method": review.get("method"), "review_minimum": minimum,
            "done": done, "pending": pending, "owner_approval_recorded": bool(state.get("approval")),
            "owner_approval_required": not local,
            "delivery_authorized": done and (
                (local and state["progress"] == "qualified")
                or (state["progress"] == "approved_for_delivery" and bool(state.get("approval")))),
            "delivery_verified": state["status"] == "completed", "destination_mutation_authorized": False}


def qualify_recorded(path: str | Path, *, session_state: Any, workflow_id: str,
                     expected_generation: int, request_id: str,
                     public_request: dict[str, Any] | None = None) -> dict[str, Any]:
    """Qualify only retained collector evidence after a fresh candidate read."""
    from odibi_anchor.codebase._workflow import transition_workflow

    owner = workflow_owner(session_state)
    state = read_workflow(path, owner=owner, workflow_id=workflow_id)
    _accepted_task(path, session_state, session_state.task_window_id)
    candidate = collect_candidate(path, session_state=session_state, workflow_id=workflow_id)
    if candidate != state["candidate"]:
        raise WorkflowError("stale_evidence", "candidate changed since implementation")
    review = state.get("review_result")
    if not review:
        raise WorkflowError("review_required", "no retained review evidence")
    minimum = review_minimum(state["plan"])
    if not review_meets(review.get("method"), minimum):
        raise WorkflowError(
            "review_required",
            f"the recorded review ran as {review.get('method')}, below this project's "
            f"{state['plan']['risk']}-risk minimum {minimum}; it stays recorded, but qualification "
            "needs a review that meets the minimum",
        )
    criteria = {criterion["id"]: criterion for criterion in state["plan"]["criteria"]}
    measurements = state.get("measurements", {})
    environments = {}
    stale = []
    for check in measurements.values():
        strategy = criteria[check["criterion_id"]].get("baseline")
        if strategy and (check.get("baseline", {}).get("strategy") != strategy
                         or check["baseline"].get("satisfied") is not True):
            raise WorkflowError("missing_evidence", "required baseline comparison is absent or failed")
        if check["method"] in {"pytest", "command"}:
            name = criteria[check["criterion_id"]].get("environment")
            if name not in environments:
                environments[name] = digest(runtime_environment(name))
            if check.get("environment_sha256") != environments[name]:
                stale.append(check["criterion_id"])
    if stale:
        from odibi_anchor._recovery import attach_recovery, dispatcher_operation

        raise attach_recovery(WorkflowError(
            "stale_evidence", "qualification environment differs from retained measurement for " + ", ".join(stale)
            + ". From an open task bound to this workflow, rerun test with workflow_criterion for each stale "
              "criterion, then refresh workflow status and qualify. The unchanged candidate keeps its review.",
        ), error_code="workflow_stale_measurements", context={"workflow_id": workflow_id, "criteria": stale},
            next_operations=[dispatcher_operation("test", kwargs={"workflow_criterion": key},
                                                  reason="measure again in the current environment",
                                                  retry_safety="not_idempotent") for key in stale])
    # A review criterion is satisfied by the recorded workflow review itself.
    checks = [check for key, check in measurements.items() if criteria[key]["method"] != "review"]
    checks += [{"plan_sha256": review["plan_sha256"], "candidate_sha256": review["candidate_sha256"],
                "criterion_id": key, "method": "review", "collector": "anchor.workflow_review",
                "status": review["status"], "evidence_ref": review["evidence_ref"],
                "review_method": review["method"], "reviewer": review["reviewer"]}
               for key, criterion in criteria.items() if criterion["method"] == "review"]
    completion = producer_completion(path, session_state=session_state, producer=candidate["producer"])
    return transition_workflow(
        path, owner=owner, workflow_id=workflow_id, expected_generation=expected_generation,
        request_id=request_id, operation="qualify", payload={
            "plan_sha256": state["plan_sha256"], "candidate_sha256": digest(candidate),
            "checks": checks, "review": review, "review_minimum": minimum,
            "producer_terminal_record_sha256": completion,
        }, public_request=public_request,
    )
