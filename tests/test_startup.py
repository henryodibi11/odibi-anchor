import hashlib
import io
import json
import os
import runpy
import shlex
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

import odibi_anchor.startup as startup_module
from odibi_anchor.legacy_import import apply_legacy_import, plan_legacy_import
from odibi_anchor.portfolio import write_portfolio
from odibi_anchor.startup import (
    bootstrap_managed_project,
    doctor,
    install_guidance,
    launch,
    prepare_portfolio_runtime,
    register_project,
)


def _managed_orientation(project_id: str, target: Path, artifact: Path) -> dict:
    return {
        "kind": "orientation",
        "status": {
            "runtime": {
                "route_binding": {
                    "project_id": project_id,
                    "target_root": str(target),
                    "artifact_root": str(artifact),
                    "binding_source": "explicit",
                }
            }
        },
        "metrics": {"next_required_action": "new_session"},
        "managed_artifact_actions": [
            {
                "artifact": "work_items/",
                "name": "work_item",
                "list_or_show": 'anchor("work_item", "list", output_format="dict")',
            }
        ],
    }


def test_bootstrap_managed_project_infers_host_and_returns_compact_packet(
    tmp_path, monkeypatch
):
    instruction = tmp_path / "instructions"
    target = tmp_path / "target"
    home = tmp_path / "state"
    artifact = home / "workspace" / "projects" / "alpha"
    config = tmp_path / "anchor.toml"
    instruction.mkdir()
    target.mkdir()
    # A real 0.3.23-era descriptor without an id line: the packet must surface the default.
    artifact.mkdir(parents=True)
    (artifact / "PROJECT.md").write_text(
        f"---\ntarget_root: {target}\nproject_type: referenced\n---\n# Alpha\n", encoding="utf-8",
    )
    write_portfolio(config, {
        "schema_version": 1,
        "authority": {"id": "owner", "trust_domain": "work"},
        "hosts": {"local": {
            "adapter": "amp", "local_state_root": str(home),
            "instruction_root": str(instruction),
        }},
        "projects": {"alpha": {"targets": {"local": str(target)}}},
        "personas": {},
    })
    prepared = {
        "environment": {
            "ANCHOR_HOME": str(home), "ANCHOR_MEMORY_DB": str(home / ".agent_memory.db"),
            "ANCHOR_AUTHORITY_ID": "owner", "ANCHOR_TRUST_DOMAIN": "work",
            "ANCHOR_PROJECT_ID": "alpha", "ANCHOR_PROJECT_ROOT": str(target),
        },
        "local_state": {
            "configured_root": str(home), "runtime_root": str(home),
            "selection": "configured", "compute_uid": None,
            "compute_identity": None,
            "configured_root_status": "not_applicable",
            "migration": "not_applicable",
        },
        "target_root": str(target),
        "restore": {"action": "not_applicable", "classification": "local_present"},
    }
    observed = {}
    monkeypatch.setattr("odibi_anchor.host_setup._setup_legacy_host", lambda root, adapter: {
        "status": "unchanged", "verified_file_count": 92, "verified_skill_count": 18,
    })
    def fake_prepare(**kwargs):
        observed["prepare"] = kwargs
        return prepared

    monkeypatch.setattr(startup_module, "prepare_portfolio_runtime", fake_prepare)

    def fake_launch(**kwargs):
        observed["launch"] = kwargs
        return lambda action, **_kwargs: _managed_orientation("alpha", target, artifact)

    monkeypatch.setattr(startup_module, "launch", fake_launch)
    isolated_environment = dict(os.environ)
    for name in prepared["environment"]:
        isolated_environment.pop(name, None)
    monkeypatch.setattr(startup_module.os, "environ", isolated_environment)

    result = bootstrap_managed_project(
        config_path=config, project_id="alpha", instruction_root=instruction
    )

    assert observed["prepare"] == {
        "config_path": config, "host_id": "local", "project_id": "alpha",
    }
    assert observed["launch"]["project_root"] == str(target)
    timings = result["startup_packet"].pop("timings")
    assert [entry["phase"] for entry in timings["phases"]] == [
        "portfolio_load", "host_guidance", "local_state_identity",
        "runtime_preparation", "orient",
    ]
    assert {entry["outcome"] for entry in timings["phases"]} == {"ok"}
    assert result["startup_packet"] == {
        "kind": "managed_startup_packet", "status": "ready", "project_id": "alpha",
        "host_id": "local", "target_root": str(target), "artifact_root": str(artifact),
        "binding_source": "explicit",
        "descriptor": {"integrity_status": "intact", "defaulted_fields": ["id"]},
        "guidance": {"status": "unchanged", "verified_files": 92, "verified_skills": 18},
        "local_state": prepared["local_state"],
        "restore": {"action": "not_applicable", "classification": "local_present"},
        "project_created": False,
        "portfolio_change": None, "durable_checkpoint": None,
        "managed_artifact_actions": result["orientation"]["managed_artifact_actions"],
        "memory_scope_semantics": {
            "project_local": "eligible only inside its exact managed project",
            "all": "eligible across projects when relevant; not selected for every task",
        },
        "next_required_action": "new_session",
    }


def test_bootstrap_managed_project_refuses_implicit_creation(tmp_path, monkeypatch):
    instruction = tmp_path / "instructions"
    target = tmp_path / "target"
    config = tmp_path / "anchor.toml"
    instruction.mkdir()
    target.mkdir()
    before = write_portfolio(config, {
        "schema_version": 1,
        "authority": {"id": "owner", "trust_domain": "work"},
        "hosts": {"local": {
            "adapter": "amp", "local_state_root": str(tmp_path / "state"),
            "instruction_root": str(instruction),
        }},
        "projects": {}, "personas": {},
    })["sha256"]
    monkeypatch.setattr("odibi_anchor.host_setup._setup_legacy_host", lambda *_args, **_kwargs: {})

    with pytest.raises(RuntimeError, match="creation requires explicit user authorization"):
        bootstrap_managed_project(
            config_path=config, project_id="new-project", instruction_root=instruction,
            project_root=target,
        )

    assert hashlib.sha256(config.read_bytes()).hexdigest() == before


def test_bootstrap_managed_project_refuses_stale_retention_environment(
    tmp_path, monkeypatch
):
    instruction = tmp_path / "instructions"
    target = tmp_path / "target"
    home = tmp_path / "state"
    config = tmp_path / "anchor.toml"
    instruction.mkdir()
    target.mkdir()
    write_portfolio(config, {
        "schema_version": 1,
        "authority": {"id": "owner", "trust_domain": "work"},
        "hosts": {"local": {
            "adapter": "amp", "local_state_root": str(home),
            "instruction_root": str(instruction),
        }},
        "projects": {"alpha": {"targets": {"local": str(target)}}},
        "personas": {},
    })
    monkeypatch.setattr("odibi_anchor.host_setup._setup_legacy_host", lambda *_args, **_kwargs: {})
    monkeypatch.setenv("ANCHOR_RETENTION_DAYS", "1")

    with pytest.raises(RuntimeError, match=r"restart Python.*ANCHOR_RETENTION_DAYS"):
        bootstrap_managed_project(
            config_path=config, project_id="alpha", instruction_root=instruction
        )


def test_bootstrap_managed_project_explicit_creation_checkpoints_state(
    tmp_path, monkeypatch
):
    instruction = tmp_path / "instructions"
    target = tmp_path / "target"
    home = tmp_path / "state"
    durable = tmp_path / "durable"
    artifact = home / "workspace" / "projects" / "new-project"
    config = tmp_path / "anchor.toml"
    instruction.mkdir()
    target.mkdir()
    durable.mkdir()
    write_portfolio(config, {
        "schema_version": 1,
        "authority": {"id": "owner", "trust_domain": "work"},
        "hosts": {"local": {
            "adapter": "amp", "local_state_root": str(home),
            "instruction_root": str(instruction), "durable_root": str(durable),
        }},
        "projects": {}, "personas": {},
    })
    prepared = {
        "environment": {
            "ANCHOR_HOME": str(home), "ANCHOR_MEMORY_DB": str(home / ".agent_memory.db"),
            "ANCHOR_AUTHORITY_ID": "owner", "ANCHOR_TRUST_DOMAIN": "work",
            "ANCHOR_PROJECT_ID": "new-project", "ANCHOR_PROJECT_ROOT": str(target),
            "ANCHOR_DURABLE_ROOT": str(durable),
        },
        "local_state": {
            "configured_root": str(home), "runtime_root": str(home),
            "selection": "configured", "compute_uid": None,
            "compute_identity": None,
            "configured_root_status": "not_applicable",
            "migration": "not_applicable",
        },
        "target_root": str(target), "restore": {"action": "created"},
    }
    monkeypatch.setattr("odibi_anchor.host_setup._setup_legacy_host", lambda *_args, **_kwargs: {
        "status": "installed", "verified_file_count": 1, "verified_skill_count": 1,
    })
    monkeypatch.setattr(startup_module, "prepare_portfolio_runtime", lambda **_kwargs: prepared)
    monkeypatch.setattr(startup_module, "launch", lambda **_kwargs: (
        lambda action, **kwargs: _managed_orientation("new-project", target, artifact)
    ))
    checkpoint_calls = []
    monkeypatch.setattr("odibi_anchor.durability.snapshot_state", lambda **kwargs: (
        checkpoint_calls.append(kwargs) or {"snapshot_id": "checkpoint"}
    ))
    isolated_environment = dict(os.environ)
    for name in prepared["environment"]:
        isolated_environment.pop(name, None)
    monkeypatch.setattr(startup_module.os, "environ", isolated_environment)

    result = bootstrap_managed_project(
        config_path=config, project_id="new-project", instruction_root=instruction,
        create_if_missing=True, project_root=target,
    )

    assert result["startup_packet"]["project_created"] is True
    assert result["startup_packet"]["durable_checkpoint"] == {"snapshot_id": "checkpoint"}
    assert checkpoint_calls[0]["source_artifacts"] == home / "workspace" / "projects"
    assert checkpoint_calls[0]["databricks"] is False
    from odibi_anchor.portfolio import load_portfolio
    assert load_portfolio(config)["projects"]["new-project"]["targets"]["local"] == str(target)


def test_bootstrap_managed_project_conflict_precedes_creation_write(tmp_path, monkeypatch):
    instruction = tmp_path / "instructions"
    target = tmp_path / "target"
    config = tmp_path / "anchor.toml"
    instruction.mkdir()
    target.mkdir()
    before = write_portfolio(config, {
        "schema_version": 1,
        "authority": {"id": "owner", "trust_domain": "work"},
        "hosts": {"local": {
            "adapter": "amp", "local_state_root": str(tmp_path / "state"),
            "instruction_root": str(instruction),
        }},
        "projects": {}, "personas": {},
    })["sha256"]
    monkeypatch.setattr("odibi_anchor.host_setup._setup_legacy_host", lambda *_args, **_kwargs: {})
    monkeypatch.setenv("ANCHOR_PROJECT_ID", "other-project")

    with pytest.raises(RuntimeError, match="restart Python before binding another project"):
        bootstrap_managed_project(
            config_path=config, project_id="new-project", instruction_root=instruction,
            create_if_missing=True, project_root=target,
        )

    assert hashlib.sha256(config.read_bytes()).hexdigest() == before


