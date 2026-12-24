---
name: setting-up-odibi-anchor
description: Installs, configures, diagnoses, upgrades, or recovers Odibi Anchor across local, Amp, Claude, ChatGPT, and Databricks hosts; do not use for ordinary work after a healthy Anchor runtime is already bound.
---

# Setting up Odibi Anchor

Establish one verified path from package installation to an exact managed-project runtime.

## When to load

Load when Anchor is missing, stale, unconfigured, bound to the wrong project, recovering
after compute replacement, or being installed for a new host or repository.

## When NOT to load

Do not load for ordinary implementation, review, data work, or memory use after the managed
launcher returns a ready startup packet.

## Workflow

1. Identify the exact intended project ID and instruction root. For an existing configured
   project, run the `agent_bootstrap.py` path from setup or fresh-compute doctor with only
   `init_globals={"ANCHOR_PROJECT_ID": "<project-id>"}`. Do not rediscover host, local state,
   durable state, authority, target, or portfolio paths manually.
2. The managed Databricks launcher checks PyPI before importing Anchor. Follow this decision table:

   | Condition | Exact action |
   |---|---|
   | Package missing or version must change | Execute the launcher's exact pinned latest-stable `%pip install` remediation, restart Python once, then rerun the launcher. |
   | Fresh Python process with the correct package | Run the launcher once. Do not reinstall or restart. |
   | Healthy runtime, new logical task | Call `new_session`; do not reinstall, restart, rerun `setup_host`, or re-bootstrap. |
   | Interrupted task after reconnect | Verify the route and inspect `open_tasks` after launch. Use `task_rebind` with the exact `task_window_id`, not `new_session`. |
   | Initial host setup, released-guidance reconciliation after upgrade, or diagnosed drift | Run `setup_host`, then launch in the current fresh process unless installation itself required a restart. |

   After installation, run `dbutils.library.restartPython()` exactly once.
   Never guess a version or use an unrecorded moving install. The launcher verifies
   distribution/runtime agreement. Restarting is required after installation or upgrade, not
   after ordinary setup, bootstrap, session creation, or task completion.
3. Inspect `STARTUP_PACKET`: require `status=ready`, the requested project ID and exact target,
   then use its `managed_artifact_actions` for artifact discovery instead of direct traversal.
4. For an approved new private setup, use `anchor init` or `odibi_anchor.onboarding.initialize`. Set `home` and `projects_root`; `discover` only lists candidates. Register explicitly with `add-project`. The project entry is `AGENTS.md` for Amp or Codex compatibility and `CLAUDE.md` for Claude. `--instruction-root` selects shared resources, not an arbitrary filename. For Databricks use a Workspace home below the user root, separate local compute state and a private durable Volume. Check that the full `.assistant_instructions.md` is at the user root. Supply `instruction_root` explicitly if ambiguous. Never overwrite conflicting guidance or infer client consumption from doctor.

   For manual setup with no existing portfolio, create a launch-ready PortfolioV1 without manual TOML surgery:

   ```bash
   anchor portfolio scaffold \
     --config <absolute-config-path> \
     --host <host-id> --adapter <adapter> \
     --target-root <absolute-project-root> --project <project-id> \
     --authority <authority-id> --local-state-root <absolute-local-state-root> \
     --instruction-root <absolute-instruction-root> \
     [--durable-root <absolute-durable-root>]
   ```

   If the portfolio exists but the explicitly approved project does not, prefer the managed
   launcher with `ANCHOR_CREATE_PROJECT=True` and one exact existing `ANCHOR_PROJECT_ROOT`.
   It performs the guarded portfolio update, scaffold/register, and durable checkpoint. The
   target need not be Git unless source-change evidence is required. A request merely to use a
   project does not authorize this write-capable path.

5. For an explicitly approved retention-policy change to an existing portfolio, use the
   public optimistic-concurrency API instead of editing TOML or snapshot storage directly:

   ```python
   from odibi_anchor.portfolio import (
       load_portfolio_document,
       validate_portfolio,
       write_portfolio,
   )

   config_path = "<absolute-portfolio-path>"
   host_id = "<host-id>"
   document = load_portfolio_document(config_path)
   portfolio = document["portfolio"]
   portfolio.setdefault("durability", {})["retention"] = {
       "days": 1,
       "minimum_snapshots": 3,
   }
   validation = validate_portfolio(portfolio, host_id=host_id)
   assert validation["status"] == "valid", validation
   written = write_portfolio(
       config_path,
       portfolio,
       expected_sha256=document["sha256"],
   )
   assert written["validation_status"] == "valid", written
   ```

   This policy is portfolio-wide. After the write, start a fresh Python process and rerun the
   managed launcher before checkpointing so the runtime loads the new policy. Let the next
   successful managed checkpoint enforce retention; never delete manifests or blobs manually.

