"""Candidate identity and runtime task separation are not caller attestations."""

from pathlib import Path

import pytest

from odibi_anchor._dispatcher._workflow_admission import bind_workflow, workflow_owner
from odibi_anchor._dispatcher._workflow_evidence import (
    bind_review,
    collect_artifact_baseline,
    collect_candidate,
    collect_review,
    collect_test_measurement,
    qualify_recorded,
    runtime_environment,
)
from odibi_anchor.codebase._task_authority import persist_accepted_task
from odibi_anchor.codebase._workflow import (
    WorkflowError,
    create_workflow,
    digest,
    read_workflow,
    transition_workflow,
)
from odibi_anchor.planning._task_profile import normalize_task_profile
from tests._dispatcher.reviewer import record_for
from tests.codebase.test_task_authority import fresh_state, result, state


def approve_fixture_plan(producer, plan, monkeypatch):
    from tests._dispatcher.test_work_item_planning import APPROVED, call, review

    root = Path(producer.artifact_root)
    item = call(root, "create", title=plan["goal"], outcome=plan["criteria"][0]["expected"])["work_item_id"]
    producer.linked_work_item = plan["work_item"] = item
    for angle in ("problem", "workplan", "conventions", "adversarial"):
        review(root, item, angle)
    with monkeypatch.context() as patch:
        patch.setattr("odibi_anchor.owner_approval.request_owner_approval", lambda **kw: dict(APPROVED))
        call(root, "request_plan_approval", work_items=[item], rigor="full")


@pytest.fixture
def work(tmp_path, request, monkeypatch):
    from odibi_anchor._dispatcher._workflow_admission import work_item_plan_approval

    producer = state(tmp_path)
    producer.trust_domain = "personal"
    mode = getattr(request, "param", "source_change")
    producer.active_task_profile = normalize_task_profile(
        work_type="change", execution_mode=mode, risk="high", rigor="full",
    )
    plan = {"schema_version": 1, "goal": "Change source constant", "risk": "high",
            "execution_mode": mode, "scope": ["constant"], "source_paths": ["source.py"],
            "artifact_paths": ["notebooks/result.md"],
            "exclusions": [], "constraints": [], "risks": [], "stop_conditions": [],
            "unresolved_decisions": [], "destination": {"kind": "git", "ref": "main"},
            "reconciliation": {"requirements": [{"id": "learning", "method": "producer_learning"}]},
            "criteria": [{"id": "constant", "expected": "VALUE is 2", "method": "pytest",
                          "test_targets": ["tests/test_constant.py"]}]}
    approve_fixture_plan(producer, plan, monkeypatch)
    db = tmp_path / "authority.db"
    baseline = collect_artifact_baseline(plan, session_state=producer)
    workflow = create_workflow(db, owner=workflow_owner(producer), request_id="create", plan=plan,
                               artifact_baseline=baseline)
    producer.workflow_binding = bind_workflow(db, session_state=producer, workflow_id=workflow["workflow_id"])
    accepted = persist_accepted_task(db, session_state=producer, task_stage={"trust_domain": "personal"}, task_result=result())
    workflow = transition_workflow(
        db, owner=workflow_owner(producer), workflow_id=workflow["workflow_id"],
        expected_generation=0, request_id="plan", operation="accept_plan",
        payload={"baseline": {"task_window_id": producer.task_window_id, "artifact_observation": baseline,
                              "accepted_task_record": accepted["record_id"]},
                 "work_item_plan_approval": work_item_plan_approval(workflow, session_state=producer, accepting=True),
                 "authority_ref": "accepted_task:" + producer.task_window_id},
    )
    if mode == "source_change":
        (Path(producer.target_root) / "source.py").write_text("VALUE = 2\n")
    else:
        artifact = Path(producer.artifact_root) / "notebooks/result.md"
        artifact.parent.mkdir()
        artifact.write_text("Result: 2\n")
    candidate = collect_candidate(db, session_state=producer, workflow_id=workflow["workflow_id"])
    workflow = transition_workflow(
        db, owner=workflow_owner(producer), workflow_id=workflow["workflow_id"],
        expected_generation=1, request_id="implemented", operation="implemented",
        payload={"candidate": candidate},
    )
    return db, producer, workflow