def test_bootstrap_managed_project_refuses_ambiguous_instruction_host(tmp_path):
    instruction = tmp_path / "instructions"
    target = tmp_path / "target"
    config = tmp_path / "anchor.toml"
    instruction.mkdir()
    target.mkdir()
    write_portfolio(config, {
        "schema_version": 1,
        "authority": {"id": "owner", "trust_domain": "work"},
        "hosts": {
            "one": {
                "adapter": "amp", "local_state_root": str(tmp_path / "one"),
                "instruction_root": str(instruction),
            },
            "two": {
                "adapter": "amp", "local_state_root": str(tmp_path / "two"),
                "instruction_root": str(instruction),
            },
        },
        "projects": {"alpha": {"targets": {
            "one": str(target), "two": str(target),
        }}},
        "personas": {},
    })

    with pytest.raises(ValueError, match="multiple portfolio hosts"):
        bootstrap_managed_project(
            config_path=config, project_id="alpha", instruction_root=instruction,
        )


def test_launch_binds_exact_route_and_returns_callable(tmp_path, monkeypatch):
    home = tmp_path / "home"
    target = tmp_path / "target"
    artifact = home / "workspace" / "projects" / "alpha"
    home.mkdir()
    target.mkdir()
    artifact.mkdir(parents=True)
    (home / "workspace" / ".active_project").write_text("alpha\n")
    (artifact / "PROJECT.md").write_text(
        "---\nid: alpha\nname: alpha\nstatus: active\nproject_type: referenced\n"
        f"target_root: {target}\n---\n"
    )
    for name in ("ANCHOR_HOME", "ANCHOR_PROJECT_ID", "ANCHOR_PROJECT_ROOT"):
        monkeypatch.delenv(name, raising=False)

    anchor = launch(anchor_home=home, project_id="alpha", project_root=target)

    assert callable(anchor)
    status = anchor("status", output_format="dict")
    assert status["runtime"]["route_binding"]["project_id"] == "alpha"


def test_launch_derives_unique_project_from_verified_target(tmp_path, monkeypatch):
    home = tmp_path / "home"
    target = tmp_path / "target"
    artifact = home / "workspace" / "projects" / "alpha"
    target.mkdir()
    artifact.mkdir(parents=True)
    (artifact / "PROJECT.md").write_text(
        "---\nid: alpha\nname: alpha\nstatus: active\nproject_type: referenced\n"
        f"target_root: {target}\n---\n"
    )
    for name in ("ANCHOR_HOME", "ANCHOR_PROJECT_ID", "ANCHOR_PROJECT_ROOT"):
        monkeypatch.delenv(name, raising=False)

    anchor = launch(anchor_home=home, project_root=target)

    assert callable(anchor)
    status = anchor("status", output_format="dict")
    assert status["runtime"]["route_binding"]["project_id"] == "alpha"


def test_launch_passes_auto_configured_repository_provider(tmp_path, monkeypatch):
    import odibi_anchor.bootstrap as bootstrap_module

    home = tmp_path / "home"
    target = tmp_path / "target"
    artifact = home / "workspace" / "projects" / "alpha"
    target.mkdir()
    artifact.mkdir(parents=True)
    (artifact / "PROJECT.md").write_text(
        "---\nid: alpha\nname: alpha\nstatus: active\nproject_type: referenced\n"
        f"target_root: {target}\n---\n"
    )
    provider = object()
    observed = {}
    for name in ("ANCHOR_HOME", "ANCHOR_PROJECT_ID", "ANCHOR_PROJECT_ROOT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        startup_module,
        "_repository_provider_for_target",
        lambda candidate: provider if candidate == target else None,
    )

    def fake_init(**kwargs):
        observed.update(kwargs)
        return lambda *_args, **_kwargs: {}, str(target), {}

    monkeypatch.setattr(bootstrap_module, "init", fake_init)

    anchor = launch(anchor_home=home, project_id="alpha", project_root=target)

    assert callable(anchor)
    assert observed["repository_provider"] is provider
    assert observed["route_binding"].project_id == "alpha"


def test_local_target_does_not_attempt_databricks_repository_discovery(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "odibi_anchor.operational._databricks.autoconfigure_databricks_git_folder_repository",
        lambda *_args: pytest.fail("Databricks discovery must not run for a local target"),
    )

    assert startup_module._repository_provider_for_target(tmp_path) is None


def test_workspace_target_uses_databricks_repository_discovery(monkeypatch):
    target = Path("/Workspace/Users/test@example.invalid/project")
    provider = object()
    observed = []

    def autoconfigure(candidate):
        observed.append(candidate)
        return provider, {"acquisition_outcome": "available"}

    monkeypatch.setattr(
        "odibi_anchor.operational._databricks.autoconfigure_databricks_git_folder_repository",
        autoconfigure,
    )

    assert startup_module._repository_provider_for_target(target) is provider
    assert observed == [target]


@pytest.mark.parametrize("with_durability", [False, True])
def test_launch_refuses_database_owned_by_another_authority(
    tmp_path, monkeypatch, with_durability
):
    from odibi_anchor.durability import ensure_database_authority

    home = tmp_path / "home"
    target = tmp_path / "target"
    artifact = home / "workspace" / "projects" / "alpha"
    target.mkdir()
    artifact.mkdir(parents=True)
    (artifact / "PROJECT.md").write_text(
        "---\nid: alpha\nname: alpha\nstatus: active\nproject_type: referenced\n"
        f"target_root: {target}\n---\n"
    )
    ensure_database_authority(
        home / ".agent_memory.db", authority_id="authority-a",
        trust_domain="work", initialize=True,
    )
    monkeypatch.setenv("ANCHOR_HOME", str(home))
    monkeypatch.setenv("ANCHOR_MEMORY_DB", str(home / ".agent_memory.db"))
    monkeypatch.setenv("ANCHOR_AUTHORITY_ID", "authority-b")
    monkeypatch.setenv("ANCHOR_TRUST_DOMAIN", "work")
    if with_durability:
        durable = tmp_path / "durable"
        durable.mkdir()
        monkeypatch.setenv("ANCHOR_DURABLE_ROOT", str(durable))
    else:
        monkeypatch.delenv("ANCHOR_DURABLE_ROOT", raising=False)

    with pytest.raises(RuntimeError, match="authority identity conflicts"):
        launch(anchor_home=home, project_id="alpha", project_root=target)


def test_launch_stops_before_database_initialization_when_durable_root_is_unavailable(
    tmp_path, monkeypatch
):
    home = tmp_path / "home"
    target = tmp_path / "target"
    artifact = home / "workspace" / "projects" / "alpha"
    target.mkdir()
    artifact.mkdir(parents=True)
    (artifact / "PROJECT.md").write_text(
        "---\nid: alpha\nname: alpha\nstatus: active\nproject_type: referenced\n"
        f"target_root: {target}\n---\n"
    )
    database = home / ".agent_memory.db"
    monkeypatch.setenv("ANCHOR_HOME", str(home))
    monkeypatch.setenv("ANCHOR_MEMORY_DB", str(database))
    monkeypatch.setenv("ANCHOR_AUTHORITY_ID", "work")
    monkeypatch.setenv("ANCHOR_TRUST_DOMAIN", "work")
    monkeypatch.setenv("ANCHOR_DURABLE_ROOT", str(tmp_path / "missing-durable"))

    with pytest.raises(FileNotFoundError, match="durable_root is unavailable"):
        launch(anchor_home=home, project_id="alpha", project_root=target)
    assert not database.exists()


def test_register_project_prepares_exact_first_launch(tmp_path, monkeypatch):
    home = tmp_path / "new-home"
    target = tmp_path / "target"
    target.mkdir()
    for name in ("ANCHOR_HOME", "ANCHOR_PROJECT_ID", "ANCHOR_PROJECT_ROOT"):
        monkeypatch.delenv(name, raising=False)

    result = register_project(anchor_home=home, project_id="alpha", project_root=target)

    assert result["next_operation"] == {
        "operation": "launch",
        "arguments": {
            "anchor_home": str(home),
            "project_id": "alpha",
            "project_root": str(target),
        },
    }
    anchor = launch(**result["next_operation"]["arguments"])
    assert anchor("status", output_format="dict")["runtime"]["route_binding"]["project_id"] == "alpha"
    with pytest.raises(FileExistsError):
        register_project(anchor_home=home, project_id="alpha", project_root=target)


def test_prepare_portfolio_runtime_registers_exact_route_without_mutating_environment(
    tmp_path, monkeypatch
):
    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    state = tmp_path / "state"
    target.mkdir()
    write_portfolio(
        config,
        {
            "schema_version": 1,
            "authority": {"id": "work", "trust_domain": "work"},
            "hosts": {"local": {"adapter": "amp", "local_state_root": str(state)}},
            "projects": {"alpha": {"targets": {"local": str(target)}}},
            "personas": {},
        },
    )
    before = dict(os.environ)

    result = prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")

    assert result["status"] == "ready"
    assert result["registration"]["status"] == "created"
    assert result["environment"]["ANCHOR_PROJECT_ID"] == "alpha"
    assert result["restore"]["status"] == "not_applicable"
    assert result["restore"]["classification"] == "not_configured"
    assert dict(os.environ) == before
    again = prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")
    assert again["registration"]["status"] == "existing"


def test_cli_portfolio_route_binds_one_project_and_refuses_a_conflicting_environment(tmp_path):
    import json
    import subprocess
    import sys

    config, target, state = tmp_path / "anchor.toml", tmp_path / "target", tmp_path / "state"
    target.mkdir()
    write_portfolio(config, {
        "schema_version": 1, "authority": {"id": "work", "trust_domain": "work"},
        "hosts": {"local": {"adapter": "amp", "local_state_root": str(state)}},
        "projects": {"alpha": {"targets": {"local": str(target)}, "review_minimum": {"low": "same_session"}}},
        "personas": {},
    })
    env = {key: value for key, value in os.environ.items() if not key.startswith(("ANCHOR_", "CW_SLACK_"))}
    route = ["--portfolio", str(config), "--host-id", "local", "--project-id", "alpha"]

    def cli(*args, environ=env, stdin='{"action": "status"}'):
        result = subprocess.run([sys.executable, "-m", "odibi_anchor.cli", *route, *args], input=stdin,
                                capture_output=True, text=True, env=environ, cwd=tmp_path, timeout=120)
        return result.returncode, [json.loads(line) for line in result.stdout.splitlines() if line.strip()]

    code, [status] = cli("batch")
    assert code == 0, status
    binding = status["result"]["runtime"]["route_binding"]
    assert binding["project_id"] == "alpha" and os.path.samefile(binding["target_root"], target)
    assert (state / ".agent_memory.db").is_file()
    code, [refused] = cli("batch", environ={**env, "ANCHOR_REVIEW_MINIMUM": '{"high": "same_session"}'})
    assert code != 0 and "ANCHOR_REVIEW_MINIMUM" in refused["error"]["message"]
    route = route[:4]
    code, [partial] = cli("batch")
    assert code != 0 and "used together" in partial["error"]["message"]


