# Set up Anchor locally (0.4.32)

Start with two folders. Anchor keeps its files in one and looks for projects in the other. **You choose which projects to register.**

| Folder | Default | What to choose |
| --- | --- | --- |
| Anchor home | `~/.odibi-anchor` | A new, empty, private location on local disk, separate from your projects. |
| Projects root | `~/Repos` | An existing folder containing your project directories, not an individual checkout. |

`~` means your user folder. Already have an Anchor installation? Don't empty it or run `init` over it. See the [installation reference](../guides/getting-started.md) and [portfolio guide](../configuration/portfolio.md) instead.

## 1. Install and start setup

Use Python 3.11 or newer and check that `git --version` works. Orientation needs Git even for a plain folder. Pick one shell. These examples create a separate virtual environment for the CLI. If you don't have a project yet, create an empty `Repos/example` folder under your user folder first.

**Windows PowerShell**

```powershell
py -3.12 -m venv "$HOME\anchor-venv"
& "$HOME\anchor-venv\Scripts\python.exe" -m pip install "odibi-anchor==0.4.32"
$env:Path = "$HOME\anchor-venv\Scripts;$env:Path"
anchor init
```

**Linux or WSL (Bash)**

```bash
python3 -m venv "$HOME/anchor-venv"
source "$HOME/anchor-venv/bin/activate"
python -m pip install "odibi-anchor==0.4.32"
anchor init
```

Confirm the two folders or enter absolute paths. Choose `amp` for Amp, `claude` for Claude Code or `chatgpt` for the Codex compatibility path. The default authority, `personal`, identifies whose work this is. It doesn't grant approval.

Setup creates a portfolio for host `local` at `<home>/host/anchor.toml`. The instruction root is `<home>/instructions` and runtime state lives under `<home>/state`. Automatic backups are off by default.

To store shared resources elsewhere, pass `--instruction-root` with a dedicated absolute directory, for example `anchor init --instruction-root "$HOME/anchor-guidance"`. Use `--local-state-root` to choose a separate private runtime directory. Keep these directories separate from one another, your projects, backups and `<home>/host`. The portfolio records both paths. Repeat the same options when rerunning `init`. Other quick commands only need `--home`.

## 2. Choose a project and check it

Keep the same terminal open. **If you chose a custom home, repeat `--home` with its absolute path on every command below.**

```sh
anchor discover
```

Discovery lists immediate directories under the projects root without registering them. Pick one you own. Replace `example` with its directory name:

```sh
anchor add-project example
anchor list-projects
```

Check that `example` is registered at the intended path. Each registered project gets a small `CLAUDE.md` (`claude`) or `AGENTS.md` (`amp` or `chatgpt`) naming the project and pointing to the shared instructions. Anchor won't overwrite a conflicting file. If there's a conflict, keep the existing file and review it with the project owner before continuing.

Changing the shared directory never changes those project filenames. Registration doesn't configure MCP, change approval settings or verify a live client connection. A generic MCP client needs its own instruction configuration: point it at `<home>/host/instructions.md` and supply the registered project ID. MCP is a transport, not a filename convention.

## Other ways to register

| To register… | Run |
| --- | --- |
| Several directories you chose | `anchor add-project api web` |
| The directory you're standing in | `anchor add-project .` |
| A specific checkout under a chosen name | `anchor add-project api --path /absolute/path/to/checkout` |

## Set up without prompts

Use this **instead of** interactive `init` for a fresh installation. This Bash example uses a custom home and registers the existing `example` directory immediately. Omit `--project example` to choose projects later.

```bash
anchor init --defaults --adapter claude --home "$HOME/anchor-local" --projects-root "$HOME/Repos" --authority personal --project example
anchor list-projects --home "$HOME/anchor-local"
```

To opt into durable storage, add `--durable-root /absolute/path/to/backups` to `anchor init`. Choose an existing, empty, private directory separate from the home and projects root. Keep live state on local disk.

Project IDs use lowercase letters, digits and single internal hyphens. For a folder named `My App`, use `anchor add-project my-app --path "My App"` from its parent. Review the generated instruction file before committing anything: it names a machine-specific path. The shared skills live under `<instruction_root>/.assistant/skills`, so clients that only scan the checkout may need manual skill discovery.

`init` without a project leaves `projects.id` incomplete by design. `list-projects` lists configured paths, not proof of a completed registration. If setup stops midway, check the reported conflict and rerun the same command. Earlier portfolio writes can persist. A completed `add-project` reports `ready` for each project after checking the launcher and runtime. To check again independently, run `anchor doctor --fresh-compute --config /absolute/path/to/host/anchor.toml --host local --project example`.

## Python and notebooks

The same setup is available without a terminal. Use `interactive_setup()` for prompts or pass all inputs to `initialize`. Both use the same registration and diagnostic checks.

```python
from pathlib import Path
from odibi_anchor.onboarding import initialize, register_projects, discover, list_projects

home = Path.home() / "anchor-local"
result = initialize(home=home, projects_root=Path.home() / "Repos", adapter="claude")
print(discover(home=home))
print(register_projects("example", home=home))
print(list_projects(home=home))
```

For **personal Databricks**, use the [notebook prerequisites](databricks.md) with `odibi-anchor[databricks]==0.4.32`. The following alternative needs an existing Workspace projects directory containing `example`, writable Workspace paths and a new private, empty Volume visible to Python and the Files API. Use a fresh home. Replace the Volume path with yours. This path hasn't been exercised on live compute.

```python
from odibi_anchor.onboarding import initialize

user = spark.sql("SELECT current_user()").first()[0]
result = initialize(
    home=f"/Workspace/Users/{user}/anchor",
    projects_root=f"/Workspace/Users/{user}/projects",
    adapter="databricks", authority="personal-owner", project="example",
    local_state_root=f"/tmp/anchor-local-{user}",
    durable_root="/Volumes/workspace/default/odibi_anchor_state",
)
print(result["launcher"], result["projects"][0]["status"])
```

Use the returned launcher with project ID `example` and version `0.4.32`. Look under `/Workspace/Users/<user>/`:

- `anchor/` holds `anchor.toml`, `agent_bootstrap.py` and `instructions.md`.
- `.assistant_instructions.md` contains the full rendered contract because Genie Code may not follow links. `.assistant/` holds the supporting resources. This guidance applies across the user workspace. Registering a project does not add another copy.

If the home isn't below `/Workspace/Users/<user>/`, pass `instruction_root=f"/Workspace/Users/{user}"` explicitly. Choose an existing Workspace directory. A custom path or a retained 0.4.31 private layout can be valid for Anchor without being visible to Genie Code. Existing setups do not move automatically. Preserve conflicting instructions and review them before changing anything.

## Check what the client can find

In `anchor doctor --fresh-compute` for a quick setup, inspect `native_instructions` for the installed path and placement. A missing or edited project pointer blocks readiness. Doctor does not repair it. Repeat `add-project` for a missing pointer after checking the route. Keep edited files for manual reconciliation. `client_loaded: unverified` means Anchor checked files only. In a fresh client session, confirm which instructions it loaded and compare the project ID and target it reports with your portfolio before allowing edits.
