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


def _config(base, *, workspace=False):
    direct = base / "anchor.toml"
    nested = base / "host" / "anchor.toml"
    if os.path.lexists(direct) and os.path.lexists(nested):
        raise ValueError("Ambiguous home: both anchor.toml and host/anchor.toml exist")
    config = direct if os.path.lexists(direct) or (workspace and not os.path.lexists(nested)) else nested
    if config.resolve() != config or config.is_symlink():
        raise ValueError("Check the original setup: linked portfolio path")
    return config


def _load(home):
    base = _directory(home)
    config = _config(base)
    document = portfolio.load_portfolio_document(config)
    host = document["portfolio"].get("hosts", {}).get("local", {})
    if (
        not host.get("projects_root")
        or not host.get("instruction_root")
        or (config.parent == base and host["adapter"] != "databricks")
    ):
        raise ValueError("Not an anchor init home. Use the existing portfolio commands or a new home.")
    for field in ("local_state_root", "durable_root", "projects_root", "instruction_root"):
        if field in host and Path(host[field]).resolve() != Path(host[field]):
            raise ValueError(f"{field} now resolves to another location. Check the original setup.")
    return document, host


def _install(config, host):
    return setup_host(
        host["instruction_root"],
        adapter=host["adapter"],
        home=Path(config).parent,
        portfolio_config=config,
        host_id="local",
    )


def _instructions(base, workspace, override):
    if override is not None:
        path = Path(override).expanduser()
        if not path.is_absolute() or path.resolve() != path:
            raise ValueError("Use an absolute, unlinked instruction_root")
        if workspace and not path.as_posix().startswith("/Workspace/"):
            raise ValueError("Use a Workspace instruction_root")
        return path
    if not workspace:
        return base / "instructions"
    if base.parts[:3] != ("/", "Workspace", "Users") or len(base.parts) < 5:
        raise ValueError("Cannot infer the Workspace user directory. Supply instruction_root explicitly.")
    return Path(*base.parts[:4])


def initialize(
    *, home, projects_root, adapter, authority="personal", durable_root=None, local_state_root=None,
    instruction_root=None, project=None
):
    """Configure an empty home or verify an exact repeat. Only project opts into registration."""
    if not home:
        raise ValueError("Supply a nonempty home")
    _check_runtime(adapter)
    base = Path(home).expanduser().resolve()
    root = _directory(projects_root)
    _separate(base, root)
    workspace = adapter == "databricks"
    config = _config(base, workspace=workspace)
    if workspace and not (
        base.as_posix().startswith("/Workspace/")
        and local_state_root
        and durable_root
        and Path(durable_root).resolve().as_posix().startswith("/Volumes/")
    ):
        raise ValueError("Databricks requires a Workspace home, local_state_root and durable Volume")
    state = Path(local_state_root).expanduser().resolve() if local_state_root else base / "state"
    if workspace and state.parts[1:2] in {("Workspace",), ("Volumes",), ("dbfs",)}:
        raise ValueError("Use local compute storage for local_state_root")
    _separate(state, root)
    if state != base / "state":
        _separate(state, base)
    # A 0.4.31 Workspace home used host/anchor.toml and private instructions.
    legacy = workspace and config.parent != base
    instructions = _instructions(base, workspace and not legacy, instruction_root)
    _separate(instructions, state)
    if workspace and not legacy:
        _directory(instructions)
        if instructions.is_relative_to(root) or instructions.is_relative_to(base):
            raise ValueError("Keep Workspace instructions outside the home and projects directory")
        for child in (base, root):
            _separate(instructions / ".assistant", child)
    else:
        _separate(instructions, root)
        _separate(instructions, base / "host")
        if base.is_relative_to(instructions):
            raise ValueError("Use a dedicated instruction_root outside or below the home")
    host = dict(
        adapter=adapter,
        instruction_root=str(instructions),
        projects_root=str(root),
        local_state_root=str(state),
    )
    if durable_root is not None:
        durable = _directory(durable_root)
        for directory in (root, state, base, instructions):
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
        if instructions.exists():
            from .host_home import _io

            read, _ = _io(adapter)
            for name in (".assistant_instructions.md", _ADAPTER_FILES[adapter], ".odibi-anchor/anchor.toml"):
                if read(instructions / name) is not None:
                    raise ValueError(f"Instruction conflict at {instructions / name}. Preserve it and use manual setup.")
        if durable_root is not None and any(durable.iterdir()):
            raise ValueError("Use an empty durable directory for a new setup; use recovery for existing backups.")
        if state.exists() and any(state.iterdir()):
            raise ValueError("Use an empty state directory or recover the existing portfolio.")
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
        portfolio.scaffold_portfolio(config, host_id="local", target_root=str(root), authority_id=authority, **host)
        status = "created"
    if not workspace:
        instructions.mkdir(parents=True, exist_ok=True)
    guidance = _install(config, host)
    result = dict(
        status=status,
        config=str(config),
        instruction_root=str(instructions),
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
        adapter=adapter or ask("Adapter (amp, claude, chatgpt, databricks)", "amp"),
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


def _pointer(home, host, target, key):
    if host["adapter"] == "databricks":
        return None, None
    entry = target / _ADAPTER_FILES[host["adapter"]]
    content = (
        f"For project `{key}`, follow `{home / 'instructions.md'}` before substantive work. "
        f"Launch `{home / 'agent_bootstrap.py'}` with ANCHOR_PROJECT_ID set to `{key}`. "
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
    config = Path(document["path"])
    root = Path(host["projects_root"])
    instructions = Path(host["instruction_root"])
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
        _separate(target, instructions / ".assistant" if host["adapter"] == "databricks" else instructions)
        planned[key] = (target, *_pointer(config.parent, host, target, key))

    if "ANCHOR_PORTFOLIO_CONFIG" in os.environ and Path(os.environ["ANCHOR_PORTFOLIO_CONFIG"]).resolve() != Path(
        config
    ):
        raise ValueError("ANCHOR_PORTFOLIO_CONFIG selects another portfolio. Start in a clean environment.")
    _install(config, host)
    digest = document["sha256"]
    existing = _targets(document)
    for key, (target, _, _) in planned.items():
        if key not in existing:
            digest = portfolio.add_project(
                config, project_id=key, host_id="local", target_root=str(target), expected_sha256=digest
            )["sha256"]
    if digest != document["sha256"]:
        _install(config, host)
    results = []
    for key, (target, entry, content) in planned.items():
        if portfolio.load_portfolio_document(config)["sha256"] != digest:
            raise ValueError("Portfolio changed during setup. Check routes before retrying.")
        route = dict(config_path=config, host_id="local", project_id=key)
        prepared = prepare_portfolio_runtime(**route)
        if prepared["config_sha256"] != digest or Path(prepared["target_root"]) != target:
            raise RuntimeError(f"Route changed during registration: {key}")
        if entry is not None and not entry.exists():
            with entry.open("xb") as stream:
                stream.write(content)
        check = doctor(fresh_compute=True, **route)
        if check["status"] != "ready" or Path(check["launch_inputs"]["target_root"]) != target:
            raise RuntimeError(
                f"Check {key} with anchor doctor --fresh-compute --config {config} --host local --project {key}"
            )
        results.append(
            dict(
                project_id=key,
                target_root=str(target),
                status=check["status"],
                registration=prepared["registration"]["status"],
                launcher=check["launch_inputs"]["launcher"],
                native_instructions=str(entry or instructions / ".assistant_instructions.md"),
            )
        )
    return {"projects": results}
