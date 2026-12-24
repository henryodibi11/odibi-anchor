# Set up Anchor in a personal Databricks workspace

For a new installation, read the prerequisites below and use the [quick notebook setup](local.md#python-and-notebooks) instead of the manual walkthrough. Both install the full instructions at the Workspace user root. Choose one setup, not both.

Use a notebook to install Odibi Anchor **0.4.30**, create a project called `personal-work`,
and verify that Anchor opens the right folder. You can start with a plain Workspace folder.
You don't need Git to analyze a project or maintain Anchor-managed records.

## Before you start

Use a personal workspace and a Python 3.11+ notebook with `spark`, `dbutils`, and notebook
authentication. You need permission to install packages, write files in your Workspace user
folder, and create or use a private Unity Catalog Volume with read/write access through the
Files API. Use one writer at a time. Don't paste credentials into the notebook.

**Free Edition and restricted workspaces:** Check these capabilities on your compute first.
An edition name doesn't guarantee access to Volumes, package downloads, Git Folders, or
agent features. This notebook doesn't require Genie Code. If durable storage or Workspace
file access is unavailable, stop and use the [local setup](../getting-started.md)
instead. A temporary folder alone isn't a recovery plan.

| Location | What goes there | What survives compute replacement |
| --- | --- | --- |
| `/Workspace/Users/<user>` | Agent instructions, the `anchor` host folder, and your project folder | Workspace files, including `anchor/anchor.toml` (the portfolio that maps project IDs to folders) |
| `/tmp/odibi-anchor-<user>` | Logical base for the live SQLite database and managed working records | Don't rely on local files surviving |
| `/Volumes/<catalog>/<schema>/<volume>` | Immutable recovery snapshots via the Files API | The database and managed records as of the last successful checkpoint, **not** your project source |

Start with a new authority (the owner of this state). Never copy a portfolio, memories,
database, managed artifacts, or snapshots from another workspace. If you already completed
setup here, skip to [returning to your project](#returning-to-your-project).

## 1. Install and restart Python

Run each block in a **separate** notebook cell. The Databricks extra adds `databricks-sdk`;
Anchor doesn't pin protobuf. Leave the runtime's protobuf alone for Spark Connect.

```text
%pip install --no-cache-dir "odibi-anchor[databricks]==0.4.30"
```

Restart Python once after installation. This clears notebook variables.

```python
dbutils.library.restartPython()
```

Check that the installed package and the imported code agree. Expect `0.4.30` and a module
path. If the assertion fails, resolve the installation mismatch before creating anything.

```python
from importlib.metadata import version
import odibi_anchor

assert version("odibi-anchor") == odibi_anchor.__version__ == "0.4.30"
print(odibi_anchor.__version__, odibi_anchor.__file__)
```

## 2. Create private snapshot storage once

In a **SQL** cell, use a catalog and schema you control. If `workspace.default` isn't
yours, change both the SQL name here and the corresponding `durable_root` in step 4.
If the Volume already exists, confirm it's private and intended for this authority.

```sql
CREATE VOLUME IF NOT EXISTS workspace.default.odibi_anchor_state;
```

## 3. Choose paths and install host guidance

Save this **paths cell** for later sessions. It computes names without creating anything.
The Workspace API uses `/Users/...`; notebook file paths use `/Workspace/Users/...`.

```python
user = spark.sql("SELECT current_user()").first()[0]
user_root = f"/Workspace/Users/{user}"
project_id = "personal-work"
project_root = f"{user_root}/projects/{project_id}"
instruction_root = user_root
host_home = f"{instruction_root}/anchor"
config_path = f"{host_home}/anchor.toml"
```

Now create the project folder and install the instructions and launcher. The host home
is persistent configuration, **not** the live `ANCHOR_HOME`. Don't set that variable yourself.

```python
from databricks.sdk import WorkspaceClient
from odibi_anchor import setup_host

workspace = WorkspaceClient().workspace
workspace.mkdirs(project_root.removeprefix("/Workspace"))
guidance = setup_host(instruction_root, adapter="databricks", home=host_home)
print(guidance["status"])
```

### If setup reports an unmanaged destination collision

Otherwise, skip to step 4. A collision means Anchor found a file it doesn't own and stopped
before publishing guidance. To keep that file, create a dedicated instruction folder:

```python
workspace.mkdirs(f"/Users/{user}/odibi-anchor-host")
```

In the saved paths cell, replace `instruction_root = user_root` with
`instruction_root = f"{user_root}/odibi-anchor-host"`. Rerun both step 3 cells so setup,
the portfolio, and future launches all use this location. The project folder stays put.
Check instruction discovery separately if your agent only reads the user root.

If the old guidance is confirmed obsolete, an alternative is to inspect the
[host-home reconciliation dry run and rollback procedure](../guides/host-home.md)
before approving any replacement. Never delete `.assistant`, manifests, or backups to force
setup through. If a Workspace write timed out, establish its outcome before retrying.

## 4. Create the portfolio once

This cell records the host, owner, and project paths. It refuses to overwrite an existing
portfolio. If one already exists, verify its intended route rather than replacing it.

```python
from odibi_anchor import scaffold_portfolio

portfolio = scaffold_portfolio(
    config_path,
    host_id="databricks-personal",
    adapter="databricks",
    project_id=project_id,
    target_root=project_root,
    authority_id="personal-owner",
    local_state_root=f"/tmp/odibi-anchor-{user}",
    instruction_root=instruction_root,
    durable_root="/Volumes/workspace/default/odibi_anchor_state",
)
assert portfolio["validation"]["status"] == "valid"
```

`valid` checks configuration, not live access. Keep `local_state_root` stable. On shared or
serverless compute, Anchor isolates the physical directory using the effective user ID and
an OS-account fingerprint. Don't put a temporary numeric ID in the portfolio.

## 5. Launch and verify

Run this **launch cell** once per fresh Python process. The explicit version pin skips the
launcher's default latest-stable index lookup. It doesn't install the package for you.

```python
import runpy

namespace = runpy.run_path(
    f"{host_home}/agent_bootstrap.py",
    init_globals={"ANCHOR_PROJECT_ID": project_id, "ANCHOR_PACKAGE_VERSION": "0.4.30"},
)
anchor = namespace["anchor"]
startup = namespace["STARTUP_PACKET"]
assert namespace["BOOTSTRAP"]["success"] is True
assert namespace["ORIENTATION"]["kind"] == "orientation"
assert startup["status"] == "ready"
assert startup["project_id"] == project_id
assert startup["target_root"] == project_root
print(startup["status"], startup["project_id"], startup["restore"])
```

Expect `ready personal-work` and a restore report. A new project may have no snapshot yet.
Keep `namespace` and `anchor` alive; don't import `anchor` from the package. Stop if the
project or target differs. A ready launch verifies routing, not permission to edit source.

## Returning to your project

- **Same running Python process:** Start a new session for a new task. Don't reinstall,
  restart, or repeat setup.
- **New process or replacement compute:** If the package is missing or stale, repeat step 1.
  Otherwise skip installation and restart. Run only the saved paths cell and the launch cell.
  Don't recreate the Volume or portfolio.
- **Lost local state:** The launcher prepares local storage. When local state is absent,
  it restores the database and managed records from the latest verified v2 snapshot, if
  available. Check `startup["restore"]` before continuing. Substantive writes checkpoint state;
  bookkeeping such as opening a session doesn't guarantee a new snapshot.
- **Expected records missing, partial restore, or access denied:** Stop. Confirm the host,
  authority, Volume path, and Files API permissions. Preserve local files and snapshots;
  don't delete partial state, copy SQLite manually, or run it on a Volume or Workspace mount.
  Follow the reported recovery action and the [durable state guide](../guides/portfolio-and-durable-state.md).

## Choose what the agent may change

Choose `execution_mode` by the deliverable. The following examples are task templates,
not additional installation steps. Follow the installed guidance for session creation,
project and trust selection, workflow approval, and required skills.

| Deliverable | Execution mode | Repository requirement |
| --- | --- | --- |
| Inspect, analyze, review | `read_only` | No source baseline required |
| Only Anchor-managed records | `artifact_only` | Plain folder is enough; arbitrary files aren't managed records |
| Project source files | `source_change` | Canonical local Git worktree or attested Databricks Git Folder |
| Tables or other data | `data_change` | Separate data policy; no source permission |

For a managed record, after bootstrap and session creation, include these task arguments:

```python
task = anchor("task", "<description>", goal="<goal>", mode="implementation",
              work_type="change", execution_mode="artifact_only",
              acceptance_criteria=["<completion check>"])
```

`artifact_only` cannot write target source. The gate rejects non-artifact target changes
even in implementation mode. Don't relabel source work as documentation or artifacts.

For source work, use an existing or explicitly approved clone at its canonical local Git
root with a clean task-start worktree, or a Databricks Git Folder. The managed launch can
attach a read-only repository provider when the Workspace API attests the target. For
manual initialization, supply an explicit `repository_provider`. **Only for a Git Folder**,
declare the exact scope and acknowledge that local Git state is unknown:

```python
task = anchor("task", "<description>", goal="<goal>", mode="implementation",
              work_type="change", execution_mode="source_change",
              repository_scope=["<relative-source-path>"], accept_unknown_git_state=True,
              acceptance_criteria=["<completion check>"])
```

An accepted task reports `source_authority` with `status`, `reason`, `capabilities`, and
`guidance`. Non-source tasks report `not_requested` without probing a source baseline.
Source tasks report `available_local_git` or `available_databricks_git_folder` only after
baseline capture. Git Folder evidence covers host identity and scoped starting bytes, not
Git cleanliness, history, merge-base, or PR readiness. Local Git `pr_readiness: not_verified`
also needs separate verification. A plain Workspace `DIRECTORY` isn't converted automatically.
If neither source route is available, stop and ask the owner before proceeding.