def test_prepare_portfolio_runtime_restores_v2_database_and_managed_projects(tmp_path):
    from odibi_anchor import durability

    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    state = tmp_path / "state"
    durable = tmp_path / "durable"
    target.mkdir()
    durable.mkdir()
    register_project(anchor_home=state, project_id="alpha", project_root=target)
    database = state / ".agent_memory.db"
    projects = state / "workspace" / "projects"
    (projects / "alpha" / "problems" / "P-1.md").write_text("# Recovered\n")
    durability.ensure_database_authority(
        database, authority_id="work", trust_domain="work", initialize=True
    )
    snapshot = durability.snapshot_state(
        source_db=database,
        source_artifacts=projects,
        durable_root=durable,
        authority_id="work",
    )
    shutil.rmtree(state)
    write_portfolio(
        config,
        {
            "schema_version": 1,
            "authority": {"id": "work", "trust_domain": "work"},
            "hosts": {"local": {
                "adapter": "amp", "local_state_root": str(state),
                "durable_root": str(durable),
            }},
            "projects": {"alpha": {"targets": {"local": str(target)}}},
            "personas": {},
        },
    )

    result = prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")

    assert result["restore"]["snapshot_id"] == snapshot["manifest"]["snapshot_id"]
    assert result["restore"]["classification"] == "restored"
    assert result["restore"]["artifacts"]["status"] == "restored"
    assert result["registration"]["status"] == "existing"
    assert (projects / "alpha" / "problems" / "P-1.md").read_text() == "# Recovered\n"


def test_prepare_portfolio_runtime_relocates_continuity_to_new_local_state_root(
    tmp_path, monkeypatch
):
    from odibi_anchor import durability
    from odibi_anchor._dispatcher._project import resolve_route_binding
    from odibi_anchor._dispatcher._session import _save_continuity_state

    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    old_state = tmp_path / "old-state"
    new_state = tmp_path / "new-state"
    durable = tmp_path / "durable"
    target.mkdir()
    durable.mkdir()
    register_project(anchor_home=old_state, project_id="alpha", project_root=target)
    database = old_state / ".agent_memory.db"
    durability.ensure_database_authority(
        database, authority_id="work", trust_domain="work", initialize=True
    )
    route = resolve_route_binding(
        old_state,
        project="alpha",
        target_hint=target,
        runtime_instance_id="runtime-a",
    )
    assert route is not None
    _save_continuity_state(
        route,
        SimpleNamespace(
            session_id="session-a",
            task_window_id="task-a",
            continuity_generation=0,
            continuity_record_sha256=None,
            continuity_status="uninitialized",
        ),
        {"open_task": "task-a"},
    )
    durability.snapshot_state(
        source_db=database,
        source_artifacts=old_state / "workspace" / "projects",
        durable_root=durable,
        authority_id="work",
    )
    write_portfolio(
        config,
        {
            "schema_version": 1,
            "authority": {"id": "work", "trust_domain": "work"},
            "hosts": {"local": {
                "adapter": "amp", "local_state_root": str(new_state),
                "durable_root": str(durable),
            }},
            "projects": {"alpha": {"targets": {"local": str(target)}}},
            "personas": {},
        },
    )

    result = prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")
    for name, value in result["environment"].items():
        monkeypatch.setenv(name, value)
    anchor = launch(anchor_home=new_state, project_id="alpha", project_root=target)

    from odibi_anchor.codebase._authority_relocation import load_relocations

    with sqlite3.connect(f"file:{new_state / '.agent_memory.db'}?mode=ro", uri=True) as connection:
        attestations = load_relocations(connection)
        assert len(attestations) == 1
        raw_event, event_sha256 = connection.execute(
            "SELECT event_json,event_sha256 FROM anchor_home_relocations"
        ).fetchone()
    assert json.loads(raw_event) == attestations[0]
    assert hashlib.sha256(raw_event.encode()).hexdigest() == event_sha256
    assert attestations[0]["source_home"] == str(old_state.resolve())
    assert attestations[0]["destination_home"] == str(new_state.resolve())
    assert attestations[0]["snapshot_id"] == result["restore"]["snapshot_id"]
    assert attestations[0]["authority_id"] == "work"
    assert result["restore"]["artifacts"]["continuity"] == {
        "status": "relocated",
        "owners_relocated": 1,
        "records_relocated": 1,
        "source_home": str(old_state.resolve()),
        "destination_home": str(new_state.resolve()),
        "attestation_id": "ar_" + event_sha256,
    }
    assert callable(anchor)
    status = anchor("status", output_format="dict")
    assert status["runtime"]["route_binding"]["project_id"] == "alpha"


def test_prepare_databricks_runtime_restores_v2_into_current_identity_root(
    tmp_path, monkeypatch
):
    from odibi_anchor import durability

    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    configured_state = tmp_path / "state"
    durable = tmp_path / "durable"
    target.mkdir()
    durable.mkdir()
    register_project(anchor_home=configured_state, project_id="alpha", project_root=target)
    database = configured_state / ".agent_memory.db"
    projects = configured_state / "workspace" / "projects"
    recovered_record = projects / "alpha" / "problems" / "P-1.md"
    recovered_record.parent.mkdir(parents=True, exist_ok=True)
    recovered_record.write_text("# Recovered\n")
    durability.ensure_database_authority(
        database, authority_id="work", trust_domain="work", initialize=True
    )
    snapshot = durability.snapshot_state(
        source_db=database,
        source_artifacts=projects,
        durable_root=durable,
        authority_id="work",
    )
    simulated_uid = os.geteuid() + 10_000
    compute_identity = "current12345"
    runtime_state = Path(
        f"{configured_state}.identity-{simulated_uid}-{compute_identity}"
    )
    write_portfolio(
        config,
        {
            "schema_version": 1,
            "authority": {"id": "work", "trust_domain": "work"},
            "hosts": {"serverless": {
                "adapter": "databricks", "local_state_root": str(configured_state),
                "durable_root": "/Volumes/catalog/schema/anchor",
            }},
            "projects": {"alpha": {"targets": {"serverless": str(target)}}},
            "personas": {},
        },
    )
    actual_restore = durability.restore_latest
    monkeypatch.setattr(
        startup_module, "_databricks_compute_identity",
        lambda: (simulated_uid, compute_identity),
    )
    monkeypatch.setattr(durability, "qualify_durability", lambda **_kwargs: None)

    def restore_from_test_storage(**kwargs):
        return actual_restore(
            durable_root=durable,
            destination_db=kwargs["destination_db"],
            destination_artifacts=kwargs["destination_artifacts"],
            authority_id=kwargs["authority_id"],
        )

    monkeypatch.setattr(durability, "restore_latest", restore_from_test_storage)

    result = prepare_portfolio_runtime(
        config_path=config, host_id="serverless", project_id="alpha"
    )

    assert result["environment"]["ANCHOR_HOME"] == str(runtime_state)
    assert result["environment"]["ANCHOR_MEMORY_DB"] == str(
        runtime_state / ".agent_memory.db"
    )
    assert result["local_state"] == {
        "configured_root": str(configured_state),
        "runtime_root": str(runtime_state),
        "selection": "identity_isolated",
        "compute_uid": simulated_uid,
        "compute_identity": compute_identity,
        "configured_root_status": "different_identity",
        "migration": "not_required",
    }
    assert result["restore"]["snapshot_id"] == snapshot["manifest"]["snapshot_id"]
    assert (runtime_state / "workspace" / "projects" / "alpha" / "problems" / "P-1.md").read_text() == "# Recovered\n"
    assert recovered_record.read_text() == "# Recovered\n"


def test_prepare_databricks_runtime_fails_closed_when_identity_root_is_unowned(
    tmp_path, monkeypatch
):
    from odibi_anchor import durability

    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    configured_state = tmp_path / "state"
    target.mkdir()
    configured_state.mkdir()
    simulated_uid = os.geteuid() + 10_000
    compute_identity = "current12345"
    runtime_state = Path(
        f"{configured_state}.identity-{simulated_uid}-{compute_identity}"
    )
    runtime_state.mkdir()
    write_portfolio(
        config,
        {
            "schema_version": 1,
            "authority": {"id": "work", "trust_domain": "work"},
            "hosts": {"serverless": {
                "adapter": "databricks", "local_state_root": str(configured_state),
                "durable_root": "/Volumes/catalog/schema/anchor",
            }},
            "projects": {"alpha": {"targets": {"serverless": str(target)}}},
            "personas": {},
        },
    )
    monkeypatch.setattr(
        startup_module, "_databricks_compute_identity",
        lambda: (simulated_uid, compute_identity),
    )
    monkeypatch.setattr(durability, "qualify_durability", lambda **_kwargs: None)

    with pytest.raises(RuntimeError, match="identity-isolated local state root") as caught:
        prepare_portfolio_runtime(
            config_path=config, host_id="serverless", project_id="alpha"
        )

    recovery_error = cast(Any, caught.value)
    assert recovery_error.error_code == "databricks_local_state_identity_collision"
    assert recovery_error.context == {
        "configured_root": str(configured_state),
        "runtime_root": str(runtime_state),
        "compute_uid": simulated_uid,
        "compute_identity": compute_identity,
        "runtime_root_status": "different_identity",
    }
    assert recovery_error.next_operations == []


def test_databricks_runtime_root_changes_when_account_changes_under_recycled_uid(
    tmp_path, monkeypatch
):
    environment = {
        "ANCHOR_HOME": str(tmp_path / "state"),
        "ANCHOR_MEMORY_DB": str(tmp_path / "state" / ".agent_memory.db"),
    }
    monkeypatch.setattr(
        startup_module, "_databricks_compute_identity", lambda: (9763, "first1234567")
    )
    first, _first_state = startup_module._runtime_environment(
        environment, adapter="databricks"
    )
    monkeypatch.setattr(
        startup_module, "_databricks_compute_identity", lambda: (9763, "second123456")
    )
    second, _second_state = startup_module._runtime_environment(
        environment, adapter="databricks"
    )

    assert first["ANCHOR_HOME"] != second["ANCHOR_HOME"]
    assert first["ANCHOR_HOME"].endswith(".identity-9763-first1234567")
    assert second["ANCHOR_HOME"].endswith(".identity-9763-second123456")


@pytest.mark.parametrize("remove", ["database", "projects"])
def test_prepare_portfolio_runtime_refuses_partial_local_v2_state(tmp_path, remove):
    from odibi_anchor import durability

    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    state = tmp_path / "state"
    durable = tmp_path / "durable"
    target.mkdir()
    durable.mkdir()
    register_project(anchor_home=state, project_id="alpha", project_root=target)
    database = state / ".agent_memory.db"
    projects = state / "workspace" / "projects"
    durability.ensure_database_authority(
        database, authority_id="work", trust_domain="work", initialize=True
    )
    durability.snapshot_state(
        source_db=database,
        source_artifacts=projects,
        durable_root=durable,
        authority_id="work",
    )
    if remove == "database":
        database.unlink()
    else:
        shutil.rmtree(projects)
    write_portfolio(
        config,
        {
            "schema_version": 1,
            "authority": {"id": "work", "trust_domain": "work"},
            "hosts": {"local": {
                "adapter": "amp", "local_state_root": str(state),
                "durable_root": str(durable),
            }},
            "projects": {"alpha": {"targets": {"local": str(target)}}},
            "personas": {},
        },
    )

    with pytest.raises(RuntimeError, match="local durable state is partial"):
        prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")


def test_prepare_portfolio_runtime_stops_when_durable_storage_is_unavailable(
    tmp_path, monkeypatch
):
    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    state = tmp_path / "state"
    unavailable = tmp_path / "unavailable-durable-root"
    target.mkdir()
    write_portfolio(
        config,
        {
            "schema_version": 1,
            "authority": {"id": "work", "trust_domain": "work"},
            "hosts": {"local": {
                "adapter": "amp", "local_state_root": str(state),
                "durable_root": str(unavailable),
            }},
            "projects": {"alpha": {"targets": {"local": str(target)}}},
            "personas": {},
        },
    )

    with pytest.raises(FileNotFoundError, match="durable_root is unavailable") as caught:
        prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")
    assert cast(Any, caught.value).error_code == "durable_root_unavailable"
    assert not state.exists()