def reviewer(work, *, mode="review", binding_changes=None):
    db, producer, workflow = work
    observer = fresh_state(
        producer, task_window_id="ltw_review", session_id="review-session",
        active_task_profile=normalize_task_profile(legacy_mode=mode), workflow_binding=None,
        bps_kernel=producer.bps_kernel,
    )
    if mode == "review":
        observer.workflow_binding = bind_review(db, session_state=observer, workflow_id=workflow["workflow_id"])
        observer.workflow_binding.update(binding_changes or {})
    persist_accepted_task(db, session_state=observer, task_stage={"trust_domain": "personal"}, task_result=result())
    return observer


def test_source_candidate_uses_observed_identity_and_changes_with_bytes(work):
    db, producer, workflow = work
    first = workflow["candidate"]
    assert first["producer"] == producer.task_window_id
    assert first["kind"] == "git"
    assert first["snapshot"]["changed_paths"] == ["source.py"]
    (Path(producer.target_root) / "source.py").write_text("VALUE = 3\n")
    changed = collect_candidate(db, session_state=producer, workflow_id=workflow["workflow_id"])
    assert changed["identity"] != first["identity"]


def test_out_of_band_scope_expansion_cannot_be_qualified(work):
    db, producer, workflow = work
    (Path(producer.target_root) / "outside.py").write_text("SECRET = 4\n")
    with pytest.raises(WorkflowError, match="exceed the accepted plan"):
        collect_candidate(db, session_state=producer, workflow_id=workflow["workflow_id"])


def test_same_task_cannot_supply_high_risk_review(work):
    db, producer, workflow = work
    with pytest.raises(WorkflowError, match="separate session"):
        collect_review(db, session_state=producer, workflow_id=workflow["workflow_id"], review=record_for(workflow))


def test_separate_task_review_is_recorded_as_declared_with_its_content(work):
    db, _, workflow = work
    record = record_for(workflow, [{"summary": "Boundary value", "status": "resolved",
                                    "reasoning": "Looked for VALUE below zero; none found."}])
    review = collect_review(db, session_state=reviewer(work), workflow_id=workflow["workflow_id"], review=record)
    assert review["method"] == "separate_session_declared"
    assert review["reviewer"] == "ltw_review" and review["status"] == "satisfied"
    assert review["record"] == record
    assert review["evidence_ref"] == digest(record)


def _broken(workflow, **changes):
    return {**record_for(workflow), **changes}


def _unchanged_note(workflow):
    """A file the reviewer can read that is not part of the candidate (ignored by Git)."""
    root = Path(workflow["owner"]["target_root"])
    (root / ".git" / "info").mkdir(parents=True, exist_ok=True)
    (root / ".git" / "info" / "exclude").write_text("notes.md\n")
    (root / "notes.md").write_text("context\n")
    return root


@pytest.mark.parametrize(("change", "message"), [
    (lambda w: _broken(w, criteria=[]), "each plan criterion exactly once"),
    (lambda w: _broken(w, criteria=record_for(w)["criteria"] * 2), "each plan criterion exactly once"),
    (lambda w: _broken(w, files_read=[]), "at least one"),
    (lambda w: _broken(w, files_read=["missing.py", "source.py"]), "missing.py, which is not a file"),
    (lambda w: _broken(w, files_read=["../outside.py", "source.py"]), "not a file in the candidate"),
    (lambda w: _broken(w, files_read=["notes.md"]), "changed candidate file"),
    (lambda w: _broken(w, findings=[{"summary": "Gap", "status": "open", "reasoning": "Unhandled"}]),
     "approving review cannot have open findings"),
    (lambda w: _broken(w, criteria=[{**item, "result": "fail"} for item in record_for(w)["criteria"]]),
     "approving review cannot have open findings or failed criteria"),
    (lambda w: _broken(w, findings=[{"summary": "Gap", "status": "resolved", "reasoning": " "}]),
     "nonempty reasoning"),
    (lambda w: {key: value for key, value in record_for(w).items() if key != "verdict"}, "exactly"),
])
def test_review_record_mechanical_checks_refuse_incomplete_reviews(work, change, message):
    db, _, workflow = work
    root = _unchanged_note(workflow)
    (root.parent / "outside.py").write_text("OUTSIDE = 1\n")
    with pytest.raises(ValueError, match=message):
        collect_review(db, session_state=reviewer(work), workflow_id=workflow["workflow_id"], review=change(workflow))


