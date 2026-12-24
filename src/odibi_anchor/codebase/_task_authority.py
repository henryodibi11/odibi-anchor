"""Immutable accepted-task authority and restart-safe rebinding.

Forensic and terminal records prove that activity occurred, but neither contains the
complete policy state needed to continue an open task.  This domain stores that state at
acceptance and appends lifecycle events without rewriting the accepted record.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
from dataclasses import fields, is_dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from odibi_anchor.codebase._authority_relocation import load_relocations, rebase_identity

DOMAIN = "task_authority"
VERSION = 1
FORMAT = "odibi-anchor-accepted-task-v1"
WORKFLOW_FORMAT = "odibi-anchor-accepted-task-v2"
_DDL = (
    "CREATE TABLE accepted_task_records (task_window_id TEXT PRIMARY KEY, record_id TEXT NOT NULL UNIQUE, project_id TEXT, target_root TEXT NOT NULL, execution_mode TEXT NOT NULL, accepted_at TEXT NOT NULL, record_json TEXT NOT NULL, record_sha256 TEXT NOT NULL CHECK(length(record_sha256)=64), created_at TEXT NOT NULL)",
    "CREATE INDEX idx_accepted_task_identity ON accepted_task_records(project_id,target_root,accepted_at,task_window_id)",
    "CREATE TRIGGER accepted_task_records_no_update BEFORE UPDATE ON accepted_task_records BEGIN SELECT RAISE(ABORT,'accepted task records are immutable'); END",
    "CREATE TRIGGER accepted_task_records_no_delete BEFORE DELETE ON accepted_task_records BEGIN SELECT RAISE(ABORT,'accepted task records are immutable'); END",
    "CREATE TABLE accepted_task_events (event_id TEXT PRIMARY KEY, task_window_id TEXT NOT NULL REFERENCES accepted_task_records(task_window_id), event_type TEXT NOT NULL CHECK(event_type IN ('rebound','closed')), event_json TEXT NOT NULL, event_sha256 TEXT NOT NULL CHECK(length(event_sha256)=64), created_at TEXT NOT NULL, UNIQUE(task_window_id,event_type))",
    "CREATE INDEX idx_accepted_task_events_window ON accepted_task_events(task_window_id,created_at,event_id)",
    "CREATE TRIGGER accepted_task_events_no_update BEFORE UPDATE ON accepted_task_events BEGIN SELECT RAISE(ABORT,'accepted task events are immutable'); END",
    "CREATE TRIGGER accepted_task_events_no_delete BEFORE DELETE ON accepted_task_events BEGIN SELECT RAISE(ABORT,'accepted task events are immutable'); END",
)
SCHEMA_TEXT = ";\n".join(_DDL) + ";\n"
SCHEMA_SHA256 = hashlib.sha256(SCHEMA_TEXT.encode()).hexdigest()

# Optional additive domain: the v1 rebound event is unique per task and cannot
# truthfully represent each fresh runtime. Never rewrite that historical event.
_SESSION_DOMAIN = "task_rebind_sessions"
_SESSION_DDL = (
    "CREATE TABLE task_rebind_sessions (task_window_id TEXT NOT NULL REFERENCES accepted_task_records(task_window_id), session_id TEXT NOT NULL, receipt_json TEXT NOT NULL, receipt_sha256 TEXT NOT NULL, PRIMARY KEY(task_window_id,session_id))",
    "CREATE TRIGGER task_rebind_sessions_no_update BEFORE UPDATE ON task_rebind_sessions BEGIN SELECT RAISE(ABORT,'rebind session receipts are immutable'); END",
    "CREATE TRIGGER task_rebind_sessions_no_delete BEFORE DELETE ON task_rebind_sessions BEGIN SELECT RAISE(ABORT,'rebind session receipts are immutable'); END",
)
_SESSION_SCHEMA = hashlib.sha256((";\n".join(_SESSION_DDL) + ";\n").encode()).hexdigest()


class TaskAuthorityUnavailable(RuntimeError):
    """The requested durable task authority cannot be safely rebound."""


def _canonical(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
    )


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _canonical_path(value: str | os.PathLike[str] | None) -> str | None:
    if value is None:
        return None
    return os.path.normcase(str(Path(value).expanduser().resolve()))


def _owner_identity(session_state: Any, *, trust_domain: str | None = None) -> dict[str, Any]:
    return {
        "project_id": session_state.active_project,
        "anchor_home": _canonical_path(session_state.anchor_home),
        "project_root": _canonical_path(session_state.project_root),
        "artifact_root": _canonical_path(session_state.artifact_root),
        "target_root": _canonical_path(session_state.target_root or session_state.artifact_root),
        "repository_provider_id": getattr(session_state.repository_provider, "provider_id", None),
        "trust_domain": (
            trust_domain if trust_domain is not None else getattr(session_state, "trust_domain", None)
        ),
    }


def _matches_owner(record: dict[str, Any], owner: dict[str, Any], relocations=()) -> bool:
    identity = rebase_identity(record["identity"], relocations, owner.get("anchor_home"))
    return all(identity.get(key) == value for key, value in owner.items())


def _terminal_records(path: str | Path) -> list[dict[str, Any]]:
    from odibi_anchor.codebase._task_execution import inspect_terminal_records

    return inspect_terminal_records(path)["records"]


def _terminal_task_ids(path: str | Path) -> set[str]:
    return {
        str(item["task_window_id"])
        for item in _terminal_records(path)
    }


def _connect(path: str | Path, *, read_only: bool = False) -> sqlite3.Connection:
    from odibi_anchor.codebase._sqlite_contention import connect_shared_memory

    resolved = Path(path).expanduser().resolve()
    if not read_only:
        resolved.parent.mkdir(parents=True, exist_ok=True)
    target = resolved.as_uri() + "?mode=ro" if read_only else str(resolved)
    connection = connect_shared_memory(
        target, owner_key_kind="task_window_id", uri=read_only, isolation_level=None,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    if not read_only:
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute("PRAGMA synchronous=FULL")
    return connection


def initialize_schema(path: str | Path) -> dict[str, Any]:
    """Create or exactly verify the additive accepted-task authority domain."""
    connection = _connect(path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS anchor_schema_versions (domain TEXT PRIMARY KEY, version INTEGER NOT NULL CHECK(version>0), schema_sha256 TEXT NOT NULL CHECK(length(schema_sha256)=64), applied_at TEXT NOT NULL)"
        )
        row = connection.execute(
            "SELECT version,schema_sha256 FROM anchor_schema_versions WHERE domain=?", (DOMAIN,),
        ).fetchone()
        if row and tuple(row) != (VERSION, SCHEMA_SHA256):
            raise RuntimeError("task authority schema version/checksum mismatch")
        if row is None:
            for statement in _DDL:
                connection.execute(statement)
            connection.execute(
                "INSERT INTO anchor_schema_versions VALUES(?,?,?,?)",
                (DOMAIN, VERSION, SCHEMA_SHA256, _now()),
            )
        _verify_schema(connection)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    return {"domain": DOMAIN, "version": VERSION, "schema_sha256": SCHEMA_SHA256}


def _verify_schema(connection: sqlite3.Connection) -> None:
    row = connection.execute(
        "SELECT version,schema_sha256 FROM anchor_schema_versions WHERE domain=?", (DOMAIN,),
    ).fetchone()
    if tuple(row or ()) != (VERSION, SCHEMA_SHA256):
        raise RuntimeError("task authority schema version/checksum mismatch")
    expected = sqlite3.connect(":memory:")
    try:
        for statement in _DDL:
            expected.execute(statement)
        expected_rows = expected.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE (tbl_name='accepted_task_records' OR tbl_name='accepted_task_events') AND sql IS NOT NULL ORDER BY type,name",
        ).fetchall()
    finally:
        expected.close()
    actual_rows = connection.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE (tbl_name='accepted_task_records' OR tbl_name='accepted_task_events') AND sql IS NOT NULL ORDER BY type,name",
    ).fetchall()
    if [tuple(row) for row in actual_rows] != expected_rows:
        raise RuntimeError("task authority schema checksum mismatch")
    _load_rebind_sessions(connection)


def _load_rebind_sessions(connection):
    """Validate optional immutable runtime lineage without inventing legacy proof."""
    version = connection.execute(
        "SELECT version,schema_sha256 FROM anchor_schema_versions WHERE domain=?", (_SESSION_DOMAIN,),
    ).fetchone()
    query = "SELECT type,name,sql FROM sqlite_master WHERE tbl_name='task_rebind_sessions' AND sql IS NOT NULL ORDER BY type,name"
    actual = [tuple(row) for row in connection.execute(query)]
    if version is None and not actual:
        return []
    if tuple(version or ()) != (1, _SESSION_SCHEMA):
        raise TaskAuthorityUnavailable("rebind session schema version/checksum mismatch")
    with sqlite3.connect(":memory:") as expected:
        for statement in _SESSION_DDL:
            expected.execute(statement)
        if actual != expected.execute(query).fetchall():
            raise TaskAuthorityUnavailable("rebind session schema modified")
    receipts = []
    for task, session, raw, checksum in connection.execute(
        "SELECT task_window_id,session_id,receipt_json,receipt_sha256 FROM task_rebind_sessions"
    ):
        receipt = json.loads(raw)
        if (_canonical(receipt) != raw or hashlib.sha256(raw.encode()).hexdigest() != checksum
                or set(receipt) != {"task_window_id", "session_id", "accepted_record_sha256",
                                    "owner", "rebind_event_sha256", "created_at"}
                or receipt["task_window_id"] != task or receipt["session_id"] != session
                or not isinstance(session, str) or not session
                or set(receipt["owner"]) != {"project_id", "anchor_home", "project_root", "artifact_root",
                                             "target_root", "repository_provider_id", "trust_domain"}):
            raise TaskAuthorityUnavailable("rebind session receipt integrity mismatch")
        receipts.append(receipt)
    return receipts


def _record_rebind_session(path, *, record, session_state, event):
    """Append only after exact open-task restoration; preserve actual runtime IDs."""
    connection = _connect(path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        _verify_schema(connection)
        task = record["identity"]["task_window_id"]
        session = session_state.session_id
        if not isinstance(session, str) or not session:
            raise TaskAuthorityUnavailable("rebind requires an exact runtime session")
        if connection.execute("SELECT 1 FROM accepted_task_events WHERE task_window_id=? AND event_type='closed'", (task,)).fetchone():
            raise TaskAuthorityUnavailable("closed task cannot acquire runtime lineage")
        if (connection.execute("SELECT 1 FROM sqlite_master WHERE name='terminal_task_records'").fetchone()
                and connection.execute("SELECT 1 FROM terminal_task_records WHERE task_window_id=?", (task,)).fetchone()):
            raise TaskAuthorityUnavailable("terminal task cannot acquire runtime lineage")
        owner = _owner_identity(session_state)
        if not _matches_owner(record, owner, load_relocations(connection)):
            raise TaskAuthorityUnavailable("rebind session requires exact task owner")
        receipt = {"task_window_id": task, "session_id": session, "owner": owner,
                   "accepted_record_sha256": hashlib.sha256(_canonical(record).encode()).hexdigest(),
                   "rebind_event_sha256": event["event_sha256"], "created_at": _now()}
        existing = next((r for r in _load_rebind_sessions(connection)
                         if r["task_window_id"] == task and r["session_id"] == session), None)
        if existing is not None:
            receipt["created_at"] = existing["created_at"]
            if receipt != existing:
                raise TaskAuthorityUnavailable("rebind session idempotency conflict")
        else:
            if not connection.execute("SELECT 1 FROM anchor_schema_versions WHERE domain=?", (_SESSION_DOMAIN,)).fetchone():
                for statement in _SESSION_DDL:
                    connection.execute(statement)
                connection.execute("INSERT INTO anchor_schema_versions VALUES(?,?,?,?)",
                                   (_SESSION_DOMAIN, 1, _SESSION_SCHEMA, _now()))
            raw = _canonical(receipt)
            connection.execute("INSERT INTO task_rebind_sessions VALUES(?,?,?,?)",
                               (task, session, raw, hashlib.sha256(raw.encode()).hexdigest()))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def verified_task_session(connection, *, accepted, session_id, ended_at):
    """A terminal runtime is the accepted session or an exact pre-terminal rebind."""
    if session_id == accepted["identity"]["session_id"]:
        return True
    task = accepted["identity"]["task_window_id"]
    checksum = hashlib.sha256(_canonical(accepted).encode()).hexdigest()
    relocations = load_relocations(connection)
    for receipt in _load_rebind_sessions(connection):
        if (receipt["task_window_id"] != task or receipt["session_id"] != session_id
                or receipt["accepted_record_sha256"] != checksum
                or not _matches_owner(accepted, receipt["owner"], relocations)
                or datetime.fromisoformat(receipt["created_at"].replace("Z", "+00:00"))
                > datetime.fromisoformat(ended_at.replace("Z", "+00:00"))):
            continue
        row = connection.execute(
            "SELECT event_id,event_json,event_sha256,created_at FROM accepted_task_events WHERE task_window_id=? AND event_type='rebound'",
            (task,),
        ).fetchone()
        if row is not None:
            event = {"event_id": row["event_id"], "task_window_id": task, "event_type": "rebound",
                     "details": {"accepted_record_sha256": checksum}, "created_at": row["created_at"]}
            if (_canonical(event) == row["event_json"] and hashlib.sha256(row["event_json"].encode()).hexdigest()
                    == row["event_sha256"] == receipt["rebind_event_sha256"]):
                return True
    return False


def _encode(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, bytes):
        return {"$bytes_b64": base64.b64encode(value).decode("ascii")}
    if isinstance(value, dict):
        return {str(key): _encode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_encode(item) for item in value]
    if hasattr(value, "to_dict"):
        return _encode(value.to_dict())
    if is_dataclass(value):
        return {
            item.name: _encode(getattr(value, item.name))
            for item in fields(value)
            if item.name != "identity_provider"
        }
    raise TypeError(f"accepted task authority cannot encode {type(value).__name__}")


def _baseline_payload(baseline: Any, repository_provider: Any) -> dict[str, Any] | None:
    if baseline is None:
        return None
    kind = type(baseline).__name__
    supported = {
        "TaskRepositoryBaseline", "UnbornTaskRepositoryBaseline",
        "DatabricksGitFolderTaskBaseline",
    }
    if kind not in supported:
        raise TypeError(f"unsupported task repository baseline: {kind}")
    payload = _encode(baseline)
    if kind == "TaskRepositoryBaseline" and payload.get("authority_kind") == "clean":
        payload.pop("authority_kind")
        payload.pop("adoption_provenance")
    if kind == "DatabricksGitFolderTaskBaseline":
        payload["identity_provider_id"] = getattr(repository_provider, "provider_id", None)
    return {"kind": kind, "value": payload}


def build_accepted_task_record(
    *, session_state: Any, task_stage: dict[str, Any], task_result: dict[str, Any],
) -> dict[str, Any]:
    """Build the complete immutable authority needed to resume one accepted task."""
    profile = session_state.active_task_profile
    if profile is None or not session_state.task_window_id:
        raise RuntimeError("accepted task authority requires a materialized task profile and window")
    target_root = _canonical_path(session_state.target_root or session_state.artifact_root)
    if target_root is None:
        raise RuntimeError("accepted task authority requires a target root")
    verification = task_result.get("verification")
    acceptance_criteria = task_result.get("acceptance_criteria")
    if acceptance_criteria is None and isinstance(verification, dict):
        acceptance_criteria = verification.get("acceptance_criteria")
    accepted_at = _now()
    record = {
        "format": FORMAT,
        "accepted_at": accepted_at,
        "identity": {
            "task_window_id": session_state.task_window_id,
            "session_id": session_state.session_id,
            "session_name": getattr(session_state, "session_name", None),
            "project_id": session_state.active_project,
            "anchor_home": _canonical_path(session_state.anchor_home),
            "project_root": _canonical_path(session_state.project_root),
            "artifact_root": _canonical_path(session_state.artifact_root),
            "target_root": target_root,
            "repository_provider_id": getattr(session_state.repository_provider, "provider_id", None),
            "trust_domain": task_stage.get("trust_domain"),
        },
        "task": {
            "mode": session_state.active_task_mode,
            "preset": task_stage.get("preset"),
            "goal": session_state.task_goal,
            "tags": list(session_state.task_tags),
            "profile": profile.to_dict(),
            "assurance_plan": _encode(session_state.active_assurance_plan),
            "bps_kernel": _encode(session_state.bps_kernel),
            "referenced_facts": list(session_state.referenced_facts),
            "linked_problem": session_state.linked_problem,
            "linked_spec": session_state.linked_spec,
            "linked_work_item": session_state.linked_work_item,
            "persisted_spec_name": session_state.persisted_spec_name,
            "active_spec": _encode(session_state.active_spec),
            "explicit_problem_requested": session_state.explicit_problem_requested,
            "explicit_spec_requested": session_state.explicit_spec_requested,
            "explicit_pr_draft_requested": session_state.explicit_pr_draft_requested,
            "phase_count": session_state.phase_count,
            "current_phase": session_state.current_phase,
            "repository_scope": list(task_stage.get("repository_scope") or ()),
            "handoff_context": _encode(getattr(session_state, "task_handoff_context", {})),
        },
        "repository_baseline": _baseline_payload(
            session_state.task_repository_baseline, session_state.repository_provider,
        ),
        "baseline_qualification": _encode(
            getattr(session_state, "task_repository_baseline_qualification", None)
        ),
        "obligations": {
            "acceptance_criteria": list(acceptance_criteria or ()),
            "required_skills": _encode(task_result.get("required_skills") or ()),
            "assurance": _encode(task_result.get("assurance")),
        },
        "initial_ledgers": {
            "evidence": _encode(session_state.evidence_ledger),
            "managed_artifacts": _encode(session_state.managed_artifact_ledger),
            "guidance_attestations": _encode(session_state.guidance_attestations),
            "observed_effects": list(session_state.observed_effects),
            "intended_pr_paths": list(session_state.intended_pr_paths),
            "repository_write_fingerprints": dict(session_state.task_repository_write_fingerprints),
        },
    }
    binding = getattr(session_state, "workflow_binding", None)
    if binding is not None:
        # Older readers reject this format instead of restoring write authority
        # while silently discarding the workflow's phase/scope restrictions.
        record["format"] = WORKFLOW_FORMAT
        record["task"]["workflow_binding"] = _encode(binding)
    return record


def _validate_record(record: Any) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    if not isinstance(record, dict) or record.get("format") not in {FORMAT, WORKFLOW_FORMAT}:
        raise ValueError("unsupported accepted task record format")
    identity, task, obligations = (
        record.get("identity"), record.get("task"), record.get("obligations"),
    )
    if not all(isinstance(value, dict) for value in (identity, task, obligations)):
        raise ValueError("accepted task record sections are incomplete")
    if record["format"] == FORMAT:
        if "workflow_binding" in task:
            raise ValueError("legacy accepted task format cannot carry a workflow binding")
    elif not isinstance(task.get("workflow_binding"), dict) or not task["workflow_binding"]:
        raise ValueError("workflow accepted task format requires a workflow binding")
    required_identity = {"task_window_id", "session_id", "artifact_root", "target_root"}
    if any(not identity.get(key) for key in required_identity):
        raise ValueError("accepted task identity is incomplete")
    if not isinstance(task.get("profile"), dict) or not task.get("profile", {}).get("execution_mode"):
        raise ValueError("accepted task profile is incomplete")
    if not isinstance(obligations.get("acceptance_criteria"), list):
        raise ValueError("accepted task acceptance criteria are incomplete")
    if not isinstance(obligations.get("required_skills"), list):
        raise ValueError("accepted task skill obligations are incomplete")
    return identity, task, obligations


def persist_accepted_task(
    path: str | Path, *, session_state: Any, task_stage: dict[str, Any],
    task_result: dict[str, Any], supersede_task_window_id: str | None = None,
    prepared_adoption: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist one accepted task before its acceptance is returned to the caller."""
    session_state.trust_domain = task_stage.get("trust_domain")
    if getattr(session_state, "workflow_binding", None) is not None:
        from odibi_anchor._dispatcher._workflow_admission import bound_workflow

        bound_workflow(path, session_state=session_state)
    record = build_accepted_task_record(
        session_state=session_state, task_stage=task_stage, task_result=task_result,
    )
    identity, task, _ = _validate_record(record)
    window = str(identity["task_window_id"])
    record_id = "atr_" + hashlib.sha256(window.encode()).hexdigest()
    record["record_id"] = record_id
    initialize_schema(path)
    if prepared_adoption is not None:
        from odibi_anchor.codebase._adopted_dirty import initialize_schema as initialize_adoption

        initialize_adoption(path)
    connection = _connect(path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        _verify_schema(connection)
        existing = connection.execute(
            "SELECT * FROM accepted_task_records WHERE task_window_id=?", (window,),
        ).fetchone()
        if existing is not None:
            existing_record = _load_verified_record(existing)
            record["accepted_at"] = existing_record["accepted_at"]
        payload = _canonical(record)
        digest = hashlib.sha256(payload.encode()).hexdigest()
        if existing is not None and existing["record_sha256"] != digest:
            raise RuntimeError("accepted task authority idempotency conflict")
        if existing is None:
            connection.execute(
                "INSERT INTO accepted_task_records VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    window, record_id, identity.get("project_id"), identity["target_root"],
                    task["profile"]["execution_mode"], record["accepted_at"], payload,
                    digest, record["accepted_at"],
                ),
            )
        adoption = None
        if prepared_adoption is not None:
            from odibi_anchor.codebase._adopted_dirty import commit_prepared_adoption

            adoption = commit_prepared_adoption(
                connection, prepared=prepared_adoption, task_window_id=window,
            )
        superseded = None
        if supersede_task_window_id and supersede_task_window_id != window:
            prior = connection.execute(
                "SELECT 1 FROM accepted_task_records WHERE task_window_id=?",
                (supersede_task_window_id,),
            ).fetchone()
            prior_closed = connection.execute(
                "SELECT 1 FROM accepted_task_events WHERE task_window_id=? AND event_type='closed'",
                (supersede_task_window_id,),
            ).fetchone()
            if prior is not None and prior_closed is None:
                event_id, event_payload, event_digest, event_created_at = _event_record(
                    supersede_task_window_id, "closed", {"terminal_status": "superseded"},
                )
                connection.execute(
                    "INSERT INTO accepted_task_events VALUES(?,?,?,?,?,?)",
                    (
                        event_id, supersede_task_window_id, "closed", event_payload,
                        event_digest, event_created_at,
                    ),
                )
                superseded = supersede_task_window_id
        connection.commit()
    except Exception as exc:
        connection.rollback()
        if prepared_adoption is not None:
            from odibi_anchor.codebase._adopted_dirty import (
                AdoptionUnavailable,
                record_adoption_refusal,
            )

            if isinstance(exc, AdoptionUnavailable):
                connection.close()
                record_adoption_refusal(
                    path, exc, operation="commit",
                    approval_id=prepared_adoption.get("approval_id"),
                    prior_task_window_id=prepared_adoption.get("prior_task_window_id"),
                )
        raise
    finally:
        connection.close()
    return {
        "record_id": record_id, "task_window_id": window, "record_sha256": digest,
        "superseded_task_window_id": superseded, "adoption": adoption,
    }