def test_prepare_databricks_runtime_and_launch_use_sdk_without_volume_fuse(
    tmp_path, monkeypatch
):
    from odibi_anchor import durability

    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    state = tmp_path / "state"
    durable = "/Volumes/catalog/schema/anchor"
    target.mkdir()
    write_portfolio(
        config,
        {
            "schema_version": 1,
            "authority": {"id": "work", "trust_domain": "work"},
            "hosts": {"serverless": {
                "adapter": "databricks", "local_state_root": str(state),
                "durable_root": durable,
            }},
            "projects": {"alpha": {"targets": {"serverless": str(target)}}},
            "personas": {},
        },
    )
    calls = []
    monkeypatch.setattr(durability, "qualify_durability", lambda **kwargs: calls.append(("qualify", kwargs)))
    def restore(**kwargs):
        calls.append(("restore", kwargs))
        durability.ensure_database_authority(
            kwargs["destination_db"], authority_id="work", trust_domain="work", initialize=True,
        )
        return {"status": "restored", "snapshot_id": "one"}

    monkeypatch.setattr(durability, "restore_latest", restore)
    original_is_dir = Path.is_dir
    original_iterdir = Path.iterdir

    def reject_volume_is_dir(path):
        if str(path).startswith("/Volumes"):
            raise AssertionError(f"FUSE access attempted: {path}")
        return original_is_dir(path)

    def reject_volume_iterdir(path):
        if str(path).startswith("/Volumes"):
            raise AssertionError(f"FUSE access attempted: {path}")
        return original_iterdir(path)

    monkeypatch.setattr(Path, "is_dir", reject_volume_is_dir)
    monkeypatch.setattr(Path, "iterdir", reject_volume_iterdir)

    result = prepare_portfolio_runtime(
        config_path=config, host_id="serverless", project_id="alpha"
    )
    for name, value in result["environment"].items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("DATABRICKS_RUNTIME_VERSION", "serverless")

    anchor = launch(
        anchor_home=result["environment"]["ANCHOR_HOME"],
        project_id="alpha",
        project_root=target,
    )

    assert result["restore"] == {"status": "restored", "snapshot_id": "one"}
    assert result["local_state"]["selection"] == "identity_isolated"
    assert callable(anchor)
    assert [name for name, _ in calls] == ["qualify", "restore"]
    assert all(arguments["databricks"] is True for _, arguments in calls)


@pytest.mark.parametrize(
    "error", ["first_use", FileNotFoundError("absent"), PermissionError("denied")]
)
def test_prepare_databricks_runtime_only_treats_confirmed_first_use_as_clean_start(
    tmp_path, monkeypatch, error
):
    from odibi_anchor import durability

    if error == "first_use":
        error = durability.DurableSnapshotUnavailable("no valid durable snapshots")

    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    state = tmp_path / "state"
    target.mkdir()
    write_portfolio(
        config,
        {
            "schema_version": 1,
            "authority": {"id": "work", "trust_domain": "work"},
            "hosts": {"serverless": {
                "adapter": "databricks", "local_state_root": str(state),
                "durable_root": "/Volumes/catalog/schema/anchor",
            }},
            "projects": {"alpha": {"targets": {"serverless": str(target)}}},
            "personas": {},
        },
    )
    monkeypatch.setattr(durability, "qualify_durability", lambda **_kwargs: None)
    monkeypatch.setattr(
        durability, "restore_latest", lambda **_kwargs: (_ for _ in ()).throw(error)
    )

    if not isinstance(error, durability.DurableSnapshotUnavailable):
        with pytest.raises(type(error), match=str(error)):
            prepare_portfolio_runtime(
                config_path=config, host_id="serverless", project_id="alpha"
            )
        assert not list(tmp_path.glob("state*/.agent_memory.db"))
    else:
        result = prepare_portfolio_runtime(
            config_path=config, host_id="serverless", project_id="alpha"
        )
        assert result["restore"] == {
            "status": "not_applicable", "reason": "no durable snapshot exists",
            "classification": "no_lineage",
        }
        assert result["authority"]["status"] == "initialized"


def test_prepare_databricks_runtime_skips_remote_snapshot_io_when_local_state_is_complete(
    tmp_path, monkeypatch
):
    from odibi_anchor import durability

    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    state = tmp_path / "state"
    projects = state / "workspace" / "projects"
    target.mkdir()
    projects.mkdir(parents=True)
    durability.ensure_database_authority(
        state / ".agent_memory.db", authority_id="work",
        trust_domain="work", initialize=True,
    )
    write_portfolio(config, {
        "schema_version": 1,
        "authority": {"id": "work", "trust_domain": "work"},
        "hosts": {"serverless": {
            "adapter": "databricks", "local_state_root": str(state),
            "durable_root": "/Volumes/catalog/schema/anchor",
        }},
        "projects": {"alpha": {"targets": {"serverless": str(target)}}},
        "personas": {},
    })
    monkeypatch.setattr(durability, "qualify_durability", lambda **_kwargs: None)
    monkeypatch.setattr(
        durability, "list_snapshots",
        lambda **_kwargs: pytest.fail("warm startup must not enumerate remote snapshots"),
    )
    monkeypatch.setattr(
        durability, "restore_latest",
        lambda **_kwargs: pytest.fail("warm startup must not restore remote snapshots"),
    )

    result = prepare_portfolio_runtime(
        config_path=config, host_id="serverless", project_id="alpha",
    )

    runtime_state = Path(result["environment"]["ANCHOR_HOME"])
    assert result["restore"] == {
        "status": "not_applicable", "reason": "local database already exists",
        "classification": "local_present",
    }
    assert result["local_state"]["migration"] == "moved_configured_root"
    assert runtime_state.name.startswith(f"{state.name}.identity-{os.geteuid()}-")
    assert len(result["local_state"]["compute_identity"]) == 12
    assert not state.exists()
    assert (runtime_state / ".agent_memory.db").is_file()


def test_prepare_portfolio_runtime_refuses_existing_unowned_database(tmp_path):
    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    state = tmp_path / "state"
    target.mkdir()
    state.mkdir()
    _legacy_db(state / ".agent_memory.db")
    write_portfolio(
        config,
        {
            "schema_version": 1,
            "authority": {"id": "work", "trust_domain": "work"},
            "hosts": {"local": {"adapter": "amp", "local_state_root": str(state)}},
            "projects": {"alpha": {"targets": {"local": str(target)}}},
            "personas": {},
        },
    )

    with pytest.raises(RuntimeError, match="no authority identity"):
        prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")


def test_doctor_is_read_only_secret_safe_and_truthful(tmp_path):
    home = tmp_path / "missing-home"
    target = tmp_path / "target"
    target.mkdir()
    before = set(tmp_path.rglob("*"))

    result = doctor(environment={"ANCHOR_HOME": str(home), "ANCHOR_PROJECT_ID": "alpha",
                                 "ANCHOR_PROJECT_ROOT": str(target), "TOKEN": "secret"})

    assert result["read_only"] is True
    assert result["status"] == "attention"
    assert result["route_inputs"] == {"ANCHOR_HOME": str(home), "ANCHOR_PROJECT_ID": "alpha",
                                      "ANCHOR_PROJECT_ROOT": str(target)}
    assert result["routing"]["status"] == "ambiguous_or_invalid"
    assert result["next_operation"]["operation"] == "register_project"
    assert result["tasks"]["status"] == "unavailable"
    assert result["concurrency"]["status"] == "unqualified"
    assert "secret" not in repr(result)
    assert set(tmp_path.rglob("*")) == before

    project = home / "workspace" / "projects" / "alpha"
    project.mkdir(parents=True)
    (project / "PROJECT.md").write_text(f"---\ntarget_root: {target}\n---\n", encoding="utf-8")
    registered = doctor(environment={"ANCHOR_HOME": str(home), "ANCHOR_PROJECT_ID": "alpha",
                                     "ANCHOR_PROJECT_ROOT": str(target)})
    assert (registered["status"], registered["routing"]["status"]) == ("ready", "exact")


def test_launch_requirements_do_not_contact_slack_or_create_a_decision_store(tmp_path, monkeypatch):
    from odibi_anchor.launch_diagnostics import compare_approval_environments

    monkeypatch.setenv("ANCHOR_SLACK_BOT_TOKEN", "ambient-secret")
    parent = {f"ANCHOR_SLACK_{key}": "private" for key in ("BOT_TOKEN", "CHANNEL_ID", "USER_ID")}
    parent["ANCHOR_HUMAN_INPUT_STATE_PATH"] = str(tmp_path / "private.sqlite")
    child = {"ANCHOR_HOME": str(tmp_path), "ANCHOR_IMPLEMENTATION_RECEIPT": "required"}
    report = doctor(environment=child)["capabilities"]["workflow"]
    assert report["candidate_capture"] == "fresh_host_receipt_required"
    assert report["slack"] == "absent"
    assert report["independent_review"] == "review_record_meeting_project_minimum"
    assert compare_approval_environments(parent, child) == {
        "same_decision_path": False, "parent_slack": "configured_unverified", "child_slack": "absent",
    }
    legacy = {k.replace("ANCHOR_SLACK", "CW_SLACK"): v for k, v in parent.items()}
    assert compare_approval_environments(parent, legacy)["same_decision_path"]
    legacy["ANCHOR_SLACK_USER_ID"] = "private"
    assert compare_approval_environments(parent, legacy)["child_slack"] == "incomplete"
    assert "private" not in repr(doctor(environment={**child, **parent}))
    assert not list(tmp_path.iterdir())


def test_doctor_counts_open_task_stored_under_the_authority_canonical_root(tmp_path, monkeypatch):
    from odibi_anchor.codebase._task_authority import _canonical_path

    monkeypatch.setattr(os.path, "normcase", str.lower)  # Windows folds case; POSIX does not
    home = tmp_path / "home"
    target = tmp_path / "MixedCaseProject"
    target.mkdir()
    project = home / "workspace" / "projects" / "alpha"
    project.mkdir(parents=True)
    (project / "PROJECT.md").write_text(f"---\ntarget_root: {target}\n---\n", encoding="utf-8")
    with sqlite3.connect(home / ".agent_memory.db") as connection:
        connection.execute(
            "CREATE TABLE accepted_task_records (task_window_id TEXT PRIMARY KEY, project_id TEXT, target_root TEXT)"
        )
        connection.execute("CREATE TABLE accepted_task_events (task_window_id TEXT, event_type TEXT)")
        connection.execute(
            "INSERT INTO accepted_task_records VALUES ('ltw_open', 'alpha', ?)", (_canonical_path(target),)
        )

    result = doctor(environment={"ANCHOR_HOME": str(home), "ANCHOR_PROJECT_ID": "alpha",
                                 "ANCHOR_PROJECT_ROOT": str(target)})

    assert result["tasks"] == {"status": "observed", "count": 1, "implication": "task_rebind is available"}


