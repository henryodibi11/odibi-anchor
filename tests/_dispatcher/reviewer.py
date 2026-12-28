"""Exercise review through a separate trusted test host without replacing producer globals."""

import json
import subprocess
import sys


def record_for(state, findings=()):
    """A complete review record for ``state``'s candidate: every criterion passes, each finding kept."""
    candidate = state["candidate"]
    snapshot = candidate["snapshot"]
    changed = (snapshot["changed_paths"] if candidate["kind"] == "git"
               else list(snapshot["content_changes"]) if candidate["kind"] == "databricks_git_folder"
               else [*snapshot["data_after"], *snapshot.get("source_files", {})] if candidate["kind"] == "data"
               else list(snapshot))
    findings = [{"summary": item["summary"], "status": item["status"],
                 "reasoning": item.get("reasoning", "Observed while reading the changed files.")}
                for item in findings]
    return {"verdict": "reject" if any(item["status"] == "open" for item in findings) else "approve",
            "files_read": sorted(changed)[:5],
            "criteria": [{"criterion_id": criterion["id"], "checked": f"Read the candidate against {criterion['id']}",
                          "result": "pass", "reasoning": "The changed files meet the expected result."}
                         for criterion in state["plan"]["criteria"]],
            "findings": findings}


def independent_review(state, findings):
    result = subprocess.run(
        [sys.executable, "-m", "tests._dispatcher.reviewer"],
        input=json.dumps([state, findings]), capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stderr[-1500:]
    return json.loads(result.stdout)


if __name__ == "__main__":
    from odibi_anchor.bootstrap import init_host

    state, findings = json.load(sys.stdin)
    owner = state["owner"]
    provider = None
    if state["candidate"]["kind"] == "databricks_git_folder":
        from tests._dispatcher.test_databricks_repository_integration import SimulatedDatabricksProvider
        provider = SimulatedDatabricksProvider()
    anchor, _, _, host = init_host(project=owner["project_id"], root=owner["target_root"],
                                   repository_provider=provider, output_format="dict")
    anchor("orient")
    anchor("new_session", name="candidate_review", inline=True)
    anchor("task", "Review the candidate", goal="Inspect the exact workflow output", mode="review",
           risk=state["plan"]["risk"], trust_domain=owner["trust_domain"], workflow_id=state["workflow_id"],
           acceptance_criteria=["Review exact implemented bytes"])
    anchor("skill_loaded", "code-comprehension")
    host.issue(role="reviewer", principal="fixture-reviewer")
    reviewed = anchor("workflow", "review", expected_generation=state["generation"],
                      request_id=f"review:{state['generation']}", review=record_for(state, findings))["state"]
    anchor("learning", "assess", outcome="nothing_reusable_learned")
    print(json.dumps(reviewed))
