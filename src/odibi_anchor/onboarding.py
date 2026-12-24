"""Two-root setup. Discovery never grants a project a route."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from . import portfolio
from .host_setup import _ADAPTER_FILES, setup_host
from .startup import doctor, prepare_portfolio_runtime


def _directory(path):
    if not path:
        raise ValueError("Supply a nonempty directory")
    result = Path(path).expanduser().resolve(strict=True)
    if not result.is_dir():
        raise ValueError(f"Expected a directory: {result}")
    return result


def _separate(a, b):
    if a.is_relative_to(b) or b.is_relative_to(a):
        raise ValueError(f"Choose separate, non-overlapping directories: {a} and {b}")


def _check_runtime(adapter):
    if adapter != "databricks" and not shutil.which("git"):
        raise ValueError("Install Git and reopen the terminal before local setup. Orientation needs git on PATH.")


def _load(home):
    base = _directory(home)
    config = base / "host" / "anchor.toml"
    document = portfolio.load_portfolio_document(config)
    host = document["portfolio"].get("hosts", {}).get("local", {})
    if (
        not host.get("projects_root")
        or host.get("instruction_root") != str(base / "instructions")
        or config.resolve() != config
        or (base / "instructions").resolve() != base / "instructions"
    ):
        raise ValueError("Not an anchor init home. Use the existing portfolio commands or a new home.")
    for field in ("local_state_root", "durable_root", "projects_root"):
        if field in host and Path(host[field]).resolve() != Path(host[field]):
            raise ValueError(f"{field} now resolves to another location. Check the original setup.")
    return document, host


def _install(base, host):
    return setup_host(
        base / "instructions",
        adapter=host["adapter"],
        home=base / "host",
        portfolio_config=base / "host" / "anchor.toml",
        host_id="local",
    )


def initialize(
    *, home, projects_root, adapter, authority="personal", durable_root=None, local_state_root=None, project=None
):
    """Configure an empty home or verify an exact repeat. Only project opts into registration."""
    if not home:
        raise ValueError("Supply a nonempty home")
    _check_runtime(adapter)
    base = Path(home).expanduser().resolve()
    root = _directory(projects_root)
    _separate(base, root)
    config = base / "host" / "anchor.toml"
    workspace = adapter == "databricks"
    if workspace and not (
        base.as_posix().startswith("/Workspace/")
        and local_state_root
        and durable_root
        and str(durable_root).startswith("/Volumes/")
    ):
        raise ValueError("Databricks requires a Workspace home, local_state_root and durable Volume")
    state = Path(local_state_root).expanduser().resolve() if local_state_root else base / "state"
    if workspace and state.parts[1:2] in {("Workspace",), ("Volumes",), ("dbfs",)}:
        raise ValueError("Use local compute storage for local_state_root")
    _separate(state, root)
    if state != base / "state":
        _separate(state, base)
    host = dict(
        adapter=adapter,
        instruction_root=str(base / "instructions"),
        projects_root=str(root),
        local_state_root=str(state),
    )
    if durable_root is not None:
        durable = _directory(durable_root)
        for directory in (root, state, base):
            _separate(durable, directory)
        host["durable_root"] = str(durable)
    if config.exists():
        document, existing = _load(base)
        if (
            document["portfolio"]["authority"]["id"] != authority
            or any(existing.get(k) != v for k, v in host.items())
            or existing.get("durable_root") != host.get("durable_root")
        ):
            raise ValueError("Existing setup differs. Check --home or use the existing portfolio commands.")
        status = "unchanged"
    else:
        if base.exists() and any(base.iterdir()):
            raise ValueError("Refusing a nonempty home without a quick setup portfolio. Choose a new --home.")
        if durable_root is not None and any(durable.iterdir()):
            raise ValueError("Use an empty durable directory for a new setup; use recovery for existing backups.")
        if state.exists() and any(state.iterdir()):
            raise ValueError("Use an empty state directory or recover the existing portfolio.")
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
        portfolio.scaffold_portfolio(config, host_id="local", target_root=str(root), authority_id=authority, **host)
        status = "created"
    (base / "instructions").mkdir(exist_ok=True)
    guidance = _install(base, host)
    result = dict(
        status=status,
        config=str(config),
        launcher=guidance["launcher"],
        guidance=guidance["status"],
        projects_root=str(root),
        adapter=adapter,
    )
    if project is not None:
        result.update(register_projects(project, home=base))
    else:
        result["next_operation"] = "add-project"
    return result


def interactive_setup(*, home=None, projects_root=None, adapter=None, authority=None, **options):
    """Prompt only for missing inputs; keep CLI stdout available for JSON."""

    def ask(label, default):
        print(f"{label} [{default}]: ", file=sys.stderr, end="", flush=True)
        return input().strip() or default

    return initialize(
        home=home or ask("New Anchor home", Path.home() / ".odibi-anchor"),
        projects_root=projects_root or ask("Existing projects folder", Path.home() / "Repos"),
        adapter=adapter or ask("Adapter (amp, claude, chatgpt)", "amp"),
        authority=authority or ask("Authority ID", "personal"),
        **options,
    )


def _targets(document):
    return {
        key: Path(item["targets"]["local"])
        for key, item in document["portfolio"].get("projects", {}).items()
        if "local" in item.get("targets", {})
    }


def list_projects(*, home):
    """List configured targets, including unavailable checkouts."""
    document, _ = _load(home)
    return [
        {"project_id": key, "target_root": str(path), "exists": path.is_dir()}
        for key, path in sorted(_targets(document).items())
    ]


def discover(*, home):
    """Inspect direct children only, without reading project files or following links."""
    document, host = _load(home)
    targets = {path: key for key, path in _targets(document).items()}
    root = _directory(host["projects_root"])
    return [
        {"target_root": str(path), "project_id": targets.get(path), "registered": path in targets}
        for path in sorted(root.iterdir())
        if not path.is_symlink() and path.is_dir() and path.resolve() == path
    ]


def _pointer(base, host, target, key):
    if host["adapter"] == "databricks":
        return None, None
    entry = target / _ADAPTER_FILES[host["adapter"]]
    content = (
        f"For project `{key}`, follow `{base / 'host' / 'instructions.md'}` before substantive work. "
        f"Launch `{base / 'host' / 'agent_bootstrap.py'}` with ANCHOR_PROJECT_ID set to `{key}`. "
        "Stop if the returned target differs from this checkout.\n"
    ).encode()
    if entry.is_symlink() or (entry.exists() and (not entry.is_file() or entry.read_bytes() != content)):
        raise ValueError(f"Instruction conflict at {entry}. Preserve it and use manual host setup.")
    return entry, content


def register_projects(*names, home, path=None):
    """Preflight the whole selection. Each successful route is independently resumable."""
    if not names or (path is not None and (len(names) != 1 or names[0] == ".")):
        raise ValueError("Supply project names, or one explicit name with --path")
    base = _directory(home)
    document, host = _load(base)
    _check_runtime(host["adapter"])
    root = Path(host["projects_root"])
    targets = _targets(document)
    planned = {}
    for name in names:
        key = portfolio._safe_project_id(Path.cwd().name if name == "." else name)
        target = _directory(path if path is not None else Path.cwd() if name == "." else root / key)
        if path is None and name != "." and target != root / key:
            raise ValueError("Linked directory: specify its actual target with --path")
        if target == root or root.is_relative_to(target):
            raise ValueError("Register a project, not the projects root or its parent")
        _separate(base, target)
        for field in ("local_state_root", "durable_root"):
            if field in host:
                _separate(target, Path(host[field]).resolve())
        if key in targets and targets[key] != target:
            raise ValueError(f"{key} already points to another directory; use the move preflight")
        for other, location in targets.items():
            if other != key and location.resolve() == target:
                raise ValueError(f"Target already registered as {other}")
        targets[key] = target
        planned[key] = (target, *_pointer(base, host, target, key))

    config = document["path"]
    if "ANCHOR_PORTFOLIO_CONFIG" in os.environ and Path(os.environ["ANCHOR_PORTFOLIO_CONFIG"]).resolve() != Path(
        config
    ):
        raise ValueError("ANCHOR_PORTFOLIO_CONFIG selects another portfolio. Start in a clean environment.")
    _install(base, host)
    digest = document["sha256"]
    existing = _targets(document)
    for key, (target, _, _) in planned.items():
        if key not in existing:
            digest = portfolio.add_project(
                config, project_id=key, host_id="local", target_root=str(target), expected_sha256=digest
            )["sha256"]
    if digest != document["sha256"]:
        _install(base, host)
    results = []
    for key, (target, entry, content) in planned.items():
        if portfolio.load_portfolio_document(config)["sha256"] != digest:
            raise ValueError("Portfolio changed during setup. Check routes before retrying.")
        route = dict(config_path=config, host_id="local", project_id=key)
        prepared = prepare_portfolio_runtime(**route)
        check = doctor(fresh_compute=True, **route)
        if (
            prepared["config_sha256"] != digest
            or Path(prepared["target_root"]) != target
            or check["status"] != "ready"
            or Path(check["launch_inputs"]["target_root"]) != target
        ):
            raise RuntimeError(
                f"Check {key} with anchor doctor --fresh-compute --config {config} --host local --project {key}"
            )
        if entry is not None:
            if not entry.exists():
                with entry.open("xb") as stream:
                    stream.write(content)
            _pointer(base, host, target, key)
        results.append(
            dict(
                project_id=key,
                target_root=str(target),
                status=check["status"],
                registration=prepared["registration"]["status"],
                launcher=check["launch_inputs"]["launcher"],
            )
        )
    return {"projects": results}
