# OpenCode with Anchor 0.4.30 over generic MCP

## 1. Keep the existing demo host

Complete [Windows](../setup/windows.md) or [Linux](../setup/linux.md) setup and
the [generic MCP smoke test](generic-mcp.md). Keep the default `claude` host
adapter for the demo (`local` host, `example` project, `personal` authority).
`$HOME/anchor-demo/host/anchor.toml` is Anchor's portfolio, not OpenCode config.

There is no `setup-host opencode` in this release. This connects **generic stdio
tools**. It doesn't install a dedicated OpenCode harness, plugins, hooks, role
mappings or workflow enforcement. If you already use a separate harness, check
its server and instructions first; don't register a second writer.

OpenCode can read `repo/AGENTS.md`, falling back to `CLAUDE.md` in that directory
when supported and no `AGENTS.md` exists. Check which file wins. If team rules
take precedence, ask the owner to include a direction to read
`.assistant_instructions.md` before substantive work. Don't replace team files
or edit managed pointers. Instructions alone don't connect MCP.

## 2. Configure the project server

In `$HOME/anchor-demo/repo`, merge this into `opencode.jsonc`. Don't create a
competing config if the project already has one. This follows the linked
OpenCode docs' `mcp.servers` schema. If your version expects server names directly
under `mcp`, move just the `anchor` object up one level; don't configure both.
Check global settings for a conflicting name too.

Replace `/home/alex/anchor-demo` throughout with the absolute demo base. For
Windows the first command element looks like `C:/Users/alex/anchor-demo/venv/Scripts/python.exe`.
Keep these paths local. OpenCode uses a command **array** and `environment`, not
separate `args` and `env` keys.

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "anchor": {
        "type": "local",
        "command": ["/home/alex/anchor-demo/venv/bin/python", "-m", "odibi_anchor.mcp_server"],
        "environment": {
          "ANCHOR_HOME": "/home/alex/anchor-demo/state",
          "ANCHOR_PROJECT_ID": "example",
          "ANCHOR_PROJECT_ROOT": "/home/alex/anchor-demo/repo"
        }
      }
    }
  }
}
```

## 3. Verify discovery separately from execution

After reviewing the executable and project config, use `opencode mcp list`
from `repo` to check for a connected `anchor`. In a fresh project session ask:

> Which project instruction file was loaded? Follow any Anchor pointer and
> identify the launcher. Discover the Anchor tools without invoking them.

Look for `host/agent_bootstrap.py`, `anchor_help` and `anchor_execute`. If tools
are missing, check the active agent's permissions and server status. Then ask:

> Through Anchor MCP only, call anchor_help for action concurrency and then
> anchor_execute with action concurrency and args {"command":"inspect"}.
> Report project_id and target_root from the response or the blocker. No edits.

Inspect the actual tool trace for the calls and check for `example` and your
canonical `repo` path. Stop on a mismatch. A connection or a model's summary
alone doesn't verify the route, and this test doesn't validate a separate harness.

OpenCode: [instructions](https://opencode.ai/docs/rules/) · [local MCP servers](https://opencode.ai/docs/mcp-servers/).
