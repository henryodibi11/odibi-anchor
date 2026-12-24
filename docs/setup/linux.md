# Set up Anchor on Linux or WSL

For a new installation, use the [interactive Bash setup (0.4.31)](local.md) instead of this manual 0.4.30 demo.

Use Bash as your normal user. This walkthrough installs Anchor 0.4.30 in a new virtual environment and opens a sample project without an AI client. Docker is optional. If using a container, keep the whole demo on private persistent storage if you want it to survive container removal.

## 1. Check Python, venv and Git

```bash
python3 --version
git --version
```

Use Python 3.11 or newer. On Debian 12 or Ubuntu 24.04, an administrator can install missing prerequisites with `sudo apt update` and `sudo apt install python3 python3-venv git`. Check the version again. On older distributions use a separate supported interpreter such as `python3.11` for the `-m venv` command. If you already use uv, `uv python find 3.11` prints the interpreter path when installed. Don't replace the system Python or use `sudo pip`.

**WSL:** Open your distribution, not PowerShell. Use Linux Python, a Linux virtual environment and a separate checkout under your Linux home. Windows and WSL paths and interpreters are different. Don't share live SQLite files or reuse `Scripts/python.exe` through `/mnt/c`. Run the client in the same environment as Anchor for this tutorial.

## 2. Create a clean demo

Use a fresh shell with no other Anchor route configured. Keep it open for the remaining steps. Stop at the first error. Pick `claude` for Claude Code, `chatgpt` for the [Codex compatibility path](../integrations/codex.md), or `amp` for Amp. You can test `claude` without installing the client.

```bash
base="$HOME/anchor-demo"
adapter=claude
repo="$base/repo"
config="$base/host/anchor.toml"
python="$base/venv/bin/python"
anchor="$base/venv/bin/anchor"
mkdir -m 700 "$base"
```

If `mkdir` reports that the folder exists, **stop**. Choose an unused base or skip to step 5 for a previously prepared demo. The private parent keeps the configuration, database and project separate from other users.

```bash
mkdir "$repo"
printf '%s\n' 'Flow unit: m3/h' > "$repo/flow.txt"
python3 -m venv "$base/venv"
"$python" -m pip install 'odibi-anchor[mcp,dev,semantic,governance]==0.4.30'
"$python" -m pip check
"$python" -c 'import odibi_anchor as a; print(a.__version__, a.__file__)'
```

Expect `No broken requirements found` and version `0.4.30` under `anchor-demo/venv`. Quoting the package name protects brackets from shell expansion. The extras provide MCP and development tools. Use `odibi-anchor==0.4.30` alone for basic CLI investigation. Explicit executable paths work even without activation.

## 3. Create and check the portfolio

```bash
"$anchor" portfolio scaffold --config "$config" --host local --adapter "$adapter" --project example --target-root "$repo" --authority personal --local-state-root "$base/state" --instruction-root "$repo"
"$anchor" portfolio validate --config "$config" --host local
```

Look for `valid`. The [portfolio](../configuration/portfolio.md) connects host `local` and project `example` to the exact directory where you work. The authority ID `personal` is a label, not a login. Use [add-project](../tutorials/adding-another-project.md) instead of scaffolding over a portfolio.

## 4. Install guidance and register the project

```bash
"$anchor" setup-host "$adapter" --target "$repo" --home "$base/host" --portfolio "$config" --host local
"$anchor" portfolio prepare --config "$config" --host local --project example
ls -A "$repo"
```

Look for `CLAUDE.md` or `AGENTS.md`, `.assistant_instructions.md` and `.assistant`. The agent discovers instructions here. The launcher lives in `host`, and `prepare` registers or restores the project under `state`. Keep the returned environment private. If a file conflicts, [inspect the collision](troubleshooting.md) before proceeding.

## 5. Verify now or reconnect later

These assignments work in a new Bash window too. Use the same base as before.

```bash
base="$HOME/anchor-demo"
repo="$base/repo"
config="$base/host/anchor.toml"
python="$base/venv/bin/python"
anchor="$base/venv/bin/anchor"
route=(--portfolio "$config" --host-id local --project-id example)
"$anchor" "${route[@]}" exec orient | "$python" -c 'import json,sys; r=json.load(sys.stdin); assert r["ok"] and r["result"]["envelope"]["state"]["project"]=="example"; print(r["result"]["kind"], "example")'
```

Expect `orientation example`. This verifies the CLI route. Next, [inspect the project](../tutorials/first-project.md), [close a task](../tutorials/first-task.md) and [connect the agent](../getting-started.md#connect-an-agent). For real use choose [backups](../configuration/storage-and-recovery.md), [approval delivery](../configuration/approvals.md) and [review rules](../configuration/review-policies.md).
