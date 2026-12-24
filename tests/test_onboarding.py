"""Exercise the quick setup commands against real, private portfolios."""

import json
import os
from pathlib import Path

import pytest

from odibi_anchor import onboarding
from odibi_anchor.cli import main


@pytest.fixture
def roots(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith(("ANCHOR_", "CW_SLACK_")):
            monkeypatch.delenv(key)
    root = tmp_path / "My Projects"
    for name in ("alpha", "beta"):
        (root / name).mkdir(parents=True)
    return tmp_path / "Private Home", root


def test_interactive_selection_and_reconnect(roots, monkeypatch, capsys):
    home, root = roots
    answers = iter([str(home), str(root), "claude", ""])
    monkeypatch.setattr("builtins.input", lambda: next(answers))

    def run(*args):
        code = main(list(args))
        reply = json.loads(capsys.readouterr().out)
        assert code == 0 and reply["ok"], reply
        return reply["result"]

    config = Path(run("init")["config"])
    initial = config.read_bytes()
    assert run("list-projects", "--home", str(home)) == []
    assert [p["registered"] for p in run("discover", "--home", str(home))] == [False, False]
    assert config.read_bytes() == initial
    assert not list((root / "beta").iterdir())
    monkeypatch.chdir(root / "alpha")
    result = run("add-project", ".", "--home", str(home))["projects"][0]
    assert result["status"] == "ready" and result["project_id"] == "alpha"
    assert "alpha" in (root / "alpha" / "CLAUDE.md").read_text()
    assert [p["registered"] for p in run("discover", "--home", str(home))] == [True, False]
    assert not list((root / "beta").iterdir())
    results = run("add-project", "alpha", "beta", "--home", str(home))["projects"]
    assert [item["registration"] for item in results] == ["existing", "created"]
    before = config.read_bytes()
    repeat = run(
        "init",
        "--defaults",
        "--home",
        str(home),
        "--projects-root",
        str(root),
        "--adapter",
        "claude",
        "--project",
        "alpha",
    )
    assert repeat["status"] == "unchanged" and repeat["guidance"] == "unchanged"
    assert config.read_bytes() == before
    assert [p["project_id"] for p in run("list-projects", "--home", str(home))] == ["alpha", "beta"]


def test_refuse_collisions_without_partial_registration(roots, monkeypatch):
    home, root = roots
    setup = onboarding.initialize(home=home, projects_root=root, adapter="amp")
    config = Path(setup["config"])
    before = config.read_bytes()
    owner_file = root / "beta" / "AGENTS.md"
    owner_file.write_text("team guidance")
    with pytest.raises(ValueError, match="conflict"):
        onboarding.register_projects("alpha", "beta", home=home)
    with pytest.raises(ValueError, match="differs"):
        onboarding.initialize(home=home, projects_root=root, adapter="claude")
    with pytest.raises(ValueError, match="project ID"):
        onboarding.register_projects("../outside", home=home)
    with pytest.raises(FileNotFoundError):
        onboarding.register_projects("missing", home=home)
    monkeypatch.setenv("ANCHOR_PORTFOLIO_CONFIG", str(root / "other.toml"))
    with pytest.raises(ValueError, match="another portfolio"):
        onboarding.register_projects("alpha", home=home)
    assert owner_file.read_text() == "team guidance"
    assert not list((root / "alpha").iterdir())
    assert config.read_bytes() == before


def test_explicit_external_target_cannot_be_aliased_or_retargeted(roots, tmp_path):
    home, root = roots
    outside = tmp_path / "Another Repo"
    outside.mkdir()
    onboarding.initialize(home=home, projects_root=root, adapter="chatgpt")
    onboarding.register_projects("external", home=home, path=outside)
    assert (outside / "AGENTS.md").is_file()
    with pytest.raises(ValueError, match="already registered"):
        onboarding.register_projects("alias", home=home, path=outside)
    with pytest.raises(ValueError, match="another directory"):
        onboarding.register_projects("external", home=home, path=root / "beta")
    with pytest.raises(ValueError, match="overlapping"):
        onboarding.register_projects("state", home=home, path=home / "state")
    assert onboarding.list_projects(home=home) == [dict(project_id="external", target_root=str(outside), exists=True)]


def test_preserve_existing_install_and_reject_unsafe_roots(roots):
    home, root = roots
    home.mkdir()
    (home / "records").touch()
    with pytest.raises(ValueError, match="nonempty"):
        onboarding.initialize(home=home, projects_root=root, adapter="amp")
    with pytest.raises(ValueError, match="overlapping"):
        onboarding.initialize(home=root / "nested", projects_root=root, adapter="amp")
    with pytest.raises(ValueError, match="Workspace"):
        onboarding.initialize(home=home, projects_root=root, adapter="databricks")
    assert list(home.iterdir()) == [home / "records"]


def test_missing_git_blocks_before_setup(roots, monkeypatch):
    home, root = roots
    monkeypatch.setenv("PATH", "")
    with pytest.raises(ValueError, match="Install Git"):
        onboarding.initialize(home=home, projects_root=root, adapter="amp")
    assert not home.exists()


@pytest.mark.parametrize("adapter,filename", [("amp", "AGENTS.md"), ("chatgpt", "AGENTS.md"), ("claude", "CLAUDE.md")])
def test_custom_resources_and_project_discovery(roots, tmp_path, capsys, adapter, filename):
    home, root = roots
    shared = tmp_path / "Agent Resources"
    args = ["init", "--defaults", "--adapter", adapter, "--home", str(home), "--projects-root", str(root),
            "--instruction-root", str(shared), "--local-state-root", str(tmp_path / "runtime"), "--project", "alpha"]
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert result["instruction_root"] == str(shared)
    assert (shared / ".assistant/skills").is_dir()
    assert not (home / "instructions").exists()
    assert f"`{shared.as_posix()}`" in (home / "host/instructions.md").read_text(encoding="utf-8")
    entry = root / "alpha" / filename
    assert result["projects"][0]["native_instructions"] == str(entry)
    assert str(home / "host/agent_bootstrap.py") in entry.read_text()
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["result"]["guidance"] == "unchanged"

    def diagnose():
        plan = onboarding.doctor(fresh_compute=True, config_path=result["config"], host_id="local", project_id="alpha")
        step = next(s for s in plan["steps"] if s["step"] == "native_instructions")
        assert step["client_loaded"] == "unverified"
        return plan["status"], step["status"]

    assert diagnose() == ("ready", "ok")
    marker = shared / ".assistant_instructions.md"
    original = marker.read_bytes()
    marker.unlink()
    assert diagnose() == ("blocked", "blocked")
    marker.write_bytes(original)
    entry.unlink()
    assert diagnose() == ("blocked", "blocked")
    assert not entry.exists()
    entry.write_text("owner guidance")
    assert diagnose() == ("blocked", "blocked")
    assert entry.read_text() == "owner guidance"


def test_refuse_unsafe_instruction_roots_and_ambiguous_config(roots, tmp_path):
    home, root = roots
    for path in ("relative", root, root / "alpha", home, home / "host", home / "state/child"):
        with pytest.raises(ValueError):
            onboarding.initialize(home=home, projects_root=root, adapter="amp", instruction_root=path)
        assert not home.exists()
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "AGENTS.md").write_text("team guidance")
    with pytest.raises(ValueError, match="conflict"):
        onboarding.initialize(home=home, projects_root=root, adapter="amp", instruction_root=shared)
    assert not home.exists()
    assert (shared / "AGENTS.md").read_text() == "team guidance"
    onboarding.initialize(home=home, projects_root=root, adapter="amp")
    (home / "anchor.toml").touch()
    with pytest.raises(ValueError, match="Ambiguous"):
        onboarding.discover(home=home)


@pytest.mark.skipif(os.name == "nt", reason="Workspace uses POSIX paths")
def test_workspace_defaults_and_override(tmp_path):
    user = Path("/Workspace/Users/test@example.invalid")
    assert onboarding._instructions(user / "tools/anchor", True, None) == user
    with pytest.raises(ValueError, match="Cannot infer"):
        onboarding._instructions(Path("/Workspace/Shared/anchor"), True, None)
    assert onboarding._instructions(Path("/Workspace/Shared/anchor"), True, user) == user
    with pytest.raises(ValueError, match="Workspace"):
        onboarding._instructions(user / "anchor", True, tmp_path)
    assert onboarding._config(tmp_path, workspace=True) == tmp_path / "anchor.toml"
    (tmp_path / "host").mkdir()
    (tmp_path / "host/anchor.toml").touch()
    assert onboarding._config(tmp_path, workspace=True) == tmp_path / "host/anchor.toml"
