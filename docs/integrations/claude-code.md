# Claude Code with Anchor 0.4.30

## 1. Check the instruction files

Finish [Windows](../setup/windows.md) or [Linux](../setup/linux.md) setup with the
default `claude` adapter. Use host `local`, project `example`, authority `personal`.
The setup guide's `setup-host claude` step uses `$HOME/anchor-demo/host` as
`--home` and `$HOME/anchor-demo/repo` as `--target`. Don't repeat it after `prepare`.

Open `$HOME/anchor-demo/repo`, not its parent. `CLAUDE.md` points Claude Code to
`.assistant_instructions.md`, which leads to `host/instructions.md` under the demo
base. The portfolio is `host/anchor.toml`. Claude also gets native discovery under
`.claude/skills/`. None of this registers an MCP server. If setup reports a conflict
with team instructions, skills or a prior host, preserve them and review the
[reconciliation plan](../guides/host-home.md) before changing anything.

## 2. Connect the local tools

Run the [stdio check](generic-mcp.md) first. Merge this entry into `repo/.mcp.json`.
Replace `/home/alex/anchor-demo` throughout with your absolute demo base. On Windows
use forward slashes and a command like `C:/Users/alex/anchor-demo/venv/Scripts/python.exe`.
Keep machine paths out of commits. Check for an existing `anchor` in local, project
or user settings first; a local definition can hide the project one.

```json
{
  "mcpServers": {
    "anchor": {
      "type": "stdio",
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

## 3. Verify both paths

Start `claude` in `repo`. Review the executable and approve the project server
only if trusted. Check `/memory` for `CLAUDE.md` and `/mcp` for a connected `anchor`.
Ask in a fresh session:

> Which project instructions did you load? Follow the Anchor pointer and name
> the managed launcher. Discover the Anchor MCP tools without calling them yet.

Expect `host/agent_bootstrap.py` and tools including `anchor_help` and `anchor_execute`.
Now ask:

> Use Anchor MCP, not a shell. Call anchor_help for action concurrency, then
> anchor_execute with action concurrency and args {"command":"inspect"}.
> Report the returned project_id and target_root or the blocker. Don't edit files.

Inspect the actual tool calls. Expect `example` and your canonical `repo` path.
A connected server alone doesn't prove routing, and this diagnostic doesn't run
the managed Python workflow or authorize edits. Stop on a mismatch; correct the
settings and restart rather than starting a second writer.

Claude Code: [memory](https://code.claude.com/docs/en/memory) · [MCP scopes and approval](https://code.claude.com/docs/en/mcp).
