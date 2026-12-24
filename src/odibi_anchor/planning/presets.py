"""The agent-facing choices compile to existing task profiles and workflow authority."""

from __future__ import annotations

from pathlib import Path, PureWindowsPath

PRESETS = {
    "investigate": ("analysis", "Question, sources examined and conclusion"),
    "quick_change": ("implementation", "Exact local files, measured checks and candidate review"),
    "change": ("implementation", "Accepted plan, measured criteria and candidate review"),
    "data_change": ("data", "Bounded data, before and after evidence and rollback instructions"),
    "problem_solving": ("planning", "Seven-step Problem Record linked to the work"),
}


def describe(name):
    if not isinstance(name, str) or name not in PRESETS:
        raise ValueError("Choose preset: " + ", ".join(PRESETS))
    return {"preset": name, "evidence": PRESETS[name][1], "workflow": {
        "quick_change": "inline", "change": "required", "data_change": "required",
        "problem_solving": "required for implementation", "investigate": "read only",
    }[name]}


def task_options(options):
    values = dict(options)
    name = values["preset"]
    describe(name)
    if "mode" in values or "work_type" in values:
        raise ValueError("preset determines mode and work_type; do not combine them")
    execution = values.get("execution_mode")
    allowed = {
        "investigate": ("read_only",), "quick_change": ("source_change",),
        "change": ("source_change", "artifact_only"), "data_change": ("data_change",),
        "problem_solving": ("artifact_only", "source_change", "data_change", "read_only"),
    }[name]
    if execution is not None and execution not in allowed:
        raise ValueError(f"{name} requires execution_mode in {allowed}")
    values["mode"] = PRESETS[name][0]
    if name != "quick_change" and ("files" in values or "checks" in values):
        raise ValueError("files and checks belong to quick_change only")
    if name == "investigate" and values.get("workflow_id"):
        values["mode"] = "review"
    if name == "problem_solving":
        if values.get("rigor", "full") != "full":
            raise ValueError("problem_solving requires full rigor")
        values["rigor"] = "full"
        if not values.get("problem") and values.get("create_problem") is not True:
            raise ValueError("Link problem= or explicitly request create_problem=True")
        if execution in ("source_change", "data_change", "read_only"):
            values["mode"] = {"source_change": "implementation", "data_change": "data",
                              "read_only": "analysis"}[execution]
    if name == "change" and execution == "artifact_only":
        values["mode"] = "documentation"
    if name in ("change", "data_change") or execution == "data_change":
        if not values.get("workflow_id"):
            raise ValueError(f"{name} requires workflow_id; draft the plan with preset='investigate' first")
    if name == "quick_change":
        from odibi_anchor._dispatcher._workflow_evidence import _paths

        if any(k in values for k in ("workflow_id", "adoption_approval_id", "repository_scope")):
            raise ValueError("quick_change creates its own local workflow; use change for an existing plan")
        if values.get("risk", "low") != "low" or values.get("rigor", "direct") != "direct" or values.get("priority") == "critical":
            raise ValueError("quick_change is low risk and direct only; use change")
        files = _paths({"source_paths": values.get("files")}, "source_paths")
        if any(PureWindowsPath(f).drive or ":" in f or ".git" in f.lower().split("/") for f in files):
            raise ValueError("quick_change requires repository-relative files")
        checks = values.get("checks")
        if not isinstance(checks, list) or not checks or any(
            not isinstance(c, dict) or c.get("method") not in ("command", "pytest")
            or not isinstance(c.get("expected"), str) or not c["expected"].strip() for c in checks
        ):
            raise ValueError("quick_change needs checks with id, expected and method command or pytest")
        values.update(risk="low", rigor="direct")
        values.setdefault("constraints", ["Only declared files on the current local branch"])
        values.setdefault("in_scope", files)
        values.setdefault("deliverables", files)
        values.setdefault("acceptance_criteria", [c["expected"] for c in checks])
    return values


