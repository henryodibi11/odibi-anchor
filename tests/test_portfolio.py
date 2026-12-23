from __future__ import annotations

import hashlib
import os
from copy import deepcopy

import pytest

from odibi_anchor import portfolio as portfolio_module
from odibi_anchor.portfolio import (
    add_project,
    load_portfolio,
    load_portfolio_document,
    resolve_project,
    scaffold_portfolio,
    validate_portfolio,
    write_portfolio,
)


def _portfolio(tmp_path):
    return {
        "schema_version": 1,
        "authority": {"id": "odibi", "trust_domain": "work"},
        "hosts": {
            "amp-host": {"adapter": "amp", "local_state_root": str(tmp_path / "state")},
            "remote": {"adapter": "claude", "local_state_root": "/remote/state"},
        },
        "projects": {
            "alpha": {
                "repository": "https://example.invalid/alpha.git",
                "artifact_namespace": "alpha",
                "targets": {"amp-host": str(tmp_path / "alpha"), "remote": "/remote/missing"},
            }
        },
        "personas": {"reviewer": {"task_mode": "review", "memory_scope": "project"}},
    }


def test_setup_digest_covers_parsed_bytes_even_when_config_changes(tmp_path, monkeypatch):
    path = tmp_path / "anchor.toml"
    original = write_portfolio(path, _portfolio(tmp_path))
    parse = portfolio_module.tomllib.loads

    def concurrent_update(text):
        parsed = parse(text)
        path.write_text(text + "\n# owner change\n", encoding="utf-8")
        return parsed

    monkeypatch.setattr(portfolio_module.tomllib, "loads", concurrent_update)
    snapshot = load_portfolio_document(path)
    assert snapshot["sha256"] == original["sha256"]
    with pytest.raises(ValueError, match="base digest changed"):
        write_portfolio(path, snapshot["portfolio"], expected_sha256=snapshot["sha256"])


def test_deterministic_bytes_ignore_dictionary_insertion_order(tmp_path):
    first = _portfolio(tmp_path)
    second = {
        "personas": first["personas"],
        "projects": first["projects"],
        "hosts": dict(reversed(list(first["hosts"].items()))),
        "authority": {"trust_domain": "work", "id": "odibi"},
        "schema_version": 1,
    }
    one, two = tmp_path / "one.toml", tmp_path / "two.toml"
    assert write_portfolio(one, first)["sha256"] == write_portfolio(two, second)["sha256"]
    assert one.read_bytes() == two.read_bytes()


def test_retention_configuration_round_trips_and_resolves_to_environment(tmp_path):
    path = tmp_path / "anchor.toml"
    portfolio = _portfolio(tmp_path)
    portfolio["durability"] = {
        "retention": {"days": 7, "minimum_snapshots": 3}
    }

    write_portfolio(path, portfolio)
    loaded = load_portfolio(path)
    resolved = resolve_project(loaded, host_id="amp-host", project_id="alpha")

    assert loaded["durability"]["retention"] == {
        "days": 7,
        "minimum_snapshots": 3,
    }
    assert resolved["environment"]["ANCHOR_RETENTION_DAYS"] == "7"
    assert resolved["environment"]["ANCHOR_RETENTION_MINIMUM_SNAPSHOTS"] == "3"
    assert "[durability.retention]" in path.read_text()


def test_review_minimum_round_trips_resolves_and_rejects_unknown_methods(tmp_path):
    import json

    path = tmp_path / "anchor.toml"
    portfolio = _portfolio(tmp_path)
    minimum = {"low": "separate_session_declared", "high": "human"}
    portfolio["projects"]["alpha"]["review_minimum"] = minimum
    write_portfolio(path, portfolio)
    loaded = load_portfolio(path)
    assert loaded["projects"]["alpha"]["review_minimum"] == minimum
    assert json.loads(resolve_project(loaded, host_id="amp-host", project_id="alpha")["environment"][
        "ANCHOR_REVIEW_MINIMUM"]) == minimum
    for bad, message in (({"low": "trust_me"}, "must be one of"), ({"urgent": "human"}, "urgent")):
        portfolio["projects"]["alpha"]["review_minimum"] = bad
        with pytest.raises(ValueError, match=message):
            write_portfolio(tmp_path / "bad.toml", portfolio)


