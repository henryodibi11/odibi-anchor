"""A task's open or closed state, and its mode-specific ending, through the public dispatcher."""

from __future__ import annotations

import pytest

from tests._dispatcher import test_workflow_runtime as workflow

producer_runtime = workflow.runtime


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    anchor_home = tmp_path.parent / f"{tmp_path.name}-anchor-home"
    monkeypatch.setenv("ANCHOR_HOME", str(anchor_home))
    monkeypatch.setenv("ANCHOR_MEMORY_DB", str(anchor_home / ".agent_memory.db"))
    from odibi_anchor.bootstrap import init

    def start():
        anchor, _, _ = init(root=tmp_path, output_format="dict")
        return anchor

    anchor = start()
    anchor("orient", output_format="dict")
    return anchor, start


def _read_only_task(anchor):
    anchor("new_session", name="question", inline=True, output_format="dict")
    return anchor(
        "task", "Investigate one bounded read-only question.", goal="Answer the question and finish.",
        mode="analysis", acceptance_criteria=["Answer the question."], output_format="dict",
    )


def _artifact_task(anchor):
    accepted = anchor(
        "task", "Record one managed note.", goal="Write and close one artifact change.",
        mode="documentation", work_type="change", execution_mode="artifact_only",
        risk="low", rigor="direct", continuation=True,
        acceptance_criteria=["The note is recorded."], output_format="dict",
    )
    anchor("skill_loaded", "documentation", output_format="dict")
    return accepted


def test_close_validates_lesson_and_assessment_together_before_retry(runtime):
    anchor, _ = runtime
    window = _read_only_task(anchor)["task_window_id"]
    with pytest.raises(ValueError) as refused:
        anchor("learning", "close", lesson={"summary": "", "signal_key": "Bad Key"},
               outcome="nothing_reusable_learned", notes="x" * 501)
    fields = {row["field"] for row in refused.value.context["problems"]}
    assert {"lesson.summary", "lesson.signal_key", "outcome", "notes"} <= fields
    assert anchor("status")["operating_protocol"]["task_closure"]["state"] == "open"
    result = anchor("learning", "close", lesson="Compare both counts before accepting an export.")
    assert result["accepted_task_closure"]["status"] == "closed"
    assert result["operating_protocol"]["task_closure"]["closed_as"] == "completed"
    assert result["assessment"]["observation_ids"] == [result["observation_id"]]
    exported = anchor("learning", "export")
    assert len(exported["items"]) == len(exported["assessments"]) == 1
    assert {row["reference"] for row in exported["evidence_refs"]} == {
        exported["obligations"][0]["session_ref"], window,
    }


@pytest.mark.parametrize("prior_gate", [False, True])
def test_close_runs_write_gate_and_only_then_assesses(runtime, prior_gate):
    anchor, _ = runtime
    _artifact_task(anchor)
    if prior_gate:
        anchor("gate")
    result = anchor("learning", "close", outcome="nothing_reusable_learned")
    assert result["accepted_task_closure"]["status"] == "closed"
    assert result["operating_protocol"]["task_closure"]["closed_as"] == "completed"
    assert len(result["terminal_task_record"]["record"]["checks"]["gate"]) == 1
    assert result["gate_status"] == ("already_passed" if prior_gate else "passed")


@pytest.mark.parametrize("producer_runtime", ["artifact"], indirect=True)
def test_close_refuses_before_candidate_then_links_real_workflow(producer_runtime):
    anchor, _, _, draft = producer_runtime
    lesson = "Compare exact report bytes before accepting the result."
    with pytest.raises(RuntimeError, match="before workflow implemented"):
        anchor("learning", "close", lesson=lesson)
    assert anchor("status")["operating_protocol"]["task_closure"]["state"] == "open"
    workflow.implement(producer_runtime)
    workflow.advance(anchor, "check_artifact", criterion_id="report")
    anchor("review")
    result = anchor("learning", "close", lesson=lesson)
    assert result["accepted_task_closure"]["status"] == "closed"
    exported = anchor("learning", "export")
    assert len(exported["items"]) == 1
    assert "workflow:" + draft["workflow_id"] in {row["reference"] for row in exported["evidence_refs"]}
    assert anchor("workflow")["state"]["status"] == "active"