def inline_workflow(path, session_state, stage, baseline):
    from copy import copy

    from odibi_anchor._dispatcher._workflow_admission import workflow_owner
    from odibi_anchor._dispatcher._workflow_delivery import DESTINATION_KEYS
    from odibi_anchor._dispatcher._workflow_evidence import criterion_problems, validate_producer_policy
    from odibi_anchor._repository_snapshot import TaskRepositoryBaseline
    from odibi_anchor.codebase._workflow import create_workflow

    if not isinstance(baseline, TaskRepositoryBaseline) or not baseline.branch:
        raise ValueError("quick_change requires a clean local Git branch; use change for other providers")
    owner = copy(session_state)
    owner.trust_domain = stage["trust_domain"]
    root = Path(owner.target_root).resolve()
    plan = stage["inline_plan"]
    profile = stage["profile"]
    if profile.risk != "low" or profile.traits & {
        "cross-system", "schema-change", "public-contract-change", "material-migration", "rollback-design",
    }:
        raise ValueError("quick_change cannot authorize material changes; use change and an approved plan")
    for name in plan["source_paths"]:
        item = root / name
        if item.resolve() != item or not item.resolve().is_relative_to(root) or item.is_dir():
            raise ValueError("quick_change needs exact files inside the checkout, not directories or links")
    plan["destination"] = {"kind": "local_git_ref", "ref": "refs/heads/" + baseline.branch}
    if stage.get("linked_work_item"):
        plan["work_item"] = stage["linked_work_item"]
    validate_producer_policy(plan, stage["profile"])
    from odibi_anchor.codebase._workflow import require_acceptable
    require_acceptable(plan, DESTINATION_KEYS, stored=False, criterion_problems=criterion_problems)
    return create_workflow(path, owner=workflow_owner(owner), request_id="inline:" + owner.task_window_id,
                           plan=plan, destination_keys=DESTINATION_KEYS, criterion_problems=criterion_problems)["workflow_id"]


def _advance(anchor, state, command, **kwargs):
    return anchor("workflow", command, expected_generation=state["generation"], output_format="dict",
                  request_id=f"{state['workflow_id']}:{state['generation']}:{command}", **kwargs)["state"]


def start_inline(anchor, result):
    state = result["workflow"]["state"]
    _advance(anchor, state, "accept_plan")
    result["known_bad"] = anchor("known_bad", changed_files=state["plan"]["source_paths"], output_format="dict")
    result["workflow"] = anchor("workflow", "status", output_format="dict")


def check_inline(anchor, path, session, review, timings):
    from odibi_anchor._dispatcher._workflow_admission import bound_workflow
    from odibi_anchor._dispatcher._workflow_evidence import _accepted_task, check_claim, collect_candidate, runtime_environment
    from odibi_anchor.codebase._workflow import digest

    task = _accepted_task(path, session, session.task_window_id, require_open=True)["task"]
    if task.get("preset") not in {"quick_change", "change"} or task["profile"]["execution_mode"] != "source_change":
        raise ValueError("run_checks requires an accepted quick_change or change source producer")
    state = bound_workflow(path, session_state=session)
    if (not state or state["progress"] not in {"planned", "implemented"} or state["status"] != "active"
            or any(c["method"] not in {"pytest", "command"} for c in state["plan"]["criteria"])):
        raise ValueError("run_checks requires an active accepted plan with only command or pytest criteria")
    current = collect_candidate(path, session_state=session, workflow_id=state["workflow_id"])
    if (current["kind"] != "git" or current["producer"] != session.task_window_id
            or not current["snapshot"]["clean_head"] or not current["snapshot"]["changed_paths"]):
        raise ValueError("Commit the declared changes locally on a clean branch before running checks as producer")
    if current != state["candidate"]:
        state = _advance(anchor, state, "implemented")
    measured = {t["evidence_ref"] for t in timings if t["action"] == "test" and t.get("passed") and t.get("evidence_ref")}
    for check in state["plan"]["criteria"]:
        key = check["id"]
        prior = state["measurements"].get(key, {})
        if (prior.get("status") == "satisfied" and prior.get("candidate_sha256") == digest(state["candidate"])
                and prior.get("plan_sha256") == state["plan_sha256"] and prior.get("method") == check["method"]
                and prior.get("evidence_ref") in measured and prior["evidence_ref"] == digest(prior.get("result"))
                and prior.get("environment_sha256") == digest(runtime_environment(check.get("environment")))):
            continue
        options = {"target": check["test_targets"]} if check["method"] == "pytest" else {}
        result = anchor("test", workflow_criterion=key, output_format="dict", **options)
        if result.get("workflow_measurement", {}).get("status") != "satisfied":
            raise RuntimeError(f"Check {key} failed; inspect the measurement and correct the candidate before closure")
    claim = check_claim(path, session_state=session, workflow_id=state["workflow_id"])
    if not claim["tests_passed"]:
        raise RuntimeError("Change evidence is stale; recapture the candidate and repeat the checks")
    if review is not None:
        _advance(anchor, bound_workflow(path, session_state=session), "review", review=review)
    preflight = next((t for t in reversed(timings) if t["action"] in {"preflight", "touched", "checkpoint", "gate"}
                      and (t["action"] != "gate" or t.get("passed"))), {})
    if preflight.get("candidate_sha256") != digest(state["candidate"]):
        anchor("preflight", output_format="dict")
    anchor("review", output_format="dict")