def test_test_python_round_trips_and_resolves_only_for_its_host(tmp_path):
    path = tmp_path / "anchor.toml"
    portfolio = _portfolio(tmp_path)
    python = str(tmp_path / "alpha" / ".venv" / "bin" / "python")
    portfolio["projects"]["alpha"]["test_python"] = {"amp-host": python}

    write_portfolio(path, portfolio)
    loaded = load_portfolio(path)

    assert loaded["projects"]["alpha"]["test_python"] == {"amp-host": python}
    assert '[projects."alpha".test_python]' in path.read_text()
    assert resolve_project(loaded, host_id="amp-host", project_id="alpha")["environment"][
        "ANCHOR_TEST_PYTHON"] == python
    assert "ANCHOR_TEST_PYTHON" not in resolve_project(loaded, host_id="remote", project_id="alpha")["environment"]
    portfolio["projects"]["alpha"]["test_python"] = {"amp-host": "relative/python"}
    with pytest.raises(ValueError, match=r"test_python\.amp-host must be a non-empty absolute path"):
        write_portfolio(tmp_path / "bad.toml", portfolio)


@pytest.mark.parametrize(
    "retention, message",
    [
        ({"days": 7}, "requires days and minimum_snapshots"),
        ({"days": 0, "minimum_snapshots": 3}, "days must be an integer"),
        ({"days": 7, "minimum_snapshots": True}, "minimum_snapshots must be an integer"),
    ],
)
def test_retention_configuration_rejects_partial_or_unbounded_values(
    tmp_path, retention, message
):
    portfolio = _portfolio(tmp_path)
    portfolio["durability"] = {"retention": retention}

    with pytest.raises(ValueError, match=message):
        validate_portfolio(portfolio)


def test_scaffold_is_commented_and_truthfully_incomplete(tmp_path):
    path = tmp_path / "anchor.toml"
    result = scaffold_portfolio(path, host_id="amp", adapter="amp", target_root="/work/repo")
    assert path.read_text().startswith("# Odibi Anchor PortfolioV1")
    assert result["validation"]["status"] == "incomplete"
    assert {item["field"] for item in result["validation"]["required_missing"]} >= {
        "authority.id",
        "hosts.amp.local_state_root",
        "projects.id",
    }
    assert result["next_operation"]["operation"] == "supply_field"


def test_scaffold_can_create_launch_ready_databricks_portfolio(tmp_path):
    path = tmp_path / "anchor.toml"
    result = scaffold_portfolio(
        path,
        host_id="databricks-work",
        adapter="databricks",
        target_root="/Workspace/Users/name/project",
        project_id="project",
        authority_id="enterprise-analytics",
        local_state_root="/tmp/odibi-anchor",
        instruction_root="/Workspace/Users/name",
        durable_root="/Volumes/catalog/schema/odibi-anchor",
    )

    assert result["validation"]["status"] == "valid"
    assert result["portfolio"]["incomplete_fields"] == []
    assert result["portfolio"]["hosts"]["databricks-work"] == {
        "adapter": "databricks",
        "local_state_root": "/tmp/odibi-anchor",
        "instruction_root": "/Workspace/Users/name",
        "durable_root": "/Volumes/catalog/schema/odibi-anchor",
    }