def test_review_may_cite_unchanged_files_alongside_changed_ones(work):
    db, _, workflow = work
    _unchanged_note(workflow)
    review = collect_review(db, session_state=reviewer(work), workflow_id=workflow["workflow_id"],
                            review=_broken(workflow, files_read=["notes.md", "source.py"]))
    assert review["record"]["files_read"] == ["notes.md", "source.py"]


def test_below_minimum_review_stays_recorded_but_does_not_qualify(work, monkeypatch):
    db, producer, workflow = work
    assert workflow["plan"]["risk"] == "high"
    retain_evidence(work, method="separate_session_declared")
    with pytest.raises(WorkflowError, match="below this project's high-risk minimum separate_session_enforced"):
        qualify_recorded(db, session_state=producer, workflow_id=workflow["workflow_id"],
                         expected_generation=4, request_id="qualify")
    assert read_workflow(db, owner=workflow_owner(producer),
                         workflow_id=workflow["workflow_id"])["review_result"]["method"] == "separate_session_declared"
    # The project may set its own minimum; a high-risk floor still refuses same_session.
    monkeypatch.setenv("ANCHOR_REVIEW_MINIMUM", '{"high": "same_session"}')
    qualified = qualify_recorded(db, session_state=producer, workflow_id=workflow["workflow_id"],
                                 expected_generation=4, request_id="qualify")
    assert qualified["qualification"]["review_minimum"] == "separate_session_declared"


@pytest.mark.parametrize("field", ["plan_sha256", "review_candidate_sha256"])
def test_review_task_cannot_accept_wrong_subject(work, field):
    from odibi_anchor.codebase._workflow import WorkflowError

    with pytest.raises(WorkflowError, match="exact plan and candidate"):
        reviewer(work, binding_changes={field: "other"})


def test_review_task_cannot_accept_unknown_workflow(work):
    from odibi_anchor.codebase._workflow import WorkflowError

    with pytest.raises(WorkflowError, match="workflow not found"):
        reviewer(work, binding_changes={"workflow_id": "other"})


def test_write_capable_reviewer_is_not_independent(work):
    db, _, workflow = work
    observer = reviewer(work, mode="implementation")
    with pytest.raises(WorkflowError, match="read-only verification task"):
        collect_review(db, session_state=observer, workflow_id=workflow["workflow_id"], review=record_for(workflow))


def test_review_rejects_candidate_change_after_implementation(work):
    db, producer, workflow = work
    observer = reviewer(work)
    (Path(producer.target_root) / "source.py").write_text("VALUE = 4\n")
    with pytest.raises(WorkflowError, match="candidate changed"):
        collect_review(db, session_state=observer, workflow_id=workflow["workflow_id"], review=record_for(workflow))


def test_open_review_finding_remains_failed(work):
    db, _, workflow = work
    review = collect_review(db, session_state=reviewer(work), workflow_id=workflow["workflow_id"],
                            review=record_for(workflow, [{"summary": "Missing boundary case", "status": "open"}]))
    assert review["status"] == "failed"


@pytest.mark.parametrize("changes", [{}, {"skipped": 1}, {"passed": 0}, {"failed": 1},
                                     {"errors": 1}, {"timed_out": True}, {"exit_code": 2}])
def test_measurements_preserve_unsatisfied_results(work, changes):
    _, _, workflow = work
    metrics = {"passed": 3, "failed": 0, "errors": 0, "skipped": 0, "xfailed": 0, "xpassed": 0,
               "exit_code": 0, "timed_out": False}
    metrics.update(changes)
    candidate = workflow["candidate"]
    check = collect_test_measurement(state=workflow, before=candidate, after=candidate,
                                     targets=["tests/test_constant.py"], environment_before=runtime_environment(),
                                     criterion_id="constant", result={"kind": "test_run", "metrics": metrics})
    assert check["status"] == ("failed" if changes else "satisfied")
    assert check["counts"]["passed"] == metrics["passed"]


