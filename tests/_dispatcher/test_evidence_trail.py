"""Evidence links come only from retained, correctly scoped records."""

import json
from pathlib import Path

import pytest

from odibi_anchor._dispatcher._evidence_trail import evidence_trail
from odibi_anchor._dispatcher._workflow_admission import workflow_owner
from odibi_anchor._dispatcher._workflow_evidence import collect_candidate
from odibi_anchor.codebase import structured_learning_context as learning
from odibi_anchor.codebase._task_authority import persist_accepted_task
from odibi_anchor.codebase._task_execution import persist_terminal_record
from odibi_anchor.codebase._workflow import WorkflowError, digest, transition_workflow
from tests._dispatcher.test_workflow_delivery import approve, delivery  # noqa: F401
from tests._dispatcher.test_workflow_evidence import reviewer, work  # noqa: F401
from tests.codebase.test_structured_learning_context import capture_payload
from tests.codebase.test_task_authority import fresh_state, result, state
from tests.codebase.test_task_execution import record


def test_requires_one_explicit_selector_and_does_not_initialize(tmp_path):
    db = tmp_path / "absent.db"
    session = state(tmp_path)
    session.trust_domain = "personal"
    for args in ({}, {"workflow_id": " "}, {"workflow_id": "w", "task_window_id": "t"}):
        with pytest.raises(ValueError, match="exactly one"):
            evidence_trail(db, session_state=session, **args)
    with pytest.raises(WorkflowError):
        evidence_trail(db, session_state=session, task_window_id=session.task_window_id)
    assert not db.exists()


def test_workflow_and_task_are_exact_owner_and_subject_scoped(work):
    db, producer, saved = work
    stale = reviewer(work)
    (Path(producer.target_root) / "source.py").write_text("VALUE = 3\n")
    candidate = collect_candidate(db, session_state=producer, workflow_id=saved["workflow_id"])
    saved = transition_workflow(db, owner=workflow_owner(producer), workflow_id=saved["workflow_id"],
                                expected_generation=saved["generation"], request_id="replace",
                                operation="implemented", payload={"candidate": candidate})
    other = fresh_state(producer, trust_domain="other")
    for selector in ({"workflow_id": saved["workflow_id"]}, {"task_window_id": producer.task_window_id}):
        with pytest.raises(WorkflowError):
            evidence_trail(db, session_state=other, **selector)
    trail = evidence_trail(db, session_state=fresh_state(producer), workflow_id=saved["workflow_id"])
    assert [item["task_window_id"] for item in trail["tasks"]] == [producer.task_window_id]
    assert trail["candidate"]["candidate_sha256"] == digest(saved["candidate"])
    assert trail["tasks"][0]["terminal"] is None
    assert not trail["reviews"] and not trail["measurements"] and trail["delivery"] is None
    old = evidence_trail(db, session_state=producer, task_window_id=stale.task_window_id)
    assert old["workflow"]["binding_current"] is False and old["candidate"] is None


def test_saved_delivery_not_live_files_or_raw_payloads(delivery, monkeypatch):
    approved = approve(delivery, monkeypatch)
    observed = delivery.d.observe_destination(delivery.db, **delivery.args)
    for operation, payload in (("reconcile_delivery", {**observed, "outcome": "delivered"}),
                               ("verify_delivery", observed)):
        approved = transition_workflow(
            delivery.db, owner=workflow_owner(delivery.producer), workflow_id=approved["workflow_id"],
            expected_generation=approved["generation"], request_id=operation, operation=operation, payload=payload,
        )
    delivery.artifact.unlink()
    before = delivery.db.read_bytes()
    trail = evidence_trail(delivery.db, **delivery.args)
    assert delivery.db.read_bytes() == before
    assert trail["authority"] == "projection" and trail["delivery"]["verified"] is True
    assert trail["delivery"]["evidence_ref"] == observed["evidence_ref"]
    assert trail["artifacts"][0]["path"] == "notebooks/result.md"
    assert trail["measurements"][0]["criterion_id"] == "constant"
    assert trail["reviews"][0]["reviewer"] == "ltw_review"
    assert len(trail["tasks"]) == 2
    assert trail["tasks"][0]["terminal"]["record_sha256"] == approved["qualification"]["producer_terminal_record_sha256"]
    rendered = json.dumps(trail, allow_nan=False)
    for excluded in ("distributions", "authority_ref", "tests/test_constant.py", "reasoning", "secret-value"):
        assert excluded not in rendered


def test_unbound_task_learning_and_artifacts_use_saved_scope(tmp_path, monkeypatch):
    db = tmp_path / "memory.db"
    session = state(tmp_path)
    session.trust_domain = "personal"
    persist_accepted_task(db, session_state=session, task_stage={"trust_domain": "personal"}, task_result=result())
    monkeypatch.setattr(learning, "_db_path", lambda **kw: db)
    obligation = learning.activate_learning_obligation(task_window_id=session.task_window_id, session_ref="session:a",
                                                        checkpoint_ref="gate:1", project_ref=session.active_project)
    ids = []
    for project in (session.active_project, "elsewhere"):
        captured = learning._structured_learning_dispatch(
            command="capture", _project_id=session.active_project, _task_window_id=session.task_window_id,
            _obligation_id=obligation["obligation_id"],
            **capture_payload(applicability_scope="project_local", project_refs=[project], signal_key=project),
        )
        ids.append(captured["item"]["item_id"])
    terminal = record(session.task_window_id)
    terminal["identities"].update(project_id=session.active_project, session_id=session.session_id)
    terminal["managed_artifacts"] = [{"value": {"path": name}} for name in (
        "report.md", session.artifact_root + "/private.md", "../elsewhere.txt", "https://example.invalid/?token=secret-value")]
    persist_terminal_record(db, terminal)
    session.workflow_binding = {"workflow_id": "not-saved"}
    trail = evidence_trail(db, session_state=fresh_state(session), task_window_id=session.task_window_id)
    assert trail["workflow_id"] is None and trail["workflow"] is None
    task, = trail["tasks"]
    assert (task["problem_id"], task["work_item_id"], task["spec_id"]) == (
        session.linked_problem, session.linked_work_item, session.linked_spec)
    assert [i["observation_id"] for i in trail["learning_observations"]] == ids[:1]
    assert [i["path"] for i in trail["artifacts"]] == ["report.md"]
    assert "secret-value" not in json.dumps(trail)