def _event_record(
    task_window_id: str, event_type: str, details: dict[str, Any],
) -> tuple[str, str, str, str]:
    event_id = "ate_" + hashlib.sha256(f"{task_window_id}:{event_type}".encode()).hexdigest()
    created_at = _now()
    event = {
        "event_id": event_id, "task_window_id": task_window_id,
        "event_type": event_type, "details": details, "created_at": created_at,
    }
    payload = _canonical(event)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    return event_id, payload, digest, created_at


def _append_event(path: str | Path, task_window_id: str, event_type: str, details: dict[str, Any]) -> dict[str, Any]:
    initialize_schema(path)
    connection = _connect(path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        _verify_schema(connection)
        existing = connection.execute(
            "SELECT event_id,event_json,event_sha256,created_at FROM accepted_task_events "
            "WHERE task_window_id=? AND event_type=?",
            (task_window_id, event_type),
        ).fetchone()
        if existing is None:
            event_id, payload, digest, created_at = _event_record(task_window_id, event_type, details)
            connection.execute(
                "INSERT INTO accepted_task_events VALUES(?,?,?,?,?,?)",
                (event_id, task_window_id, event_type, payload, digest, created_at),
            )
        else:
            event_id, payload, digest, created_at = existing
            decoded = json.loads(payload)
            if (
                _canonical(decoded) != payload
                or
                hashlib.sha256(payload.encode()).hexdigest() != digest
                or decoded != {
                    "event_id": event_id, "task_window_id": task_window_id,
                    "event_type": event_type, "details": details, "created_at": created_at,
                }
            ):
                raise RuntimeError(f"accepted task {event_type} event idempotency conflict")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    return {"event_id": event_id, "event_sha256": digest, "created": existing is None}


def close_accepted_task(path: str | Path, *, task_window_id: str, terminal_status: str) -> dict[str, Any]:
    """Append the terminal closure of an accepted task without rewriting authority."""
    if terminal_status not in {"completed", "blocked", "failed", "superseded"}:
        raise ValueError("invalid accepted task terminal status")
    initialize_schema(path)
    connection = _connect(path, read_only=True)
    try:
        exists = connection.execute(
            "SELECT 1 FROM accepted_task_records WHERE task_window_id=?", (task_window_id,),
        ).fetchone()
    finally:
        connection.close()
    if exists is None:
        return {"status": "unavailable", "task_window_id": task_window_id, "created": False}
    result = _append_event(
        path, task_window_id, "closed", {"terminal_status": terminal_status},
    )
    result.update(
        status="closed" if result["created"] else "already_closed",
        task_window_id=task_window_id,
    )
    return result


def _load_verified_record(row: sqlite3.Row) -> dict[str, Any]:
    raw = row["record_json"]
    record = json.loads(raw)
    if raw != _canonical(record):
        raise TaskAuthorityUnavailable("accepted task record is not canonical JSON")
    digest = hashlib.sha256(raw.encode()).hexdigest()
    if digest != row["record_sha256"]:
        raise TaskAuthorityUnavailable("accepted task record checksum mismatch")
    try:
        identity, task, _ = _validate_record(record)
    except ValueError as exc:
        raise TaskAuthorityUnavailable(f"accepted task record is incomplete: {exc}") from exc
    duplicated = (
        row["record_id"], row["task_window_id"], row["project_id"], row["target_root"],
        row["execution_mode"], row["accepted_at"], row["created_at"],
    )
    expected = (
        record.get("record_id"), identity.get("task_window_id"), identity.get("project_id"),
        identity.get("target_root"), task.get("profile", {}).get("execution_mode"),
        record.get("accepted_at"), record.get("accepted_at"),
    )
    if duplicated != expected:
        raise TaskAuthorityUnavailable("accepted task indexed identity mismatch")
    deterministic_id = "atr_" + hashlib.sha256(str(identity["task_window_id"]).encode()).hexdigest()
    if record.get("record_id") != deterministic_id:
        raise TaskAuthorityUnavailable("accepted task record id mismatch")
    return record


def _restore_baseline(value: dict[str, Any] | None, repository_provider: Any) -> Any:
    """Decode accepted evidence; callers capture live scope before using Git authority."""
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"kind", "value"}:
        raise TaskAuthorityUnavailable("accepted task repository baseline is incomplete")
    kind, payload = value["kind"], value["value"]
    if not isinstance(payload, dict):
        raise TaskAuthorityUnavailable("accepted task repository baseline payload is invalid")
    payload = dict(payload)
    from odibi_anchor._repository_snapshot import (
        DatabricksGitFolderIdentity,
        DatabricksGitFolderTaskBaseline,
        ScopedFilePreimage,
        TaskRepositoryBaseline,
        UnbornTaskRepositoryBaseline,
        _provider_identity,
    )
    if kind == "TaskRepositoryBaseline":
        return TaskRepositoryBaseline(**payload)
    if kind == "UnbornTaskRepositoryBaseline":
        return UnbornTaskRepositoryBaseline(**payload)
    if kind != "DatabricksGitFolderTaskBaseline":
        raise TaskAuthorityUnavailable("accepted task repository baseline kind is unsupported")
    if repository_provider is None:
        raise TaskAuthorityUnavailable("accepted task repository provider is unavailable")
    if payload.pop("identity_provider_id", None) != getattr(repository_provider, "provider_id", None):
        raise TaskAuthorityUnavailable("accepted task repository provider identity mismatch")
    identity = DatabricksGitFolderIdentity(**payload.pop("identity"))
    preimages = tuple(
        ScopedFilePreimage(
            item["path"], item["sha256"], item["size"],
            base64.b64decode(item["content"]["$bytes_b64"], validate=True),
        )
        for item in payload.pop("preimages")
    )
    baseline = DatabricksGitFolderTaskBaseline(
        identity=identity, preimages=preimages, identity_provider=repository_provider,
        repository_scope=tuple(payload.pop("repository_scope")),
        directory_scopes=tuple(payload.pop("directory_scopes")), **payload,
    )
    current = _provider_identity(repository_provider, baseline.target_worktree)
    if current != identity:
        raise TaskAuthorityUnavailable("accepted task repository identity mismatch")
    return baseline


