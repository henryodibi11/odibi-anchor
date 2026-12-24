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
