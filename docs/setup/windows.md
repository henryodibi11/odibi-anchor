# Set up Anchor on Windows

For a new installation, use the [interactive PowerShell setup (0.4.31)](local.md) instead of this manual 0.4.30 demo.

Start in a normal PowerShell window. This walkthrough creates a disposable project in your user folder, installs Anchor 0.4.30 privately and verifies the project it opens. You don't need Docker, administrator access to run Anchor, an AI subscription or a running MCP server.

## 1. Check the prerequisites

Install [64-bit Python](https://www.python.org/downloads/windows/) with the Python launcher and [Git for Windows](https://git-scm.com/download/win) if missing. Reopen PowerShell after installation. Anchor requires Python 3.11 or later. The example uses 3.12. Orientation needs Git on PATH even if the sample folder isn't a Git checkout.

```powershell
py -3.12 --version
git --version
```

You should see two versions. If `py` isn't available, use the full path to your Python executable instead of `py -3.12` below. Run the blocks in order in **one window**. Stop if a command fails. Don't paste the whole guide into a terminal.

## 2. Make a private installation

Choose a **new** folder. Keep the environment, configuration and database outside the project. Use a local disk, not a synchronized or shared folder. Choose the adapter before installing guidance: `claude` for Claude Code, `chatgpt` for the [Codex compatibility path](../integrations/codex.md), or `amp` for Amp. For a command-line trial you can leave `claude` selected without having Claude installed.

```powershell
$base = Join-Path $HOME 'anchor-demo'
$adapter = 'claude'
if (Test-Path $base) { throw 'Choose a new demo folder. For an existing installation, use the reconnect section.' }
$repo = Join-Path $base 'repo'
$config = Join-Path $base 'host\anchor.toml'
$python = Join-Path $base 'venv\Scripts\python.exe'
$anchor = Join-Path $base 'venv\Scripts\anchor.exe'
New-Item -ItemType Directory -Path $repo -Force | Out-Null
Set-Content -LiteralPath "$repo\flow.txt" -Value 'Flow unit: m3/h' -Encoding ascii
py -3.12 -m venv "$base\venv"
& $python -m pip install 'odibi-anchor[mcp,dev,semantic,governance]==0.4.30'
& $python -m pip check
& $python -c "import odibi_anchor as a; print(a.__version__, a.__file__)"
```

`venv` isolates Python packages. `&` runs the exact program at the path in the variable, so you don't need to activate the environment or change PowerShell execution policy. Expect `No broken requirements found` and `0.4.30` under `anchor-demo\venv`. The extras include the MCP server and tools for checks and edits. For CLI-only investigation, the base `odibi-anchor==0.4.30` package is enough.

## 3. Tell Anchor where work belongs

The portfolio maps a host (`local`) and a project (`example`) to your checkout. `personal` names the authority for this demo. It doesn't sign you in or grant approval. The [portfolio guide](../configuration/portfolio.md) explains the generated fields.

```powershell
& $anchor portfolio scaffold --config $config --host local --adapter $adapter --project example --target-root $repo --authority personal --local-state-root "$base\state" --instruction-root $repo
& $anchor portfolio validate --config $config --host local
```

Look for `valid`. If `anchor.toml` already exists, don't recreate it. An existing project goes through [add-project](../tutorials/adding-another-project.md).

## 4. Install instructions and prepare the project

```powershell
& $anchor setup-host $adapter --target $repo --home "$base\host" --portfolio $config --host local
& $anchor portfolio prepare --config $config --host local --project example
Get-ChildItem -Force $repo -Name
```

`setup-host` writes managed instructions and a binding to the portfolio. Look for `CLAUDE.md` or `AGENTS.md`, `.assistant_instructions.md` and `.assistant`. `prepare` registers or restores this project under `state`. Neither command connects an AI client. Keep the preparation output private. If setup finds existing instructions, [resolve the collision](troubleshooting.md) rather than overwriting them.

## 5. Verify now or reconnect later

In a new PowerShell window, you only need the paths and route. Adjust the base if you used another folder. Do **not** rerun installation or scaffold.

```powershell
$base = Join-Path $HOME 'anchor-demo'
$repo = Join-Path $base 'repo'
$config = Join-Path $base 'host\anchor.toml'
$python = Join-Path $base 'venv\Scripts\python.exe'
$anchor = Join-Path $base 'venv\Scripts\anchor.exe'
$route = @('--portfolio', $config, '--host-id', 'local', '--project-id', 'example')
$reply = & $anchor @route exec orient | ConvertFrom-Json
if (-not $reply.ok -or $reply.result.envelope.state.project -ne 'example') { throw 'Stop: check the project route' }
$reply.result.kind
$reply.result.envelope.state.project
```

Expect `orientation` and `example`. That's a CLI check, not proof that an agent loaded the instructions. Next, [inspect the project](../tutorials/first-project.md), [close a task](../tutorials/first-task.md) and [connect your client](../getting-started.md#connect-an-agent). Before using real data, decide [where to back up](../configuration/storage-and-recovery.md), [how decisions reach you](../configuration/approvals.md) and [what review you require](../configuration/review-policies.md).