def _restore_state(record: dict[str, Any], session_state: Any) -> None:
    identity, task, _ = _validate_record(record)
    from odibi_anchor._repository_snapshot import (
        TaskRepositoryBaseline,
        UnbornTaskRepositoryBaseline,
        capture_task_change_scope,
    )
    from odibi_anchor.assurance import AssurancePlan
    from odibi_anchor.planning._task_policy import (
        BpsKernel,
        EvidenceEntry,
        ManagedArtifactEntry,
    )
    from odibi_anchor.planning._task_profile import TaskProfile

    baseline = _restore_baseline(record.get("repository_baseline"), session_state.repository_provider)
    # Rebinding needs its own live validation. Other restoration callers immediately
    # capture the scope they consume, rather than discarding a duplicate capture here.
    if isinstance(baseline, (TaskRepositoryBaseline, UnbornTaskRepositoryBaseline)):
        capture_task_change_scope(baseline)
    qualification = record.get("baseline_qualification")
    if qualification is not None:
        if not isinstance(qualification, dict):
            raise TaskAuthorityUnavailable("accepted task baseline qualification is invalid")
        from odibi_anchor._dispatcher._baseline_qualification import (
            BaselineQualification,
            project_baseline_qualification,
        )
        try:
            qualification = BaselineQualification(
                **{**qualification, "command_identity": tuple(qualification.get("command_identity", ()))},
            )
        except (TypeError, ValueError) as exc:
            raise TaskAuthorityUnavailable("accepted task baseline qualification is invalid") from exc
        projection = project_baseline_qualification(
            qualification, baseline, task_window_id=identity["task_window_id"],
        )
        if projection["status"] == "stale":
            raise TaskAuthorityUnavailable("accepted task baseline qualification is stale")
    ledgers = record.get("initial_ledgers")
    if not isinstance(ledgers, dict):
        raise TaskAuthorityUnavailable("accepted task initial ledgers are incomplete")
    session_state.task_window_id = identity["task_window_id"]
    session_state.active_task_mode = task.get("mode")
    session_state.task_goal = task.get("goal")
    session_state.task_tags = list(task.get("tags") or ())
    session_state.active_task_profile = TaskProfile.from_dict(task["profile"])
    session_state.active_assurance_plan = (
        AssurancePlan.from_dict(task["assurance_plan"]) if task.get("assurance_plan") else None
    )
    session_state.bps_kernel = BpsKernel.from_dict(task["bps_kernel"])
    session_state.referenced_facts = tuple(task.get("referenced_facts") or ())
    session_state.linked_problem = task.get("linked_problem")
    session_state.linked_spec = task.get("linked_spec")
    session_state.linked_work_item = task.get("linked_work_item")
    session_state.persisted_spec_name = task.get("persisted_spec_name")
    session_state.spec_persisted = bool(
        session_state.linked_spec
        and session_state.persisted_spec_name == session_state.linked_spec
    )
    session_state.active_spec = task.get("active_spec")
    session_state.explicit_problem_requested = task.get("explicit_problem_requested", False)
    session_state.explicit_spec_requested = task.get("explicit_spec_requested", False)
    session_state.explicit_pr_draft_requested = task.get("explicit_pr_draft_requested")
    session_state.phase_count = task.get("phase_count", 1)
    session_state.current_phase = task.get("current_phase", 1)
    session_state.task_handoff_context = dict(task.get("handoff_context") or {})
    session_state.workflow_binding = task.get("workflow_binding")
    session_state.active_problem = session_state.linked_problem
    session_state.task_repository_baseline = baseline
    session_state.task_repository_baseline_qualification = qualification
    session_state.task_repository_write_fingerprints = dict(
        ledgers.get("repository_write_fingerprints") or {},
    )
    session_state.evidence_ledger = [EvidenceEntry.from_dict(item) for item in ledgers.get("evidence", ())]
    session_state.managed_artifact_ledger = [
        ManagedArtifactEntry.from_dict(item) for item in ledgers.get("managed_artifacts", ())
    ]
    session_state.guidance_attestations = [
        EvidenceEntry.from_dict(item) for item in ledgers.get("guidance_attestations", ())
    ]
    session_state.observed_effects = list(ledgers.get("observed_effects") or ())
    session_state.intended_pr_paths = tuple(ledgers.get("intended_pr_paths") or ())
    session_state.task_verification_epoch = 0
    session_state.learning_obligation_id = None
    session_state.latest_closed_obligation_id = None
    session_state.terminal_status = None
    session_state.terminal_basis = None
    session_state.terminal_reason = None