def test_exact_resolution_and_explicit_mismatch(tmp_path):
    portfolio = _portfolio(tmp_path)
    target = str(tmp_path / "alpha")
    assert resolve_project(portfolio, host_id="amp-host", target_root=target)["binding_inputs"] == {
        "host_id": "amp-host",
        "project_id": "alpha",
        "target_root": target,
    }
    assert resolve_project(portfolio, host_id="amp-host", project_id="alpha")["binding_source"] == "explicit_project"
    with pytest.raises(ValueError, match="does not match"):
        resolve_project(portfolio, host_id="amp-host", project_id="alpha", target_root="/wrong")
    with pytest.raises(ValueError, match="ambient selectors"):
        resolve_project(portfolio, host_id="amp-host")


def test_duplicate_roots_fail_closed_as_ambiguous_authority(tmp_path):
    portfolio = _portfolio(tmp_path)
    portfolio["projects"]["beta"] = {
        "repository": "beta",
        "artifact_namespace": "beta",
        "targets": {"amp-host": str(tmp_path / "alpha")},
    }
    with pytest.raises(ValueError, match="duplicate target root"):
        validate_portfolio(portfolio)


@pytest.mark.parametrize(
    "text, message",
    [
        ("schema_version = 2\n", "unsupported"),
        ("schema_version = 1\nunknown = true\n", "unknown"),
        ("schema_version = 1\nschema_version = 1\n", "invalid PortfolioV1 TOML"),
        ("schema_version = 1\napi_key = 'nope'\n", "forbidden|unknown"),
        ("schema_version = 1\nactive_project = 'alpha'\n", "active-project|unknown"),
        (
            "schema_version = 1\n[personas.bad]\npermission = 'admin'\n",
            "routing/permission",
        ),
    ],
)
def test_unsupported_unknown_duplicate_secret_selector_and_persona_authority(tmp_path, text, message):
    path = tmp_path / "anchor.toml"
    path.write_text(text)
    with pytest.raises(ValueError, match=message):
        load_portfolio(path)


def test_explicit_path_symlink_and_size_contracts(tmp_path):
    with pytest.raises(ValueError, match="absolute"):
        load_portfolio("anchor.toml")
    with pytest.raises(ValueError, match="single-line"):
        load_portfolio("/tmp/a\nb")
    large = tmp_path / "large.toml"
    large.write_bytes(b"x" * (1024 * 1024 + 1))
    with pytest.raises(ValueError, match="1 MiB"):
        load_portfolio(large)
    target, link = tmp_path / "real.toml", tmp_path / "link.toml"
    target.write_text("schema_version = 1\n")
    link.symlink_to(target)
    with pytest.raises(ValueError, match="symlink"):
        load_portfolio(link)


def test_stale_cas_and_validation_failure_preserve_existing_bytes(tmp_path):
    path = tmp_path / "anchor.toml"
    portfolio = _portfolio(tmp_path)
    digest = write_portfolio(path, portfolio)["sha256"]
    before = path.read_bytes()
    with pytest.raises(ValueError, match="base digest changed"):
        write_portfolio(path, portfolio, expected_sha256="0" * 64)
    assert path.read_bytes() == before
    broken = deepcopy(portfolio)
    broken["hosts"]["amp-host"]["local_state_root"] = "relative"
    with pytest.raises(ValueError, match="absolute"):
        write_portfolio(path, broken, expected_sha256=digest)
    assert path.read_bytes() == before
    assert not list(tmp_path.glob(".anchor.toml.*.tmp"))


