# Get started with Odibi Anchor

**New to Anchor on Windows, Linux or WSL?** [Set up a local project with `anchor init` (0.4.31)](setup/local.md). Choose an Anchor home and a projects root, then register only the projects you want. You don't need an AI client.

Already have a portfolio? [Inspect it](configuration/portfolio.md) before creating anything.

## Manual walkthroughs and Databricks

| Where the work runs | Start here |
| --- | --- |
| Windows PowerShell | [Install and reconnect on Windows](setup/windows.md) |
| Linux, including Ubuntu in WSL | [Install and reconnect in Bash](setup/linux.md) |
| Personal Databricks workspace | [Notebook setup, durable storage and relaunch](setup/databricks.md) |

Use **one** path. The manual local walkthroughs and tutorials below use Anchor 0.4.30, a private virtual environment and a disposable `anchor-demo` folder. They're alternatives to `anchor init`, not steps to run after it. The notebook has its own launcher and recovery steps.

## Learn the local workflow

1. [Verify your first project](tutorials/first-project.md). Compare the configured path with the directory the running process selected.
2. [Complete a first task](tutorials/first-task.md). Inspect a flow unit and retrieve the saved observation. See the 0.4.30 journal warning before interpreting closure.
3. [Add another project](tutorials/adding-another-project.md). Check both routes and deliberately try an unknown ID.

## Connect an agent

`anchor.toml` maps names to locations. It doesn't teach an agent the workflow, start tools or authorize decisions. Choose the instruction adapter **before** the OS walkthrough. Then [test generic MCP](integrations/generic-mcp.md) and follow one client guide.

| Client | Setup adapter | What to verify |
| --- | --- | --- |
| [Claude Code](integrations/claude-code.md) | `claude` | `CLAUDE.md`, skills and project MCP |
| [Codex CLI](integrations/codex.md) | `chatgpt` | `AGENTS.md` compatibility and trusted project TOML |
| [Amp CLI](integrations/amp.md) | `amp` | Workspace instructions and local server settings |
| [OpenCode](integrations/opencode.md) | Demo `claude` | Generic tools only, separate from a supervised harness |

## Before using real work

Check [routing](configuration/portfolio.md), [backup and restore](configuration/storage-and-recovery.md), [owner approvals](configuration/approvals.md) and [review requirements](configuration/review-policies.md). Practice restoring to an empty destination. For a failure, [start with the symptom](setup/troubleshooting.md). For existing deployments see the [installation reference](guides/getting-started.md).

## What was exercised on 0.4.30

Clean local setup and orientation ran on Windows, Debian Linux and Ubuntu WSL. A real stdio client checked the server on Windows and Linux. The task trail was readable despite the journal warning. Client configuration examples were syntax checked; that doesn't establish a live session with any of the four products. The notebook used static and simulated checks, not a live Databricks workspace. No external approval channel was exercised.
