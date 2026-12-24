# Find the first setup step that failed

Stop at the first mismatch. Don't delete a database, replace instructions or repeat a write just because the terminal lost its reply. For the local demo, restore the step 5 variables from [Windows](windows.md) or [Linux](linux.md). Use [notebook recovery](databricks.md#returning-to-your-project) for Databricks.

## Start with diagnostics

```powershell
& $python -m pip check
& $python -c "import sys, odibi_anchor as a; print(sys.executable, a.__version__, a.__file__)"
& $anchor doctor --fresh-compute --config $config --host local --project example
```

```bash
"$python" -m pip check
"$python" -c 'import sys, odibi_anchor as a; print(sys.executable, a.__version__, a.__file__)'
"$anchor" doctor --fresh-compute --config "$config" --host local --project example
```

Expect the demo interpreter, `0.4.30`, a package inside that environment and `ready` after setup. Read `next_operation` for a blocked step. Don't paste full diagnostics, paths, environments, request IDs or approval challenges into public issues.

## Match the symptom

| Symptom | What to check next |
| --- | --- |
| Command missing, import error or wrong version | Check the absolute executable. Use that Python's `-m pip`, not a global `pip`. In WSL use Linux paths and `bin`. Avoid running the check inside an Anchor source checkout. |
| `anchor.toml` already exists | [Inspect host, project and authority](../configuration/portfolio.md). Use `add-project` only for an approved new project. |
| Unmanaged destination collision | Preserve the named file. Review the [host dry run and backup](../guides/host-home.md) with the owner, or start the demo in a fresh folder. Don't force an overwrite. |
| Unexpected project, missing history or empty database | Stop writers. Compare resolved and actual paths. Verify the mount and [recovery lineage](../configuration/storage-and-recovery.md) before `prepare`. |
| CLI works, agent ignores guidance | Check which directory the client opened, competing instruction files and the adapter. Start a fresh session after fixing discovery. |
| Agent sees instructions but no tools | Run the [stdio check](../integrations/generic-mcp.md) in the client's environment. Check project trust and executable paths. A remote agent can't use your desktop paths. |
| Shell appears idle or JSON fails | `anchor shell` expects one complete JSON object per line. For PowerShell one-shot requests, pipe JSON into `exec ACTION --request-file -`. Separate `exec` processes don't share a session. |
| `ok: true` with warnings | Inspect `envelope.outcome` and `warnings`. For a journal conflict, [read the existing trail](../tutorials/first-task.md) before considering any retry. |
| Work is recorded but delivery waits | Check the [review minimum](../configuration/review-policies.md) and [pending decisions](../configuration/approvals.md). Neither a new client nor a repeated prompt grants authority. |

After correcting the cause, repeat the **read-only check** that exposed it. For a support report, give the OS, package version, failing step, redacted error code, expected outcome and what the readback showed.
