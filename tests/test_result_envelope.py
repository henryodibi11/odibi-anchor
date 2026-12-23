"""Result envelope contract and dispatch-table ratchet.

The ratchet boots a real dispatcher and calls every built-in action. Each call must
return a dict with an ``envelope`` (or raise an exception carrying ``.envelope``) whose
``outcome`` is one of the four allowed values. Every mutating invocation must report
``effects`` and ``retry_safety``. ``ENVELOPE_EXEMPT`` lists actions that return a
non-dict value and therefore cannot carry the additive key; it may only shrink.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from odibi_anchor._dispatcher import _envelope
from odibi_anchor._recovery import attach_recovery, dispatcher_operation

OUTCOMES = {"succeeded", "succeeded_with_warnings", "blocked", "failed"}

# Actions whose result is not a dict. Shrink only: an exempt action that starts
# returning a dict fails the ratchet until it is removed from this mapping.
ENVELOPE_EXEMPT = {
    "export_md": "returns markdown text",
    "help": "returns help text",
    "session_log": "returns a list of log entries",
}


def _target(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    subprocess.run(["git", "init", "-q", str(target)], check=True)
    (target / "module.py").write_text("VALUE = 1\n")
    subprocess.run(["git", "-C", str(target), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(target), "-c", "user.email=t@example.invalid", "-c", "user.name=t",
         "commit", "-qm", "init"],
        check=True,
    )
    return target


@pytest.fixture
def launched(tmp_path, monkeypatch, capsys):
    from odibi_anchor.startup import launch, register_project

    for name in ("ANCHOR_HOME", "ANCHOR_PROJECT_ID", "ANCHOR_PROJECT_ROOT"):
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / "home"
    target = _target(tmp_path)
    register_project(anchor_home=home, project_id="alpha", project_root=target)
    anchor = launch(anchor_home=home, project_id="alpha", project_root=target)
    boot_output = capsys.readouterr()
    return SimpleNamespace(anchor=anchor, home=home, target=target, boot_output=boot_output)


def _envelope_of(anchor, action, *args, **kwargs):
    try:
        result = anchor(action, *args, **kwargs)
    except Exception as exc:  # the ratchet inspects every failure's envelope
        return "raised", getattr(exc, "envelope", None)
    if isinstance(result, dict):
        return "dict", result.get(_envelope.ENVELOPE_KEY)
    return type(result).__name__, None


# ── Unit contract ────────────────────────────────────────────────────────────


def test_failure_envelope_maps_attach_recovery_fields():
    exc = attach_recovery(
        ValueError("descriptor changed"),
        error_code="project_descriptor_changed",
        context={"project_id": "alpha"},
        next_operations=[dispatcher_operation(
            "project", "status", reason="refresh", requires_owner=True, retry_safety="state_checked",
        )],
    )

    envelope = _envelope.build_failure_envelope("project", exc, args=("use",), effects=("artifact_write",))

    assert envelope["outcome"] == "blocked"  # owner decision required
    assert envelope["error"] == {
        "type": "ValueError", "error_code": "project_descriptor_changed", "message": "descriptor changed",
    }
    assert envelope["next_operation"] == {
        "copy_ready": "anchor('project', 'status')", "requires_owner": True,
        "retry_safety": "state_checked", "reason": "refresh",
    }
    assert envelope["effects"]["changed"] is None
    assert envelope["effects"]["verified_readback"] is False
    assert envelope["retry_safety"] == "not_idempotent"


def test_legacy_blocked_message_yields_the_recovery_call_not_the_refused_call():
    exc = RuntimeError(
        'BLOCKED: anchor("touched") on .py files requires known-bad check first. '
        'Run anchor("known_bad", changed_files=["a.py"])\nCheck first.'
    )

    envelope = _envelope.build_failure_envelope("touched", exc, effects=("artifact_write",))

    assert envelope["outcome"] == "blocked"
    assert envelope["next_operation"]["copy_ready"] == 'anchor("known_bad", changed_files=["a.py"])'
    assert envelope["next_operation"]["retry_safety"] == "read_only"

    template = RuntimeError(
        'BLOCKED: Mode "implementation" requires skills not yet loaded: writing-specs.\n'
        'Load the skills, then register: anchor("skill_loaded", "writing-specs")\n'
        'Call anchor("skill_loaded", "<name>") for each to receive its complete guidance.'
    )
    exact = _envelope.build_failure_envelope("workflow", template)
    assert exact["next_operation"]["copy_ready"] == 'anchor("skill_loaded", "writing-specs")'


def test_dict_outcomes_are_exclusive_and_warnings_are_explicit():
    blocked = _envelope.build_envelope("gate", {"passed": False, "status": "blocked"})
    failed = _envelope.build_envelope("gate", {"passed": False})
    gap = _envelope.build_envelope(
        "task", {"readiness": {"status": "needs_clarification", "score": 55,
                               "missing_details": ["Constraints are missing."]}},
    )
    degraded = _envelope.build_envelope(
        "status", {"kind": "session_status"},
        degraded=[{"component": "boot_frame_init", "reason": "unavailable"}],
    )

    assert (blocked["outcome"], failed["outcome"]) == ("blocked", "failed")
    assert gap["outcome"] == "succeeded_with_warnings"
    assert gap["warnings"][0]["code"] == "readiness_gap"
    assert degraded["outcome"] == "succeeded_with_warnings"
    assert degraded["warnings"] == [{
        "code": "degraded", "component": "boot_frame_init", "message": "unavailable",
        "fallback_used": True,
    }]


def test_mutating_success_without_a_readback_probe_is_not_verified():
    envelope = _envelope.build_envelope("save", {"kind": "save"}, effects=("artifact_write",))

    assert envelope["effects"]["changed"] is True
    assert envelope["effects"]["verified_readback"] is False
    assert envelope["undo"]["status"] == "irreversible"


def test_compact_task_projection_meets_budget_and_keeps_decision_fields():
    selections = [
        {"selection_id": f"sel_{index}", "memory_id": f"mem_{index}", "summary": "s" * 400,
         "provenance": {"source": "x"}, "content": "c" * 4000}
        for index in range(5)
    ]
    full = {
        "kind": "task_execution_context", "status": "ready", "task_window_id": "ltw_1",
        "readiness": {"status": "ready", "score": 90, "missing_details": ["m"] * 9},
        "memory_context": {"selection_count": 5, "selections": selections},
        "plan": ["p" * 2000] * 20, "handoff": {"prompt_brief": "h" * 20000},
        "agent_context": {"next_operation": {"action": "preflight", "copy_ready": 'anchor("preflight")'}},
        "envelope": {"outcome": "succeeded"},
    }

    compact = _envelope.compact_task_result(full)

    assert _envelope._estimate_tokens(compact) <= _envelope.COMPACT_TASK_TOKEN_BUDGET
    assert compact["envelope"] == full["envelope"]
    assert compact["task_window_id"] == "ltw_1"
    assert [item["selection_id"] for item in compact["memory_context"]["selections"]] == [
        f"sel_{index}" for index in range(5)
    ]
    assert {"plan", "handoff"} <= set(compact["transport"]["omitted_sections"])


def test_obligation_required_now_and_pending_is_counted_once():
    protocol = {
        "phase": "learning",
        "required_now": [{"id": "learning_closure", "satisfy_with": {"route": "learning.assess"}}],
        "verification_obligations": [
            {"id": "learning_closure", "status": "pending"},
            {"id": "test", "status": "pending"},
        ],
    }

    envelope = _envelope.build_envelope("gate", {"passed": True, "operating_protocol": protocol})

    assert envelope["obligations"] == [
        {"id": "learning_closure", "status": "required", "route": "learning.assess"},
        {"id": "test", "status": "pending", "route": None},
    ]
    assert envelope["state"]["open_obligations"] == 2


def test_compact_task_keeps_bound_workflow_identity_and_source_status():
    full = {
        "kind": "task_execution_context", "task_window_id": "ltw_1",
        "workflow": {"kind": "workflow_packet", "authority": "projection", "state": {
            "workflow_id": "wf_1", "phase": "implement_and_qualify", "progress": "planned",
            "generation": 3, "status": "active", "plan": {"scope": ["x"] * 50},
        }},
        "source_authority": {"status": "available_local_git", "reason": "baseline captured",
                             "capabilities": {"a": "available"}, "guidance": "g" * 500},
    }

    compact = _envelope.compact_task_result(full)

    assert compact["workflow"] == {
        "workflow_id": "wf_1", "status": "active", "phase": "implement_and_qualify",
        "progress": "planned", "generation": 3,
    }
    assert compact["source_authority"] == {"status": "available_local_git", "reason": "baseline captured"}


def test_read_only_readiness_is_ready_once_the_task_is_acceptable():
    from odibi_anchor.planning._task_builders import _build_readiness

    readiness = _build_readiness(
        goal="Explain the module.", desired_outcome=None, background=None, current_state=None,
        trigger=None, constraints=[], in_scope=[], out_of_scope=[], artifacts=[], inputs=[],
        dependencies=[], acceptance_criteria=["Explain."], risks=[], stop_conditions=[],
        deliverables=[], expected_output_format=None, requester=None, executor=None,
        evidence=[], evidence_gaps=[], known_facts=None, mode="analysis",
    )

    assert readiness["score"] == 50  # accepted: post-dispatch minimum is 40
    assert readiness["status"] == "ready"
    assert readiness["missing_details"]  # gaps remain advisory


# ── Real dispatcher ──────────────────────────────────────────────────────────


def test_bootstrap_banner_goes_to_stderr_not_stdout(launched):
    assert "[Anchor]" not in launched.boot_output.out
    assert "[Anchor] Ready" in launched.boot_output.err


def test_new_session_reports_what_it_did(launched):
    anchor = launched.anchor
    anchor("orient")
    before = anchor("status")["runtime"]["session_id"]

    result = anchor("new_session", name="envelope_session")

    after = anchor("status")["runtime"]["session_id"]
    assert result["status"] == "configured"
    assert result["session_id"] == after != before
    assert result["reset"]["files_changed_cleared"] is True
    effects = result["envelope"]["effects"]
    assert effects["verified_readback"] is True
    assert effects["readback"]["method"] == "runtime_session_state"
    assert "session_file_ledger" in effects["invalidated"]


def test_every_dispatch_table_action_returns_an_envelope(launched):
    from odibi_anchor._dispatcher._effects import (
        BUILTIN_ACTION_NAMES,
        build_static_action_contracts,
        resolve_invocation,
    )

    anchor = launched.anchor
    contracts = build_static_action_contracts(anchor_home=launched.home)
    anchor("orient")
    anchor("new_session", name="ratchet")
    accepted = anchor(
        "task", "Inspect the module.", goal="Explain module.py.", mode="analysis",
        acceptance_criteria=["Explain."],
    )
    assert accepted["envelope"]["outcome"] == "succeeded"
    assert accepted["envelope"]["effects"]["verified_readback"] is True

    covered, non_dict, problems = set(), set(), []
    for action in sorted(BUILTIN_ACTION_NAMES - {"task", "new_session"}):
        shape, envelope = _envelope_of(anchor, action)
        if shape not in {"dict", "raised"}:
            non_dict.add(action)
            continue
        if not isinstance(envelope, dict) or envelope.get("outcome") not in OUTCOMES:
            problems.append(f"{action}: missing or invalid envelope ({shape})")
            continue
        resolution = resolve_invocation(contracts[action], (), {})
        if _envelope.is_mutating(resolution.effects) and (
            not isinstance(envelope.get("effects"), dict) or not envelope.get("retry_safety")
        ):
            problems.append(f"{action}: mutating invocation without effects/retry_safety")
        if envelope["schema"] != _envelope.ENVELOPE_SCHEMA or envelope["version"] != 1:
            problems.append(f"{action}: wrong schema")
        covered.add(action)

    assert problems == []
    assert non_dict == set(ENVELOPE_EXEMPT), "update ENVELOPE_EXEMPT (it may only shrink)"
    total = len(BUILTIN_ACTION_NAMES)
    coverage = (len(covered) + 2) / total  # + task and new_session asserted above
    assert coverage == (total - len(ENVELOPE_EXEMPT)) / total


def test_in_process_compact_task_is_budgeted(launched):
    anchor = launched.anchor
    anchor("orient")
    anchor("new_session", name="compact")
    compact = anchor(
        "task", "Inspect the module.", goal="Explain module.py.", mode="analysis",
        acceptance_criteria=["Explain."], response_detail="compact",
    )

    assert _envelope._estimate_tokens(compact) <= _envelope.COMPACT_TASK_TOKEN_BUDGET
    assert compact["transport"]["response_detail"] == "compact"
    assert compact["envelope"]["outcome"] == "succeeded"
    assert compact["readiness"]["status"] == "ready"
    assert len(json.dumps(compact)) < 8000

    with pytest.raises(ValueError, match="response_detail"):
        anchor("status", response_detail="verbose")


@pytest.fixture
def planning(launched, monkeypatch, tmp_path):
    """A real planning task with a durable snapshot root and one linked plan item."""
    from odibi_anchor.bootstrap import init_host

    monkeypatch.setenv("ANCHOR_HOME", str(launched.home))
    monkeypatch.setenv("ANCHOR_TRUST_DOMAIN", "work")
    anchor, _, _, host = init_host(project="alpha", root=str(launched.target), output_format="dict")
    import odibi_anchor._dispatcher._boot as boot

    durable = tmp_path / "durable"
    durable.mkdir()
    for key, value in {"durable_root": str(durable), "authority_id": "review-receipts",
                       "trust_domain": "work"}.items():
        monkeypatch.setitem(boot._ENV, key, value)
    anchor("orient")
    anchor("new_session", name="review_receipts")
    anchor("task", "Plan two items.", goal="Record plan reviews.", mode="planning",
           in_scope=["synthetic plan items"], acceptance_criteria=["Reviews are recorded."])
    anchor("spec", "create", "DESIGN", content="# Design\n\n## Success Criteria\n- [ ] Exact reviews\n")
    items = [anchor("work_item", "create", title=f"Item {n}", outcome="Exact receipts", specification="DESIGN",
                    output_format="dict") for n in range(2)]
    host.issue(role="reviewer", principal="fixture-reviewer")
    return SimpleNamespace(anchor=anchor, items=items, durable=durable)


def _review_values(anchor, item, angle, **extra):
    subject = anchor("work_item", "review_subject", item["work_item_id"], output_format="dict")["subject"]
    return {"angle": angle, "verdict": "changes_requested", "reviewer_ref": "fixture-reviewer",
            "findings": [{"summary": f"{angle} gap", "status": "open", "severity": "blocking"}],
            "expected_fingerprint": item["fingerprint"], "subject_type": "plan", "expected_subject": subject,
            "write_version": 2, "output_format": "dict", **extra}


def test_compact_review_receipt_matches_the_saved_review_and_keeps_safety_fields(planning):
    anchor, item = planning.anchor, planning.items[0]
    item_id = item["work_item_id"]
    full = anchor("work_item", "review", item_id, **_review_values(anchor, item, "workplan"))
    receipt = anchor("work_item", "review", item_id,
                     **_review_values(anchor, item, "adversarial", response_detail="compact"))
    shown = anchor("work_item", "show", item_id, output_format="dict")

    # The default stays the complete context; compact is opt-in.
    assert full["kind"] == "work_item_context" and len(full["reviews"]) == 1 and "durable_state" in full
    assert receipt["kind"] == "work_item_review_receipt"
    assert receipt["receipt_schema"] == _envelope.REVIEW_RECEIPT_SCHEMA
    # Every review stays saved; the receipt's review is exactly the saved one.
    saved = {r["review_id"]: {k: v for k, v in r.items() if k not in {"stale", "binding_assurance"}}
             for r in shown["reviews"]}
    assert list(saved) == [full["review_id"], receipt["review_id"]]
    assert receipt["review"] == saved[receipt["review_id"]]
    assert receipt["review"]["findings"] == [{"summary": "adversarial gap", "status": "open", "severity": "blocking"}]
    assert (receipt["work_item_id"], receipt["fingerprint"], receipt["artifact_path"]) == (
        item_id, shown["fingerprint"], shown["artifact_path"])
    assert receipt["content_sha256"] == shown["content_sha256"] and receipt["write_performed"] is True
    assert receipt["review_summary"]["total"] == 2 and receipt["review_summary"]["stale"] == 0
    # Envelope, obligations and recovery stay whole; bulky repeated sections are named.
    assert receipt["envelope"]["outcome"] == "succeeded"
    assert receipt["envelope"]["retry_safety"] == "not_idempotent"
    assert "obligations" in receipt["envelope"]
    assert {"reviews", "approval_projection", "plan_approvals"} <= set(receipt["transport"]["omitted_sections"])
    assert item_id in receipt["transport"]["full_context"]
    assert receipt["operating_protocol"]["task_closure"]["remaining"]
    # The durable snapshot was written in full; the receipt names its exact manifest.
    manifest = Path(receipt["transport"]["durable_manifest"])
    assert manifest.is_file()
    assert json.loads(manifest.read_bytes())["manifest_sha256"] == receipt["durable_state"]["manifest"]["manifest_sha256"]
    assert receipt["durable_state"]["next_operation"]["operation"] == "restore_latest"
    # Receipts do not repeat the growing review history.
    later = anchor("work_item", "review", item_id,
                   **_review_values(anchor, item, "conventions", response_detail="compact"))
    assert len(json.dumps(later)) - len(json.dumps(receipt)) < 300
    assert len(json.dumps(later)) < len(json.dumps(full))


def test_compact_review_keeps_warnings_and_never_records_stale_or_foreign_subjects(planning):
    anchor, item, other = planning.anchor, planning.items[0], planning.items[1]
    item_id = item["work_item_id"]
    legacy = anchor("work_item", "review", item_id,
                    **{**_review_values(anchor, item, "workplan", response_detail="compact"), "write_version": 1})
    assert legacy["kind"] == "work_item_review_receipt"
    assert any("Legacy" in warning for warning in legacy["warnings"])
    path = Path(legacy["artifact_path"])
    before = path.read_bytes()
    foreign = _review_values(anchor, other, "conventions", response_detail="compact")
    with pytest.raises(ValueError, match="stale or foreign"):
        anchor("work_item", "review", item_id, **{**foreign, "expected_fingerprint": item["fingerprint"]})
    stale = _review_values(anchor, item, "conventions", response_detail="compact")
    anchor("work_item", "update", item_id, scope="Changed scope", write_version=2,
           expected_sha256=anchor("work_item", "show", item_id, output_format="dict")["content_sha256"])
    with pytest.raises(ValueError, match="fingerprint"):
        anchor("work_item", "review", item_id, **stale)
    reviews = anchor("work_item", "show", item_id, output_format="dict")["reviews"]
    assert [r["angle"] for r in reviews] == ["workplan"] and reviews[0]["stale"]
    assert path.read_bytes() != before  # only the owner-visible update wrote
    # Reads are not receipts: show keeps its complete context under compact detail.
    shown = anchor("work_item", "show", item_id, output_format="dict", response_detail="compact")
    assert shown["kind"] == "work_item_context" and shown["reviews"]


def test_lost_compact_receipt_is_recovered_by_reading_back_not_by_replaying(planning):
    anchor, item = planning.anchor, planning.items[0]
    item_id = item["work_item_id"]
    values = _review_values(anchor, item, "problem", response_detail="compact")
    anchor("work_item", "review", item_id, **values)  # the acknowledgement is lost
    shown = anchor("work_item", "show", item_id, output_format="dict")
    recovered = [r for r in shown["reviews"] if r["reviewer_ref"] == values["reviewer_ref"]
                 and r["subject"]["binding_sha256"] == values["expected_subject"]["binding_sha256"]]
    assert len(recovered) == 1 and recovered[0]["findings"] == values["findings"] and not recovered[0]["stale"]
    # Replaying with the original subject is refused because the saved bytes changed.
    with pytest.raises(ValueError, match=r"stale|changed"):
        anchor("work_item", "review", item_id, **{**values, "expected_sha256": values["expected_subject"]["content_sha256"]})
    assert len(anchor("work_item", "show", item_id, output_format="dict")["reviews"]) == 1


def _batch_entry(anchor, item, angle, **extra):
    values = _review_values(anchor, item, angle, **extra)
    for key in ("write_version", "output_format"):
        values.pop(key)
    return {"work_item_id": item["work_item_id"], **values}


def _saved_reviews(anchor, item):
    return anchor("work_item", "show", item["work_item_id"], output_format="dict")["reviews"]


ANGLES = ("workplan", "adversarial", "conventions", "problem")


def test_review_batch_records_every_bound_review_once_and_retry_never_duplicates(planning):
    anchor, items = planning.anchor, planning.items
    entries = [_batch_entry(anchor, item, angle) for item in items for angle in ANGLES]
    receipt = anchor("work_item", "review_batch", reviews=entries, write_version=2, output_format="dict",
                     response_detail="compact")
    assert receipt["kind"] == "work_item_review_batch_receipt" and receipt["status"] == "recorded"
    assert receipt["atomicity"] == "per_item" and receipt["write_performed"] is True
    assert [r["outcome"] for r in receipt["results"]] == ["recorded"] * 8
    assert receipt["envelope"]["outcome"] == "succeeded"
    for item in items:
        saved = _saved_reviews(anchor, item)
        assert [(r["angle"], r["reviewer_ref"], r["findings"]) for r in saved] == [
            (e["angle"], e["reviewer_ref"], e["findings"]) for e in entries if e["work_item_id"] == item["work_item_id"]]
        assert not any(r["stale"] for r in saved)
        by_id = {r["review_id"]: r for r in saved}
        for row in receipt["results"]:
            if row["work_item_id"] == item["work_item_id"]:
                assert row["review"]["subject"] == by_id[row["review_id"]]["subject"]
    # One durable snapshot covers the batch; the compact receipt names it.
    manifest = Path(receipt["transport"]["durable_manifest"])
    assert json.loads(manifest.read_bytes())["manifest_sha256"] == receipt["durable_state"]["manifest"]["manifest_sha256"]
    # A lost acknowledgement is safe to retry: nothing is written twice.
    bytes_before = [Path(i["artifact_path"]).read_bytes() for i in receipt["items"]]
    again = anchor("work_item", "review_batch", reviews=entries, write_version=2, output_format="dict")
    assert [r["outcome"] for r in again["results"]] == ["already_recorded"] * 8
    assert [r["review_id"] for r in again["results"]] == [r["review_id"] for r in receipt["results"]]
    assert again["write_performed"] is False
    assert [Path(i["artifact_path"]).read_bytes() for i in receipt["items"]] == bytes_before


def test_review_batch_refuses_everything_for_one_stale_foreign_or_duplicate_entry(planning):
    anchor, (item, other) = planning.anchor, planning.items
    paths = [Path(anchor("work_item", "show", i["work_item_id"], output_format="dict")["artifact_path"])
             for i in (item, other)]
    good = [_batch_entry(anchor, item, "workplan"), _batch_entry(anchor, other, "workplan")]
    foreign = {**_batch_entry(anchor, other, "adversarial"), "work_item_id": item["work_item_id"],
               "expected_fingerprint": item["fingerprint"]}
    stale = {**_batch_entry(anchor, other, "conventions"), "expected_fingerprint": "sha256:" + "0" * 64}
    before = [p.read_bytes() for p in paths]
    for bad, message in ((foreign, "stale or foreign"), (stale, "fingerprint"),
                         (dict(good[0]), "duplicates"), ({**good[0], "angle": "problem", "extra": 1}, "unknown")):
        with pytest.raises(ValueError, match="nothing was written") as raised:
            anchor("work_item", "review_batch", reviews=[*good, bad], write_version=2, output_format="dict")
        assert message in str(raised.value)
        assert [p.read_bytes() for p in paths] == before
    for bad_call in ({"write_version": 1}, {"write_version": 2, "expected_sha256": "x"}):
        with pytest.raises(ValueError, match="write_version=2"):
            anchor("work_item", "review_batch", reviews=good, output_format="dict", **bad_call)
    assert [p.read_bytes() for p in paths] == before


def test_review_batch_reports_per_item_outcomes_when_a_concurrent_change_stops_it(planning, monkeypatch):
    import odibi_anchor._dispatcher._work_item as work_item

    anchor, (item, other) = planning.anchor, planning.items
    entries = [_batch_entry(anchor, i, angle) for i in (item, other) for angle in ("workplan", "problem")]
    real_write = work_item._write
    calls = []

    def racing_write(path, candidate, *, expected_sha256):
        calls.append(path)
        if len(calls) == 2:  # another writer changes the second item between validation and write
            text = path.read_text(encoding="utf-8")
            path.write_text(text + "\n", encoding="utf-8")
        return real_write(path, candidate, expected_sha256=expected_sha256)

    monkeypatch.setattr(work_item, "_write", racing_write)
    receipt = anchor("work_item", "review_batch", reviews=entries, write_version=2, output_format="dict")
    monkeypatch.setattr(work_item, "_write", real_write)
    assert receipt["status"] == "partial" and receipt["warnings"]
    outcomes = {(r["work_item_id"], r["outcome"]) for r in receipt["results"]}
    assert outcomes == {(item["work_item_id"], "recorded"), (other["work_item_id"], "not_written")}
    assert all("review_id" not in r for r in receipt["results"] if r["outcome"] == "not_written")
    assert [r["angle"] for r in _saved_reviews(anchor, item)] == ["workplan", "problem"]
    assert _saved_reviews(anchor, other) == []
    assert [i["written"] for i in receipt["items"]] == [True, False]
    shown = anchor("work_item", "show", item["work_item_id"], output_format="dict")
    observed = receipt["items"][0]
    assert {k: observed[k] for k in ("project_id", "artifact_id", "artifact_path", "content_sha256", "fingerprint")} == {
        k: shown[k] for k in ("project_id", "artifact_id", "artifact_path", "content_sha256", "fingerprint")}