@pytest.mark.parametrize(("changes", "declared", "status"), [
    ({"xfailed": 1}, None, "failed"),
    ({"xfailed": 1}, 1, "satisfied"),
    ({"xfailed": 2}, 1, "failed"),
    ({"xfailed": 1, "xpassed": 1}, 1, "failed"),
    ({"skipped": 1}, 1, "failed"),
])
def test_expected_failures_are_counted_distinctly_and_qualify_only_when_declared(
    work, changes, declared, status,
):
    from odibi_anchor._dispatcher._workflow_evidence import validate_producer_policy

    _, producer, workflow = work
    criterion = dict(workflow["plan"]["criteria"][0])
    if declared is not None:
        criterion["expected_xfailed"] = declared
    workflow = {**workflow, "plan": {**workflow["plan"], "criteria": [criterion]}}
    metrics = {"passed": 3, "failed": 0, "errors": 0, "skipped": 0, "xfailed": 0, "xpassed": 0,
               "exit_code": 0, "timed_out": False, **changes}
    candidate = workflow["candidate"]
    check = collect_test_measurement(state=workflow, before=candidate, after=candidate,
                                     targets=["tests/test_constant.py"], environment_before=runtime_environment(),
                                     criterion_id="constant", result={"kind": "test_run", "metrics": metrics})
    assert check["status"] == status
    assert (check["counts"]["skipped"], check["counts"]["xfailed"], check["counts"]["xpassed"]) == (
        metrics["skipped"], metrics["xfailed"], metrics["xpassed"])
    raised = validate_producer_policy.__globals__["WorkflowError"]  # robust to module re-imports
    for invalid in (-1, True, "1"):
        with pytest.raises(raised, match="expected_xfailed"):
            validate_producer_policy({**workflow["plan"], "criteria": [{**criterion, "expected_xfailed": invalid}]},
                                     producer.active_task_profile)


def test_measurements_require_complete_counts_and_stable_candidate(work):
    _, _, workflow = work
    candidate = workflow["candidate"]
    with pytest.raises(WorkflowError, match="complete exact counts"):
        collect_test_measurement(state=workflow, before=candidate, after=candidate,
                                 targets=["tests/test_constant.py"], environment_before=runtime_environment(),
                                 criterion_id="constant", result={"kind": "test_run", "metrics": {"exit_code": 0}})
    with pytest.raises(WorkflowError, match="changed across"):
        collect_test_measurement(state=workflow, before=candidate, after={**candidate, "identity": "other"},
                                 targets=["tests/test_constant.py"], environment_before=runtime_environment(),
                                 criterion_id="constant", result={})


def complete_producer(work):
    """Model trusted closure in collector unit tests; public tests run the real gate."""
    from odibi_anchor.codebase._task_authority import close_accepted_task
    from odibi_anchor.codebase._task_execution import persist_terminal_record
    from tests.codebase.test_task_execution import record

    db, producer, _ = work
    terminal = record(producer.task_window_id)
    terminal["identities"].update(project_id=producer.active_project, session_id=producer.session_id)
    terminal["learning_assessment"] = {"value": {"outcome": "nothing_reusable_learned"}}
    retained = persist_terminal_record(db, terminal)
    close_accepted_task(db, task_window_id=producer.task_window_id, terminal_status="completed")
    return retained


def retain_evidence(work, *, skipped=0, close=True, method="separate_session_enforced"):
    db, producer, workflow = work
    candidate = workflow["candidate"]
    measurement = collect_test_measurement(
        state=workflow, before=candidate, after=candidate, criterion_id="constant",
        targets=["tests/test_constant.py"], environment_before=runtime_environment(),
        result={"kind": "test_run", "metrics": {"passed": 2, "failed": 0, "errors": 0,
                                                 "skipped": skipped, "xfailed": 0, "xpassed": 0,
                                                 "exit_code": 0, "timed_out": False}},
    )
    transition_workflow(db, owner=workflow_owner(producer), workflow_id=workflow["workflow_id"],
                        expected_generation=2, request_id="measurement", operation="record_check", payload=measurement)
    review = collect_review(db, session_state=reviewer(work), workflow_id=workflow["workflow_id"], review=record_for(workflow))
    review["method"] = method  # a host-assigned reviewer records separate_session_enforced
    retained = transition_workflow(db, owner=workflow_owner(producer), workflow_id=workflow["workflow_id"],
                                   expected_generation=3, request_id="review", operation="record_review", payload=review)
    if close:
        complete_producer(work)
    return retained


