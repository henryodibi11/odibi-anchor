# Codex CLI with Anchor 0.4.30

## 1. Choose the instruction adapter before setup

Follow [Windows](../setup/windows.md) or [Linux](../setup/linux.md) for host `local`,
project `example`, authority `personal`. Use `chatgpt` **instead of** `claude` for
the adapter variable before creating `host/anchor.toml`. The setup guide's
`setup-host chatgpt` step uses `$HOME/anchor-demo/host` as `--home` and
`$HOME/anchor-demo/repo` as `--target`. Don't repeat it after `prepare`.

`chatgpt` is an **AGENTS.md compatibility choice**, not a dedicated Codex adapter
or a ChatGPT service connection. `repo/AGENTS.md` directs Codex to
`.assistant_instructions.md` and ultimately `host/instructions.md`. It doesn't
configure tools. Don't layer this over a Claude or Amp installation. If you already
have a host or conflicting team rules, use a fresh demo or review
[host reconciliation](../guides/host-home.md); don't replace team guidance.

## 2. Configure stdio for this project

Complete the [MCP smoke test](generic-mcp.md). In the trusted demo repo, create
`.codex/` if needed and merge these tables into `.codex/config.toml`. Check for
another `anchor` in project or user config first. Never duplicate a TOML table.
Replace `/home/alex/anchor-demo` everywhere with your absolute base. On Windows
use paths like `C:/Users/alex/anchor-demo` and `venv/Scripts/python.exe` instead
of `venv/bin/python`. Don't commit personal paths.

```toml
[mcp_servers.anchor]
command = "/home/alex/anchor-demo/venv/bin/python"
args = ["-m", "odibi_anchor.mcp_server"]

[mcp_servers.anchor.env]
ANCHOR_HOME = "/home/alex/anchor-demo/state"
ANCHOR_PROJECT_ID = "example"
ANCHOR_PROJECT_ROOT = "/home/alex/anchor-demo/repo"
```

## 3. Check discovery, then request a real call

Start a new `codex` session from `$HOME/anchor-demo/repo`. Project config requires
trust; review the files first. Check `/mcp` for `anchor`, then ask:

> List the project instruction files already loaded. Follow the Anchor guidance
> pointer and identify the launcher. Which Anchor MCP tools can you discover?

Look for `AGENTS.md`, `host/agent_bootstrap.py`, `anchor_help` and `anchor_execute`.
An `AGENTS.override.md` can displace `AGENTS.md`; long instruction chains can also
hit Codex's byte limit. Resolve missing guidance before relying on it.

> Use Anchor MCP only. Call anchor_help for action concurrency, then call
> anchor_execute with action concurrency and args {"command":"inspect"}.
> Show just project_id and target_root from the result. Stop on errors. No edits.

Verify the tool trace and compare `example` and the canonical repo path with
setup. If wrong, stop and check the active config and state directory. Discovery
isn't execution; a successful inspection isn't task registration, a persistent
Python session or permission to write outside the sandbox.

Codex: [instruction discovery](https://developers.openai.com/codex/guides/agents-md/) · [MCP configuration](https://developers.openai.com/codex/mcp/).