def test_doctor_directs_unconfigured_databricks_to_portfolio_prepare(monkeypatch):
    monkeypatch.setattr(
        "odibi_anchor.startup.importlib.metadata.version",
        lambda _name: "0.138.0",
    )

    result = doctor(environment={
        "DATABRICKS_RUNTIME_VERSION": "serverless",
        "TOKEN": "secret",
    })

    assert result["read_only"] is True
    assert result["status"] == "attention"
    assert result["home"] == {"path": None, "exists": False, "status": "unconfigured"}
    assert result["database"] == {
        "path": None, "exists": False, "status": "unconfigured"
    }
    assert result["routing"]["status"] == "unconfigured"
    assert result["next_operation"] == {
        "operation": "portfolio.prepare",
        "required_inputs": ["config_path", "host_id", "project_id"],
        "command": (
            "anchor portfolio prepare --config <absolute-config> "
            "--host <host-id> --project <project-id>"
        ),
        "reason": (
            "Portfolio preparation selects local live state, durable snapshots, "
            "and the exact managed-project route. Do not set ANCHOR_HOME manually."
        ),
    }
    assert result["tasks"]["status"] == "unavailable"
    assert "secret" not in repr(result)


def test_doctor_reports_copy_ready_databricks_dependency_remediation(tmp_path, monkeypatch):
    home = tmp_path / "home"
    target = tmp_path / "target"
    target.mkdir()
    monkeypatch.setattr(startup_module, "__version__", "1.2.3")
    monkeypatch.setattr(
        "odibi_anchor.startup.importlib.metadata.version",
        lambda _name: "0.137.0",
    )

    result = doctor(environment={
        "ANCHOR_HOME": str(home),
        "ANCHOR_PROJECT_ID": "alpha",
        "ANCHOR_PROJECT_ROOT": str(target),
        "DATABRICKS_RUNTIME_VERSION": "serverless",
    })

    capability = result["capabilities"]["databricks_sdk"]
    assert capability == {
        "status": "outdated",
        "required": True,
        "minimum_version": "0.138.0",
        "installed_version": "0.137.0",
        "qualified": False,
        "install_command": '%pip install --no-cache-dir "odibi-anchor[databricks]==1.2.3"',
        "restart_required_after_install": True,
    }
    assert result["status"] == "attention"
    assert result["next_operation"] == {
        "operation": "install_dependency",
        "command": '%pip install --no-cache-dir "odibi-anchor[databricks]==1.2.3"',
        "restart_python": True,
        "reason": "Databricks durability requires the qualified Workspace Files API SDK.",
    }


def test_doctor_accepts_semantically_equivalent_databricks_sdk_version(tmp_path, monkeypatch):
    target = tmp_path / "target"
    target.mkdir()
    monkeypatch.setattr(
        "odibi_anchor.startup.importlib.metadata.version",
        lambda _name: "0.138",
    )

    result = doctor(environment={
        "ANCHOR_HOME": str(tmp_path / "home"),
        "ANCHOR_PROJECT_ID": "alpha",
        "ANCHOR_PROJECT_ROOT": str(target),
        "DATABRICKS_RUNTIME_VERSION": "serverless",
    })

    assert result["capabilities"]["databricks_sdk"]["qualified"] is True
    assert result["capabilities"]["databricks_sdk"]["install_command"] is None
    assert result["next_operation"]["operation"] == "register_project"


def test_install_guidance_copies_packaged_contract_and_rejects_collision(tmp_path):
    target = tmp_path / "target"
    target.mkdir()

    result = install_guidance(target)

    assert result["status"] == "installed"
    assert result["file_count"] > 2
    assert len(result["content_sha256"]) == 64
    assert (target / ".assistant" / "agent_bootstrap.py").is_file()
    assert (target / ".assistant_instructions.md").is_file()
    with pytest.raises(RuntimeError, match="destination collision"):
        install_guidance(target)


def test_assistant_launcher_uses_installed_package_without_source_checkout(tmp_path):
    repository = Path(__file__).resolve().parents[1]
    home = tmp_path / "home"
    target = tmp_path / "target"
    project = home / "workspace" / "projects" / "alpha"
    launcher = target / ".assistant" / "agent_bootstrap.py"
    project.mkdir(parents=True)
    launcher.parent.mkdir(parents=True)
    shutil.copy2(repository / ".assistant" / "agent_bootstrap.py", launcher)
    (project / "PROJECT.md").write_text(
        "---\nid: alpha\nname: alpha\nstatus: active\nproject_type: referenced\n"
        f"target_root: {target}\n---\n"
    )
    script = (
        "import json,runpy,sys; n=runpy.run_path(sys.argv[1]); "
        "print('RESULT='+json.dumps(n['BOOTSTRAP'],sort_keys=True))"
    )
    environment = {
        **os.environ,
        "ANCHOR_HOME": str(home),
        "ANCHOR_PROJECT_ROOT": str(target),
        "PYTHONPATH": str(repository / "src"),
    }
    environment.pop("ANCHOR_PROJECT_ID", None)
    environment.pop("ANCHOR_SOURCE_CHECKOUT", None)

    completed = subprocess.run(
        [sys.executable, "-B", "-c", script, str(launcher)],
        env=environment, capture_output=True, text=True, check=True,
    )
    result = json.loads(next(
        line.removeprefix("RESULT=") for line in completed.stdout.splitlines()
        if line.startswith("RESULT=")
    ))
    assert result["runtime"] == "installed_distribution"
    assert result["project_id"] == "alpha"
    assert result["target_root"] == str(target)


def test_assistant_launcher_resolves_exact_latest_stable_databricks_install(
    tmp_path, monkeypatch
):
    repository = Path(__file__).resolve().parents[1]
    host = tmp_path / "host"
    launcher = host / ".assistant" / "agent_bootstrap.py"
    launcher.parent.mkdir(parents=True)
    shutil.copy2(repository / ".assistant" / "agent_bootstrap.py", launcher)
    payload = {
        "releases": {
            "0.3.20": [{"yanked": False}],
            "0.4.0rc1": [{"yanked": False}],
            "9.9.9": [{"yanked": True}],
        }
    }
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *_args, **_kwargs: io.BytesIO(json.dumps(payload).encode()),
    )
    monkeypatch.setattr("importlib.metadata.version", lambda _name: "0.3.6")
    monkeypatch.setenv("DATABRICKS_RUNTIME_VERSION", "serverless")
    monkeypatch.delenv("ANCHOR_SOURCE_CHECKOUT", raising=False)

    with pytest.raises(RuntimeError) as raised:
        runpy.run_path(str(launcher))

    message = str(raised.value)
    assert '%pip install --no-cache-dir "odibi-anchor[databricks]==0.3.20"' in message
    # A just-published release can lag in pip's view; the launcher says so instead of letting
    # an agent guess --pre.
    assert "do not add --pre" in message
    assert "dbutils.library.restartPython()" in message
    assert "0.4.0rc1" not in message
    assert "9.9.9" not in message


def test_assistant_launcher_bootstraps_managed_project_from_id_only(
    tmp_path, monkeypatch, capsys
):
    import odibi_anchor

    repository = Path(__file__).resolve().parents[1]
    host = tmp_path / "host"
    target = tmp_path / "target"
    launcher = host / ".assistant" / "agent_bootstrap.py"
    config = host / ".odibi-anchor" / "anchor.toml"
    launcher.parent.mkdir(parents=True)
    config.parent.mkdir(parents=True)
    target.mkdir()
    shutil.copy2(repository / ".assistant" / "agent_bootstrap.py", launcher)
    config.write_text("managed by test\n", encoding="utf-8")
    packet = {
        "kind": "managed_startup_packet", "status": "ready", "project_id": "alpha",
        "target_root": str(target), "managed_artifact_actions": [],
        "next_required_action": "new_session",
    }
    observed = {}

    def fake_bootstrap_managed_project(**kwargs):
        observed.update(kwargs)
        return {
            "anchor": lambda *_args, **_kwargs: {}, "root": str(target), "manifest": None,
            "orientation": {"kind": "orientation"}, "startup_packet": packet,
            "preparation": {"environment": {"ANCHOR_HOME": str(tmp_path / "state")}},
        }

    monkeypatch.setattr(
        odibi_anchor, "bootstrap_managed_project", fake_bootstrap_managed_project
    )
    monkeypatch.delenv("DATABRICKS_RUNTIME_VERSION", raising=False)
    monkeypatch.delenv("ANCHOR_SOURCE_CHECKOUT", raising=False)
    monkeypatch.delenv("ANCHOR_PROJECT_ID", raising=False)

    namespace = runpy.run_path(
        str(launcher), init_globals={"ANCHOR_PROJECT_ID": "alpha"}
    )

    assert observed == {
        "config_path": config, "project_id": "alpha", "instruction_root": host,
        "create_if_missing": False, "project_root": None,
    }
    assert namespace["STARTUP_PACKET"] == packet
    assert namespace["BOOTSTRAP"]["runtime"] == "managed_installed_distribution"
    printed = capsys.readouterr().out
    assert 'ODIBI_ANCHOR_STARTUP={"kind": "managed_startup_packet"' in printed


def _legacy_db(path, *, overrides=None):
    from odibi_anchor.legacy_import import _LEGACY_V0110_SCHEMAS

    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE cw_schema_versions "
                       "(domain TEXT PRIMARY KEY,version INTEGER,schema_sha256 TEXT,applied_at TEXT)")
    values = dict(_LEGACY_V0110_SCHEMAS)
    values.update(overrides or {})
    connection.executemany(
        "INSERT INTO cw_schema_versions VALUES(?,?,?,?)",
        [(domain, version, checksum, "2026-09-10T00:00:00Z")
         for domain, (version, checksum) in values.items()],
    )
    connection.commit()
    connection.close()


def test_legacy_import_plans_without_mutation_then_backs_up_copies_and_launches(
    tmp_path, monkeypatch
):
    source = tmp_path / "cw"
    destination = tmp_path / "anchor"
    source.mkdir()
    _legacy_db(source / ".agent_memory.db")
    managed = source / "workspace" / "projects" / "managed-project"
    managed.mkdir(parents=True)
    (managed / "PROJECT.md").write_text(
        "---\nid: managed-project\nname: Managed\nstatus: active\n"
        f"project_type: \"managed\"\ntarget_root: \"{managed}\"\n---\n"
    )
    legacy_owner = managed / "continuity" / "v1" / "OWNER.json"
    legacy_owner.parent.mkdir(parents=True)
    legacy_owner.write_text("{}\n", encoding="utf-8")
    (source / "workspace" / "record.txt").write_text("legacy")
    source_digest = hashlib.sha256((source / ".agent_memory.db").read_bytes()).hexdigest()

    plan = plan_legacy_import(source, anchor_home=destination)
    assert not destination.exists()
    assert plan["live_history_imported"] is False
    result = apply_legacy_import(plan)

    assert result["status"] == "applied"
    assert result["history_disposition"] == "verified_backup_only"
    assert hashlib.sha256((source / ".agent_memory.db").read_bytes()).hexdigest() == source_digest
    assert (destination / "workspace" / "record.txt").read_text() == "legacy"
    assert not (destination / ".agent_memory.db").exists()
    backup = (destination / "legacy-import-backups" / plan["plan_id"].split(":", 1)[1]
              / ".agent_memory.db")
    assert backup.is_file()
    assert result["legacy_database_backup_sha256"] == hashlib.sha256(backup.read_bytes()).hexdigest()
    with sqlite3.connect(backup) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    imported = (destination / "workspace" / "projects" / "managed-project" / "PROJECT.md")
    assert f"target_root: {destination / 'workspace' / 'projects' / 'managed-project'}" in imported.read_text()
    assert (backup.parent / "workspace" / "projects" / "managed-project" /
            "continuity" / "v1" / "OWNER.json").is_file()
    assert not (imported.parent / "continuity").exists()

    monkeypatch.setenv("ANCHOR_HOME", str(destination))
    monkeypatch.setenv("ANCHOR_PROJECT_ID", "managed-project")
    monkeypatch.setenv("ANCHOR_PROJECT_ROOT", str(imported.parent))
    monkeypatch.setenv("ANCHOR_MEMORY_DB", str(destination / ".agent_memory.db"))
    anchor = launch(
        anchor_home=destination,
        project_id="managed-project",
        project_root=imported.parent,
    )
    assert anchor("status", output_format="dict")["runtime"]["route_binding"]["project_id"] == "managed-project"
    assert (imported.parent / "continuity" / "v1" / "OWNER.json").is_file()