def test_close_does_not_assess_after_a_gate_refusal(runtime, tmp_path):
    anchor, _ = runtime
    _artifact_task(anchor)
    (tmp_path / "note.md").write_text("one note", encoding="utf-8")
    anchor("touched", "note.md")
    with pytest.raises(RuntimeError, match="Mode mismatch"):
        anchor("learning", "close", lesson="Check the note first.")
    assert anchor("status")["operating_protocol"]["task_closure"]["state"] == "open"
    exported = anchor("learning", "export")
    assert exported["items"] == exported["assessments"] == []


def test_close_cli_batch_uses_the_accepted_task(tmp_path, monkeypatch, capsys):
    import io
    import json

    from odibi_anchor import cli

    home = tmp_path.parent / f"{tmp_path.name}-anchor-home"
    monkeypatch.setenv("ANCHOR_HOME", str(home))
    monkeypatch.setenv("ANCHOR_MEMORY_DB", str(home / ".agent_memory.db"))
    requests = [
        {"action": "orient"},
        {"action": "new_session", "name": "question", "inline": True},
        {"action": "task", "arg0": "Investigate a bounded question.", "goal": "Answer the question.",
         "mode": "analysis", "acceptance_criteria": ["Answer the question."]},
        {"action": "learning", "arg0": "close", "outcome": "nothing_reusable_learned"},
    ]
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(json.dumps(requests)))
    assert cli.main(["--root", str(tmp_path), "batch"]) == 0
    _, _, accepted, closed = [json.loads(line)["result"] for line in capsys.readouterr().out.splitlines()]
    assert closed["accepted_task_closure"]["task_window_id"] == accepted["task_window_id"]
    assert closed["operating_protocol"]["task_closure"]["closed_as"] == "completed"


@pytest.mark.parametrize("feedback", ["unknown", "not_consulted", "applied", "evaluated"])
def test_close_records_only_explicit_memory_feedback(runtime, tmp_path, feedback):
    from odibi_anchor.codebase.memory_context import append_memory

    anchor, _ = runtime
    append_memory(tmp_path, entry_type="gotcha", content="Investigate the bounded read-only question.",
                  tags=["question"], project="all")
    task = _read_only_task(anchor)
    selected, = task["memory_context"]["selections"]
    options = {}
    if feedback == "not_consulted":
        options["not_consulted"] = True
    if feedback in {"applied", "evaluated"}:
        options["memory_feedback"] = [dict(
            command="disposition", selection_id=selected["selection_id"], disposition="applied",
            action="bound the inquiry", reason={"basis": "Shaped the inquiry"},
        )]
        if feedback == "evaluated":
            options["memory_feedback"].append(dict(
                command="evaluate", memory_id=selected["memory_id"], outcome="helpful",
                evidence={"scope": "Inquiry remained read-only"},
            ))
    closed = anchor("learning", "close", outcome="nothing_reusable_learned", **options)
    memory = closed["terminal_task_record"]["record"]["memory"]
    assert len(memory["selections"]) == 1
    expected = [] if feedback == "unknown" else ["not_consulted" if feedback == "not_consulted" else "applied"]
    assert [row["disposition"] for row in memory["dispositions"]] == expected
    assert len(memory["applications"]) == int(feedback in {"applied", "evaluated"})
    assert [row["outcome"] for row in memory["evaluations"]] == (["helpful"] if feedback == "evaluated" else [])