def test_only_retained_fresh_evidence_qualifies_and_retry_is_idempotent(work):
    db, producer, workflow = work
    with pytest.raises(WorkflowError, match="no retained review"):
        qualify_recorded(db, session_state=producer, workflow_id=workflow["workflow_id"],
                          expected_generation=2, request_id="qualify")
    retain_evidence(work)
    first = qualify_recorded(db, session_state=producer, workflow_id=workflow["workflow_id"],
                              expected_generation=4, request_id="qualify")
    repeated = qualify_recorded(db, session_state=producer, workflow_id=workflow["workflow_id"],
                                 expected_generation=4, request_id="qualify")
    assert first == repeated
    assert first["progress"] == "qualified"
    assert first["completed"] is False
    assert first["qualification"]["review"]["method"] == "separate_session_enforced"


def test_retained_skips_block_qualification(work):
    from odibi_anchor.codebase._workflow import WorkflowError

    db, producer, workflow = work
    retained = retain_evidence(work, skipped=1)
    assert retained["measurements"]["constant"]["status"] == "failed"
    with pytest.raises(WorkflowError, match="required evidence is not satisfied"):
        qualify_recorded(db, session_state=producer, workflow_id=workflow["workflow_id"],
                          expected_generation=4, request_id="qualify")


def test_measurement_rejects_wrong_test_targets(work):
    _, _, workflow = work
    candidate = workflow["candidate"]
    with pytest.raises(WorkflowError, match="test targets differ"):
        collect_test_measurement(
            state=workflow, before=candidate, after=candidate, criterion_id="constant",
            targets=["tests/test_unrelated.py"], environment_before=runtime_environment(), result={},
        )


def test_measurement_rejects_environment_change(work):
    _, _, workflow = work
    candidate = workflow["candidate"]
    with pytest.raises(WorkflowError, match="environment changed"):
        collect_test_measurement(
            state=workflow, before=candidate, after=candidate, criterion_id="constant",
            targets=["tests/test_constant.py"], environment_before={"python": "other"}, result={},
        )


def test_qualification_rejects_environment_change(work, monkeypatch):
    from odibi_anchor._dispatcher import _workflow_evidence
    from odibi_anchor.codebase._workflow import WorkflowError

    db, producer, workflow = work
    retain_evidence(work)
    monkeypatch.setattr(_workflow_evidence, "runtime_environment", lambda name=None: {"python": "other"})
    with pytest.raises(WorkflowError, match="differs from retained measurement.*workflow_criterion") as refused:
        _workflow_evidence.qualify_recorded(db, session_state=producer, workflow_id=workflow["workflow_id"],
                                           expected_generation=4, request_id="qualify")
    assert refused.value.context["criteria"]


def test_new_implementation_clears_previous_measurements_and_review(work):
    db, producer, workflow = work
    retain_evidence(work, close=False)
    (Path(producer.target_root) / "source.py").write_text("VALUE = 9\n")
    candidate = collect_candidate(db, session_state=producer, workflow_id=workflow["workflow_id"])
    changed = transition_workflow(db, owner=workflow_owner(producer), workflow_id=workflow["workflow_id"],
                                  expected_generation=4, request_id="new-candidate", operation="implemented",
                                  payload={"candidate": candidate})
    assert changed["measurements"] == {}
    assert changed["review_result"] is None
    assert changed["candidate"]["identity"] != workflow["candidate"]["identity"]