6. Run `anchor portfolio validate`, then `anchor setup-host <adapter> --target
   <instruction-root>`. Setup is manifest-managed and must refuse modified managed files
   or incompatible user-owned collisions.
7. The managed launcher is the primary preparation path. Use the direct preparation API below
   only to recover or diagnose a launcher failure; do not substitute a prohibited CLI subprocess:

   ```python
   import os
   import runpy
   from odibi_anchor import prepare_portfolio_runtime

   prepared = prepare_portfolio_runtime(
       config_path="<absolute-portfolio-path>",
       host_id="<host-id>",
       project_id="<project-id>",
   )
   os.environ.update(prepared["environment"])
   namespace = runpy.run_path(prepared["next_operation"]["arguments"]["script"])
   anchor = namespace["anchor"]
   ```

   Do not set `ANCHOR_HOME` manually, map `ANCHOR_DURABLE_ROOT` to it, or probe the durable
   Volume through FUSE. Preparation keeps live state on local compute and restores immutable
   snapshots through the Databricks Files API. Apply every returned environment field exactly.
   On shared/serverless compute, configure a stable user-specific local state base rather than
   a generic `/tmp/odibi-anchor` path. The launcher derives a physical root from the effective UID
   and a non-reversible OS-account fingerprint so recycled numeric UIDs never reopen another
   identity's live SQLite state.
   It atomically migrates an accessible legacy base once; when the base belongs to a prior
   identity, a verified v2 restore safely relocates database, artifact, and continuity state.
   Do not persist an ephemeral UID in the portfolio or update the portfolio after each restart.
   Other hosts may use `anchor portfolio prepare --config <path> --host <id> --project <id>`.
   The `anchor` callable comes from the launcher namespace or `launch()` return value; never
   attempt `from odibi_anchor import anchor`.
8. Run doctor after applying the prepared environment and follow any remediation. If doctor
   is run earlier on unconfigured Databricks, follow its `portfolio.prepare` operation rather
   than inventing route or state paths.
9. Verify the immutable route, orientation, and task lifecycle before substantive work.
   Accept the task before loading task-specific skills; then load every skill named in the
   accepted task result with `anchor("skill_loaded", "<name>")`. `skill_loaded` requires the
   active task by design, so calling it before task acceptance is an invocation error, not a
   circular dependency.

## Host boundaries

- **Databricks/Genie:** keep live SQLite and managed project artifacts under `/tmp`; use a UC
  Volume only for immutable database-and-artifact snapshots through the Workspace Files API.
  Use the Databricks extra. After compute replacement, rerun portfolio preparation to restore
  both before launch. Never run concurrent
  writers unless the actual filesystem/runtime has been qualified. The preferred launcher
  automatically attaches read-only Git Folder identity when the Workspace API can attest the
  target. For source changes, retain implementation mode, declare exact repository scope, and
  explicitly acknowledge unknown local Git state; do not downgrade source work to planning.
- **Amp:** install the MCP extra when using the stdio server. Keep the virtual environment
  and `ANCHOR_HOME` outside ephemeral build output.
- **Claude:** install guidance at the host's instruction root and preserve user-owned
  `CLAUDE.md` content when it already delegates to `.assistant_instructions.md`.
- **ChatGPT:** use only the execution and persistence capabilities actually available;
  do not claim durable or stateful operation from a guidance-only attachment.

## Recovery

For absent local Databricks state, rerun portfolio preparation before doctor or bootstrap rather
than copying SQLite manually. For modified managed guidance, inspect the collision and preserve
the user's file; never delete staging, legacy, state, or snapshot directories by pattern.
Cleanup requires an exact inventory and classification as active, evidence, rollback, or
disposable.

Never replace a managed project's whole `PROJECT.md`; edit it only in place and preserve its
frontmatter route fields `id`, `project_type`, and `target_root`. Never hand-edit route fields,
the portfolio, or state; the gate blocks route changes with `managed_descriptor_route_change`.
If startup reports `managed_descriptor_damaged`, repair `PROJECT.md` only through the
owner-approved `anchor portfolio repair-descriptor` (dry run first, then `--approve` with the
same expected SHA-256). To change a launched project's target, the owner runs
`anchor portfolio move-target` (dry run first; it refuses unless no task is open).
`anchor("project", "set_target", ...)` retargets only a never-launched project and otherwise
refuses with `project_retarget_requires_migration`. For edited or stale managed guidance, run
`anchor setup-host <adapter> --target <root> --reconcile` (a dry run) before any approved apply;
on a fresh Databricks compute, `anchor doctor --fresh-compute` explains each startup step without
writing.

## Related skills

Use [[dependency-management]] when changing package dependency policy. Use
[[debugging]] only when a verified setup path fails because of a product defect.

## Enforcement

Self-enforced. Portfolio validation, immutable routing, host manifests, authority checks,
and lifecycle gates enforce the underlying runtime boundaries.