def _bound_workflow_id(record: dict[str, Any]) -> str:
    return ((record.get("task") or {}).get("workflow_binding") or {}).get("workflow_id") or "none"


def open_task_summaries(path: str | Path, *, session_state: Any, limit: int = 10) -> list[dict[str, Any]]:
    """List exact-owner open tasks with their bound workflow, read-only and diagnostic only.

    Grants no authority; any storage problem returns an empty list so the caller's own
    refusal or guidance stands unchanged.
    """
    target = Path(path).expanduser()
    if not target.is_file():
        return []
    try:
        terminal = _terminal_task_ids(target)
        connection = _connect(target, read_only=True)
        try:
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "accepted_task_records" not in tables:
                return []
            _verify_schema(connection)
            relocations = load_relocations(connection)
            rows = connection.execute(
                "SELECT r.* FROM accepted_task_records r WHERE r.project_id IS ? AND r.target_root=? AND NOT EXISTS "
                "(SELECT 1 FROM accepted_task_events e WHERE e.task_window_id=r.task_window_id AND e.event_type='closed') "
                "ORDER BY r.accepted_at,r.task_window_id",
                (session_state.active_project,
                 _canonical_path(session_state.target_root or session_state.artifact_root)),
            ).fetchall()
            records = [_load_verified_record(row) for row in rows]
        finally:
            connection.close()
        owner = _owner_identity(session_state)
    except (KeyError, TypeError, ValueError, RuntimeError, sqlite3.DatabaseError):
        return []
    return [
        {"task_window_id": record["identity"]["task_window_id"],
         "workflow_id": _bound_workflow_id(record),
         "execution_mode": record["task"].get("profile", {}).get("execution_mode", "unknown"),
         "session": record["identity"].get("session_name") or record["identity"].get("session_id", "unknown"),
         "goal": str(record["task"].get("goal") or "unspecified")[:120]}
        for record in records
        if record["identity"]["task_window_id"] not in terminal and _matches_owner(record, owner, relocations)
    ][:limit]