@pytest.mark.parametrize("work", ["artifact_only"], indirect=True)
def test_managed_artifact_candidate_observes_bytes_and_rejects_links(work, tmp_path):
    db, producer, workflow = work
    assert workflow["candidate"]["kind"] == "managed_artifacts"
    artifact = Path(producer.artifact_root) / "notebooks/result.md"
    artifact.write_text("Result: 9\n")
    changed = collect_candidate(db, session_state=producer, workflow_id=workflow["workflow_id"])
    assert changed["identity"] != workflow["candidate"]["identity"]
    artifact.unlink()
    outside = tmp_path / "outside.md"
    outside.write_text("Not managed\n")
    artifact.symlink_to(outside)
    with pytest.raises(WorkflowError, match="managed regular artifacts"):
        collect_candidate(db, session_state=producer, workflow_id=workflow["workflow_id"])


@pytest.mark.parametrize("risk,traits", [("high", []), ("medium", []), ("low", ["destructive"])])
def test_plan_binding_cannot_downgrade_producer_risk(work, risk, traits):
    from odibi_anchor._dispatcher._workflow_runtime import bind_task_workflow
    from odibi_anchor.codebase._workflow import WorkflowError

    db, producer, workflow = work
    profile = normalize_task_profile(work_type="change", execution_mode="source_change", risk=risk, traits=traits)
    observer = fresh_state(producer, active_task_profile=profile)
    draft = create_workflow(db, owner=workflow_owner(producer), request_id="low-plan",
                            plan={**workflow["plan"], "risk": "low"})
    with pytest.raises(WorkflowError, match="accepted producer risk"):
        bind_task_workflow(db, session_state=observer, workflow_id=draft["workflow_id"])


def test_candidate_uses_immutable_producer_risk_not_mutable_runtime_profile(work):
    db, producer, workflow = work
    draft = create_workflow(db, owner=workflow_owner(producer), request_id="old-low-plan",
                            plan={**workflow["plan"], "risk": "low"})
    older = fresh_state(producer, task_window_id="ltw_older_policy", workflow_binding=None,
                        active_task_profile=producer.active_task_profile, bps_kernel=producer.bps_kernel,
                        task_repository_baseline=producer.task_repository_baseline)
    older.workflow_binding = bind_workflow(db, session_state=older, workflow_id=draft["workflow_id"])
    persist_accepted_task(db, session_state=older, task_stage={"trust_domain": "personal"}, task_result=result())
    older.active_task_profile = normalize_task_profile(legacy_mode="implementation", risk="low")
    with pytest.raises(WorkflowError, match="accepted producer risk"):
        collect_candidate(db, session_state=older, workflow_id=draft["workflow_id"])


@pytest.mark.parametrize("path,expected", [("../secret", "a" * 64), ("notebooks/result.md", "A" * 64),
                                           ("notebooks/result.md", "short"), ("notebooks/result.md", None)])
def test_artifact_policy_rejects_unplanned_paths_and_invalid_digests(work, path, expected):
    from odibi_anchor._dispatcher._workflow_evidence import validate_producer_policy
    from odibi_anchor.codebase._workflow import WorkflowError

    _, _, workflow = work
    profile = normalize_task_profile(legacy_mode="documentation", risk="low")
    plan = {**workflow["plan"], "risk": "low", "execution_mode": "artifact_only", "criteria": [
        {"id": "result", "expected": "Exact result", "method": "artifact_sha256", "expected_sha256": {path: expected}}]}
    with pytest.raises(WorkflowError, match="exact planned paths and SHA256"):
        validate_producer_policy(plan, profile)


def test_artifact_policy_cannot_omit_a_planned_file_or_accept_caller_pass(work):
    from odibi_anchor._dispatcher._workflow_evidence import validate_producer_policy
    from odibi_anchor.codebase._workflow import WorkflowError

    _, _, workflow = work
    profile = normalize_task_profile(legacy_mode="documentation", risk="low")
    plan = {**workflow["plan"], "risk": "low", "execution_mode": "artifact_only",
            "artifact_paths": ["notebooks/result.md", "notebooks/other.md"], "criteria": [
                {"id": "result", "expected": "Exact result", "method": "artifact_sha256",
                 "expected_sha256": {"notebooks/result.md": "a" * 64}}]}
    with pytest.raises(WorkflowError, match="cover all planned"):
        validate_producer_policy(plan, profile)
    plan["criteria"][0]["method"] = "caller_says_pass"
    with pytest.raises(WorkflowError, match="no supported trusted collector"):
        validate_producer_policy(plan, profile)