def test_legacy_import_rejects_open_tasks_before_destination_mutation(tmp_path):
    source = tmp_path / "cw"
    destination = tmp_path / "anchor"
    source.mkdir()
    database = source / ".agent_memory.db"
    _legacy_db(database)
    (source / "workspace").mkdir()
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE accepted_task_records (task_window_id TEXT PRIMARY KEY)")
        connection.execute(
            "CREATE TABLE accepted_task_events "
            "(task_window_id TEXT,event_type TEXT)"
        )
        connection.execute("INSERT INTO accepted_task_records VALUES ('ltw_open')")

    with pytest.raises(RuntimeError, match="1 open task"):
        plan_legacy_import(source, anchor_home=destination)
    assert not destination.exists()


def test_legacy_import_fails_closed_on_collision_newer_schema_and_cw_env(tmp_path, monkeypatch):
    source = tmp_path / "selected"
    other = tmp_path / "implicit"
    destination = tmp_path / "anchor"
    source.mkdir()
    other.mkdir()
    destination.mkdir()
    (source / "workspace").mkdir()
    _legacy_db(source / ".agent_memory.db", overrides={"memory_lifecycle": (999, "f" * 64)})
    _legacy_db(other / ".agent_memory.db")
    monkeypatch.setenv("CW_HOME", str(other))

    with pytest.raises(RuntimeError, match="newer or incompatible"):
        plan_legacy_import(source, anchor_home=destination)

    (source / ".agent_memory.db").unlink()
    (destination / "workspace").mkdir()
    with pytest.raises(RuntimeError, match="destination collision"):
        plan_legacy_import(source, anchor_home=destination)


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ("project_type: referenced\n", "duplicate field"),
        ("", "unsupported project_type"),
    ],
)
def test_legacy_import_rejects_ambiguous_project_descriptors(tmp_path, extra, message):
    source = tmp_path / "cw"
    destination = tmp_path / "anchor"
    project = source / "workspace" / "projects" / "alpha"
    project.mkdir(parents=True)
    _legacy_db(source / ".agent_memory.db")
    kind = "unsupported" if not extra else "managed"
    (project / "PROJECT.md").write_text(
        f"---\nid: alpha\nproject_type: {kind}\n{extra}target_root: {project}\n---\n"
    )

    with pytest.raises(RuntimeError, match=message):
        plan_legacy_import(source, anchor_home=destination)
    assert not destination.exists()


def test_legacy_import_rejects_routing_quote_disagreement(tmp_path):
    source = tmp_path / "cw"
    project = source / "workspace" / "projects" / "alpha"
    project.mkdir(parents=True)
    _legacy_db(source / ".agent_memory.db")
    (project / "PROJECT.md").write_text(
        "---\nid: alpha\nproject_type: referenced\ntarget_root: \"/srv/project'\"\n---\n"
    )

    with pytest.raises(RuntimeError, match="ambiguous quoting"):
        plan_legacy_import(source, anchor_home=tmp_path / "anchor")


@pytest.mark.parametrize("entry", ["workspace", ".agent_memory.db"])
def test_legacy_import_rejects_symlinked_source_authority(tmp_path, entry):
    source = tmp_path / "cw"
    source.mkdir()
    real_workspace = tmp_path / "real-workspace"
    real_workspace.mkdir()
    real_database = tmp_path / "real.db"
    _legacy_db(real_database)
    if entry == "workspace":
        (source / "workspace").symlink_to(real_workspace, target_is_directory=True)
        shutil.copy2(real_database, source / ".agent_memory.db")
    else:
        (source / "workspace").mkdir()
        (source / ".agent_memory.db").symlink_to(real_database)

    with pytest.raises(RuntimeError, match="symlink"):
        plan_legacy_import(source, anchor_home=tmp_path / "anchor")


def test_legacy_import_rejects_dangling_destination_symlink(tmp_path):
    source = tmp_path / "cw"
    destination = tmp_path / "anchor"
    source.mkdir()
    (source / "workspace").mkdir()
    _legacy_db(source / ".agent_memory.db")
    destination.mkdir()
    (destination / "workspace").symlink_to(tmp_path / "missing", target_is_directory=True)

    with pytest.raises(RuntimeError, match="destination collision"):
        plan_legacy_import(source, anchor_home=destination)
    assert (destination / "workspace").is_symlink()


def test_legacy_import_rejects_symlinked_backup_destination(tmp_path):
    source = tmp_path / "cw"
    destination = tmp_path / "anchor"
    source.mkdir()
    (source / "workspace").mkdir()
    _legacy_db(source / ".agent_memory.db")
    plan = plan_legacy_import(source, anchor_home=destination)
    destination.mkdir()
    (destination / "legacy-import-backups").symlink_to(
        tmp_path / "outside", target_is_directory=True
    )

    with pytest.raises(RuntimeError, match="backup destination is a symlink"):
        apply_legacy_import(plan)
    assert not (tmp_path / "outside").exists()


def test_legacy_import_rollback_removes_only_entries_it_created(tmp_path, monkeypatch):
    source = tmp_path / "cw"
    destination = tmp_path / "anchor"
    source.mkdir()
    (source / "workspace").mkdir()
    (source / "workspace" / "record.txt").write_text("legacy")
    _legacy_db(source / ".agent_memory.db")
    plan = plan_legacy_import(source, anchor_home=destination)
    destination.mkdir()
    preserved = destination / "preserved.txt"
    preserved.write_text("keep")
    original_copytree = shutil.copytree

    def failing_copytree(source_path, target_path, *args, **kwargs):
        if Path(target_path) == destination / "workspace":
            (Path(target_path) / "partial.txt").write_text("partial")
            raise OSError("injected activation failure")
        return original_copytree(source_path, target_path, *args, **kwargs)

    monkeypatch.setattr("odibi_anchor.legacy_import.shutil.copytree", failing_copytree)
    with pytest.raises(OSError, match="injected activation failure"):
        apply_legacy_import(plan)

    assert preserved.read_text() == "keep"
    assert not (destination / "workspace").exists()


def test_legacy_import_does_not_delete_competing_destination(tmp_path, monkeypatch):
    source = tmp_path / "cw"
    destination = tmp_path / "anchor"
    source.mkdir()
    (source / "workspace").mkdir()
    _legacy_db(source / ".agent_memory.db")
    plan = plan_legacy_import(source, anchor_home=destination)
    target = destination / "workspace"
    original_mkdir = Path.mkdir
    injected = False

    def racing_mkdir(path, *args, **kwargs):
        nonlocal injected
        if path == target and not injected:
            injected = True
            original_mkdir(path)
            (path / "competing.txt").write_text("keep")
        return original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", racing_mkdir)
    with pytest.raises(FileExistsError):
        apply_legacy_import(plan)

    assert (target / "competing.txt").read_text() == "keep"


def test_legacy_import_detects_file_to_directory_snapshot_drift(tmp_path, monkeypatch):
    source = tmp_path / "cw"
    destination = tmp_path / "anchor"
    source.mkdir()
    workspace = source / "workspace"
    workspace.mkdir()
    changing = workspace / "changing"
    changing.write_text("")
    _legacy_db(source / ".agent_memory.db")
    plan = plan_legacy_import(source, anchor_home=destination)
    original_copytree = shutil.copytree
    injected = False

    def drifting_copytree(source_path, target_path, *args, **kwargs):
        nonlocal injected
        if Path(source_path) == workspace and not injected:
            injected = True
            changing.unlink()
            changing.mkdir()
        return original_copytree(source_path, target_path, *args, **kwargs)

    monkeypatch.setattr("odibi_anchor.legacy_import.shutil.copytree", drifting_copytree)
    with pytest.raises(RuntimeError, match="workspace changed"):
        apply_legacy_import(plan)

    assert not (destination / "workspace").exists()


def _isolated_anchor_environment(monkeypatch) -> dict[str, str]:
    environment = {
        name: value for name, value in os.environ.items() if not name.startswith("ANCHOR_")
    }
    monkeypatch.setattr(startup_module.os, "environ", environment)
    return environment


def _local_portfolio(instruction: Path, target: Path, state: Path, durable: Path) -> dict:
    return {
        "schema_version": 1,
        "authority": {"id": "owner", "trust_domain": "work"},
        "hosts": {"local": {
            "adapter": "amp", "local_state_root": str(state),
            "instruction_root": str(instruction), "durable_root": str(durable),
        }},
        "projects": {"alpha": {"targets": {"local": str(target)}}},
        "personas": {},
    }


def test_managed_bootstrap_times_every_phase_including_restore(tmp_path, monkeypatch):
    from odibi_anchor import durability

    instruction, target, durable = tmp_path / "instructions", tmp_path / "target", tmp_path / "durable"
    first_state, second_state = tmp_path / "state-a", tmp_path / "state-b"
    for directory in (instruction, target, durable):
        directory.mkdir()
    environment = _isolated_anchor_environment(monkeypatch)
    first_config, second_config = tmp_path / "first.toml", tmp_path / "second.toml"
    write_portfolio(first_config, _local_portfolio(instruction, target, first_state, durable))
    first = bootstrap_managed_project(
        config_path=first_config, project_id="alpha", instruction_root=instruction
    )
    durability.snapshot_state(
        source_db=first_state / ".agent_memory.db",
        source_artifacts=first_state / "workspace" / "projects",
        durable_root=durable, authority_id="owner",
    )
    for name in [name for name in environment if name.startswith("ANCHOR_")]:
        environment.pop(name)
    write_portfolio(second_config, _local_portfolio(instruction, target, second_state, durable))

    second = bootstrap_managed_project(
        config_path=second_config, project_id="alpha", instruction_root=instruction
    )

    # No snapshot existed yet: restore raised, preparation handled it, startup succeeded.
    first_restore = first["startup_packet"]["timings"]["phases"][3]["sub_phases"][0]
    assert (first_restore["phase"], first_restore["outcome"]) == ("restore", "raised")
    assert first["startup_packet"]["restore"]["status"] == "not_applicable"
    assert first["startup_packet"]["status"] == second["startup_packet"]["status"] == "ready"
    assert second["startup_packet"]["restore"]["action"] == "created"
    timings = second["startup_packet"]["timings"]
    json.dumps(timings)
    phases = {entry["phase"]: entry for entry in timings["phases"]}
    assert list(phases) == [
        "portfolio_load", "host_guidance", "local_state_identity", "runtime_preparation",
        "route_binding", "repository_provider", "init", "orient",
    ]
    assert {entry["outcome"] for entry in timings["phases"]} == {"ok"}
    assert [
        (entry["phase"], entry["outcome"]) for entry in phases["host_guidance"]["sub_phases"]
    ] == [("package_resources", "ok"), ("read", "ok"), ("verify", "ok"),
          ("publish", "not_required")]
    assert [
        (entry["phase"], entry["outcome"]) for entry in phases["runtime_preparation"]["sub_phases"]
    ] == [("restore", "ok")]
    assert all(
        isinstance(entry["elapsed_ms"], float) and entry["elapsed_ms"] >= 0
        for entry in timings["phases"]
    )
    attributed = sum(entry["elapsed_ms"] for entry in timings["phases"])
    assert timings["total_elapsed_ms"] >= attributed
    assert timings["unattributed_ms"] == pytest.approx(timings["total_elapsed_ms"] - attributed, abs=0.01)


