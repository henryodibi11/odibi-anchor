# Amp CLI with Anchor 0.4.30

## 1. Install the workspace instructions

Use [Windows](../setup/windows.md) or [Linux](../setup/linux.md) setup for host
`local`, project `example`, authority `personal`. Choose `amp` instead of `claude`
in the adapter variable **before** creating `host/anchor.toml`. The setup guide's
`setup-host amp` step uses `$HOME/anchor-demo/host` as `--home` and
`$HOME/anchor-demo/repo` as `--target`. Don't repeat it after `prepare`.

Check `repo/AGENTS.md` for the pointer to `.assistant_instructions.md`, then
follow that to `host/instructions.md`. These files tell Amp how to work; they
don't start Anchor. If team guidance conflicts or another adapter already owns
the installation, stop and review [host reconciliation](../guides/host-home.md)
instead of overwriting `AGENTS.md` or switching adapters in place.

## 2. Add a local workspace server

Run the [stdio smoke test](generic-mcp.md). Merge the `anchor` entry into
`repo/.amp/settings.json`, creating `.amp/` if needed. `amp.mcpServers` is one
literal key. Check for the same name in CLI flags, workspace settings, user
settings and skills, in that precedence order. Keep only one intended route.

Replace every `/home/alex/anchor-demo` with your absolute base. On Windows use
forward slashes and a command like `C:/Users/alex/anchor-demo/venv/Scripts/python.exe`.
Keep this machine-specific configuration local. An orb won't have your local
venv, checkout or state directory.

```json
{
  "amp.mcpServers": {
    "anchor": {
      "command": "/home/alex/anchor-demo/venv/bin/python",
      "args": ["-m", "odibi_anchor.mcp_server"],
      "env": {
        "ANCHOR_HOME": "/home/alex/anchor-demo/state",
        "ANCHOR_PROJECT_ID": "example",
        "ANCHOR_PROJECT_ROOT": "/home/alex/anchor-demo/repo"
      }
    }
  }
}
```

## 3. Confirm trust and routing

From `$HOME/anchor-demo/repo`, run `amp mcp doctor`. If awaiting approval,
review the command and paths, then run `amp mcp approve anchor` only if trusted.
Recheck with `amp mcp doctor`. Start a fresh local Amp session in the repo and ask:

> Which workspace instructions did you load? Follow the Anchor pointer to its
> launcher. Search for Anchor MCP tools and list their names without invoking them.

Expect `AGENTS.md`, `host/agent_bootstrap.py` and tools including `anchor_help`
and `anchor_execute`. To verify that Amp actually uses the server, ask:

> Use Anchor MCP, not shell commands. Call anchor_help for action concurrency,
> then anchor_execute with action concurrency and args {"command":"inspect"}.
> Report the returned project_id and target_root or the error. Don't edit files.

Check the tool trace for both calls and verify `example` and the canonical repo
path. Stop if they differ. This tests MCP routing, not automatic compliance with
the host contract. Don't run another writer against the same project.

Amp: [AGENTS.md](https://ampcode.com/docs/customize/agents-md) · [local MCP configuration and trust](https://ampcode.com/docs/customize/mcp).