def rebind_latest_open_task(
    path: str | Path, *, session_state: Any, task_window_id: str | None = None,
) -> dict[str, Any]:
    """Restore the single open authority matching every current owner identity."""
    target = Path(path).expanduser()
    if not target.is_file():
        raise TaskAuthorityUnavailable("accepted task authority is unavailable")
    try:
        terminal_task_ids = _terminal_task_ids(target)
    except (KeyError, TypeError, ValueError, RuntimeError, sqlite3.DatabaseError) as exc:
        raise TaskAuthorityUnavailable("terminal task authority storage is inconsistent") from exc
    connection = _connect(target, read_only=True)
    try:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "accepted_task_records" not in tables:
            raise TaskAuthorityUnavailable("accepted task authority is unavailable")
        _verify_schema(connection)
        relocations = load_relocations(connection)
        project = session_state.active_project
        target_root = _canonical_path(session_state.target_root or session_state.artifact_root)
        rows = connection.execute(
            "SELECT r.* FROM accepted_task_records r WHERE r.project_id IS ? AND r.target_root=? AND NOT EXISTS (SELECT 1 FROM accepted_task_events e WHERE e.task_window_id=r.task_window_id AND e.event_type='closed') ORDER BY r.accepted_at,r.task_window_id",
            (project, target_root),
        ).fetchall()
        records = [
            record for row in rows
            if (record := _load_verified_record(row))["identity"]["task_window_id"]
            not in terminal_task_ids
        ]
    except TaskAuthorityUnavailable:
        raise
    except (KeyError, TypeError, ValueError, RuntimeError, sqlite3.DatabaseError) as exc:
        raise TaskAuthorityUnavailable("accepted task authority storage is inconsistent") from exc
    finally:
        connection.close()
    current_identity = _owner_identity(session_state)
    matches = [
        candidate for candidate in records
        if _matches_owner(candidate, current_identity, relocations)
    ]
    if task_window_id is not None and not isinstance(task_window_id, str):
        raise TaskAuthorityUnavailable(
            "task_window_id must be a non-empty string; call "
            "anchor('task_rebind', task_window_id='<exact-id>')"
        )
    requested = task_window_id.strip() if task_window_id is not None else None
    if task_window_id is not None and not requested:
        raise TaskAuthorityUnavailable(
            "task_window_id must be a non-empty string; call "
            "anchor('task_rebind', task_window_id='<exact-id>')"
        )
    if requested is not None:
        matches = [
            candidate for candidate in matches
            if candidate["identity"]["task_window_id"] == requested
        ]
    if not matches:
        detail = (
            f" and task window {requested}" if requested is not None else ""
        )
        raise TaskAuthorityUnavailable(
            "no open accepted task matches the exact project, Anchor home, project root, "
            "artifact root, target, repository provider, and trust domain" + detail + "; call "
            "anchor('task_rebind') to list matching open tasks or use an exact reported ID"
        )
    if len(matches) > 1:
        bounded = sorted(matches, key=lambda item: item["identity"]["task_window_id"])[:10]
        open_tasks = [
            {
                "task_window_id": item["identity"]["task_window_id"],
                "accepted_at": item.get("accepted_at", "unknown"),
                "session": item["identity"].get("session_name")
                or item["identity"].get("session_id", "unknown"),
                "execution_mode": item["task"].get("profile", {}).get(
                    "execution_mode", "unknown"
                ),
                "goal": str(item["task"].get("goal") or "unspecified")[:120],
                "workflow_id": _bound_workflow_id(item),
                "open_reason": "no terminal record or closure event",
            }
            for item in bounded
        ]
        context = "; ".join(
            "id={id}, accepted_at={accepted}, session={session}, mode={mode}, workflow={workflow}, "
            "goal={goal}".format(
                id=item["task_window_id"], accepted=item["accepted_at"], session=item["session"],
                mode=item["execution_mode"], workflow=item["workflow_id"], goal=item["goal"],
            )
            for item in open_tasks
        )
        omitted = len(matches) - len(bounded)
        suffix = f" ({omitted} additional open tasks omitted.)" if omitted else ""
        from odibi_anchor._recovery import attach_recovery, dispatcher_operation

        raise attach_recovery(TaskAuthorityUnavailable(
            "multiple open accepted tasks match the exact owner; select one with "
            "anchor('task_rebind', task_window_id='<exact-id>'). Open tasks: " + context + ". "
            "To close an abandoned task, rebind it, dispose pending memories in one "
            "all_pending=True call when all are irrelevant, then run review, gate, and "
            "learning assess; if delivery is blocked, assess learning and use learning "
            "safe_stop. If its authority can no longer be restored, record it as abandoned "
            "with anchor('task_rebind', task_window_id='<exact-id>', abandon=True, reason='...'). "
            "task_adoption is only for authenticated takeover of dirty work, "
            "not orphan recovery." + suffix
        ), error_code="multiple_open_task_windows", context={
            "matching_open_task_count": len(matches),
            "displayed_open_task_count": len(bounded),
            "omitted_open_task_count": omitted,
            "open_tasks": open_tasks,
            "terminal_invariant": (
                "A task is open only when it has neither a terminal task record nor a "
                "closed accepted-task event."
            ),
        }, next_operations=[
            dispatcher_operation(
                "task_rebind", kwargs={"task_window_id": item["task_window_id"]},
                reason="rebind this exact verified open task window",
            )
            for item in open_tasks
        ])
    record = matches[0]
    identity = record["identity"]
    prior_state = vars(session_state).copy()
    try:
        _restore_state(record, session_state)
        event = _append_event(
            path, identity["task_window_id"], "rebound",
            {"accepted_record_sha256": hashlib.sha256(_canonical(record).encode()).hexdigest()},
        )
        _record_rebind_session(path, record=record, session_state=session_state, event=event)
    except TaskAuthorityUnavailable as exc:
        vars(session_state).clear()
        vars(session_state).update(prior_state)
        if not hasattr(exc, "error_code"):
            from odibi_anchor._recovery import attach_recovery, dispatcher_operation

            task = identity["task_window_id"]
            attach_recovery(exc, error_code="task_authority_unrestorable", context={
                "task_window_id": task, "cause": str(exc)[:200],
            }, next_operations=[dispatcher_operation(
                "task_rebind", kwargs={"task_window_id": task, "abandon": True,
                                       "reason": "<why this orphan is abandoned>"},
                reason="if this orphan cannot be recovered, record it as abandoned; grants no authority",
            )])
        raise
    except Exception as exc:
        vars(session_state).clear()
        vars(session_state).update(prior_state)
        from odibi_anchor._recovery import attach_recovery, dispatcher_operation

        task = identity["task_window_id"]
        raise attach_recovery(TaskAuthorityUnavailable(
            "accepted task authority could not be restored "
            f"({type(exc).__name__}: {str(exc)[:800]}). If this orphan cannot be recovered, "
            f"close it as abandoned with anchor('task_rebind', task_window_id={task!r}, "
            "abandon=True, reason='...'); that grants no authority."
        ), error_code="task_authority_unrestorable", context={
            "task_window_id": task, "cause": type(exc).__name__,
        }, next_operations=[dispatcher_operation(
            "task_rebind", kwargs={"task_window_id": task, "abandon": True,
                                   "reason": "<why this orphan is abandoned>"},
            reason="record the unrestorable orphan as abandoned without restoring authority",
            retry_safety="idempotent",
        )]) from exc
    result = {
        "status": "rebound", "task_window_id": identity["task_window_id"],
        "record_id": record["record_id"], "rebind_event_id": event["event_id"],
        "event_created": event["created"], "obligations": record["obligations"],
        "repository_scope": record["task"]["repository_scope"],
        "owner_relocated": identity.get("anchor_home") != current_identity["anchor_home"],
    }
    result["diagnostics"] = inspect_task_authority(path)
    return result


