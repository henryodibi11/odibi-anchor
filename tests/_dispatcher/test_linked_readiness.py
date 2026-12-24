"""Readiness and review must agree with the linked records, not task prose."""

from types import SimpleNamespace

import pytest

from odibi_anchor._dispatcher._action_preparation import prepare_action
from odibi_anchor._dispatcher._task_injection import inject_session_context
from odibi_anchor._dispatcher._work_item import work_item_action
from odibi_anchor.codebase.review_context import review_context
from tests._dispatcher import test_lifecycle_friction

lifecycle = test_lifecycle_friction.lifecycle


def test_linked_records_fill_only_grounded_dimensions(tmp_path):
    specs = tmp_path / "specs"
    specs.mkdir()
    (specs / "FIX_SPEC.md").write_text(
        "---\nstatus: ready\nfiles_touched:\n  - src/parser.py\nsuccess_criteria:\n  - Reject malformed rows\n---\n"
    )
    item = work_item_action(
        tmp_path, "create", title="Fix parser", outcome="Reject invalid rows", scope="Parser only",
        non_goals="No UI changes", acceptance_criteria=["Keep valid rows"], specification="FIX_SPEC",
        output_format="dict",
    )
    state = SimpleNamespace(artifact_root=tmp_path)
    for link in ({"spec": "FIX_SPEC"}, {"work_item": item["work_item_id"]}):
        args = dict(task="Repair parsing", goal="Reject invalid rows", mode="implementation", **link)
        prepared = prepare_action(state, operation="task.create", inputs=args)
        assert prepared["status"] == "ready"
        assert "acceptance_criteria" not in prepared["next_operation"]["kwargs"]
        assert {"background", "deliverables"} <= {i["field"] for i in prepared["recommended_missing"]}
        result = inject_session_context(args, None, set(), False, specs_dir=specs,
                                        problems_dir=tmp_path / "problems", session_state=state)
        assert result["acceptance_criteria"] and result["in_scope"]
        assert not {"inputs", "background", "deliverables"}.intersection(result)
    assert result["out_of_scope"] == ["No UI changes"]


def test_preparation_rejects_ambiguous_or_foreign_spec(tmp_path):
    specs = tmp_path / "specs"
    specs.mkdir()
    for path in [specs / "FIX_A_SPEC.md", specs / "FIX_B_SPEC.md", tmp_path / "OTHER_SPEC.md"]:
        path.write_text("---\nstatus: ready\nsuccess_criteria:\n  - Reject malformed rows\n---\n")
    for spec, reason in [("FIX", "Ambiguous"), ("../OTHER_SPEC.md", "managed specs")]:
        with pytest.raises(ValueError, match=reason):
            prepare_action(SimpleNamespace(artifact_root=tmp_path), operation="task.create",
                           inputs=dict(task="Repair parsing", goal="Reject invalid rows", spec=spec))


def test_workflow_preparation_uses_current_owner_only(lifecycle):
    draft, task = lifecycle.producer(lifecycle.paths[:1])
    assert task["scope"]["in_scope"] == lifecycle.paths[:1]
    args = dict(task="Implement module change", goal="Change module values", mode="implementation",
                workflow_id=draft["workflow_id"], trust_domain="personal")
    prepare = lifecycle.anchor
    assert prepare("prepare", operation="task.create", inputs=args, output_format="dict")["status"] == "ready"
    args["trust_domain"] = "another"
    assert prepare("prepare", operation="task.create", inputs=args, output_format="dict")["status"] == "blocked"


def test_review_never_credits_stale_candidate(lifecycle, monkeypatch):
    test_lifecycle_friction._implemented(lifecycle)
    anchor = lifecycle.anchor
    anchor("test", target=["test_pkg.py"], workflow_criterion="ok", output_format="dict")
    assert anchor("review", output_format="dict")["samples"]["criteria"][0]["workflow_status"] == "satisfied"
    with monkeypatch.context() as changed:
        changed.setattr("odibi_anchor._dispatcher._workflow_evidence.runtime_environment", lambda name=None: {})
        assert anchor("review", output_format="dict")["samples"]["criteria"][0]["workflow_status"] == "stale"
    (lifecycle.target / lifecycle.paths[0]).write_text("VALUE = 3\n")
    criterion = anchor("review", output_format="dict")["samples"]["criteria"][0]
    assert criterion["workflow_status"] == "stale" and not criterion["matched"]


def test_review_does_not_extend_measurement_to_extra_claims():
    diff = {"metrics": {"files_changed": 1}, "samples": {"per_file": {"tests.py": {"diff": "+migration"}}}}
    result = review_context(
        ".", session_diff=diff, output_format="dict",
        acceptance_criteria=["[spec] Tests pass", "Tests pass and migration is safe", "pending", "failed"],
        workflow_criteria=[{"id": "ok", "expected": "Tests pass", "status": "satisfied"},
                           {"id": "pending", "status": "pending"}, {"id": "failed", "status": "failed"}],
    )
    assert [c["matched"] for c in result["samples"]["criteria"]] == [True, False, False, False]
    assert result["metrics"]["criteria_matched"] == 1