@pytest.mark.parametrize("item", [
    {"command": "promotion"}, {"command": "disposition", "db_path": "other.db"},
    {"command": "evaluate", "memory_id": "missing", "outcome": "helpful", "evidence": {}},
])
def test_invalid_close_feedback_does_not_capture_or_assess(runtime, item):
    anchor, _ = runtime
    _read_only_task(anchor)
    with pytest.raises(ValueError):
        anchor("learning", "close", lesson="Check the scope first.", memory_feedback=[item])
    assert anchor("status")["operating_protocol"]["task_closure"]["state"] == "open"
    exported = anchor("learning", "export")
    assert exported["items"] == exported["assessments"] == []


def test_read_only_task_reports_open_until_assessment_closes_it_as_completed(runtime):
    anchor, _ = runtime
    accepted = _read_only_task(anchor)
    window = accepted["task_window_id"]

    closure = accepted["operating_protocol"]["task_closure"]
    assert closure["state"] == "open" and closure["task_window_id"] == window
    assert closure["complete_with"] == ['anchor("learning", "assess", outcome="...")']
    assert closure["stop_with"] == ['anchor("learning", "safe_stop", status="blocked", reason="...")']
    assert closure["resume_with"] == f"anchor('task_rebind', task_window_id={window!r})"
    # A read-only task has no file checks or gate, so its next step is closure, not preflight.
    assert "learning.assess" in accepted["envelope"]["next_operation"]["copy_ready"]
    status = anchor("status", output_format="dict")
    assert status["operating_protocol"]["task_closure"]["state"] == "open"
    assert not any("Session clean" in item for item in status["suggested_next_actions"])
    assert any(f"Task {window} is still open" in item for item in status["suggested_next_actions"])

    assessed = anchor("learning", "assess", outcome="nothing_reusable_learned", output_format="dict")

    assert assessed["accepted_task_closure"]["status"] == "closed"
    assert assessed["operating_protocol"]["task_closure"] == {
        "task_window_id": window, "execution_mode": "read_only", "workflow_id": None,
        "state": "closed", "closed_as": "completed",
    }
    assert assessed["operating_protocol"]["terminal_return"] == {
        "status": "ready", "basis": "no_change_assessment_committed",
    }
    assert assessed["envelope"]["next_operation"] is None
    with pytest.raises(RuntimeError, match="already closed as completed"):
        anchor("learning", "safe_stop", status="blocked", reason="late", output_format="dict")


def test_read_only_task_stops_as_blocked_without_claiming_completion(runtime):
    anchor, start = runtime
    window = _read_only_task(anchor)["task_window_id"]

    stopped = anchor("learning", "safe_stop", status="blocked", reason="owner unavailable", output_format="dict")

    assert stopped["terminal_task_record"]["record"]["terminal"]["status"] == "blocked"
    assert stopped["metrics"]["learning_assessed"] is False
    assert stopped["operating_protocol"]["task_closure"]["closed_as"] == "blocked"
    restarted = start()
    assert restarted("orient", output_format="dict").get("open_tasks") in (None, [])
    with pytest.raises(RuntimeError, match="no open accepted task"):
        restarted("task_rebind", task_window_id=window, output_format="dict")


def test_task_left_open_is_discovered_and_resumable_after_restart(runtime):
    anchor, start = runtime
    window = _read_only_task(anchor)["task_window_id"]

    restarted = start()
    before_rebind = restarted("status", output_format="dict")
    assert not any("ready for delivery" in item for item in before_rebind["suggested_next_actions"])
    assert any("task_rebind" in item for item in before_rebind["suggested_next_actions"])
    with pytest.raises(RuntimeError, match="task_rebind"):
        restarted("learning", "assess", outcome="nothing_reusable_learned", output_format="dict")
    oriented = restarted("orient", output_format="dict")
    assert [task["task_window_id"] for task in oriented["open_tasks"]] == [window]
    assert oriented["next_operation"]["kwargs"] == {"task_window_id": window}
    restarted("task_rebind", task_window_id=window, output_format="dict")
    status = restarted("status", output_format="dict")

    assert status["operating_protocol"]["task_closure"]["state"] == "open"
    assert status["operating_protocol"]["task_closure"]["task_window_id"] == window


