# Changelog

All notable changes to Odibi Anchor are documented here. This project follows [Semantic Versioning](https://semver.org/).

## [0.4.35] - 2027-01-02

- The owner can approve with a plain `approve` (or `decline`), optionally followed by a note, in Slack or in the session. Typing the 64-character challenge is no longer required; the channel binds the reply to its subject, and a reply quoting a different challenge hash is refused. Memory promotion and dirty adoption still require the exact challenge.
- Any task that can save records, such as a `planning` task, can review a work-item plan without a host-assigned reviewer role. Standalone MCP clients such as Codex and Claude Code can now record reviews that count ([#128](https://github.com/henryodibi11/odibi-anchor/issues/128)).
- Anchor records the task window of each plan write and each review. `check_plan` reports every current review's observed `independence` (`host_assigned`, `separate_task`, `self` or `unknown`); only the first two count toward rigor.
- A missing independent review is now a `review_shortfall` that the owner sees and accepts with plan approval, instead of a problem that blocked the request. The approval saves the shortfall and the owner's note.
- Any client, including the CLI and standalone MCP servers, can relay the owner's chat reply for plan approval, delivery approval and revocation. Previously only an embedding host with an owner role could, so Codex and other MCP clients could approve only through Slack. The decision keeps its lower-assurance chat label.
- A read-only task that tries to save a record is told to accept an `artifact_only` task such as `planning`.

## [0.4.34] - 2026-12-31

- A `replan` no longer drops committed source work from the candidate. A source workflow keeps its first admitted local Git baseline (`source_baseline`) across replans, so later candidates, scope checks, reviews and baseline comparisons still cover every change since that admission. Previously a fresh producer measured only from its own start, and a candidate whose work was already committed showed no changed files and could never record a review.
- `implemented` refuses a source candidate with no changes since its baseline task, naming that task, instead of accepting a candidate that review would later reject.

## [0.4.33] - 2026-12-27

- A `data_change` workflow can now reach `implemented`, review, qualify and delivery. Its plan declares `data_paths`, the target-root-relative outputs (regular files or Delta table directories), and `destination={"kind": "data_outputs"}`. Optional `source_paths` add report or source files.
- `accept_plan` records each output's before-write state and `implemented` its written state: file SHA-256 and size, or a Delta table's latest `_delta_log` commit version and commit digest. Links, paths outside the target root and other directories are refused. `verify_delivery` re-reads the outputs in place.
- `check_plan`, `create` and `accept_plan` refuse a data plan without `data_paths` or the `data_outputs` destination, before any data is written. A data workflow accepted by 0.4.32 cannot produce a candidate: cancel it and create a new plan with these fields. A `replan` that adds outputs is a scope expansion and needs high-risk owner approval.
- `problem link_spec` accepts the problem ID and spec name positionally, as in `anchor("problem", "link_spec", "PRB-2026-0001", "SPEC_NAME", write_version=2, expected_revision=3)`, alongside `problem_id=` and `spec=`. `anchor("help", "problem")` documents its fields and the recommendation precondition. A record without a ready recommendation now names the `update` call that fixes it.

## [0.4.32] - 2026-12-24

- Quick setup accepts `instruction_root` (`--instruction-root`). New Databricks homes keep their launcher and portfolio directly in the home and install inline instructions at the Workspace user root by default. Existing layouts stay in place.
- Fresh-compute doctor checks the registered project's native instructions separately from live client use. Shared guidance now points to the configured resources and teaches task presets, rebind, review evidence, approval and learning closure.

## [0.4.31] - 2026-12-24

- Set up a private home with `anchor init`, inspect directories with `discover`, and explicitly register projects with `add-project`. `list-projects` reads the configured targets. The same operations are available in `odibi_anchor.onboarding`.
- New quick setups store an optional host `projects_root` in PortfolioV1. It supplies name lookup only. Existing portfolios require no migration. Use 0.4.31 or newer to read portfolios containing this field.

## [0.4.30] - 2026-12-24

- Reconnects preserve preflight across candidate submission and keep measured checks when a gate refuses closure. A path-only guard can refresh after unregistered edits; it never registers those edits.
- Ordinary memory feedback is optional. `learning close` accepts explicit `memory_feedback`; unanswered selections and evaluations remain unknown.
- Readiness uses linked plans, specs and work items. Review distinguishes current measurements from stale results and unmatched prose.
- `learning close` with `run_checks=True` also supports `change` producers on clean Git commits with accepted command or pytest criteria. Review and delivery policies still apply.

Core feature development is frozen. Reopen for correctness or security defects, lost or misleading evidence, recurring friction that materially slows work, or demonstrated gaps a host cannot reasonably handle.

## [0.4.29] - 2026-12-23

- Five task presets return evidence contracts. Quick changes record a local plan and run declared checks on explicit request. Project review rules still apply.
- `workflow trail` links existing evidence by workflow or task. Memory diagnostics distinguish pending, unconsulted, considered and applied selections and report feedback coverage.

## [0.4.28] - 2026-12-23

- High-risk workflows require current owner plan approval. Lower-risk plans no longer wait for owner approval. Expanding an accepted file scope raises risk to high. Outward delivery still requires separate authorization.
- `anchor approvals` lists pending decisions. Remote requests no longer wait for a reply by default. An installation can pin its decision store and channel in `anchor-approvals.toml` beside the virtual environment's `pyvenv.cfg`.
- `anchor exec ACTION --request-file PATH` accepts UTF-8 JSON or `-` for stdin. In `anchor shell`, `expected_generation: "@last"` uses the last observed workflow state without silently refreshing it.
- One-call task closure combines gate, unused memory accounting and learning assessment. Stale qualification errors identify which measurements to repeat.

## [0.4.27] - 2026-12-23

### Changed

- Workflow reviews are evidence records. `workflow review` takes `review` with a verdict, the
  files read, a check, result and reasoning for every plan criterion, and findings with
  reasoning. Anchor refuses a review that skips a criterion, cites a missing file, reads no
  changed file, or approves with open findings or failed criteria.
- Anchor labels each review by how it ran: `same_session`, `separate_session_declared` or
  `separate_session_enforced` (a host-assigned reviewer). Portfolio
  `projects.<id>.review_minimum` sets the minimum per risk (default: declared for low and
  medium, enforced for high). A review below it stays recorded and qualification names the
  shortfall. High-risk and full-rigor work never accept `same_session`.
- A `local_git_ref` destination needs no owner approval: qualified work is read back from the
  local ref with `verify_delivery`. Push, merge, publish and deploy still need approval.

### Added

- `anchor --portfolio <path> --host-id <host> --project-id <project> exec|batch|shell` binds
  one portfolio project directly, without host roles or the launch environment's route.
  Any agent can produce, review and qualify a workflow this way; a review recorded from it
  is `separate_session_declared` when it runs in its own session.

## [0.4.26] - 2026-12-23

### Changed

- Doctor and workflow planning now report host receipt requirements, independent review,
  Slack configuration presence and decision storage source without contacting providers.
  Startup readiness does not grant authority. Hosts can compare approval environments locally.
- Startup and memory diagnostics share profile selection. Portfolio reads now digest the
  same bytes they parse, so an intervening edit cannot supply a newer digest for stale settings.

## [0.4.25] - 2026-12-23

### Fixed

- Plain CLI and MCP clients can recheck a plan, delivery or revocation decision recorded
  in the same approval store without submitting owner reply text. Anchor matches the exact
  subject, operation and recorded owner, and preserves the original assurance. In-session
  replies still require a trusted host. Independent review requirements are unchanged.

## [0.4.24] - 2026-12-23

### Changed

- Managed dispatch binds writes to the selected project. Work items expose project-qualified IDs.
- A trusted host must assign privileged roles. Standalone CLI and MCP clients cannot record
  authoritative reviews or attest to owner replies. Upgrade the host adapter before rollout.
  Child-session receipts attest to same-account host observations, not OS isolation.
- Rebinding restores still-valid Git checks. Workflow claims distinguish closed producers,
  independent qualification and pending delivery approval. Declared pytest comparisons can
  check regression and preserved behavior against the admitted baseline.

## [0.4.23] - 2026-12-22

### Fixed

- Workflow plans now fail `check_plan`, creation, replanning and acceptance if their
  reconciliation contract is missing, malformed or refers to an unknown criterion.
  Declare the evidence required for delivery, or explain why no obligations apply.
  Historical deliveries keep their original plans and evidence. Matching destination
  bytes alone still cannot close a workflow with a missing contract.

## [0.4.22] - 2026-12-18

### Fixed

- Owner approval no longer fails with "message must not exceed 3000 characters" when the
  prompt is long, for example a plan approval listing many open minor findings. The
  message text is shortened to fit, always ending with the exact challenge line; the
  challenge still binds the full canonical subject, so what is approved is unchanged.

## [0.4.21] - 2026-12-09

### Added

- `work_item review` accepts `response_detail="compact"` with dict output and returns a
  `work_item_review_receipt`: the exact saved review, artifact identity and hash, envelope,
  warnings, obligations and snapshot identity, without the unchanged review history,
  approval projection, repeated protocol context or snapshot manifest bodies. The saved
  work item and durable snapshot are unchanged, the default response stays the complete
  context, and other work-item commands are unaffected. In a synthetic six-item,
  four-angle run over a 14-project home, the median response fell from 18,018 to 6,569
  characters.
- `work_item review_batch` records up to 64 completed, subject-bound plan reviews in one
  call (`write_version=2`). Each entry passes the same checks as `work_item review`, and
  one stale, foreign, duplicate or malformed entry refuses the whole batch before any
  write. Writes are per item, each bound to the bytes it validated; the batch is not a
  multi-file transaction, so a concurrent change stops it at that item and the receipt
  lists `recorded`, `already_recorded` or `not_written` for every entry. Retrying the same
  batch never duplicates a saved review. In the same synthetic run, four batch calls (one
  per angle) returned 67,976 characters in total, against 157,638 for 24 compact single
  reviews.

## [0.4.20] - 2026-12-09

### Fixed

- Windows host migration accepts legacy host-guidance backups that Anchor wrote with a
  forward-slash `target_root`. The receipt root is compared as a path, as host bindings
  already are; a receipt for a different root is still refused, and format and per-file
  SHA-256 checks are unchanged (#93).
- `anchor doctor` counts open tasks using the same canonical root the task authority
  stores, so on Windows a mixed-case project root no longer reports zero rebindable tasks.
  Doctor remains read-only (#92).
- Terminal task records report the task branch HEAD instead of the target branch revision,
  keeping the target/host fallback when no Git HEAD is observed (#96).
- Task closure enforces pending memory dispositions and evidence-backed application
  evaluations for read-only and pre-gate tasks; status labels source-revision fields as
  Anchor runtime identity.
- Canonical handoffs preserve the accepted mode, work type and execution mode instead of
  upgrading every task to a source change; persisted handoff JSON uses LF on Windows so
  its bytes match the declared SHA-256.

## [0.4.19] - 2026-11-12

### Fixed

- Windows route-owned continuity records use extended filesystem paths so long
  project roots can save and restore session state. Route identity, owner checks,
  atomic replacement and stale-writer rejection remain unchanged.

## [0.4.18] - 2026-11-12

### Fixed

- Git-backed task and workflow operations avoid discarded and duplicate repository
  snapshots. Live branch, history and target-drift checks remain mandatory; task rebinding
  still validates live scope, and content evidence remains relative to task start.
  No cross-operation cache, approval-policy change or timeout increase is introduced.

## [0.4.17] - 2026-11-12

### Fixed

- Context-frame profile hints only look up table subjects for profile results. Structured
  workflow approval subjects no longer produce a degraded suggestion warning; candidate
  identity, human approval requirements and workflow state are unchanged.

## [0.4.16] - 2026-11-11

### Fixed

- Typed MCP tools preserve redacted structured recovery context, exact next operations and
  approval/retry requirements in MCP tool errors. Successful response bytes and the generic
  gateway's legacy default remain unchanged; failed actions are not automatically retried.
- Windows restore closes SQLite handles and verifies the exact workflow identity.
- Saved-workflow discovery exposes exact-owner workflow state, including compatibility
  projections for unbound callers, without treating qualification as delivery.

### Documentation

- Document the existing project-scoped `memory task_record` verifier and original JSON bytes
  so consumers can verify terminal hashes without lossy cross-runtime reserialization.

## [0.4.15] - 2026-11-10

### Added

- Project-scoped artifact inventory and exact saved UTF-8 readback through the existing
  registry, including specs, decisions, PROJECT.md and retained handoffs. Bounded pages
  carry project/path identity and whole-byte hashes, distinct from material fingerprints.
- Nonmutating `anchor artifacts`, `anchor readiness` and `anchor artifact-schema` CLI
  commands and public `odibi_anchor.artifacts` inspection APIs, without runtime bootstrap.
- Native lifecycle readiness shared with plan approval and Problem transitions; explicit
  plan and implementation review subjects and additive approval projections.
- Opt-in `write_version=2` native saved-version checks, loss-aware writes and explicit
  spec replacement/preview/destructive-removal contracts.

### Fixed

- Unknown native arguments/table cells and ambiguous aliases now fail instead of being
  silently discarded. Problem row patches preserve omitted cells and can explicitly clear cells.
- Stale/foreign project, material, dependency and linked-spec subjects cannot supply new
  subject-bound review/approval authority. Concurrent ledger edits are not rebased onto
  older parsed candidates; approval refuses lossy saved-content rewrites.

Compatibility: legacy `write_version=1` remains the default with warnings; strict writers
should select version 2. Plan approval defaults to addressed-content `readiness_version=2`;
explicit version 1 preserves historical sparse-plan readiness. MCP v1/v2 transports,
standalone workflows, legacy material approval semantics and continuity remain supported.
No record migration, new store, host authentication or dependency changes. See the
[artifact reliability guide](docs/guides/artifact-reliability.md) for contracts and limitations.

## [0.4.14] - 2026-11-07

### Fixed

- A durable snapshot that was fully published is no longer reported as
  `BLOCKED: active state could not be durably snapshotted` when only removal of its
  private temporary staging directory fails. On Windows another process can hold a
  just-written staged file (observed: `PermissionError: [WinError 32]` on the staged
  `artifacts.tar` after the manifest had been published). Staging removal now retries
  only that sharing violation, briefly and boundedly; if it still fails, the snapshot
  result reports `staging_cleanup: {"status": "retained", "path", "error"}` instead
  of failing. When the snapshot itself fails, its own error is raised and a retained
  staging directory is added as a note rather than replacing it. Published snapshot
  objects, manifests and their ordering are unchanged.
- The post-write snapshot refusal now states that authority writes made by the call
  before the snapshot are committed and were not rolled back, so state should be
  read back before retrying.

No dependency, schema, migration, or settings changes. Snapshot results may carry
the additive `staging_cleanup` key.

## [0.4.13] - 2026-11-06

### Fixed

- Client-facing error information (MCP `anchor_execute`, CLI and the request adapter)
  now includes a workflow refusal's stable identifier as `error_code`. `WorkflowError`
  stores it in `.code`, which serialization previously dropped, leaving only `type` and
  `message`; the nested failure `envelope.error.error_code` now carries it too. A
  WorkflowError from a re-imported package module is recognised by its qualified
  name. An explicitly attached `error_code` still takes precedence. Other
  exceptions' `.code` attributes (HTTP status, governance envelope codes) are not
  exported. Workflow transitions, permissions and retry behaviour are unchanged.

No dependency, schema, migration, or settings changes.

## [0.4.12] - 2026-11-05

### Fixed

- The MCP `anchor_execute` gateway no longer rejects memory subcommands that take
  their own nested `command`, such as
  `{"arg0": "promotion", "command": "request_owner_activation", "memory_id": "..."}`.
  It treated `command` as the typed-tool alias for `arg0` and refused the call before
  dispatch. For memory `promotion`, `seed` and `storage` (as `arg0` or the first `args`
  item), `command` now reaches the subcommand unchanged; the dispatcher's existing
  argument, project/trust, task-profile and owner-approval guards still apply. Combining
  the alias with any other memory subcommand, or with learning/workflow/task, is still
  refused. This affects only the MCP gateway; Python `anchor()` calls were not affected.

No dependency, schema, migration, or settings changes.

## [0.4.11] - 2026-11-05

### Fixed

- `setup-host --reconcile` on Windows no longer refuses Anchor's own host binding with
  `host binding ownership/schema mismatch`. The binding records `instruction_root` as
  a forward-slash path; host-home setup compared that text with the native backslash
  root. It now compares paths, consistent with the existing binding reader. Bindings
  for another root, extra keys, wrong versions and non-canonical bytes are still
  refused; the binding writer, existing binding bytes and portfolio configuration are
  unchanged.

No dependency, schema, migration, or settings changes.

## [0.4.10] - 2026-11-05

### Fixed

- Gate filesystem drift confirms content before registering a path. The lazy boot
  manifest now records a SHA-256 fingerprint beside mtime/size; a path whose size is
  unchanged and whose bytes still match that fingerprint is reported as timestamp-only
  drift and is not auto-registered, so it no longer blocks an artifact-only task.
  Size changes, same-size content edits, new files and deletions are detected as before.
  When either fingerprint is unavailable (unreadable baseline or current file, or files
  over 8 MiB), the path still registers as a change (fail closed). Confirmed by a
  synthetic timestamp-only reproduction; the cause of any specific field incident is
  not established by this fix.
- The artifact-only mode-mismatch refusal names the accepted task mode instead of
  `'None'`, and lists each non-artifact path with its detection basis: newly detected
  by this gate's drift check (`content_changed`, `size_changed`, `created`, or
  `metadata_changed_content_unverified`), task repository scope, or already in the
  session's change ledger. It states that the gate did not pass and that a task which
  cannot qualify ends through assessment and `safe_stop` as blocked, not completed.
- Review with no session-registered changes no longer promises that gate will pass;
  it states that gate still runs drift, mode and obligation checks.

No dependency, schema, migration, or settings changes. The fingerprint lives only in
the in-process boot manifest; no persisted state changes.

## [0.4.9] - 2026-11-04

### Fixed

- Preflight retains the full task scope while excluding authoritative, still-absent
  deletions from Python checker inputs. Git evidence includes old rename identities
  and empty-file deletions; Databricks uses its existing task deletion provenance.
  Existing replacements and recreated paths remain checked, other missing paths are
  not silently ignored, and deletion-only scope never falls back to a repository scan.
  Results distinguish full scope size from Python checker inputs and retain the
  changed-path inventory and skipped deletions. Full-scope enforcement is unchanged.
  Explicit `changed_files=None` now selects the full managed task scope rather than
  switching to repository-wide discovery; standalone builder discovery is unchanged.

## [0.4.8] - 2026-11-04

### Fixed

- Typed MCP `anchor_task` accepts an explicit `trust_domain`, forwarding it through
  existing task validation, immutable persistence and workflow admission. The optional
  `ANCHOR_TRUST_DOMAIN` fallback remains supported; project identity still comes from
  runtime startup. No authority is inferred and conflicting workflow context is refused.
- Workflow context refusals identify missing `project` and/or `trust_domain` with
  structured recovery metadata. Recovery requires closing inquiry obligations and
  accepting a fresh task with explicit context, or rebinding interrupted work under its
  original authority; retrying creation cannot repair an accepted task. Structural plan
  readiness still does not imply admission. Clean-worktree protections are unchanged.

## [0.4.7] - 2026-11-03

### Fixed

- A lost asynchronous test handle reports an unknown prior outcome and requires host
  reconciliation, never an automatic rerun of potentially live work.
- Returned workflow operations capture the producer candidate before gate/learning, select
  exact pending criteria and review, then expose qualification after producer closure.
  External implementation and semantic review remain explicit agent duties; suggestions
  never grant approval. Checks are scoped to applicable registered changes or planned criteria,
  not an implicit full test suite. Native guidance distinguishes blocking workflow findings
  from nonblocking minor work-item findings.
- Typed MCP workflow plans preserve their optional work-item binding. Generic translations
  must retain positional arguments, named arguments, generations and request identities.
- Gate envelopes report retained bookkeeping and learning obligations, warnings and durable
  readback without implying destination mutation or delivery authority.
- Preparation labels readiness as input-only, not admission or execution. The compatible
  `diagnostics.open_windows` total is explicitly database-wide across all routes and historical
  windows, not a current actionable backlog; restored authority is not excluded by home alone.

## [0.4.6] - 2026-11-03

### Fixed

- Source workflows linked to a work item now require its current owner plan approval at
  `accept_plan` (#62). Creation retains the planning task's work-item link; replans cannot
  remove or substitute it. Admission reuses the existing approval, preserving its exact
  fingerprint, dependencies, approved plan identity and assurance. Source-write admission
  and candidate collection recheck it, covering measurement, review, qualification and
  delivery preparation. Stale material/dependencies, changed approved spec bytes, blocking
  reviews and insufficient approval rigor refuse progress. Recovery is explicit re-review/
  owner approval, replan and reacceptance, with a fresh producer when its binding changed.
  Legitimate unlinked workflows remain supported.
- Work-item plan approvals retain their approved specification digest and recheck its bytes
  after an owner response. Older approvals without the digest require renewal with `spec`
  when the linked item names a specification; no history or assurance is backfilled.
- Taking over an artifact workflow before a candidate no longer silently attributes a prior
  producer's changed outputs to the new producer. Replan returns exact observations and
  requires `artifact_adoption_sha256` to adopt them. The immutable event records prior
  admission/baseline, adopting task, files, new plan and reason. Changed observations refuse
  an old digest. Bytes are preserved; all measurements, review and gates remain owed.
- Workflow pytest targets must be relative repository paths/node IDs, not external paths or
  options. Measurement also refuses targets resolving outside the candidate target root.

### Normal-use boundary and deferred work

- Approval binds the exact managed work item/plan and spec, not a semantic proof that every
  workflow criterion implements it. Scope/criterion sufficiency remains a review duty.
  `check_plan` is structural readiness, not an owner-approval certificate.
- Candidate/evidence identity includes runtime project/roots/trust, task and workflow plan,
  repository revision/worktree bytes, test environment and exact review candidate. This is
  bounded runtime observation, not universal host-attested execution or a filesystem lock.
  Arbitrary commands/tests can consult external resources or imports. Agent findings remain
  judgment with no authenticated reviewer identity; chat approvals retain their original
  lower-assurance label. Authenticated host hooks/owner-message capture remain adapters.
- No scheduling, concurrency, setup/retrieval redesign, agent_config/agent_context layout,
  live Databricks deployment or data cleanup is included. Normal-use feedback should drive
  any further nonblocking hardening; no broad new harness is introduced.

## [0.4.5] - 2026-11-03

### Added

- `work_item amend` corrects link metadata on a completed or cancelled work item (#71). It
  accepts only `problem_record` (an existing Problem), `specification` (an existing Spec) and
  `pr_url` (an https URL), or `""` to clear a wrong link, plus a non-empty JSON-object
  `reason`. Status, title, outcome, scope, acceptance criteria and disposition cannot change.
  Each amendment appends a revision with the before and after values, the reason, the accepted
  task that made it, both fingerprints, and the reviews, plan approvals and publication
  approvals it made stale. Repeating it is a no-op. It needs a write-capable task, like
  `update`, and no owner approval. `update` on a closed item now points to `amend`.
- The operating protocol carries `task_closure` for the task this process holds: whether it is
  open or closed (and closed as completed, blocked or failed), its remaining obligations, and
  the calls that complete, stop or later resume it. `complete_with` is `learning assess` for a
  read-only task, and `gate` then `learning assess` for a write-capable one. A workflow-bound
  task also names its `workflow_id`; closing it does not complete the workflow.

### Fixed

- Agents left tasks open after finishing because nothing showed a task was still open. For an
  open read-only task, `status` said the session was clean, the next
  operation was `preflight`, and the contract said read-only tasks owe no learning, although
  `learning assess` is what closes them. Now the read-only next operation is the closing call,
  `status` names the open task instead of calling the session clean, and the contract's
  terminal return reports whether the task was closed or left open.
- After `learning assess` closed a task, the projection still reported it in progress. It now
  reports the task closed, with no next operation.
- A read-only task that never opened a learning obligation can stop with `learning safe_stop`
  (`blocked` or `failed`) instead of having to close as completed.
- A workflow producer could not stop before `workflow implemented`: `learning assess` was refused
  because it would freeze the producer, and `safe_stop` demanded an assessment first. Such a
  producer now stops directly with `learning safe_stop` as `blocked` or `failed`. Its terminal
  record shows no learning assessment, the workflow stays active at the same generation, and a
  fresh producer bound to it can take over. A source producer must first restore its own
  uncommitted edits (the stop is refused and names them), because a stopped task's edits cannot
  be adopted and a fresh producer needs a clean worktree. For an artifact-only plan the stopped
  producer had accepted, the new producer runs `workflow replan` with the unchanged plan, then
  `accept_plan`. A producer that already has a candidate, or has passed a gate, still assesses
  before stopping.
- `safe_stop` is refused once a task has closed as completed.
- `work_item create` always accepted `problem_record`, but help and `prepare` did not show
  it (#71). Help and the planning mode contract now show it, and `prepare` fills it from the
  task's linked Problem when the caller does not supply one.

### Verification boundary

- Anchor enforces the closure calls, the refusals and the projection. Whether a final response
  reports closure is guidance only; nothing enforces it. Tasks stay open across a restart until
  they are rebound and closed, and `orient` lists them. Nothing closes tasks in bulk.
- A read-only task that captured an observation still closes as completed when assessed, so it
  cannot be stopped as blocked; its `task_closure.stop_with` is `null`. A read-only task under
  which the runtime recorded file changes cannot close as completed; its `complete_with` is
  `null` and its next operation is the stop call.
- Artifact bytes left by a producer that stopped before its candidate stay in place. A fresh
  producer's replan re-collects them as the admitted baseline, so they can end up in its
  candidate; they are still measured, reviewed and gated there. This predates 0.4.5.
- Focused dispatcher, work-item and protocol tests and the affected suites pass. No existing
  managed project or store was migrated, and no live host session was exercised.

## [0.4.4] - 2026-11-03

### Added

- `learning triage` accepts `decision="dismiss"` for an open or deferred observation, for
  example a duplicate (#72). It takes one `item_id` with its `expected_version`, records the
  owner's rationale as a `rejected` event, keeps the observation's evidence and history, and
  creates no lesson or watch item. The owner decision list and the assess `next_operation`
  offer it.
- `memory promotion` accepts owner-approved `command="retire"` and `command="supersede"`
  (#71). They correct inaccurate guidance, including legacy active or confirmed memories that
  have no promotion history. `retire` sets status `retired`; `supersede` also takes
  `replacement_id`, a retrievable memory in the same project, and sets status `superseded`
  with `superseded_by` linking the replacement. Both use the existing owner challenge
  (`provider`, `in_session_approval`) and a non-empty JSON-object `reason`. Each records an
  immutable receipt in a new additive `memory_owner_retirements` table, created on first use
  and listed by `inspect` under `owner_retirements`. A promotion-backed memory also gets its
  safety withdrawal event. A replay after success returns `status="existing"`, with
  `reason_matches` saying whether the replayed reason is the recorded one. The memory is no
  longer selected into new tasks.

### Fixed

- A derive decision (`derive_lesson`, `derive_watch`, `derive_improvement`) now retires each
  open or deferred source observation with an event that cites the derived item, so triage
  shrinks the open queue and its counts (#72). Lineage is unchanged, a triage-retired
  observation can still be cited by a later derivation at its new version (reported in
  `source_transitions`), and an exact replay is still deduplicated. Recurrence counts,
  `attention_due` and `insights` still count a triage-retired observation as an occurrence of
  its signal; only rejection, or retirement without derivation lineage, removes it.
- Triage refusals name the offending field and list the allowed decisions in
  `context.problems`, instead of a bare `invalid triage payload` (#72). An exact replay of a
  status decision returns `deduped=True` instead of a version conflict. Help documents every
  decision, its fields, and what it creates.
- Lowering a legacy active or confirmed memory through `withdraw`, `quarantine`, or a
  `suspect`/`superseded` disposition is still refused, but the refusal now offers the
  owner-approved `retire` and `supersede` operations (#71).
- `memory promotion inspect` no longer reports divergence for a memory whose latest promotion
  event is a safety withdrawal and whose status is a terminal correction such as `retired`,
  `superseded`, or `rejected`.

### Verification boundary

- Focused store and dispatcher tests cover valid, refused, and unauthorized operations, legacy
  and promotion-backed memories, selection exclusion, replay, and immutability; affected
  installed-wheel tests pass. A store created by 0.4.3 was operated by this build and then
  read again by 0.4.3 as a one-off check. The owner challenge was exercised with the chat
  in-session provider; Slack, Windows, and Databricks share the same challenge helpers and
  were not exercised live. No existing store was migrated or cleaned.

## [0.4.3] - 2026-11-03

### Fixed

- A candidate revised after implementation and review is recoverable without cancelling or
  replanning (#74). Once its producer is closed, a fresh producer bound to the same workflow runs
  `workflow implemented` to replace the candidate. The old measurements and review are
  invalidated and listed in `superseded_candidates`. Scope is still measured from the original
  plan admission, so out-of-plan changes stay refused. Qualification needs fresh measurements,
  a fresh review and the new producer's gate-and-learning closure. While the old producer is
  open, the refusal names it and offers `task_rebind`.
- `status` no longer reports a pending `learn` obligation after `learning assess` closed the
  task, including after `request_delivery_approval` (#73).
- After a process restart, `orient` routes to `task_rebind` for the exact open task instead of
  `new_session`, so an in-progress task is not orphaned (#74). In-process orientation already
  kept the binding.
- A workflow transition from the wrong task names the open task bound to that workflow and
  offers `task_rebind`, or says no open task holds it. The `task_rebind` listing shows each
  task's `workflow_id` (#70).
- A diverged task baseline names the start branch and commit and the current branch and HEAD,
  and says whether switching back to the start branch can restore the task (#70).

### Verification boundary

- Focused transition, refusal, recovery and restart tests cover git and Databricks Git Folder
  candidates in-process. The pre-recapture refusal on Databricks reports the unacknowledged
  write rather than "candidate changed". Live host sessions (MCP/OpenCode, Databricks) were
  not exercised.

## [0.4.2] - 2026-11-02

### Fixed

- Databricks native `.assistant_instructions.md` now includes the effective operating
  contract inline, generated from the same contract as `<host-home>/instructions.md`,
  rather than a pointer Genie Code does not proactively follow. Both copies use the
  canonical configured-home bootstrap path; the native file retains the machine-readable
  home identity. Amp, ChatGPT and Claude keep their existing instruction entrypoints.
- Refuse Databricks setup before publication if the rendered native file, including its
  identity marker, exceeds 20,000 characters. Python bootstrap paths are escaped for
  owner-selected homes containing quotes, spaces or Unicode.

### Verification boundary

- Focused tests cover native rendering, size boundaries, legacy/0.4.1 migration,
  repeat setup, rollback, other hosts and installed-wheel behavior. Fresh Genie ingestion
  and live Databricks migration require separate host validation; this release does not
  migrate a live installation or rename durable Volume paths.

## [0.4.1] - 2026-11-02

### Added

- Configurable host installation home, defaulting to `<instruction-root>/anchor`, selected
  with `setup_host(home=...)`, `setup-host --home`, or `ANCHOR_HOST_HOME`. One canonical
  managed launcher, portfolio, identity, guidance metadata and verified backups live there.
  Native instruction/skill discovery entry points and project/runtime state ownership stay
  intact. Migration detects conflicts, journals changes before publication and supports
  explicit rollback of interrupted or most recent successful publication. See
  `docs/guides/host-home.md` for the exact layout and recovery limits.

### Fixed

- Bare unscoped `test` refusal now includes copy-ready focused, criterion and intentional
  full-suite calls; removed contradictory auto-scope advice (#66).
- `anchor_execute` accepts typed first-argument keys (`command` for learning/workflow/memory,
  `task` for task), and refuses conflicting representations before dispatch (#67).
- Work-item review findings accept explicit `minor` severity: open minor notes in approving
  reviews remain visible in show/approval packets without blocking plan approval. Missing
  severity stays blocking; blocking verdicts and invalid severity still refuse (#69).

### Verification boundary

- #51 did not reproduce against the installed Linux candidate across explicit, target and
  legacy-selector binding with target/CWD/environment precedence and two MCP clients. No
  speculative startup-authority change is included; Windows/live-host qualification remains
  separate. #31 and #45 inform bootstrap/migration regression checks, not new backlog scope.

## [0.4.0] - 2026-10-25

Agents can use Anchor end to end: planning, implementation and delivery, with the owner needed
only to approve a plan, approve a delivery, decide pending lessons, or resolve a blocker. See
`docs/guides/agent-first-workflows.md`.

### Added

- **Mode contracts.** An accepted task carries `mode_contract`, and
  `anchor("help", "mode", "<mode>")` returns it: required fields, records to write, accepted
  criteria, the review its rigor requires and the owner touchpoints. New `pipeline` mode for
  pipeline and configuration work.
- **Command and review criteria.** A workflow criterion can be `method: "command"` (the plan's
  `argv`, run once without a shell in the target root and measured by
  `anchor("test", workflow_criterion=id)` with exit code, output digests and a bounded tail) or
  `method: "review"` (satisfied by the recorded workflow review). Work without tests no longer
  needs an invented test file. `check_plan` validates every criterion's method-specific keys.
- **Named test environments** in the portfolio:
  `projects.<id>.test_environments.<host>.<name>` with `kind = "local" | "wsl" | "runtime"`,
  delivered as `ANCHOR_TEST_ENVIRONMENTS`. A pytest or command criterion's `environment` selects
  one; WSL runs translate Windows paths. Evidence records the environment.
- **Plan rigor.** An optional plan `rigor`; `full` requires an independent review and replan
  cannot lower it.
- **Planning records.** Work items gain `depends_on`, `review` (angle, verdict, findings and
  reviewer bound to the item's fingerprint), `next` (ready items in dependency order) and
  `request_plan_approval` (owner approval of a spec and its items once reviews satisfy the
  rigor). `spec create` accepts `content`, and `spec update` replaces it atomically.
- **Owner approval for every host.** Delivery, revocation, plan approval and memory activation
  share one rule: the challenge is `APPROVE <64 hex>` or `REVOKE <64 hex>`; Slack is posted once
  and polled briefly, returning `pending` instead of blocking; an in-session reply with
  `provider="chat_in_session"` (lower assurance) completes it on any host; the first valid reply
  wins and closes the other channel. Workflow delivery accepts `provider`,
  `in_session_approval` and `wait_seconds`, so Databricks can approve deliveries without Slack.
- **Pending owner decisions.** `gate` and `learning assess` results carry
  `pending_owner_decisions`: open observations and candidate memories with copy-ready options.

### Fixed

- Delivery and revocation challenges carried a `sha256:` prefix that the Windows dialog could
  never match, so neither could be approved without Slack.
- An agent's approval call no longer opens a blocking Windows dialog; without Slack the owner
  answers in the session.
- `task` accepted only 12 of the 17 documented modes.
- `anchor_execute` treats `args` given as `"None"`, `"null"` or an empty string as no arguments.
- Spec review accepts the headings Anchor's own spec scaffold writes.
- Work item `update` refuses completed or cancelled items.

## [0.3.40] - 2026-10-20

A project can run its tests with its own interpreter.

### Added

- **Per-project, per-host test interpreter** in the portfolio:
  `[projects."<id>".test_python]` with `"<host-id>" = "<absolute interpreter path>"`. Bootstrap
  delivers it to the bound runtime as `ANCHOR_TEST_PYTHON`; no `anchor()` or MCP argument can set
  it. When set, `anchor("test")` and workflow pytest criteria start the runner with that
  interpreter, and the measurement environment records that interpreter and its installed
  distributions, obtained by running it, so the environment-change check still applies. The
  interpreter needs only the standard library and pytest. A missing, non-executable or pytest-less
  interpreter is refused and no tests run. Without the field, behaviour is unchanged. Before this,
  tests always ran in Anchor's own environment, so a project such as Odibi, whose tests need
  polars, deltalake or pyarrow, could not qualify a pytest criterion honestly. Anchor versions
  before 0.3.40 reject the field as unknown; upgrade every host that reads the portfolio first.

## [0.3.39] - 2026-10-20

Learning on a workflow producer no longer strands its candidate.

### Fixed

- **`learning capture` and `learning assess` on a workflow producer before `workflow implemented`
  are refused and store nothing.** Either call opens the task's learning obligation, and
  `accept_plan` and `implemented` refuse a task that has one, so an early capture froze the
  producer: `implemented` was refused, `qualify` then failed, and finished, reviewed work ended
  unqualified. The refusal gives the order (implemented, measure, review, gate, learning assess,
  then qualify) and points to `learning safe_stop` for stopping without delivering. Read-only,
  unbound and review tasks, a producer whose workflow already has a candidate or is not active,
  and `safe_stop` are unchanged.
- **The frozen-task refusal names its cause** (the task is closed, has a terminal record, or has a
  learning obligation from a gate, capture or assess) and gives the recovery path, instead of
  "gated or closed tasks cannot produce candidates; replan at a safe boundary".

## [0.3.38] - 2026-10-20

Workflow plans are complete before they are stored; producers inherit the plan's risk.

### Changed

- **Workflow `create` and `replan` refuse a plan that is not ready for acceptance**, listing
  every problem with the same text `workflow check_plan` returns, and store nothing. An
  incomplete draft used to be stored; once a producer bound to it, the replan needed to finish
  it made that producer stale, and the unbound planning inquiry could not replan it. A DeepSeek
  run spent three owner approvals that way. `accept_plan` can no longer fail on plan content for
  a new draft. `check_plan` stays the dry run and draft results keep `acceptance_check`.
- **A producer task that states no `risk` inherits its workflow plan's risk.** Anchor inferred
  a risk, often lower than the plan's, and binding refused it as a downgrade; one session looped
  on that refusal for 2.5 hours. An explicitly stated lower risk is still refused. Review tasks
  are unchanged.
- **Bundled guidance** (`.assistant_instructions.md`, `workflow.md`, `quick-reference.md`) says
  to run `workflow check_plan` and fix every listed problem before `create`.

### Fixed

- **Learning capture text no longer rejects code such as `len//2`** as a protocol-relative link.
  Only a `//` that starts a token and is followed by a host (`//cdn.internal/lib.js`,
  `//intranet/wiki`, `//10.0.0.5:8080`) is rejected; URLs are rejected as before.
- **`touched` with a list of paths, or with `path=`, raises a guided error** naming the accepted
  shape (one path per call, as the first positional argument; MCP `{"arg0": "path"}`) instead of
  `'list' object has no attribute 'endswith'`.

## [0.3.37] - 2026-10-20

Workflow plans: every acceptance problem up front, and a destination for local-only projects.

### Added

- **`workflow check_plan`** (read-only, takes `plan` only, stores nothing) returns
  `{ready, problems}` with every problem `accept_plan` would refuse, including an unsupported
  destination kind or keys. An agent can correct a plan before `create`, so the producer's
  `accept_plan` succeeds the first time. Before this, a missing field surfaced only at
  `accept_plan`, after the owner approved, and fixing it needed a replan, which made the bound
  producer stale: close it, open a fresh one and approve again. A DeepSeek V4.1 Flash run spent
  three owner approvals that way without starting work.
- **Draft workflow results carry `acceptance_check`.** `create`, `replan` and `status` on a draft
  return `{ready, problems}`.
- **`local_git_ref` destination** (`{"kind": "local_git_ref", "ref": "refs/heads/main"}`) for
  projects with no remote: a fully qualified branch or tag of the target repository.
  `verify_delivery` reads that local ref and requires the qualified commit and a clean worktree.

### Changed

- **`accept_plan` lists every unready field in one refusal**, not only the first, then says to
  replan. It now also refuses an unsupported destination kind or keys, which delivery could
  never accept.

## [0.3.36] - 2026-10-19

Durability: a latest-snapshot tie no longer blocks every later write.

### Fixed

- **Concurrent writers can no longer wedge the durable store.** Two writers on one authority
  could publish snapshot manifests with the same `created_at`. Every later authority write then
  failed with "active state could not be durably snapshotted: ambiguous latest durable snapshot"
  until the store was edited by hand. The next checkpoint now comes from the live database,
  dated after the tie, and supersedes it. Restore still refuses a tie until that next write.

## [0.3.35] - 2026-10-19

Memory: guided error for a subcommand sent by name.

### Fixed

- **`anchor("memory", command="evaluate")` no longer fails with a raw `TypeError`.** A memory
  query with fields it does not accept now raises a guided `ValueError` that names the fields,
  says to send a lifecycle subcommand positionally (MCP: `arg0`), and points to memory help.
  Agents sent `{"command": "evaluate"}` through `anchor_execute` and got
  "memory_context() got an unexpected keyword argument 'command'".

## [0.3.34] - 2026-10-19

MCP: typed tools for the structured actions agents call most.

### Added

- **`anchor_task`, `anchor_workflow`, `anchor_learning` and `anchor_memory` MCP tools.** Each
  publishes a flat, typed input schema (task fields; every workflow transition with the full plan
  and review findings; learning `capture` and `assess`; memory `disposition` and `evaluate`) and
  forwards to `anchor_execute`, so dispatch, governance and results are unchanged. Hosts convert
  some models' XML-style tool calls to JSON using the published schema; under the untyped
  `anchor_execute` `args` object, MiniMax M3 calls arrived with numbers and nested values as
  strings, lists as `{"item": ...}` and empty lists as `""`. With the typed workflow schema, its
  plans arrived with exact types in 5 of 6 probes across three hosts. The schemas carry no `$ref`
  and no nullable `anyOf`, which those converters do not follow. Wrongly shaped arguments are
  refused before dispatch with the offending field named. Learning and memory field descriptions
  say which subcommand each field belongs to, and an empty string counts as an unset optional
  field. Rarer actions, subcommands and fields stay on `anchor_execute`.

## [0.3.33] - 2026-10-19

Agent guidance: help and recovery messages no longer steer agents into failing calls.

### Fixed

- **Action help hides parameters the dispatcher supplies.** `anchor("help", "workflow")` listed
  `path` and `session_state` in its signature. Agents copied them and Anchor refused the call
  with "got multiple values for argument 'path'" (13% of workflow calls in an OpenCode
  qualification run). `gate` help likewise listed the evidence fields that the gate builds from
  the session and discards when sent. Both are now omitted from the signature and parameter list.
- **"observed source changes exceed the accepted plan" names the paths** outside `source_paths`,
  so an agent can see, for example, a `__pycache__` file a test run created.
- **"workflow transition requires request_id" says each transition needs a new unique ID**,
  reusing one only to retry the identical request.
- **An `accept_plan` refusal for an incomplete draft says how to complete it.** `accept_plan`
  takes no plan; it checks the stored draft. "plan.scope must be an explicit array" now adds that
  the draft is fixed with workflow `replan` (reason and complete plan) from the bound task.
  Agents previously resent the plan to `accept_plan` or invented a `plan` subcommand.
- **Next-step messages say `anchor("gate")`** instead of `anchor("gate", actions_taken=[...])`;
  the gate builds that list from the session and ignores a supplied one.

## [0.3.32] - 2026-10-15

Hotfix: MCP clients that send structured arguments can call `anchor_execute`.

### Fixed

- **`anchor_execute` accepts `args` as a JSON object.** The tool schema allowed only a JSON
  string or null. OpenCode with Nemotron always sends argument-bearing calls as a structured
  object, even when told to send a string, so every such call was rejected by the schema and
  the model retried in a loop. `args` now also accepts an object. The object is re-encoded and
  decoded by the same strict decoder as a string, so equivalent string and object calls dispatch
  identically. Strings and null behave as before. Malformed strings, arrays, scalars and
  non-JSON values still fail with a clear error before dispatch.

## [0.3.31] - 2026-10-15

Hotfix: the installed MCP server starts on Windows.

### Fixed

- **Installed MCP boot compares `memory_db` by path identity.** The boot authority check compared
  the memory database path as a raw string. The default path is spelled with forward slashes and
  the MCP server re-resolves it to the native Windows path, so on Windows every installed MCP
  start with a target failed with `installed orb bootstrap effective runtime does not match
  validated paths`. That included the documented `ANCHOR_HOME`/`ANCHOR_PROJECT_ID`/
  `ANCHOR_PROJECT_ROOT` configuration and the environment returned by `portfolio prepare`.
  Equivalent spellings, such as mixed separators or redundant segments, now match. A genuinely
  different memory path still fails closed.

## [0.3.30] - 2026-10-10

Agents now close the loop on managed artifacts, and GitHub CI is green again.

### Changed

- **Reconcile managed artifacts at closure.** The operating contract now tells agents to bring every
  Spec, Problem, Work Item and `PROJECT.md` they linked or touched in line with the verified
  outcome before closing a task, never beyond it, and the terminal return reports the reconciled
  statuses. `workflow.md` "Contract details" names the exact operations (`spec done`,
  `problem update`/`close`, `work_item update`/`close`) and the rules: partial work stays open with
  the remaining work recorded, blocked work records its blocker, and nothing is marked done,
  closed or completed to satisfy a checklist. The contract stays under its size limit by trimming
  wording that repeated rules stated elsewhere.

### Fixed

- **Restore fill order no longer depends on the filesystem.** Restore fill visited staged files in
  raw `os.walk` order, which differs between filesystems; GitHub runners exposed it as a failing
  parent-substitution test on main since 0.3.28. Each directory level is now sorted, still
  parent-first, and the regression test also runs with a reversed listing order.

## [0.3.29] - 2026-10-10

Hotfix for the Databricks guidance metadata receipt, found by live validation of 0.3.28.

### Fixed

- **The guidance receipt now engages on real Databricks home folders.** The receipt listed the
  instruction root and refused any entry that was not a plain file or directory. On Databricks the
  instruction root is usually the user's home folder, full of notebooks and other files that also
  change between boots, so live boots reported `content` every time and the second and later boots
  paid for the failed metadata listings (about 6 s of host_guidance against 3.3 s). In the root,
  only Anchor's own names (`.assistant`, `.assistant_instructions.md`, `agent_bootstrap.py` and the
  host manifest) now take part; folders under `.assistant` stay strict, and any change to a managed
  file still falls back to content verification.
- When a receipt cannot be used, the `metadata` timing phase records the reason.

## [0.3.28] - 2026-10-10

Faster cold starts and fewer wasted agent round trips.

### Changed

- **Restore unpacking is linear.** Validating a restored artifact bundle compared each file against
  every earlier entry, so time grew with the square of the file count (a 25.5 s step in a live
  Databricks cold boot). Collision, duplicate, traversal and limit checks are unchanged; 2,000
  files now validate in about 0.15 s instead of 12 s. Restore fill no longer sorts the whole tree.
- **Guidance metadata receipt on repeat boots.** On Databricks, the third and later boots on the
  same compute compare Workspace file metadata (one listing per guidance directory) with a
  compute-local receipt instead of re-reading every guidance file. The first boot on a compute adds
  no calls, the second records the receipt, and any difference falls back to full content
  verification. The startup packet reports `guidance.verification` (`content` or
  `metadata_receipt`); metadata equality is not a content hash. Receipts must be owned by the
  current user and not group- or world-writable, or they are ignored.
- **Every missing prerequisite at once.** `anchor("task")` and `anchor("learning", "capture")`
  refusals keep their first message but list every independent problem in
  `context.problems`. Task refusals point to the matching `prepare` operation; capture refusals
  give a corrected call when only unknown fields were wrong.
- **Start-then-check for long test runs.** `anchor("test", ..., wait_seconds=N)` (0–90) returns a
  `running` packet with a copy-ready `poll=True` call when the run outlives the wait; finalization
  and workflow measurement happen in the polling call. A `request_id` is reserved before the run
  starts, so a concurrent duplicate never runs twice; after a restart, polling fails closed. A
  poll is refused if any target file changed during the run, even if its bytes were restored.
  Running requests left by another task window are stopped when the request table is full.

### Fixed

- **Clearer edge failures.**
  - The launcher and `doctor` install with `pip --no-cache-dir`, and the launcher explains that a
    just-published release can take minutes to appear (never add `--pre`).
  - A rejected delivery approval names each failed check (reply text, owner, transport, message
    ids) without echoing the reply (`delivery_approval_mismatch`).
  - Delivery readback failures report the endpoint, HTTP status and retry-after
    (`destination_readback_unavailable`).
  - `anchor("doctor")` and other module functions called as actions point to the exact import
    (`module_function_not_action`).
  - The `stale_plan` refusal and `help("workflow")` give the rework order that avoids a
    dirty-worktree refusal.

## [0.3.27] - 2026-10-10

Hotfix for a Databricks serverless install failure.

### Fixed

- **No protobuf downgrade on Databricks serverless.** The `databricks` and `all` extras pinned
  `protobuf<6` (added in 0.3.4 after a non-blocking resolver warning). On current serverless,
  `%pip install "odibi-anchor[databricks]==…"`, the command the launcher and `doctor` print,
  downgraded protobuf 6.33.5 to 5.29.6, which breaks Spark Connect and crashed the kernel. The
  extras no longer mention protobuf; `databricks-sdk` declares its own supported range
  (`>=4.25.8,<7`). An environment whose preinstalled protobuf falls outside that range may see pip
  upgrade it with a non-blocking resolver warning, as before 0.3.4.
- For 0.3.26 and earlier on serverless, install without the extra
  (`%pip install "odibi-anchor==0.3.26"`): the base package has no dependencies, and serverless
  already provides a qualified `databricks-sdk`.

## [0.3.26] - 2026-10-10

Recovery and agent-experience release: the supported descriptor repair and target move for #29
and #30, deterministic host discovery, and the lifecycle friction found while self-hosting (#39).

### Added

- **Descriptor repair (#29).** `anchor portfolio repair-descriptor --config C --host H --project P
  --expected-sha256 S [--approve]` (also `odibi_anchor.startup.repair_portfolio_descriptor` and
  `anchor("project", "repair-descriptor", ...)`). It rebuilds only the route fields from the
  portfolio target and keeps the Markdown body byte for byte. A dry run returns the exact text;
  an approved repair writes a backup, an atomic hash-checked replacement and a receipt, then
  re-reads the result. Refusals are `descriptor_repair_refused` with a classification.
  `managed_descriptor_damaged` from portfolio preparation now offers the copy-ready dry run.
- **Route-field protection.** The gate blocks a task edit that changes or damages the bound
  `PROJECT.md` route fields with `managed_descriptor_route_change`; body-only edits pass.
- **Target move (#30).** `anchor portfolio move-target` (single, `--mapping` batch, `--dry-run`,
  `--resume`, `--rollback`) and `odibi_anchor.move_target`. Preflight checks the destination,
  quiescence (no open task window or non-terminal workflow) and exact hashes. A create-only
  journal under the artifact root records every step, so a crash at any point resumes or rolls
  back exactly. New codes: `target_migration_blocked` and `target_migration_incomplete`;
  `route_target_conflict` gains `migration_pending`, and a workflow bound to a prior target
  reports `workflow_bound_to_prior_target`. `set_target` refusals name the supported move.
- **Host discovery and reconcile (#30).** `anchor setup-host ... --portfolio <path> [--host <id>]`
  records a validated host binding that the launcher prefers over the default search.
  `setup-host --reconcile` classifies each managed guidance file (`current`, `released_version`,
  `unmanaged_edit`, `missing`), dry runs by default, and applies with backups; edited files need
  explicit approval. An apply refuses any file that changed after the plan read it. Drift at bootstrap reports every file and points to the reconcile plan.
  Released guidance bytes come from `_released_guidance_hashes.json`; regenerate it with
  `python scripts/generate_released_guidance_hashes.py --write` after each release tag.
- **Fresh-compute doctor.** `anchor doctor --fresh-compute --config --host --project` walks
  discovery, guidance, durable lineage, route comparison and launch inputs read-only, each with an
  exact next operation. `doctor()` now has a top-level `status` (`ready` or `attention`).
- **Result envelope.** Every dispatcher dict result carries one additive `envelope` key (v1) with
  `outcome`, `effects`, `retry_safety`, `obligations`, `next_operation` and `error`, identical
  across in-process, CLI and MCP calls; an approved `repair-descriptor` and a non-dry-run
  `move-target` report their writes and re-hash the files they wrote. MCP compact responses are budgeted; the boot banner goes
  to stderr; the mandatory contract shrank from about 26 KB to under 18 KB with every rule kept.
- **Snapshot descriptor integrity.** v2 manifests and `snapshot_state` report
  `descriptor_integrity` per project without blocking.

### Changed

- **Lifecycle friction (#39).** Planned workflow paths no longer consume the checkpoint cap;
  `task_rebind` restores touched files, known_bad, skills and spec links whose bytes still match;
  `continuation=True` works after the prior task closed; `test(request_id=...)` replays a result
  after a client timeout; `request_delivery_approval` accepts `timeout_minutes`; risk-downgrade,
  capture and checkpoint-cap refusals carry exact corrective calls; `task_rebind(abandon=True)`
  closes an unrestorable orphan without granting authority.
- **Visibility of defaulted descriptor fields.** The markdown project listing marks
  `(defaulted: …)`, and the startup packet reports `descriptor.integrity_status` and
  `descriptor.defaulted_fields`, so a boot that depends on a defaulted `id` is visible.
- **Restore timings.** A performed restore reports `status: "restored"`, and cold-start restore
  is timed per step (`restore_listing`, `restore_download`, `restore_verify_database`,
  `restore_extract_artifacts`, `restore_fill_artifacts`, `restore_publish`) inside
  `runtime_preparation`.
- Restore fill and cleanup act through held directory descriptors where the platform supports
  `dir_fd`.

### Fixed

- Deriving a missing `project_type` no longer raises when `target_root` is a symlink loop
  (Python 3.11 and 3.12); before, one such descriptor broke project listing for every project.
- Route lines inserted into a CRLF descriptor follow its line endings even when the closing
  `---` has no trailing newline.

## [0.3.25] - 2026-10-10

Hotfix for a 0.3.24 compatibility regression found by live Databricks validation.

### Fixed

- **Descriptor compatibility.** 0.3.24 required `id` and `project_type` in managed `PROJECT.md`
  frontmatter, so descriptors that 0.3.23 booted (for example hand-restored ones without an
  `id:` line) failed with `managed_descriptor_damaged`. Because the Databricks launcher requires
  the latest release, such projects could not start at all. `target_root` stays mandatory, so the
  #29 artifact-root fallback stays closed. A missing `id` defaults to the managed directory name,
  as in 0.3.23; a present but different `id` still fails closed. A missing `project_type` is
  derived: `managed` when the target is the artifact root, otherwise `referenced`. Project
  listings report `defaulted_fields`. `set_target` on a never-launched project inserts absent
  route lines.

## [0.3.24] - 2026-10-10

Hardening release: contain and diagnose the incidents reported in #24, #28, #29, #30 and #31.
The safe target-migration and descriptor-repair operations ship in 0.3.26.

### Fixed

- **Restore ownership (#24).** `restore_latest` claims its artifact destination exclusively
  (exclusive `mkdir`, inode identity and a per-invocation ownership marker). Cleanup removes only
  entries that invocation created, while its identity still holds. A directory created by a
  competing writer is never deleted; that case raises `restore_destination_conflict`.
- **Restore qualification.** Startup initializes empty local state only when restore classifies
  first use (`classification: no_lineage`: the durable root is reachable, with no snapshot
  manifests and no authority marker). An unreachable durable root raises
  `durable_root_unavailable`. A lineage whose authority marker exists but whose snapshots are gone
  raises `durable_lineage_missing`. A plain `FileNotFoundError` during restore is no longer read
  as "no snapshot". The startup packet reports `restore.classification`
  (`restored`, `no_lineage`, `local_present`, `not_configured`). A durable root writes
  `<durable_root>/<authority_id>/AUTHORITY.json` on its first publication, and existing lineages
  get it on their next publication. Older readers ignore the marker. Two cases still classify as
  first use: a local durable root that is an empty, unmounted mount point, and a lineage published
  before 0.3.24 (no marker yet) whose snapshots disappeared.
- **Recoverable partial restore.** A failure after the artifact copy leaves an owned record and
  raises `restore_incomplete`, with public, reversible `anchor state resume` and
  `anchor state abandon` operations (also `odibi_anchor.resume_restore` / `abandon_restore`).
  Abandon moves the owned tree to a preserved quarantine path and never deletes it.
- **Descriptor integrity (#29).** `PROJECT.md` route frontmatter is parsed strictly. A missing,
  malformed, unreadable or incomplete descriptor raises `managed_descriptor_damaged` with exact
  context. Indented content and `- item` lists under non-route fields stay accepted, as in 0.3.23.
  A referenced project no longer silently falls back to its artifact root as its target.
  Damaged descriptors are never rewritten during detection. A damaged project that is the
  remembered selector no longer breaks `project list` and `status` for other projects.
- **Structured route conflicts (#30).** The generic target-hint error is now
  `route_target_conflict`, with requested and descriptor targets, artifact root and a
  `probable_move` or `ambiguous` classification. The message keeps "conflicts with target hint"
  for existing callers.
- **Safe `set_target` (#30).** Writes are atomic, with optional `expected_sha256`
  (`managed_descriptor_changed` on a stale hash). `set_target` refuses with
  `project_retarget_requires_migration` when a continuity owner or authority records (accepted
  tasks, workflows, memory receipts) are bound to the old target. Before, it reported success and
  left the project unbootable (`ContinuityUnavailable: continuity owner mismatch`). Never-launched
  projects can still be retargeted.
- **MCP typed table resolution (#28).** The MCP gateway converts strings into DataFrames only for
  parameters that an action takes as tables. Paths such as `touched("…/manifest.json")` reach the
  action unchanged, with or without pandas. Dotted text is never sent to Spark. A missing table
  reader raises `table_input_dependency_unavailable`. The file cache is invalidated when a file's
  stat identity changes.
- **Truthful test measurement.** The pytest runner reports `xfailed` and `xpassed` separately from
  `skipped`. Workflow pytest criteria still require zero skipped and xpassed, and an `xfailed` count
  equal to the criterion's optional `expected_xfailed` (default 0).
- **Agent lifecycle fixes.** `anchor("memory", "status")` returns a clear error instead of a
  `TypeError`. `preflight` also looks for ruff and pyright beside the running interpreter and
  reports the resolved paths. `anchor("test")` accepts `timeout=` or `ANCHOR_TEST_TIMEOUT`
  (bounded to 600 s) and reports per-test timeouts explicitly. The review diffstat counts
  deletions. `touched` marks Git-untracked files as created, including files that were already
  untracked before the session. Workflow plan list fields are
  shape-checked at create. A gate before `implemented` warns with the exact next call.
  `task_rebind` returns its required next operations. `help("workflow")` documents the enforced
  order and the review findings schema.

### Added

- Bootstrap phase timings in the managed startup packet (`timings`), bounded Workspace API and
  package-index timeouts (`bootstrap_phase_timeout`), and `scripts/bootstrap_benchmark.py` (#31).
- Optional exact package pin: `ANCHOR_PACKAGE_VERSION` or `hosts.<id>.package_version`. A pinned
  launcher skips the package index. Pins must be 0.3.24 or newer (portfolio validation and the
  launcher both enforce this), and every host must run 0.3.24 or newer before the portfolio field
  is added.
- Portfolio-not-found errors list every searched path in precedence order (#30). The search
  precedence itself is unchanged.
- An incident replay harness (`tests/integration`) with a fake Databricks runtime and crash
  injection replays the reported incidents end to end.
- The owner Slack transport accepts the legacy `CW_SLACK_*` names, only when every
  `ANCHOR_SLACK_*` name is absent or empty. The two sets are never mixed.

### Changed

- Examples, packaged guidance and test fixtures use one neutral retail domain. A guard test blocks
  reintroduction; it is a regression guard, not a way to conceal the blocked terms. Memory project routing keeps only the `odibi_anchor` fragment; other roots
  resolve to their directory name, so exact roots are unchanged. The table profiler no longer
  treats `mw`, `kwh` and `mwh` name suffixes as measure-name hints (`capacity` still is), and such
  numeric columns remain MEASURE through the fallback.

### Unchanged boundaries

- Single-writer restore remains required. Ownership protects against a competing local writer but
  is not a distributed lock, and each ownership check is not atomic with the removal that follows
  it. On Databricks, the root check confirms the Unity Catalog Volume, so a
  mistyped subdirectory inside an existing Volume is treated as first use. All Databricks paths in
  this release are verified with fakes, not live workspaces.
- Relative `touched` paths still resolve against `target_root` in every mode.

## [0.3.23] - 2026-10-02

### Added

- Runtime artifact contract v1.2 exposes absolute managed artifact discovery paths in
  orientation, task context and project status. Symlinked or unavailable paths are not
  suggested as writable destinations; discovery grants no authority.
- Public help and distributed guidance explain absolute managed registration and the
  unchanged target-root-relative meaning of `touched`, including restart and blocked-task limits.

### Fixed

- Gate diagnostics distinguish registered/detected non-artifact paths from proven byte
  changes and point to canonical managed-path discovery. Correctly registered managed
  artifacts no longer receive misleading cross-project warnings.
- Cross-project warning containment uses path components instead of string prefixes.

### Unchanged boundaries

- Issue #26 was a relative-path registration mistake, not a classifier defect. Relative
  paths never change roots with execution mode. The historical Databricks task remains
  blocked; this release does not rewrite or retroactively qualify it.
- Single-writer/exclusive restore access remains mandatory; the pre-existing collision
  cleanup race tracked in #24 is not fixed by this release.

## [0.3.22] - 2026-10-02

### Added

- Durable Plan → Implement & Qualify → Deliver workflows for substantive work, with
  exact plan/candidate evidence, separate high-risk review tasks, explicit human delivery
  authority, and supported GitHub, PyPI, managed-artifact and workspace-file readback.
- Distinct implemented, qualified, approved-for-delivery, delivered and delivery-verified
  states. Only verified destination completion completes a workflow; local gates do not.

### Fixed

- Pre-plan artifact admission prevents draft-output laundering and preserves verified
  snapshot/restore provenance through implementation and exact task rebind qualification.
- Reconciliation remains a separate evidenced obligation from destination byte readback.
- Task-local drift baselines and the unsupported/unphased data-only compatibility status
  survive the relevant runtime and recovery boundaries.

### Operational restrictions

- Snapshot/restore remains single-writer: one active writer per durable authority, with
  exclusive access to restoration destinations for the entire operation. A pre-existing
  collision-cleanup race can delete a competing writer's directory and requires a separate
  repair; this release neither fixes it nor qualifies concurrent/shared-destination restore.
- Ordinary source edits in plain non-Git folders remain blocked. Historical evidence is
  never synthesized, and old runtimes cannot resume workflow-bound v2 task authority.
- High-risk review records a separate accepted read-only task with
  `reviewer_authentication=none`; it does not claim distinct authenticated principals.

## [0.3.21] - 2026-10-01

### Fixed

- Gate-time managed-artifact boundaries now use the accepted execution mode, including
  explicit artifact-only implementation tasks and documentation tasks.
- Pytest isolation preserves mandatory installed-distribution qualification and offline
  wheelhouse controls while removing Anchor routing variables.
- Dirty-worktree recovery requests missing semantic inputs through `prepare` rather than
  suggesting an incomplete task invocation.
- Memory-ID Markdown rendering uses the entry renderer, and help describes project-scoped lookup.
- Problem Record validation preserves reader defaults and exposes malformed records in Markdown.

### Changed

- Every accepted task projects explicit source-authority status, capabilities, and actionable
  guidance. Non-source modes do not probe Git or repository providers.
- Non-Git and rejected Git Folder diagnostics show the managed-artifact route and source-change
  prerequisites. Plain non-Git source editing remains blocked; no permissions are broadened.

## [0.3.20] - 2026-09-21

### Changed

- Databricks portfolios now keep a stable user-specific local-state base while managed preparation
  selects a physical runtime root isolated by effective UID and OS-account fingerprint.
- Startup packets expose the configured and physical local-state roots, compute UID, selection,
  and one-time legacy migration status for auditable recovery.

### Fixed

- Databricks compute identity recycling no longer blocks startup on a prior identity's protected
  local state or requires repeated portfolio rewrites; inaccessible legacy roots remain untouched
  while verified v2 snapshots restore database, artifacts, and continuity into the current root.
- Accessible pre-0.3.20 local state migrates atomically to the identity-isolated root, preventing a
  recycled UID from later reopening stale state at the configured base.

## [0.3.19] - 2026-09-20

### Changed

- Agent-facing Python, CLI, MCP, help, and packaged guidance surfaces now use only structured
  `learning capture/assess` and governed memory-promotion routes; obsolete `learn` and `confirm`
  actions are no longer public.
- Historical exact-owner learning markers migrate automatically to structured obligations during
  bootstrap, while unowned markers remain forensic evidence without granting or blocking authority.
- Databricks guidance now distinguishes package installation, Python restart, host setup,
  per-process bootstrap, and per-task `new_session` so healthy sessions avoid repeated setup.

### Fixed

- Checkpoints now accept and commit only structured learning payloads and require the resulting
  obligation to reach the `assessed` terminal state.
- Historical-marker migration fails closed when its structured obligation cannot be established.

## [0.3.18] - 2026-09-20

### Changed

- Dirty-worktree recovery now distinguishes exact interrupted-task ownership, exact completed-task
  delivery, and unowned or ambiguous changes before offering executable next operations.
- Ambiguous task-rebind diagnostics are bounded to ten verified open windows with exact copy-ready
  selection calls and an omitted-window count.

### Fixed

- Terminal task records now prevent completed windows from being rebound even when a process stops
  between terminal-record persistence and accepted-task closure.
- Completed artifact-only task windows remain terminal across fresh initialization instead of
  accumulating as stale rebind candidates.
- Historical terminal tasks claim dirty work only when branch, HEAD, and the complete changed-path
  set match their retained repository evidence.

## [0.3.17] - 2026-09-20

### Added

- Dirty-worktree source-task failures now carry bounded, copy-ready recovery metadata.
- Learning and task help now documents accepted schemas, field constraints, valid modes, and
  exact observation identifiers.
- Managed problem, work-item, spec, and decision directories now have a canonical schema
  registry with read enforcement or advisory reporting according to reader behavior.

### Changed

- Base-package help loads optional actions lazily, preserving help across minimal, MCP, and
  Databricks installations.
- Artifact-only tasks may deliver managed records while gates reject target-root drift that
  requires source-change authority.
- Pytest subprocesses and direct suite execution use isolated Anchor routing and unique state
  roots rather than inheriting operator projects or databases.

### Fixed

- Exact memory-ID lookup preserves project and lifecycle scope while still resolving eligible
  task selections and shared memories.
- Dirty-worktree recovery no longer recommends review before task authority can exist.
- Snapshot Markdown surfaces malformed managed records and unavailable validation; work-item
  listing isolates malformed files instead of hiding healthy records.
- Learning scope validation now enforces the documented `project_refs` cardinality for
  `workbench`, `project_local`, and `cross_project` observations.

## [0.3.16] - 2026-09-13

### Added

- Agent-facing memory, task, and learning results now expose state-valid operations, including
  copy-ready candidate rejection, governed owner approval, and completed-observation recovery.
- CLI and MCP v2 errors now preserve bounded, recursively redacted recovery metadata without
  changing direct Python exception classes or messages.
- One canonical public-action registry validates runtime contracts, help signatures, grouping,
  transport classification, and the startup action count against drift.

### Changed

- Databricks guidance drift checks read complete files with bounded concurrency while preserving
  deterministic hashing, ordering, and fail-closed behavior.
- Managed orientation advances past the status and audit checks it performs, avoiding redundant
  startup calls.
- Memory and learning help now documents unpromoted-candidate rejection, exact Databricks
  in-session approval handoff, and the evidence object schema.

### Fixed

- Compact MCP task responses retain `task_window_id` and bounded `memory_context` from Python
  results.

## [0.3.15] - 2026-09-13

### Added

- Databricks retention now maintains an immutable, authority-bound, checksummed snapshot index.
  Existing histories migrate on their first retention run; later runs fetch one index and only
  canonical manifests published since it instead of downloading the full history.
- Accepted task results expose `task_window_id` prominently, and ambiguous rebind failures include
  bounded task context plus copy-ready orphan-recovery guidance that distinguishes rebinding from
  authenticated dirty-task adoption.

### Changed

- Unchanged Databricks guidance setup reuses the file bytes already read for drift detection rather
  than downloading every managed file a second time. Mutation paths retain post-write verification.
- Startup and workflow guidance now treats managed orientation as the source of `status` and
  `audit_history`, avoiding ceremonial duplicate calls.
- Safe-stop prerequisite failures include the exact learning-assessment call needed to recover.

## [0.3.14] - 2026-09-13

### Changed

- Automatic intermediate checkpoints no longer run configured retention over the entire snapshot
  history; retention remains enforced at terminal learning closure and explicit checkpoint or
  snapshot actions.
- Irrelevant memory dispositions are recoverable bookkeeping deferred to the next durable
  lifecycle boundary, and managed guidance directs all-irrelevant selections through one
  `all_pending=True` call instead of a snapshot-producing loop.
- Databricks guidance now uses a re-raising traceback boundary for multi-step cells so generic
  execution failures remain diagnosable without unsafe retries or secret-bearing dumps.

### Fixed

- `task_adoption inspect` is now correctly classified as read-only rather than creating an
  unnecessary durable checkpoint.
- Ambiguous task rebinding now reports copy-ready recovery and accepts an exact
  `task_window_id`, while preserving full owner-identity validation.

## [0.3.13] - 2026-09-13

### Changed

- Databricks cold restore now downloads exactly the latest canonical manifest and its referenced
  database and artifact payloads instead of downloading every historical snapshot file.
- Complete warm local state skips remote snapshot enumeration, and cold startup no longer lists
  the full history before independently restoring it.
- High-frequency recoverable bookkeeping (`touched`, `skill_loaded`, `task_rebind`, and
  `new_session`) defers remote publication until the next substantive authority or lifecycle
  boundary, while task acceptance, memory/evidence changes, and terminal closure remain
  immediately durable.
- Remote snapshot listing validates canonical manifests plus referenced payload presence and size;
  payload hashes remain mandatory before restore, content reuse, or collision acceptance.

## [0.3.12] - 2026-09-12

### Changed

- Managed Databricks setup guidance now includes a copy-ready, optimistic-concurrency-safe
  portfolio retention recipe, including host validation, fresh-process re-bootstrap, and
  Anchor-managed pruning instead of manual TOML or snapshot-storage edits.
- The operating contract and quick reference now route approved portfolio-policy changes to the
  setup skill so agents discover that recipe before attempting configuration changes.

## [0.3.11] - 2026-09-12

### Fixed

- Canonical local Git baselines now resolve a configured target such as `main` or `master`
  through exactly one matching remote-tracking ref when no exact ref exists, supporting
  Databricks Git Folders that omit local default-branch refs while rejecting ambiguity.
- Missing, ambiguous, and unrelated-history target failures now identify the precise condition
  and remediation instead of reporting an apparently unresolved managed-project target.

## [0.3.10] - 2026-09-12

### Fixed

- Databricks source-change tasks now prefer canonical local Git evidence when a Git Folder exposes
  both a real local checkout and Repos API identity, while retaining the Databricks provider as the
  fallback when canonical local Git is unavailable.
- Repeating a durable task's `touched` registration after rebind is idempotent instead of failing
  while verifying the existing immutable record.

## [0.3.9] - 2026-09-12

### Added

- Learning assessment now explains each observation's semantic projection decision and returns
  the exact next operation for human triage or owner activation.
- Startup, task-memory, and help responses distinguish project-local memories from shared
  `project="all"` memories, which remain relevance-ranked rather than universally injected.

### Fixed

- Owner-governed activation, confirmation, and withdrawal now support shared memories under the
  boot-verified portfolio work authority without weakening managed-project trust boundaries.
- Host setup can cryptographically recognize and upgrade released legacy Anchor guidance when
  its ownership manifest is absent, while preserving customized operating instructions and
  continuing to reject unknown file bytes.

## [0.3.8] - 2026-09-12

### Added

- Portfolio-configurable durable snapshot retention keeps a time window plus a minimum
  number of restore points and safely reclaims only blobs unreferenced by retained manifests.

### Fixed

- Gates now report memory-verifier evidence as unavailable for Databricks Git Folder task
  baselines instead of accessing a local-Git-only target-ref field and raising `AttributeError`.

## [0.3.7] - 2026-09-12

### Added

- The managed launcher now needs only an explicit project ID for normal startup. It discovers the
  sibling portfolio and exact host, reconciles guidance, restores durable state, binds the route,
  orients once, and emits a compact startup packet.
- Explicitly authorized missing-project startup can optimistically guard the portfolio update,
  scaffold and register the exact existing target, and checkpoint the resulting durable state.
- Orientation advertises copy-ready managed actions for project, Problem, Spec, and work-item
  artifacts, while identifying artifact classes that still require a reported filesystem fallback.

### Changed

- On Databricks, the managed launcher resolves the newest non-yanked stable PyPI release and emits
  an exact pinned install-and-restart remediation only when the active distribution is stale or
  missing. Prompts and managed guidance no longer hard-code a package version.

## [0.3.6] - 2026-09-12

### Fixed

- Verified v2 restores can relocate managed continuity from a prior ephemeral local state root.
  Restore proves each original route fingerprint and canonical project path, rebases only local
  path fields plus derived fingerprints/checksums in unpublished staging, and leaves the immutable
  durable snapshot unchanged. Ambiguous or malformed continuity still fails before publication.
- Databricks setup guidance now recommends a stable user-specific local compute path to avoid
  cross-user ownership collisions on shared/serverless `/tmp`.

### Changed

- Quality CI runs the unchanged pytest coverage with two isolated workers per supported Python
  version, while the canonical local verifier remains serial unless parallelism is requested.

## [0.3.5] - 2026-09-12

### Fixed

- Managed host instructions and the setup skill now require an explicit, pinned installation
  check before the first Anchor import, including the Databricks Python restart and post-restart
  distribution, runtime-version, and module-origin verification. They also provide the exact
  direct-Python portfolio preparation sequence for notebook hosts and prohibit substituting the
  durable Volume for local `ANCHOR_HOME` or probing snapshots through FUSE.

## [0.3.4] - 2026-09-12

### Changed

- Unconfigured Databricks doctor now returns an actionable portfolio-preparation operation instead
  of requiring callers to invent `ANCHOR_HOME`.
- Startup guidance now prepares configured portfolios before doctor/bootstrap and identifies the
  process-bound source of the `anchor` callable.
- Adding a portfolio project now returns its exact preparation operation; targets may be non-Git
  directories when source-change evidence is not required.
- The Databricks extra constrains protobuf below version 6 for compatibility with Databricks
  runtime packages while retaining the qualified SDK floor.
- Durable snapshot v2 checkpoints both SQLite authority state and the complete managed-project
  artifact tree, restores both through verified no-overwrite staging, and remains able to read
  legacy v1 database-only snapshots.

## [0.3.3] - 2026-09-11

### Fixed

- Databricks Git Folder identity now recognizes the Workspace API's current
  `DIRECTORY` plus `directory_info.is_git_folder` shape while retaining legacy `REPO` support.
- Source-change evidence now records an omitted Repos provider label as unavailable instead of
  rejecting otherwise complete repository ID, path, branch, HEAD, and remote identity.

## [0.3.2] - 2026-09-11

### Fixed

- Databricks host setup now publishes and verifies Workspace guidance through the Workspace
  API, avoiding asynchronous FUSE writes, stale nodes, atomic renames, and staging residue.
- Databricks Git Folder tasks now treat a projected `.git` directory as part of the explicit
  provider-backed checkout when canonical local Git is unavailable, while still rejecting two
  genuinely usable repository authorities.

## [0.3.1] - 2026-09-11

### Fixed

- Databricks host setup now verifies every published guidance file and falls back to the
  Workspace API when FUSE cannot remove its staging directory.
- The preferred launcher now automatically supplies a Databricks Git Folder repository
  provider so implementation tasks can attest source identity without local Git commands.
- Startup guidance now states the required task-acceptance-before-skill-registration order.

## [0.3.0] - 2026-09-11

### Added

- A qualified Databricks installation extra and doctor diagnostics with exact remediation
  when the Workspace Files API SDK is missing or outdated.
- Launch-ready PortfolioV1 scaffolding for local state, instruction, and durable roots.
- A native startup skill and end-to-end getting-started guide for local, MCP, Claude,
  ChatGPT, and Databricks hosts.

### Changed

- Claude host setup now installs a managed native skill-discovery mirror while retaining
  `.assistant/skills` as the packaged authority.

## [0.2.4] - 2026-09-11

### Fixed

- Databricks bootstrap now accepts the exact prepared `ANCHOR_DURABLE_ROOT` environment
  without probing Unity Catalog Volume paths through FUSE, while preserving Files API
  qualification and fail-closed local validation on other hosts.

## [0.2.3] - 2026-09-11

### Fixed

- Host guidance setup now excludes generated Python bytecode for every adapter, preventing
  `__pycache__` staging failures on constrained filesystems such as Databricks Workspace Files.

## [0.2.2] - 2026-09-11

### Fixed

- Databricks durable snapshot, listing, startup restore, and manual restore now use the
  Workspace Files API instead of UC Volume FUSE access.
- Remote snapshot publication remains immutable and verifies uploaded content before
  publishing the manifest commit marker.

## [0.2.1] - 2026-09-11

### Fixed

- Databricks host setup now installs a Workspace Files-compatible guidance profile while
  retaining the deeply nested third-party reference snapshot cache in the installed package.

## [0.2.0] - 2026-09-11

### Added

- User-owned PortfolioV1 configuration for explicit multi-host projects and advisory personas.
- Idempotent `anchor setup-host` guidance installation with managed-file hashes and collision safety.
- Verified immutable SQLite snapshots, local restore, and automatic active-state persistence.
- Work-authority memory sharing for assessed evidence-backed candidates without crossing trust domains.

### Changed

- Project preparation now registers one exact immutable route and restores absent local state without relying on `.active_project`.
- Databricks guidance now keeps live SQLite on local compute and durable snapshots on approved storage.

## [0.1.0] - 2026-09-10

### Added

- First public release of the Odibi Anchor reliability, context, and evidence toolkit.
- `odibi_anchor` Python package, `anchor` CLI, optional MCP server, and portable agent instruction distribution.
- Local, MCP stdio, and Databricks wheel installation workflows.
- Explicit immutable project/root routing and fail-closed lifecycle checks.

[0.1.0]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.1.0
[0.2.0]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.2.0
[0.2.1]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.2.1
[0.2.2]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.2.2
[0.2.3]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.2.3
[0.2.4]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.2.4
[0.3.0]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.0
[0.3.1]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.1
[0.3.2]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.2
[0.3.3]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.3
[0.3.4]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.4
[0.3.5]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.5
[0.3.6]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.6
[0.3.7]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.7
[0.3.8]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.8
[0.3.9]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.9
[0.3.10]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.10
[0.3.11]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.11
[0.3.12]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.12
[0.3.13]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.13
[0.3.14]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.14
[0.3.15]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.15
[0.3.16]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.16
[0.3.17]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.17
[0.3.18]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.18
[0.3.19]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.19
[0.3.20]: https://github.com/henryodibi11/odibi-anchor/releases/tag/v0.3.20
