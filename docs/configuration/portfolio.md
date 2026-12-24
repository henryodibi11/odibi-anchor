# Check which project Anchor will open

Use this guide before you let an agent edit files, especially after switching machines or moving a checkout. You want two answers: **which directory will change, and where will Anchor keep its records?** You can check both without starting a session.

For a first install, follow [Windows](../setup/windows.md) or [Linux and WSL](../setup/linux.md) through setup. Those steps create a private `anchor-demo` directory and scaffold `host/anchor.toml` once. If you already have a portfolio, start with inspection, not another scaffold. The examples use Anchor 0.4.30 and the `claude` adapter.

## Read the map

A portfolio is an owner's routing file, not a login or a record of the last project opened. Look for these entries in the generated file. Paths below are relative to the demo **for illustration**; the file stores absolute paths.

| Entry | Demo value | Why it matters |
| --- | --- | --- |
| `schema_version` | `1` | Portfolio format, not the Anchor release number. |
| `authority.id` | `personal` | Names the owner scope of the database and snapshots. This example label does not change the fixed `authority.trust_domain` of `work`. Keep unrelated authorities in separate portfolios and stores. |
| `hosts.local.adapter` | `claude` | Selects host guidance. `local` is the name you gave this host, not an automatic machine lookup. |
| `hosts.local.instruction_root` | `repo` | Where the client discovers instructions. In this setup `setup-host --home` puts the managed launcher and binding in **`host`**, not the live database directory. |
| `hosts.local.local_state_root` | `state` | Private local directory for working state. Without a `durable_root`, no automatic remote recovery is configured. |
| `projects.example.targets.local` | `repo` | Exact work directory for project `example` on host `local`. Repository metadata and personas don't select it. |

The instruction root and target happen to match here. A second project needs its own target; it doesn't become active because you changed directories. Keep tokens, passwords and [approval settings](approvals.md) out of this file.

## Inspect the route without writing

Choose one shell. Run one command at a time; stop on an error or an unexpected path. Keep the returned paths and configuration private.

**PowerShell**

```powershell
$base = Join-Path $HOME 'anchor-demo'
$anchor = "$base\venv\Scripts\anchor.exe"
$config = "$base\host\anchor.toml"
& $anchor portfolio show --config $config
& $anchor portfolio validate --config $config --host local
& $anchor portfolio resolve --config $config --host local --project example
& $anchor doctor --fresh-compute --config $config --host local --project example
```

**Bash**

```bash
base="$HOME/anchor-demo"
anchor="$base/venv/bin/anchor"
config="$base/host/anchor.toml"
"$anchor" portfolio show --config "$config"
"$anchor" portfolio validate --config "$config" --host local
"$anchor" portfolio resolve --config "$config" --host local --project example
"$anchor" doctor --fresh-compute --config "$config" --host local --project example
```

Read the JSON under `result`:

1. **Show** returns the document and `sha256`, a fingerprint of the file you actually read. Save the fingerprint when a guarded change asks for it.
2. **Validate** should report `validation.status: valid` and an empty `required_missing`. Also inspect `validation.selected_host.targets`: the intended directory must exist. `valid` alone isn't proof of that. A missing optional durable root can appear under `recommended_missing`.
3. **Resolve** should return `status: resolved`, `binding_inputs` naming `local`, `example` and your exact `repo`, and `environment.ANCHOR_HOME` pointing at `state`. These are launch inputs, not variables to export yourself.
4. **Doctor** checks what the launcher would actually discover. On a prepared demo expect `ready` and `next_operation.operation: run_managed_launcher`. That doesn't start a client or prove it can review or approve work. On a new installation you may first see `action_required` for host setup or registration.

## When the checks disagree

| Observation | Next safe step |
| --- | --- |
| `project is not configured` | Compare the exact ID and host with `show`. If this really is a new project, get permission and inspect `portfolio add-project --help`, not another scaffold. Use `--expected-sha256` with the fingerprint from `show` to guard against concurrent changes. |
| Resolve is right but doctor selects another portfolio | Check the launcher's explicit `ANCHOR_PORTFOLIO_CONFIG` input and environment before the host binding and default. Have the owner reconcile the intended binding using the same adapter, instruction root and `--home` as setup. Don't edit the sidecar or move the file to silence the error. |
| `route_target_conflict` or `managed_descriptor_damaged` | Stop before editing. A moved checkout and a broken `PROJECT.md` require different repairs. Use the [move preflight](../guides/portfolio-and-durable-state.md#moving-a-project-target) or [descriptor repair preview](../guides/portfolio-and-durable-state.md#descriptor-repair) with the owner. |
| Unexpected empty state or missing durable storage | Verify the authority, mount and [recovery plan](storage-and-recovery.md) before preparing anything. |

`portfolio prepare` **writes**: it can restore data, initialize a database or register a project. Use the setup steps only after confirming the route and authorization. For later policy changes, use the guarded [review policy example](review-policies.md) rather than hand-editing TOML. The installed `portfolio schema` command and [PortfolioV1 implementation](../../src/odibi_anchor/portfolio.py) describe the supported fields; [host home](../guides/host-home.md) explains the installed layout.
