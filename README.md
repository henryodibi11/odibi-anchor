# Odibi Anchor

Odibi Anchor is a provider-neutral reliability and evidence layer for engineering agents. It gives an agent a bounded, auditable lifecycle for selecting context, authorizing work, checking changes, and retaining evidence without coupling the workflow to one host.

Odibi Anchor requires Python 3.11 or newer and is licensed under Apache-2.0.

**New local installation?** Follow the [0.4.31 fast path](docs/setup/local.md) for Windows, Linux or WSL.
`anchor init` asks where to keep Anchor's own files and where to look for projects.
`anchor discover` lists folders without registering them. Choose one with `anchor add-project example`
(replace `example` with its name), then check `anchor list-projects`.

See [Getting started](docs/getting-started.md) for the manual walkthroughs, Databricks and client setup.

To find and inspect existing saved records without runtime admission, use `anchor artifacts`,
`anchor readiness`, and `anchor artifact-schema`. See [artifact discovery, safe updates and readiness](docs/guides/artifact-reliability.md)
for the public CLI/Python APIs, exact-content pagination, version preconditions and review subjects.

## Manual local setup (0.4.30)

```bash
python -m venv .venv
. .venv/bin/activate                 # Windows: .venv\Scripts\activate
python -m pip install "odibi-anchor==0.4.30"
anchor help
```

The `anchor` CLI emits deterministic JSON. One-shot execution does not preserve process state; use `anchor batch` or `anchor shell` for a sequence that shares a bootstrap:

```bash
printf '%s\n' '{"action":"status"}' '{"action":"audit_history"}' | anchor batch -
```

Check routing before bootstrap, or install the packaged agent contract into a repository:

```bash
anchor doctor
anchor setup-host amp --target /absolute/path/to/repository
```

Host installation defaults to `<target>/anchor`; choose an absolute name/location with
`--home` (or `ANCHOR_HOST_HOME`). This is separate from runtime `ANCHOR_HOME`.
See [host-home layout and migration](docs/guides/host-home.md) for ownership, dry runs,
rollback, and the instruction/skill entry points that intentionally remain outside it.

For source development, clone the repository, create a virtual environment, and run `python -m pip install -e '.[dev,mcp]'`.

## MCP quickstart (stdio)

Install the MCP extra and configure one long-lived stdio server:

```bash
python -m pip install "odibi-anchor[mcp]==0.4.30"
export ANCHOR_HOME=/absolute/writable/odibi-anchor-state
export ANCHOR_PROJECT_ID=my-project
export ANCHOR_PROJECT_ROOT=/absolute/path/to/my-project
python -m odibi_anchor.mcp_server
```

Equivalent client configuration:

```json
{
  "command": "/absolute/path/to/python",
  "args": ["-m", "odibi_anchor.mcp_server"],
  "env": {
    "ANCHOR_HOME": "/absolute/writable/odibi-anchor-state",
    "ANCHOR_PROJECT_ID": "my-project",
    "ANCHOR_PROJECT_ROOT": "/absolute/path/to/my-project"
  }
}
```

The project must already be registered under `ANCHOR_HOME`. See [runtime rollout](docs/guides/runtime-rollout.md) and [MCP integration](docs/guides/amp-project-integration.md) for setup and operational details.

## Databricks quickstart

Install the pinned public release in a Databricks notebook:

```python
%pip install --no-cache-dir "odibi-anchor[databricks]==0.4.30"
dbutils.library.restartPython()
```