def test_managed_bootstrap_failure_keeps_error_and_attaches_timings(tmp_path, monkeypatch):
    from odibi_anchor.host_setup import HostSetupError

    instruction, target = tmp_path / "instructions", tmp_path / "target"
    instruction.mkdir()
    target.mkdir()
    config = tmp_path / "anchor.toml"
    write_portfolio(config, _local_portfolio(instruction, target, tmp_path / "state", tmp_path))
    failure = HostSetupError("modified managed file: AGENTS.md")

    def failing_setup(root, adapter):
        raise failure

    monkeypatch.setattr("odibi_anchor.host_setup._setup_legacy_host", failing_setup)
    _isolated_anchor_environment(monkeypatch)

    with pytest.raises(HostSetupError) as raised:
        bootstrap_managed_project(config_path=config, project_id="alpha", instruction_root=instruction)

    assert raised.value is failure
    phases = cast(Any, raised.value).bootstrap_timings["phases"]
    assert [(entry["phase"], entry["outcome"]) for entry in phases] == [
        ("portfolio_load", "ok"), ("host_guidance", "raised"),
    ]
    assert phases[1]["error_type"] == "HostSetupError"


def _databricks_launcher(tmp_path, monkeypatch, *, installed: str = "0.3.24") -> tuple[Path, Path]:
    repository = Path(__file__).resolve().parents[1]
    host = tmp_path / "host"
    launcher = host / ".assistant" / "agent_bootstrap.py"
    launcher.parent.mkdir(parents=True)
    shutil.copy2(repository / ".assistant" / "agent_bootstrap.py", launcher)
    monkeypatch.setattr("importlib.metadata.version", lambda _name: installed)
    monkeypatch.setenv("DATABRICKS_RUNTIME_VERSION", "serverless")
    for name in (
        "ANCHOR_SOURCE_CHECKOUT", "ANCHOR_PACKAGE_VERSION", "ANCHOR_PORTFOLIO_CONFIG",
        "ANCHOR_PROJECT_ID", "ANCHOR_HOME", "ANCHOR_VERSION_CHECK_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    return host.resolve(), launcher


def _record_package_index_calls(monkeypatch) -> list[tuple]:
    calls: list[tuple] = []

    def urlopen(*args, **kwargs):
        calls.append(args)
        raise OSError("package index must not be called")

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    return calls


@pytest.mark.parametrize(
    "pins, expected, source",
    [
        ({"init": "0.3.30", "env": "0.3.31", "portfolio": "0.3.32"}, "0.3.30",
         "ANCHOR_PACKAGE_VERSION init global"),
        ({"env": "0.3.31", "portfolio": "0.3.32"}, "0.3.31",
         "ANCHOR_PACKAGE_VERSION environment variable"),
        ({"portfolio": "0.3.32"}, "0.3.32", "portfolio {config} hosts.databricks-work.package_version"),
    ],
)
def test_assistant_launcher_pin_skips_package_index_with_exact_install(
    tmp_path, monkeypatch, pins, expected, source
):
    host, launcher = _databricks_launcher(tmp_path, monkeypatch)
    calls = _record_package_index_calls(monkeypatch)
    config = host / ".odibi-anchor" / "anchor.toml"
    if "portfolio" in pins:
        write_portfolio(config, {
            "schema_version": 1,
            "authority": {"id": "owner", "trust_domain": "work"},
            "hosts": {"databricks-work": {
                "adapter": "databricks", "local_state_root": "/tmp/anchor-state",
                "instruction_root": str(host), "durable_root": "/Volumes/c/s/anchor",
                "package_version": pins["portfolio"],
            }},
            "projects": {}, "personas": {},
        })
    if "env" in pins:
        monkeypatch.setenv("ANCHOR_PACKAGE_VERSION", pins["env"])
    init_globals = {"ANCHOR_PROJECT_ID": "alpha"}
    if "init" in pins:
        init_globals["ANCHOR_PACKAGE_VERSION"] = pins["init"]

    with pytest.raises(RuntimeError) as raised:
        runpy.run_path(str(launcher), init_globals=init_globals)

    assert calls == []
    assert str(raised.value) == (
        f"Odibi Anchor requires the pinned release {expected} in this Python process "
        f"({source.format(config=config)}). Run "
        f'`%pip install --no-cache-dir "odibi-anchor[databricks]=={expected}"`, then '
        "`dbutils.library.restartPython()` and rerun this launcher. "
        f"Pinned: {expected}; installed: 0.3.24. "
        "If pip reports no matching distribution for a release published in the last few minutes, "
        "wait a minute and rerun the same command; do not add --pre (Anchor releases are never "
        "pre-releases)."
    )
    error = cast(Any, raised.value)
    assert error.error_code == "package_version_mismatch"
    assert error.copy_ready == f'%pip install --no-cache-dir "odibi-anchor[databricks]=={expected}"'


@pytest.mark.parametrize("pin", ["latest", "0.3", "0.3.24rc1", "0.3.23"])
def test_assistant_launcher_refuses_malformed_or_unsupported_pins(tmp_path, monkeypatch, pin):
    _host, launcher = _databricks_launcher(tmp_path, monkeypatch)
    calls = _record_package_index_calls(monkeypatch)

    with pytest.raises(RuntimeError) as raised:
        runpy.run_path(
            str(launcher), init_globals={"ANCHOR_PROJECT_ID": "alpha", "ANCHOR_PACKAGE_VERSION": pin}
        )

    assert cast(Any, raised.value).error_code == "package_version_pin_invalid"
    assert calls == []


def test_assistant_launcher_matching_pin_prepends_launcher_phase_timings(tmp_path, monkeypatch):
    import odibi_anchor

    host, launcher = _databricks_launcher(tmp_path, monkeypatch)
    calls = _record_package_index_calls(monkeypatch)
    monkeypatch.setattr(odibi_anchor, "__version__", "0.3.24")
    config = host / ".odibi-anchor" / "anchor.toml"
    config.parent.mkdir()
    config.write_text("managed by test\n", encoding="utf-8")
    packet = {
        "kind": "managed_startup_packet", "status": "ready", "project_id": "alpha",
        "timings": {"phases": [{"phase": "portfolio_load", "elapsed_ms": 1.0, "outcome": "ok"}]},
    }
    monkeypatch.setattr(odibi_anchor, "bootstrap_managed_project", lambda **_kwargs: {
        "anchor": lambda *_args, **_kwargs: {}, "root": str(tmp_path), "manifest": None,
        "orientation": {"kind": "orientation"}, "startup_packet": packet,
        "preparation": {"environment": {"ANCHOR_HOME": str(tmp_path / "state")}},
    })

    namespace = runpy.run_path(
        str(launcher),
        init_globals={"ANCHOR_PROJECT_ID": "alpha", "ANCHOR_PACKAGE_VERSION": "0.3.24"},
    )

    timings = namespace["STARTUP_PACKET"]["timings"]
    assert [(entry["phase"], entry.get("scope")) for entry in timings["phases"]] == [
        ("portfolio_discovery", "launcher"), ("version_check", "launcher"),
        ("package_import", "launcher"), ("portfolio_load", None),
    ]
    version_check = timings["phases"][1]
    assert {key: version_check[key] for key in ("outcome", "policy", "required", "installed")} == {
        "outcome": "ok", "policy": "pinned", "required": "0.3.24", "installed": "0.3.24",
    }
    assert timings["launcher_elapsed_ms"] >= 0
    assert calls == []


def test_assistant_launcher_package_index_timeout_is_structured(tmp_path, monkeypatch):
    import urllib.error

    _host, launcher = _databricks_launcher(tmp_path, monkeypatch)

    def timed_out(*_args, **_kwargs):
        raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.setattr("urllib.request.urlopen", timed_out)
    monkeypatch.setenv("ANCHOR_VERSION_CHECK_TIMEOUT_SECONDS", "2")

    with pytest.raises(TimeoutError) as raised:
        runpy.run_path(str(launcher), init_globals={"ANCHOR_PROJECT_ID": "alpha"})

    error = cast(Any, raised.value)
    assert error.error_code == "bootstrap_phase_timeout"
    assert {key: error.context[key] for key in ("phase", "layer", "item", "limit_seconds")} == {
        "phase": "version_check", "layer": "pypi",
        "item": "https://pypi.org/pypi/odibi-anchor/json", "limit_seconds": 2.0,
    }
    assert error.next_operation["environment"] == {"ANCHOR_VERSION_CHECK_TIMEOUT_SECONDS": "4"}


def test_assistant_launcher_missing_portfolio_lists_every_searched_path(tmp_path, monkeypatch):
    repository = Path(__file__).resolve().parents[1]
    host = tmp_path / "host"
    launcher = host / ".assistant" / "agent_bootstrap.py"
    launcher.parent.mkdir(parents=True)
    shutil.copy2(repository / ".assistant" / "agent_bootstrap.py", launcher)
    for name in ("DATABRICKS_RUNTIME_VERSION", "ANCHOR_HOME", "ANCHOR_SOURCE_CHECKOUT",
                 "ANCHOR_PROJECT_ID"):
        monkeypatch.delenv(name, raising=False)
    explicit = tmp_path / "elsewhere" / "anchor.toml"
    monkeypatch.setenv("ANCHOR_PORTFOLIO_CONFIG", str(explicit))
    default = host.resolve() / ".odibi-anchor" / "anchor.toml"
    default.parent.mkdir()
    default.write_text("present, but lower precedence than the environment\n")

    with pytest.raises(RuntimeError) as raised:
        runpy.run_path(str(launcher), init_globals={"ANCHOR_PROJECT_ID": "alpha"})

    error = cast(Any, raised.value)
    assert error.error_code == "managed_portfolio_not_found"
    assert error.context["searched_paths"] == [
        {"precedence": 1, "source": "ANCHOR_PORTFOLIO_CONFIG init global",
         "path": None, "status": "unset"},
        {"precedence": 2, "source": "ANCHOR_PORTFOLIO_CONFIG environment variable",
         "path": str(explicit), "exists": False, "status": "selected_missing"},
        {"precedence": 3,
         "source": "instruction-root default (<launcher>/../.odibi-anchor/anchor.toml)",
         "path": str(default), "exists": True, "status": "not_consulted_lower_precedence"},
    ]
    message = str(error)
    assert message.index(str(explicit)) < message.index(str(default))
    assert "ANCHOR_PORTFOLIO_CONFIG init global or environment variable" in message
    assert '"ANCHOR_PORTFOLIO_CONFIG"' in error.copy_ready.replace("'", '"')


def test_bootstrap_benchmark_reports_each_fresh_process_run(tmp_path):
    launcher = tmp_path / ".assistant" / "agent_bootstrap.py"
    launcher.parent.mkdir()
    launcher.write_text(
        "STARTUP_PACKET = {'status': 'ready', 'project_id': ANCHOR_PROJECT_ID,\n"
        "    'restore': {'status': 'not_applicable'}, 'timings': {'phases': [\n"
        "        {'phase': 'host_guidance', 'elapsed_ms': 2.5, 'outcome': 'ok',\n"
        "         'sub_phases': [{'phase': 'read', 'elapsed_ms': 1.5, 'outcome': 'ok'}]}]}}\n",
        encoding="utf-8",
    )
    benchmark = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts" / "bootstrap_benchmark.py")
    )

    report = benchmark["run_benchmark"](launcher=str(launcher), project_id="alpha", runs=2)

    assert [(run["run"], run["ok"], run["classification"]) for run in report["runs"]] == [
        (1, True, "warm_state"), (2, True, "warm_state"),
    ]
    assert report["runs"][0]["packet"]["project_id"] == "alpha"
    assert report["phase_summary"]["host_guidance"]["count"] == 2
    assert report["phase_summary"]["host_guidance.read"]["median_ms"] == 1.5


