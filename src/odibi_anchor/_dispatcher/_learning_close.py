"""Compose existing public lifecycle actions; only assessment can complete the task."""

from __future__ import annotations

import hashlib
import json

from odibi_anchor._dispatcher._operating_protocol import latest_delivery_gate_passed
from odibi_anchor._recovery import attach_recovery, dispatcher_operation
from odibi_anchor.codebase.structured_learning_context import _assessment_fields, _capture_fields


def _prepare(state, assessment):
    problems = []
    capture = None
    if "lesson" in assessment:
        lesson = assessment.pop("lesson")
        assessment.setdefault("outcome", "observations_recorded")
        capture = dict(lesson) if isinstance(lesson, dict) else {"summary": lesson}
        capture.setdefault("observation_type", "reusable_practice")
        summary = capture.get("summary")
        if isinstance(summary, str):
            digest = hashlib.sha256(summary.strip().encode()).hexdigest()
            capture.setdefault("signal_key", "lesson:" + digest[:24])
        refs = ["session:" + state.session_id.replace("-", ""), state.task_window_id]
        workflow = (state.workflow_binding or {}).get("workflow_id")
        if workflow:
            refs.append("workflow:" + workflow)
        evidence = capture.get("evidence", [])
        if isinstance(evidence, list):
            capture["evidence"] = evidence + [{"reference_type": "session", "reference": ref} for ref in refs]
        try:
            _capture_fields(capture)
        except ValueError as exc:
            problems.extend({**row, "field": "lesson." + row["field"]} for row in exc.context["problems"])
    try:
        _assessment_fields(assessment, capturing=capture is not None)
    except ValueError as exc:
        problems.extend(exc.context["problems"])
    if problems:
        raise attach_recovery(
            ValueError("Invalid learning close: " + "; ".join(f"{p['field']}: {p['fix']}" for p in problems)),
            error_code="learning_close_invalid", context={"problems": problems},
            next_operations=[dispatcher_operation("help", "learning", reason="correct all listed fields before retry")],
        )
    return capture


def close_task(anchor, state, timings, files_changed, path=None, /, *, output_format="dict", not_consulted=False,
               memory_feedback=None, run_checks=False, review=None, **assessment):
    if output_format not in ("dict", "json") or type(not_consulted) is not bool:
        raise ValueError("close requires a supported output_format and a boolean not_consulted")
    if not state.task_window_id or not state.active_task_profile or state.terminal_status:
        raise RuntimeError("BLOCKED: close requires an open accepted task; inspect anchor('status')")
    capture = _prepare(state, assessment)
    feedback = []
    if memory_feedback is not None:
        from odibi_anchor._dispatcher._memory_actions import FEEDBACK_FIELDS

        if not isinstance(memory_feedback, list):
            raise ValueError("memory_feedback must be a list of memory commands")
        for index, item in enumerate(memory_feedback):
            fields = dict(item) if isinstance(item, dict) else {}
            command = fields.pop("command", None)
            if not isinstance(command, str) or command not in FEEDBACK_FIELDS:
                raise ValueError(f"memory_feedback[{index}].command must be disposition or evaluate")
            if not fields.keys() <= FEEDBACK_FIELDS[command]:
                raise ValueError(f"memory_feedback[{index}] contains unsupported {command} fields")
            feedback.append((command, fields))
    if type(run_checks) is not bool or (review is not None and not run_checks):
        raise ValueError("review requires run_checks=True")
    if run_checks:
        from odibi_anchor.planning.presets import check_inline
        check_inline(anchor, path, state, review, timings[state.task_verification_epoch or 0:])
    epoch = state.task_verification_epoch
    warnings = []
    if state.active_task_profile.execution_mode == "read_only":
        if files_changed:
            raise RuntimeError("BLOCKED: read-only task has recorded changes; use learning safe_stop")
        gate_status = "not_required"
    elif latest_delivery_gate_passed(timings, epoch=epoch):
        gate_status = "already_passed"
    else:
        gate = anchor("gate", output_format="dict")
        if not latest_delivery_gate_passed(timings, epoch=epoch):
            raise attach_recovery(
                RuntimeError("BLOCKED: gate failed; resolve its findings before retrying learning close."),
                error_code="learning_close_gate_failed",
                context={"gate": gate.get("metrics"), "findings": gate.get("findings", [])},
                next_operations=[dispatcher_operation("status", reason="inspect remaining gate obligations")],
            )
        warnings.extend(gate["envelope"]["warnings"])
        gate_status = "passed"
    for command, fields in feedback:
        anchor("memory", command, **fields, output_format="dict")
    if not_consulted:
        anchor("memory", "disposition", disposition="not_consulted", all_pending=True,
               reason={"basis": "Caller confirmed pending selections were not consulted."}, output_format="dict")
    if capture is not None:
        observation = anchor("learning", "capture", **capture, output_format="dict")
        assessment["observation_ids"] = [observation["observation_id"]]
    result = anchor("learning", "assess", **assessment, output_format="dict")
    result["gate_status"] = gate_status
    if run_checks:
        result["workflow"] = anchor("workflow", "status", output_format="dict")
    if warnings:
        result.setdefault("warnings", []).extend(warnings)
    if capture is not None:
        result["observation_id"] = observation["observation_id"]
    if result.get("accepted_task_closure", {}).get("status") != "closed":
        raise RuntimeError("BLOCKED: assessment returned without task closure; inspect anchor('status')")
    return json.dumps(result) if output_format == "json" else result