Before the first launch, complete the copy-ready
[personal-workspace setup](docs/guides/getting-started.md#databricks-one-time-personal-workspace-setup).
It creates a durable UC Volume, installs host guidance, and writes the portfolio where the
managed launcher expects it. Do not use `/tmp` for the portfolio or a UC Volume for live SQLite
state.

After that one-time setup, every fresh Python process launches with only the project ID:

```python
import runpy

user = spark.sql("SELECT current_user()").first()[0]
instruction_root = f"/Workspace/Users/{user}"

namespace = runpy.run_path(
    f"{instruction_root}/anchor/agent_bootstrap.py",
    init_globals={"ANCHOR_PROJECT_ID": "personal-work"},
)
anchor = namespace["anchor"]
startup = namespace["STARTUP_PACKET"]
assert startup["status"] == "ready"
```

If the installed distribution is missing or stale, the launcher returns the exact pinned
latest-stable install and Python-restart remediation; run it and rerun the same launcher call.
The `anchor` callable is process-bound and comes from the launcher namespace (or the return
value of `odibi_anchor.launch()`); `from odibi_anchor import anchor` is intentionally unsupported.
Run doctor only when additional startup diagnostics are needed.

On Databricks shared/serverless compute, the configured `local_state_root` remains a stable
user-specific base. Managed preparation selects an effective-UID-isolated physical root and uses
verified v2 snapshots when compute identities change; do not persist transient UIDs in the
portfolio or repair ownership with broad permissions.

Host setup refuses to overwrite an existing user-owned `.assistant` tree. The setup guide explains
both safe choices: retain existing guidance under a dedicated Anchor instruction root, or remove an
obsolete installation only after identifying it. Workspace targets are published and byte-verified
through the Databricks Workspace API rather than the FUSE mount.

`ANCHOR_HOME` must be writable local filesystem storage outside the installed package/source
checkout. Let portfolio preparation set it. On Databricks, `/tmp` is session-scoped and must not be treated as durable. Configure
an approved durable snapshot root while keeping live state local; Anchor checkpoints substantive
authority writes and restores only the latest absent SQLite database and managed project artifacts
through verified immutable files. Recoverable per-file bookkeeping flushes at durable lifecycle
boundaries instead of publishing a snapshot per call. Do not run live
SQLite state from Workspace Files, DBFS, Volumes, or another network/distributed filesystem.
See [portfolio and durable state](docs/guides/portfolio-and-durable-state.md) and
[Databricks MCP guidance](docs/guides/mcp-databricks.md).

## Import legacy v0.11.0 state

Legacy Context Workbench state is never selected or mutated implicitly. Import one exact
v0.11.0 home into a new, non-overlapping Anchor home with the explicit two-step API:

```python
from odibi_anchor import apply_legacy_import, plan_legacy_import

plan = plan_legacy_import(
    "/absolute/path/to/legacy-home",
    anchor_home="/absolute/path/to/new-anchor-home",
)
# Inspect the source, destination, schema set, and plan_id before approving the write.
result = apply_legacy_import(plan)
```

The importer fails closed on destination collisions, incompatible/newer schemas, symlinks,
ambiguous managed-project targets, or open tasks. It copies project artifacts, rewrites only
exact managed-project self-targets, and leaves the source unchanged. Legacy database history
is preserved in a verified backup but is not activated: its branded task/memory payloads are
not an Anchor runtime contract. The first Anchor launch creates fresh runtime ownership state;
new tasks are established through the normal lifecycle.

## Routing and concurrent runtimes

Server routing is an immutable binding between `ANCHOR_PROJECT_ID` and the exact canonical `ANCHOR_PROJECT_ROOT`. Startup verifies the ID, registered target, and requested root agree. If the root matches exactly one managed project, `launch()` can derive its ID; ambiguous roots fail closed and require an explicit ID. Once bound, changing environment variables or `workspace/.active_project` cannot redirect that process. `.active_project` is an interactive preference only—**it is not routing authority**.

Concurrent runtimes may share an `ANCHOR_HOME` only when it is a **local filesystem** that provides the required locking and atomic filesystem semantics. Do not place a concurrently shared home on DBFS, object storage, an NFS-like mount, or another network/distributed filesystem. Bind every process explicitly, use distinct project IDs for distinct roots, and use a separate per-project `ANCHOR_HOME` when local-filesystem guarantees are uncertain. A shared home does not make same-project conflicting writers safe.

**Snapshot/restore requires a single writer.** Use one active writer per durable authority,
and do not restore while another agent, process, or person can create or modify the destination.
A known pre-existing collision-cleanup race can delete a competing writer's directory after
the initial absence check. This release does not repair that race or qualify concurrent restore;
exclusive access is an operational restriction, not a distributed lock. If exclusivity cannot
be established, stop rather than retry against a destination another writer may own.
Independent-compute concurrency is separately tracked in [#22](https://github.com/henryodibi11/odibi-anchor/issues/22).

## Security and support

Odibi Anchor records operational state under `ANCHOR_HOME`; keep it outside source control and protect it as potentially sensitive. Never commit environment files, runtime databases, session records, or generated manifests.

For bugs and feature requests, use [GitHub Issues](https://github.com/henryodibi11/odibi-anchor/issues). Security-sensitive reports should not include credentials, private repository content, or runtime state in a public issue.

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CHANGELOG.md](CHANGELOG.md), and [LICENSE](LICENSE).
