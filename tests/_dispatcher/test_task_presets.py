import subprocess

import pytest

from odibi_anchor.planning.presets import task_options


@pytest.fixture
def project(tmp_path, monkeypatch):
    from odibi_anchor._dispatcher._project import project_action
    from odibi_anchor.bootstrap import init

    home, target = tmp_path / "home", tmp_path / "target"
    home.mkdir()
    target.mkdir()

    def git(*args):
        subprocess.run(["git", *args], cwd=target, check=True, capture_output=True)

    (target / "source.py").write_text("VALUE = 1\n")
    (target / "test_source.py").write_text("import source\ndef test_value():\n    assert source.VALUE == 2\n")
    git("init", "-b", "main")
    git("add", ".")
    git("commit", "-m", "base")
    monkeypatch.setenv("ANCHOR_HOME", str(home))
    monkeypatch.setenv("ANCHOR_MEMORY_DB", str(home / "memory.db"))
    monkeypatch.setenv("ANCHOR_REVIEW_MINIMUM", '{"low":"separate_session_declared"}')
    project_action(home, "create", name="alpha", target=target, output_format="dict")
    anchor, _, _ = init(root=str(target), project="alpha", output_format="dict")
    anchor("orient", output_format="dict")
    anchor("new_session", name="small_change", inline=True, output_format="dict")
    return anchor, target, git


def quick(anchor, **kwargs):
    return anchor("task", "Correct constant", goal="Make VALUE equal 2", preset="quick_change",
                  trust_domain="personal", files=["source.py"], checks=[dict(id="value", method="pytest",
                  expected="VALUE equals 2", test_targets=["test_source.py"])], output_format="dict", **kwargs)


def test_quick_change_keeps_review_floor_and_links_checks(project):
    anchor, target, git = project
    result = quick(anchor)
    assert result["preset_contract"]["review_minimum"] == "separate_session_declared"
    assert result["workflow"]["state"]["progress"] == "planned"
    (target / "source.py").write_text("VALUE = 2\n")
    anchor("touched", "source.py", output_format="dict")
    git("commit", "-am", "Correct constant")
    closed = anchor("learning", "close", run_checks=True, not_consulted=True,
                    lesson="Check the constant at the public import.", output_format="dict")
    assert closed["accepted_task_closure"]["status"] == "closed"
    assert closed["workflow"]["review_required"]
    assert closed["workflow"]["state"]["measurements"]["value"]["status"] == "satisfied"
    trail = anchor("workflow", "trail", task_window_id=result["task_window_id"], output_format="dict")
    assert trail["tasks"][0]["task_window_id"] == result["task_window_id"]
    assert trail["learning_observations"] and trail["measurements"]


def test_failed_quick_check_cannot_close(project):
    anchor, target, git = project
    quick(anchor)
    (target / "source.py").write_text("VALUE = 3\n")
    anchor("touched", "source.py", output_format="dict")
    git("commit", "-am", "Incorrect constant")
    with pytest.raises(RuntimeError, match="Check value failed"):
        anchor("learning", "close", run_checks=True, outcome="nothing_reusable_learned", output_format="dict")
    state = anchor("workflow", "status", output_format="dict")["state"]
    assert state["measurements"]["value"]["status"] != "satisfied"
    assert not state.get("review_result") and not state.get("qualification")


def test_inquiry_contract_and_trail(project):
    anchor, _, _ = project
    assert len(anchor("help", "preset", output_format="dict")["presets"]) == 5
    result = anchor("task", "Inspect the constant", goal="Identify its public value", preset="investigate",
                    trust_domain="personal", risk="low", rigor="direct", in_scope=["source.py"],
                    constraints=["No writes"], acceptance_criteria=["Report the current value"], output_format="dict")
    assert result["preset_contract"]["workflow"] == "read only"
    assert result["task_profile"]["execution_mode"] == "read_only"
    with pytest.raises(ValueError, match="quick_change"):
        anchor("learning", "close", run_checks=True, outcome="nothing_reusable_learned", output_format="dict")
    trail = anchor("workflow", "trail", task_window_id=result["task_window_id"], output_format="dict")
    assert trail["tasks"][0]["preset"] == "investigate"


@pytest.mark.parametrize("options", [{"risk": "high"}, {"execution_mode": "data_change"},
                                     {"traits": ["destructive"]}, {"traits": ["schema-change"]}])
def test_quick_rejects_escalation_before_workflow_creation(project, options):
    anchor, _, _ = project
    with pytest.raises((ValueError, RuntimeError), match="quick_change|high|full"):
        quick(anchor, **options)


def test_presets_require_their_authority():
    assert task_options(dict(preset="investigate", workflow_id="w"))["mode"] == "review"
    for name in ("change", "data_change", "problem_solving"):
        with pytest.raises(ValueError):
            task_options(dict(preset=name))
    assert task_options(dict(preset="problem_solving", create_problem=True))["rigor"] == "full"