def _local_durable_portfolio(tmp_path):
    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    state = tmp_path / "state"
    durable = tmp_path / "durable"
    target.mkdir()
    durable.mkdir()
    write_portfolio(config, {
        "schema_version": 1,
        "authority": {"id": "work", "trust_domain": "work"},
        "hosts": {"local": {
            "adapter": "amp", "local_state_root": str(state), "durable_root": str(durable),
        }},
        "projects": {"alpha": {"targets": {"local": str(target)}}},
        "personas": {},
    })
    return config, target, state, durable


def _published_lineage(state, target, durable):
    from odibi_anchor import durability

    register_project(anchor_home=state, project_id="alpha", project_root=target)
    database = state / ".agent_memory.db"
    projects = state / "workspace" / "projects"
    (projects / "alpha" / "problems" / "P-1.md").write_text("# Recovered\n")
    durability.ensure_database_authority(
        database, authority_id="work", trust_domain="work", initialize=True
    )
    snapshot = durability.snapshot_state(
        source_db=database, source_artifacts=projects, durable_root=durable, authority_id="work",
    )
    shutil.rmtree(state)
    return snapshot


def test_prepare_portfolio_runtime_first_use_and_missing_lineage_are_distinguished(tmp_path):
    config, target, state, durable = _local_durable_portfolio(tmp_path)

    first = prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")
    assert first["restore"]["classification"] == "no_lineage"
    assert first["authority"]["status"] == "initialized"

    shutil.rmtree(state)
    snapshot = _published_lineage(state, target, durable)
    for manifest in (durable / "work" / "snapshots").glob("*.manifest.json"):
        manifest.unlink()
    assert snapshot["authority_marker"] == "created"

    with pytest.raises(RuntimeError, match="durable lineage is missing") as caught:
        prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")
    assert cast(Any, caught.value).error_code == "durable_lineage_missing"
    assert not (state / ".agent_memory.db").exists()


def test_prepare_databricks_runtime_fails_closed_when_volume_root_is_not_found(
    tmp_path, monkeypatch
):
    from odibi_anchor import durability

    class NotFound(Exception):
        pass

    class MissingVolume:
        def list_directory_contents(self, path):
            raise NotFound(path)

        def get_directory_metadata(self, path):
            raise NotFound(path)

    config = tmp_path / "anchor.toml"
    target = tmp_path / "target"
    state = tmp_path / "state"
    target.mkdir()
    write_portfolio(config, {
        "schema_version": 1,
        "authority": {"id": "work", "trust_domain": "work"},
        "hosts": {"serverless": {
            "adapter": "databricks", "local_state_root": str(state),
            "durable_root": "/Volumes/catalog/schema/missing",
        }},
        "projects": {"alpha": {"targets": {"serverless": str(target)}}},
        "personas": {},
    })
    monkeypatch.setattr(durability, "_databricks_files_api", MissingVolume)
    monkeypatch.setattr(
        durability, "_is_databricks_not_found", lambda error: isinstance(error, NotFound)
    )

    with pytest.raises(FileNotFoundError, match="not found") as caught:
        prepare_portfolio_runtime(config_path=config, host_id="serverless", project_id="alpha")

    assert cast(Any, caught.value).error_code == "durable_root_unavailable"
    assert cast(Any, caught.value).context["durable_root"] == "/Volumes/catalog/schema/missing"
    assert not list(tmp_path.glob("state*/.agent_memory.db"))


@pytest.mark.parametrize("recovery", ["resume", "abandon"])
def test_prepare_portfolio_runtime_reports_incomplete_restore_with_public_recovery(
    tmp_path, monkeypatch, recovery
):
    from odibi_anchor import cli, durability

    config, target, state, durable = _local_durable_portfolio(tmp_path)
    snapshot = _published_lineage(state, target, durable)
    database = state / ".agent_memory.db"
    projects = state / "workspace" / "projects"
    real_publish = durability._publish_file_exclusive

    def fail_database(source, destination):
        if destination == database:
            raise OSError("simulated database publication failure")
        real_publish(source, destination)

    monkeypatch.setattr(durability, "_publish_file_exclusive", fail_database)
    with pytest.raises(RuntimeError, match="restore is incomplete") as through_timed_call:
        prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")
    monkeypatch.setattr(durability, "_publish_file_exclusive", real_publish)
    # Raised inside timed_call("restore", ...); the recovery contract must survive it.
    assert cast(Any, through_timed_call.value).error_code == "restore_incomplete"
    assert cast(Any, through_timed_call.value).next_operations

    with pytest.raises(RuntimeError, match="restore is incomplete") as caught:
        prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")
    error = cast(Any, caught.value)
    assert error.error_code == "restore_incomplete"
    assert error.context["snapshot_id"] == snapshot["manifest"]["snapshot_id"]
    assert not database.exists()
    operation = {item["operation"]: item for item in error.next_operations}[f"{recovery}_restore"]
    assert cli.main(shlex.split(operation["copy_ready"])[1:]) == 0

    result = prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")
    assert database.is_file()
    if recovery == "resume":
        assert result["restore"]["classification"] == "local_present"
    else:
        assert result["restore"]["classification"] == "restored"
        assert len(list(projects.parent.glob("projects.restore-abandoned-*/projects"))) == 1
    assert (projects / "alpha" / "problems" / "P-1.md").read_text() == "# Recovered\n"
    assert not (projects / ".odibi-anchor-restore-owner.json").exists()


def _portfolio_with_target(config, state, target, instruction=None):
    host = {"adapter": "amp", "local_state_root": str(state)}
    if instruction is not None:
        host["instruction_root"] = str(instruction)
    payload = {
        "schema_version": 1,
        "authority": {"id": "work", "trust_domain": "work"},
        "hosts": {"local": host},
        "projects": {"alpha": {"targets": {"local": str(target)}}},
        "personas": {},
    }
    expected = hashlib.sha256(config.read_bytes()).hexdigest() if config.exists() else None
    write_portfolio(config, payload, expected_sha256=expected)


@pytest.mark.parametrize("old_target_exists", [False, True])
def test_managed_bootstrap_surfaces_route_target_conflict_with_portfolio_context(
    tmp_path, monkeypatch, old_target_exists
):
    config = tmp_path / "anchor.toml"
    state = tmp_path / "state"
    instruction = tmp_path / "instructions"
    old_target = tmp_path / "old" / "alpha"
    new_target = tmp_path / "projects" / "alpha"
    instruction.mkdir()
    old_target.mkdir(parents=True)
    new_target.mkdir(parents=True)
    _isolated_anchor_environment(monkeypatch)
    monkeypatch.setattr("odibi_anchor.host_setup._setup_legacy_host", lambda *_args, **_kwargs: {})
    _portfolio_with_target(config, state, old_target, instruction)
    prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")
    descriptor = state / "workspace" / "projects" / "alpha" / "PROJECT.md"
    before = descriptor.read_bytes()
    if not old_target_exists:
        old_target.rmdir()
    _portfolio_with_target(config, state, new_target, instruction)

    with pytest.raises(ValueError, match="route_target_conflict") as prepared:
        prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")
    with pytest.raises(ValueError, match="route_target_conflict") as launched:
        launch(anchor_home=state, project_id="alpha", project_root=new_target)
    with pytest.raises(ValueError, match="route_target_conflict") as bootstrapped:
        bootstrap_managed_project(
            config_path=config, project_id="alpha", instruction_root=instruction,
        )

    classification = "ambiguous" if old_target_exists else "probable_move"
    context = prepared.value.context
    assert prepared.value.error_code == "route_target_conflict"
    assert context["classification"] == classification
    assert context["requested_target"] == str(new_target.resolve())
    assert context["descriptor_target"] == str(old_target.resolve())
    assert context["artifact_root"] == str(descriptor.parent.resolve())
    assert context["config_path"] == str(config.resolve())
    assert context["host_id"] == "local"
    assert prepared.value.next_operations == []
    assert launched.value.error_code == "route_target_conflict"
    assert launched.value.context["classification"] == classification
    # Bootstrap phase timing wrappers re-raise the same structured error.
    assert bootstrapped.value.error_code == "route_target_conflict"
    assert bootstrapped.value.context == context
    assert isinstance(bootstrapped.value.bootstrap_timings, dict)
    assert descriptor.read_bytes() == before


def test_managed_bootstrap_refuses_damaged_referenced_descriptor(tmp_path):
    config = tmp_path / "anchor.toml"
    state = tmp_path / "state"
    target = tmp_path / "target"
    target.mkdir()
    _portfolio_with_target(config, state, target)
    prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")
    artifact = state / "workspace" / "projects" / "alpha"
    descriptor = artifact / "PROJECT.md"
    descriptor.write_text("# Alpha\n\nAn agent replaced the managed descriptor.\n")
    before = descriptor.read_bytes()

    with pytest.raises(ValueError, match="managed_descriptor_damaged") as prepared:
        prepare_portfolio_runtime(config_path=config, host_id="local", project_id="alpha")
    with pytest.raises(ValueError, match="managed_descriptor_damaged"):
        launch(anchor_home=state, project_id="alpha", project_root=target)

    context = prepared.value.context
    assert context["integrity_status"] == "missing_frontmatter"
    assert context["requested_target"] == str(target.resolve())
    assert context["artifact_root"] == str(artifact.resolve())
    assert context["config_path"] == str(config.resolve())
    assert "conflicts with target hint" not in str(prepared.value)
    assert descriptor.read_bytes() == before


def test_set_target_after_launch_requires_migration_and_keeps_project_bootable(
    tmp_path, monkeypatch
):
    from odibi_anchor._dispatcher._project import project_action

    home = tmp_path / "home"
    target = tmp_path / "target"
    replacement = tmp_path / "replacement"
    target.mkdir()
    replacement.mkdir()
    for name in ("ANCHOR_HOME", "ANCHOR_PROJECT_ID", "ANCHOR_PROJECT_ROOT"):
        monkeypatch.delenv(name, raising=False)
    register_project(anchor_home=home, project_id="alpha", project_root=target)
    assert callable(launch(anchor_home=home, project_id="alpha", project_root=target))
    descriptor = home / "workspace" / "projects" / "alpha" / "PROJECT.md"
    before = descriptor.read_bytes()

    with pytest.raises(ValueError, match="project_retarget_requires_migration") as refused:
        project_action(home, "set_target", "alpha", target=replacement, output_format="dict")

    owner = descriptor.parent / "continuity" / "v1" / "OWNER.json"
    assert refused.value.error_code == "project_retarget_requires_migration"
    assert refused.value.context["invalidated"]["continuity_owner"] == {
        "path": str(owner.resolve()), "target_root": str(target.resolve()),
    }
    assert descriptor.read_bytes() == before
    relaunched = launch(anchor_home=home, project_id="alpha", project_root=target)
    assert relaunched("status", output_format="dict")["runtime"]["route_binding"]["target_root"] == str(
        target.resolve()
    )
