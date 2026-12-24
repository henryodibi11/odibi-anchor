"""Project-local lifecycle diagnostics over a disposable store."""

import json
from types import SimpleNamespace

from odibi_anchor._dispatcher._memory_actions import memory_action
from odibi_anchor.codebase._memory_lifecycle import (
    evaluate_application,
    initialize_schema,
    record_application,
    record_disposition,
    record_selection,
)
from odibi_anchor.codebase.memory_context import append_memory


def _report(root):
    return memory_action(
        root, ("diagnostics",), {"db_path": str(root / "memory.db")},
        session_state=SimpleNamespace(active_project="project:test"), query_fn=None, render_fn=None,
    )


def test_empty_effectiveness_has_no_observed_rates(tmp_path):
    assert _report(tmp_path) == {"kind": "memory_diagnostics", "schema_status": "uninitialized", "counts": {}}
    append_memory(tmp_path, entry_type="gotcha", project="project:test", content="No selections",
                  db_path=str(tmp_path / "memory.db"))
    initialize_schema(tmp_path / "memory.db")
    report = _report(tmp_path)
    for key in ("selection_to_consideration", "evaluation_to_helpful"):
        assert report["rates"][key] == {"numerator": 0, "denominator": 0, "rate": None}
    assert report["bounded_ids"]["repeatedly_ignored"] == []
    assert report["bounded_ids"]["repeatedly_useful"] == []


def test_effectiveness_distinguishes_selections_applications_and_task_windows(tmp_path):
    db = tmp_path / "memory.db"
    ignored, useful, once, other = [
        append_memory(tmp_path, entry_type="gotcha", project=project,
                      content=f"PRIVATE content {index}", db_path=str(db))["id"]
        for index, project in enumerate(("all", "project:test", "all", "project:other"))
    ]

    def select(memory_id, task, disposition=None, outcomes=(), project="project:test"):
        selection = record_selection(
            db, task_window_id=task, query={"project": project, "goal": "PRIVATE query"},
            memory_id=memory_id, reason={"match": "PRIVATE reason"},
        )
        if disposition:
            record_disposition(db, task_window_id=task, selection_id=selection["selection_id"],
                               disposition=disposition, reason={"why": "PRIVATE disposition"})
        for index, outcome in enumerate(outcomes):
            application = record_application(db, task_window_id=task, selection_id=selection["selection_id"],
                                             action=f"PRIVATE action {index}")
            if outcome:
                evaluate_application(db, task_window_id=task, application_id=application["application_id"],
                                     outcome=outcome, evidence={"test": "PRIVATE evidence"})
        return selection["selection_id"]

    for task in ("one", "two"):
        select(ignored, task, "not_consulted")
        select(useful, task, "applied", ("helpful",))
        select(once, task, "irrelevant")
        select(other, task, "not_consulted", project="project:other")
    select(once, "three", "applied", ("helpful", "helpful", "harmful"))
    select(once, "four", outcomes=(None,))
    select(once, "five", "not_consulted")
    foreign = select(once, "six", "not_consulted", project="project:other")
    select(once, "seven", "not_consulted", project=None)

    report = _report(tmp_path)
    counts = report["counts"]
    assert counts["selections"] == 9
    assert counts["pending"] == 1
    assert counts["unknown_dispositions"] == 1
    assert counts["unknown_outcomes"] == 1
    assert counts["not_consulted"] == 3
    assert counts["explicitly_considered"] == 5
    assert counts["applied_selections"] == 4
    assert counts["applications"] == 6
    assert counts["evaluations"] == 5
    assert counts["outcomes"] == {"helpful": 4, "harmful": 1}
    assert report["rates"]["selection_to_consideration"] == {"numerator": 5, "denominator": 9, "rate": 5 / 9}
    assert report["rates"]["selection_to_not_consulted"]["rate"] == 3 / 9
    assert report["rates"]["selection_to_application"]["rate"] == 4 / 9
    assert report["rates"]["application_to_evaluation"]["rate"] == 5 / 6
    assert report["rates"]["evaluation_to_helpful"] == {"numerator": 4, "denominator": 5, "rate": 0.8}
    assert report["bounded_ids"]["repeatedly_ignored"] == [ignored]
    assert report["bounded_ids"]["repeatedly_useful"] == [useful]
    for value in ("PRIVATE", foreign, other):
        assert value not in json.dumps(report)