def abandon_unrestorable_task(
    path: str | Path, *, session_state: Any, task_window_id: str, reason: str,
) -> dict[str, Any]:
    """Close an exact-owner open task whose authority can no longer be restored.

    This is the owner-free orphan path: it only appends a ``closed`` event recording
    ``abandoned``. It never restores, transfers or grants authority, refuses the
    current process's task, and refuses any task that can still be restored, which
    must be rebound and closed through its normal review, gate and learning path.
    """
    import copy

    from odibi_anchor._recovery import attach_recovery, dispatcher_operation

    if not isinstance(task_window_id, str) or not task_window_id.strip():
        raise TaskAuthorityUnavailable("abandon requires an exact task_window_id")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ValueError("abandon requires a non-empty reason of at most 500 characters")
    requested = task_window_id.strip()
    if (requested == getattr(session_state, "task_window_id", None)
            and getattr(session_state, "active_task_profile", None) is not None):
        raise TaskAuthorityUnavailable(
            "the current process's task cannot be abandoned; close it with review, gate and learning assess"
        )
    target = Path(path).expanduser()
    if not target.is_file():
        raise TaskAuthorityUnavailable("accepted task authority is unavailable")
    if requested in _terminal_task_ids(target):
        raise TaskAuthorityUnavailable("terminal task is already closed")
    connection = _connect(target, read_only=True)
    try:
        _verify_schema(connection)
        relocations = load_relocations(connection)
        row = connection.execute(
            "SELECT r.* FROM accepted_task_records r WHERE r.task_window_id=? AND NOT EXISTS "
            "(SELECT 1 FROM accepted_task_events e WHERE e.task_window_id=r.task_window_id AND e.event_type='closed')",
            (requested,),
        ).fetchone()
        record = _load_verified_record(row) if row is not None else None
    finally:
        connection.close()
    if record is None or not _matches_owner(record, _owner_identity(session_state), relocations):
        raise TaskAuthorityUnavailable(
            f"no open accepted task {requested} matches the exact project, Anchor home, project root, "
            "artifact root, target, repository provider, and trust domain"
        )
    probe = copy.copy(session_state)
    try:
        _restore_state(record, probe)
    except Exception as exc:  # Any restore failure is exactly what makes the task an orphan.
        restore_error = f"{type(exc).__name__}: {str(exc)[:240]}"
    else:
        raise attach_recovery(TaskAuthorityUnavailable(
            f"task {requested} can still be restored; rebind it and close it with review, gate and "
            "learning assess (or learning safe_stop) instead of abandoning it"
        ), error_code="task_restorable", context={"task_window_id": requested}, next_operations=[
            dispatcher_operation("task_rebind", kwargs={"task_window_id": requested},
                                 reason="rebind the restorable task and close it normally"),
        ])
    event = _append_event(target, requested, "closed", {
        "terminal_status": "abandoned", "basis": "authority_unrestorable",
        "reason": " ".join(reason.split()), "restore_error": restore_error,
    })
    return {"status": "abandoned" if event["created"] else "already_closed", "task_window_id": requested,
            "closure_event_id": event["event_id"], "restore_error": restore_error,
            "authority_granted": False}