@pytest.mark.parametrize("closure", [None, "superseded", "failed", "blocked"])
def test_measurements_and_review_cannot_replace_completed_producer(work, closure):
    from odibi_anchor.codebase._task_authority import close_accepted_task

    db, producer, workflow = work
    before = retain_evidence(work, close=False)
    if closure:
        close_accepted_task(db, task_window_id=producer.task_window_id, terminal_status=closure)
    with pytest.raises(WorkflowError, match="completed gate-and-learning"):
        qualify_recorded(db, session_state=producer, workflow_id=workflow["workflow_id"],
                          expected_generation=4, request_id="no-closure")
    from odibi_anchor.codebase._workflow import read_workflow

    assert read_workflow(db, owner=workflow_owner(producer), workflow_id=workflow["workflow_id"]) == before


@pytest.mark.parametrize("table,column", [("terminal_task_records", "record_sha256"),
                                         ("accepted_task_events", "event_sha256")])
def test_corrupted_producer_closure_cannot_qualify(work, table, column):
    import sqlite3

    db, producer, workflow = work
    retain_evidence(work)
    with sqlite3.connect(db) as connection:
        name, sql = connection.execute(
            "SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name=? AND name LIKE '%no_update'",
            (table,),
        ).fetchone()
        connection.execute(f"DROP TRIGGER {name}")
        connection.execute(f"UPDATE {table} SET {column}=? WHERE task_window_id=?", ("0" * 64, producer.task_window_id))
        connection.execute(sql)
    with pytest.raises(RuntimeError, match=r"checksum|integrity"):
        qualify_recorded(db, session_state=producer, workflow_id=workflow["workflow_id"],
                          expected_generation=4, request_id="corrupt-closure")


@pytest.mark.parametrize("change", [None, "bytes", "stage", "untracked", "commit", "withdraw"])
def test_plan_admission_preserves_exact_adoption_not_later_drift(tmp_path, change):
    import subprocess

    from odibi_anchor._dispatcher._workflow_evidence import _accepted_task, collect_plan_baseline
    from odibi_anchor.codebase._adopted_dirty import withdraw_adoption
    from odibi_anchor.codebase._workflow import WorkflowError
    from tests.codebase.test_task_authority import _approved_dirty_task

    db, original, approval, prepared = _approved_dirty_task(tmp_path)
    producer = fresh_state(original, task_window_id="ltw_adopted",
                           active_task_profile=original.active_task_profile,
                           bps_kernel=original.bps_kernel, task_repository_baseline=prepared["baseline"])
    accepted = persist_accepted_task(
        db, session_state=producer, task_stage={"repository_scope": (), "trust_domain": "private"},
        task_result=result(), supersede_task_window_id="ltw_durable", prepared_adoption=prepared,
    )
    target = Path(producer.target_root)
    if change == "bytes":
        (target / "source.py").write_text("VALUE = 3\n")
    elif change == "untracked":
        (target / "other.py").write_text("VALUE = 4\n")
    elif change in {"stage", "commit"}:
        subprocess.run(["git", "add", "source.py"], cwd=target, check=True, capture_output=True)
        if change == "commit":
            subprocess.run(["git", "commit", "-m", "changed since approval"], cwd=target,
                           check=True, capture_output=True)
    elif change == "withdraw":
        withdraw_adoption(db, adoption_id=accepted["adoption"]["adoption_id"],
                          reason="Owner withdrew authority", actor_ref="owner-1")
    record = _accepted_task(db, producer, producer.task_window_id)
    if change:
        with pytest.raises(WorkflowError, match="before plan acceptance"):
            collect_plan_baseline(db, session_state=producer, record=record)
    else:
        observed = collect_plan_baseline(db, session_state=producer, record=record)
        assert observed["accepted_task_record"] == record["record_id"]
        observation = observed["source_observation"]
        assert observation["basis"] == "adopted_pre_plan_source"
        assert observation["approval_id"] == approval["approval_id"]
        assert observation["repository"]["changed_paths"] == ["source.py"]
        assert observation["repository"]["worktree_fingerprint"] == prepared["subject"]["repository"]["worktree_fingerprint"]
