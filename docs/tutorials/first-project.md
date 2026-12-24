# Verify your first project

Start after step 5 of [Windows](../setup/windows.md) or [Linux and WSL](../setup/linux.md). The sample is deliberately a folder with a text file. You don't need a Git commit, a database server or an AI account to understand routing.

## Predict where a change would go

Imagine asking an agent to correct a unit. Which folder would it edit? Where would another session find the evidence? Under `anchor-demo` you should see four siblings:

| Folder | What to inspect | What it means |
| --- | --- | --- |
| `venv` | Python and `anchor` executables | Installed software. Reinstalling a package doesn't restore records. |
| `host` | `anchor.toml`, `agent_bootstrap.py`, `instructions.md` | The project map, managed entry point and guidance. |
| `repo` | `flow.txt`, instructions and `.assistant` | Work target and client discovery. |
| `state` | `.agent_memory.db` and `workspace` | Private working records. Don't commit these or open the database for editing. |

## Compare configuration with runtime

Use one shell. `resolve` reads the map. `concurrency inspect` checks the running process. The latter name refers to whether operations can coexist; here we only need the route it reports.

```powershell
& $anchor portfolio resolve --config $config --host local --project example
'{"command":"inspect"}' | & $anchor @route exec concurrency --request-file -
```

```bash
"$anchor" portfolio resolve --config "$config" --host local --project example
"$anchor" "${route[@]}" exec concurrency '{"command":"inspect"}'
```

Find `result.binding_inputs` in the first answer. In the second, look in `result.domains` for `domain: route` and read `binding`. Expect `project_id: example`, `target_root` ending in `anchor-demo/repo`, `anchor_home` ending in `anchor-demo/state` and route status `exact`. Compare **full paths**, not just the last folder name. Keep those responses private.

If anything differs, [check discovery](../configuration/portfolio.md). If everything agrees, [run a small task](first-task.md). For your own checkout, [add a project](adding-another-project.md) rather than renaming the sample in place.