def task_recovery_context(
    path: str | Path, *, session_state: Any, trust_domain: str | None = None,
) -> dict[str, Any]:
    """Classify source-task ownership for a blocked dirty-worktree acceptance."""
    target = Path(path).expanduser()
    unavailable = {
        "ownership_state": "unavailable",
        "matching_open_source_task_count": 0,
        "matching_open_source_task_ids": [],
        "matching_terminal_source_task_count": 0,
        "matching_terminal_source_task_ids": [],
    }
    if not target.is_file():
        return {**unavailable, "reason": "accepted task authority is unavailable"}
    try:
        terminal_records = _terminal_records(target)
        terminal_ids = {str(item["task_window_id"]) for item in terminal_records}
        connection = _connect(target, read_only=True)
        try:
            tables = {
                row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            if "accepted_task_records" not in tables:
                return {**unavailable, "reason": "accepted task authority is unavailable"}
            _verify_schema(connection)
            relocations = load_relocations(connection)
            rows = connection.execute(
                "SELECT r.* FROM accepted_task_records r WHERE r.project_id IS ? "
                "AND r.target_root=? ORDER BY r.accepted_at,r.task_window_id",
                (
                    session_state.active_project,
                    _canonical_path(session_state.target_root or session_state.artifact_root),
                ),
            ).fetchall()
            closed_ids = {
                str(row[0]) for row in connection.execute(
                    "SELECT task_window_id FROM accepted_task_events WHERE event_type='closed'"
                ).fetchall()
            }
            records = [_load_verified_record(row) for row in rows]
        finally:
            connection.close()
    except (KeyError, TypeError, ValueError, RuntimeError, sqlite3.DatabaseError) as exc:
        return {**unavailable, "reason": f"task authority inspection failed: {type(exc).__name__}"}

    owner = _owner_identity(session_state, trust_domain=trust_domain)
    source_records = [
        record for record in records
        if _matches_owner(record, owner, relocations)
        and record["task"].get("profile", {}).get("execution_mode") == "source_change"
    ]
    open_ids = sorted(
        record["identity"]["task_window_id"] for record in source_records
        if record["identity"]["task_window_id"] not in closed_ids
        and record["identity"]["task_window_id"] not in terminal_ids
    )
    terminal_source_ids = sorted(
        record["identity"]["task_window_id"] for record in source_records
        if record["identity"]["task_window_id"] in terminal_ids
    )
    if len(open_ids) == 1:
        ownership_state = "interrupted_source_task"
    elif len(open_ids) > 1:
        ownership_state = "ambiguous_open_source_tasks"
    elif terminal_source_ids:
        ownership_state = "terminal_source_task_candidates"
    else:
        ownership_state = "unowned_or_ambiguous"
    return {
        "ownership_state": ownership_state,
        "matching_open_source_task_count": len(open_ids),
        "matching_open_source_task_ids": open_ids[:10],
        "omitted_open_source_task_count": max(0, len(open_ids) - 10),
        "matching_terminal_source_task_count": len(terminal_source_ids),
        "matching_terminal_source_task_ids": terminal_source_ids[:10],
        "omitted_terminal_source_task_count": max(0, len(terminal_source_ids) - 10),
        "_terminal_source_candidates": [
            {
                "task_window_id": item["task_window_id"],
                "branch": item["record"]["repository"].get("branch"),
                "changed_paths": tuple(item["record"]["repository"].get("changed_paths", ())),
                "end_revision": item["record"]["repository"].get("end_revision"),
            }
            for item in terminal_records
            if item["task_window_id"] in terminal_source_ids
        ],
    }


def inspect_task_authority(path: str | Path) -> dict[str, Any]:
    """Return diagnostics derived only from verified durable records and events."""
    target = Path(path).expanduser()
    if not target.is_file():
        return {"schema_status": "uninitialized", "durable_windows": 0, "rebindings": 0, "closures": 0}
    connection = _connect(target, read_only=True)
    try:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "accepted_task_records" not in tables:
            return {"schema_status": "uninitialized", "durable_windows": 0, "rebindings": 0, "closures": 0}
        _verify_schema(connection)
        rows = connection.execute(
            "SELECT task_window_id,record_id,project_id,target_root,execution_mode,accepted_at,record_json,record_sha256,created_at FROM accepted_task_records ORDER BY accepted_at,task_window_id"
        ).fetchall()
        for row in rows:
            _load_verified_record(row)
        events = connection.execute(
            "SELECT event_id,task_window_id,event_type,event_json,event_sha256,created_at "
            "FROM accepted_task_events"
        ).fetchall()
        for row in events:
            raw = row["event_json"]
            event = json.loads(raw)
            deterministic_id = "ate_" + hashlib.sha256(
                f"{row['task_window_id']}:{row['event_type']}".encode()
            ).hexdigest()
            duplicated = (
                event.get("event_id"), event.get("task_window_id"), event.get("event_type"),
                event.get("created_at"),
            )
            if (
                raw != _canonical(event)
                or hashlib.sha256(raw.encode()).hexdigest() != row["event_sha256"]
                or duplicated != (
                    row["event_id"], row["task_window_id"], row["event_type"], row["created_at"],
                )
                or row["event_id"] != deterministic_id
            ):
                raise TaskAuthorityUnavailable("accepted task event integrity mismatch")
        terminal_ids = _terminal_task_ids(target)
        closed_ids = {
            str(row["task_window_id"]) for row in events if row["event_type"] == "closed"
        }
        accepted_ids = {str(row["task_window_id"]) for row in rows}
        return {
            "schema_status": "ready", "durable_windows": len(rows),
            "rebindings": sum(row["event_type"] == "rebound" for row in events),
            "closures": sum(row["event_type"] == "closed" for row in events),
            "open_windows": len(accepted_ids - closed_ids - terminal_ids),
            "open_windows_scope": "runtime_database_all_routes",
            "open_windows_description": (
                "Database-wide durable open windows across all routes, not the current "
                "actionable backlog. Historical home identity alone does not exclude a "
                "legitimately restored task; rebind matching uses verified relocation evidence."
            ),
            "terminal_without_closure": len((accepted_ids & terminal_ids) - closed_ids),
        }
    finally:
        connection.close()