def test_add_project_uses_cas_and_rejects_duplicate_id_and_root(tmp_path):
    path = tmp_path / "anchor.toml"
    portfolio = _portfolio(tmp_path)
    initial = write_portfolio(path, portfolio)["sha256"]
    result = add_project(
        path,
        project_id="beta",
        host_id="amp-host",
        target_root=str(tmp_path / "beta"),
        repository="beta",
        artifact_namespace="beta",
        expected_sha256=initial,
    )
    assert result["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    document = load_portfolio_document(path)
    assert document["sha256"] == result["sha256"]
    assert "beta" in document["portfolio"]["projects"]
    assert result["next_operation"] == {
        "operation": "portfolio.prepare",
        "arguments": {
            "config_path": str(path),
            "host_id": "amp-host",
            "project_id": "beta",
        },
        "reason": "Prepare and register the newly configured exact project route.",
    }
    with pytest.raises(ValueError, match="already exists"):
        add_project(path, project_id="beta", host_id="amp-host", target_root="/other")
    with pytest.raises(ValueError, match="duplicate target root"):
        add_project(
            path,
            project_id="gamma",
            host_id="amp-host",
            target_root=str(tmp_path / "alpha"),
            repository="gamma",
            artifact_namespace="gamma",
        )


def test_project_metadata_is_optional_and_configured_is_not_claimed_verified(tmp_path):
    portfolio = _portfolio(tmp_path)
    del portfolio["projects"]["alpha"]["repository"]
    del portfolio["projects"]["alpha"]["artifact_namespace"]

    result = validate_portfolio(portfolio)

    assert result["status"] == "valid"
    assert result["prefilled_verified"] == []
    assert {item["field"] for item in result["not_applicable"]} >= {
        "projects.alpha.repository",
        "projects.alpha.artifact_namespace",
    }


def test_windows_paths_are_portable_and_case_insensitive(tmp_path):
    portfolio = _portfolio(tmp_path)
    portfolio["projects"]["alpha"]["targets"]["remote"] = r"C:\\Work\\Alpha"
    assert resolve_project(
        portfolio, host_id="remote", target_root=r"c:\\work\\alpha"
    )["project_id"] == "alpha"


def test_persona_defaults_are_advisory_and_do_not_change_binding(tmp_path):
    result = resolve_project(
        _portfolio(tmp_path), host_id="amp-host", project_id="alpha", persona_id="reviewer"
    )
    assert result["persona"] == {
        "persona_id": "reviewer", "advisory": True,
        "task_mode": "review", "memory_scope": "project",
    }
    assert result["binding_inputs"]["project_id"] == "alpha"


@pytest.mark.parametrize("project_id", [" beta ", "Beta", "beta_project", "beta.project"])
def test_project_ids_must_be_canonical_before_add(tmp_path, project_id):
    path = tmp_path / "anchor.toml"
    write_portfolio(path, _portfolio(tmp_path))
    with pytest.raises(ValueError, match="canonical lowercase hyphenated"):
        add_project(
            path, project_id=project_id, host_id="amp-host",
            target_root=str(tmp_path / "beta"),
        )


def test_windows_config_publication_skips_directory_descriptor_fsync(
    tmp_path, monkeypatch
):
    path = tmp_path / "anchor.toml"
    real_open = portfolio_module.os.open

    def guarded_open(candidate, flags, *args, **kwargs):
        if candidate == path.parent and flags == os.O_RDONLY:
            raise AssertionError("Windows must not open a directory descriptor")
        return real_open(candidate, flags, *args, **kwargs)

    monkeypatch.setattr(portfolio_module, "_IS_WINDOWS", True)
    monkeypatch.setattr(portfolio_module.os, "open", guarded_open)

    result = write_portfolio(path, _portfolio(tmp_path))
    assert result["status"] == "written"


def test_only_requested_host_paths_are_probed(tmp_path, monkeypatch):
    portfolio = _portfolio(tmp_path)
    visited = []
    original = os.stat

    def recording_stat(path, *args, **kwargs):
        visited.append(os.fspath(path))
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", recording_stat)
    result = validate_portfolio(portfolio, host_id="amp-host")
    assert result["selected_host"]["targets"][0]["exists"] is False
    assert "/remote/missing" not in visited


def test_host_package_version_pin_round_trips_and_is_documented(tmp_path):
    path = tmp_path / "anchor.toml"
    portfolio = _portfolio(tmp_path)
    portfolio["hosts"]["amp-host"]["package_version"] = "0.3.24"

    write_portfolio(path, portfolio)
    loaded = load_portfolio(path)
    validation = validate_portfolio(loaded, host_id="amp-host")

    assert loaded["hosts"]["amp-host"]["package_version"] == "0.3.24"
    assert 'package_version = "0.3.24"' in path.read_text()
    assert "hosts.amp-host.package_version" in {item["field"] for item in validation["configured"]}
    assert "package_version" in portfolio_module.portfolio_schema()["hosts"]["optional"]
    # Additive: a portfolio without the pin is unchanged and still valid.
    assert "package_version" not in load_portfolio(write_portfolio(
        tmp_path / "plain.toml", _portfolio(tmp_path)
    )["path"])["hosts"]["amp-host"]


@pytest.mark.parametrize("pin", ["latest", "0.3", "0.3.24rc1", "v0.3.24", "00.3.24", 324, "0.3.23", "0.2.99"])
def test_host_package_version_pin_rejects_inexact_values(tmp_path, pin):
    portfolio = _portfolio(tmp_path)
    portfolio["hosts"]["amp-host"]["package_version"] = pin

    with pytest.raises(ValueError, match=r"hosts\.amp-host\.package_version must be an exact"):
        validate_portfolio(portfolio)


def test_test_environments_round_trip_validate_and_resolve_only_for_their_host(tmp_path):
    import json

    path = tmp_path / "anchor.toml"
    portfolio = _portfolio(tmp_path)
    environments = {
        "windows": {"kind": "local", "python": "C:\\venvs\\odibi\\Scripts\\python.exe"},
        "wsl-spark": {"kind": "wsl", "distro": "Ubuntu", "python": "/home/me/venv/bin/python",
                      "env": {"SPARK_LOCAL_IP": "127.0.0.1"}},
        "cluster": {"kind": "runtime"},
    }
    portfolio["projects"]["alpha"]["test_environments"] = {"amp-host": environments}

    write_portfolio(path, portfolio)
    loaded = load_portfolio(path)

    assert loaded["projects"]["alpha"]["test_environments"] == {"amp-host": environments}
    assert '[projects."alpha".test_environments."amp-host"."wsl-spark".env]' in path.read_text()
    assert write_portfolio(tmp_path / "again.toml", loaded)["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    delivered = resolve_project(loaded, host_id="amp-host", project_id="alpha")["environment"]
    assert json.loads(delivered["ANCHOR_TEST_ENVIRONMENTS"]) == environments
    assert "ANCHOR_TEST_ENVIRONMENTS" not in resolve_project(loaded, host_id="remote", project_id="alpha")["environment"]
    fields = {item["field"] for item in validate_portfolio(loaded)["configured"]}
    assert "projects.alpha.test_environments.amp-host.wsl-spark" in fields


@pytest.mark.parametrize("environment, message", [
    ({"kind": "local"}, r"of kind local requires kind, python"),
    ({"kind": "local", "python": "relative/python"}, r"python must be a non-empty absolute path"),
    ({"kind": "wsl", "python": "C:\\python.exe", "distro": "Ubuntu"}, r"absolute POSIX path inside the distro"),
    ({"kind": "runtime", "python": "/usr/bin/python3"}, r"allows only env, kind"),
    ({"kind": "docker"}, r"kind must be local, wsl or runtime"),
    ({"kind": "runtime", "env": {"DB_PASSWORD": "x"}}, r"secret-like field is forbidden"),
    ({"kind": "runtime", "env": {"ANCHOR_HOME": "/x"}}, r"outside the ANCHOR_ prefix"),
])
def test_invalid_test_environments_are_refused(tmp_path, environment, message):
    portfolio = _portfolio(tmp_path)
    portfolio["projects"]["alpha"]["test_environments"] = {"amp-host": {"bad": environment}}
    with pytest.raises(ValueError, match=message):
        write_portfolio(tmp_path / "bad.toml", portfolio)