def test_write_task_lists_gate_before_closure_and_stops_after_assessment(runtime):
    anchor, _ = runtime
    _artifact_task(anchor)

    closure = anchor("status", output_format="dict")["operating_protocol"]["task_closure"]
    assert closure["remaining"] == ["task_window_gate", "learning_closure"]
    assert closure["complete_with"] == ['anchor("gate")', 'anchor("learning", "assess", outcome="...")']
    assert closure["stop_with"] == [
        'anchor("learning", "assess", outcome="...")',
        'anchor("learning", "safe_stop", status="blocked", reason="...")',
    ]
    assessed = anchor("learning", "assess", outcome="nothing_reusable_learned", output_format="dict")
    # Assessment without a passing gate does not close write-capable work.
    assert assessed.get("accepted_task_closure") is None
    assert assessed["operating_protocol"]["task_closure"]["stop_with"] == [
        'anchor("learning", "safe_stop", status="blocked", reason="...")',
    ]
    stopped = anchor("learning", "safe_stop", status="failed", reason="cancelled by owner", output_format="dict")
    assert stopped["operating_protocol"]["task_closure"]["closed_as"] == "failed"


def test_work_item_amend_records_the_accepted_task_and_needs_write_authority(runtime):
    anchor, _ = runtime
    accepted = _artifact_task(anchor)
    anchor("problem", "create", title="Exports are slow", output_format="dict")
    item = anchor("work_item", "create", title="Fix exports", outcome="Faster exports",
                  problem_record="PRB-2026-0001", output_format="dict")
    item_id = item["work_item_id"]
    closed = anchor("work_item", "close", item_id, outcome="completed", implementation_disposition="implemented",
                    output_format="dict")

    amended = anchor("work_item", "amend", item_id, pr_url="https://github.com/org/repo/pull/7",
                     reason={"why": "PR link missed at close"}, _task_window_id="ltw_forged",
                     write_version=2, expected_revision=closed["revision"],
                     output_format="dict")

    assert amended["envelope"]["outcome"] == "succeeded"
    assert amended["amendment"]["task_window_id"] == accepted["task_window_id"]
    assert amended["status"] == "completed"
    _read_only_task(anchor)
    with pytest.raises(RuntimeError, match="artifact_write is incompatible"):
        anchor("work_item", "amend", item_id, pr_url="", reason={"why": "x"}, output_format="dict")


def test_read_only_task_with_recorded_changes_offers_only_a_stop(runtime, tmp_path):
    anchor, _ = runtime
    _read_only_task(anchor)
    (tmp_path / "a.py").write_text("VALUE = 1\n", encoding="utf-8")
    from odibi_anchor._utils._session_state import _SESSION_FILES_CHANGED

    _SESSION_FILES_CHANGED.add("a.py")  # what the write guard records for this write
    try:
        closure = anchor("status", output_format="dict")["operating_protocol"]["task_closure"]
        assert closure["complete_with"] is None
        assert "read_only_changes_recorded" in closure["remaining"]
        assessed = anchor("learning", "assess", outcome="nothing_reusable_learned", output_format="dict")
        # Assessment does not close a read-only task with changes, and the projection says so.
        assert assessed.get("accepted_task_closure") is None
        assert assessed["operating_protocol"]["task_closure"]["stop_with"] == [
            'anchor("learning", "safe_stop", status="blocked", reason="...")',
        ]
        assert "safe_stop" in assessed["envelope"]["next_operation"]["copy_ready"]
        stopped = anchor("learning", "safe_stop", status="failed", reason="wrote under read-only",
                         output_format="dict")
        assert stopped["operating_protocol"]["task_closure"]["closed_as"] == "failed"
    finally:
        _SESSION_FILES_CHANGED.discard("a.py")
