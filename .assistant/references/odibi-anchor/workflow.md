# Odibi Anchor workflow

> Deterministic distribution reference; it is not a discoverable skill.

Use this deterministic reference when Odibi Anchor action sequencing or signatures are needed.

## Bootstrap a managed project

For installed operation, run the managed launcher with the named project. It deterministically
discovers the sibling portfolio and exact matching host, reconciles guidance, restores durable
state, binds, orients, and emits managed artifact actions. The source-checkout path remains a
development compatibility route, not a requirement for installed use.

Use the `launcher` returned by setup or `launch_inputs.launcher` from fresh-compute doctor in the same persistent Python process that will make later `anchor()` calls. The launcher lives beside `anchor.toml` in a managed home. Only legacy layouts and source checkouts use `.assistant/agent_bootstrap.py`. In a source checkout it delegates to the repository-root development bootstrap.

```python
import runpy

bootstrap_path = "<absolute launcher path returned by setup>"
namespace = runpy.run_path(
    bootstrap_path,
    init_globals={"ANCHOR_PROJECT_ID": "<project-id>"},
)
anchor = namespace["anchor"]
ROOT = namespace["ROOT"]
MANIFEST = namespace["MANIFEST"]
orientation = namespace["ORIENTATION"]
bootstrap = namespace["BOOTSTRAP"]
startup = namespace["STARTUP_PACKET"]
assert bootstrap["success"] is True
assert startup["status"] == "ready"
```

If Databricks reports that Anchor is missing or stale, run the exact pinned latest-stable install
and restart remediation it emits, then rerun this identical call. Installation is needed only
when missing or changing versions, and Python restart is needed only after that install/upgrade.
Use `setup_host` for initial setup, released-guidance reconciliation after an upgrade, or
diagnosed guidance drift. Bootstrap once per fresh Python process; in the same healthy process,
start subsequent logical work with `anchor("new_session", ...)`, without reinstalling,
restarting, rerunning setup, or re-bootstrap. `anchor portfolio prepare` and manual environment
application remain recovery/diagnostic tools, not normal startup.

`anchor` is process-bound state returned by this namespace (or by `launch()`), not a top-level
package export. Never use `from odibi_anchor import anchor`.

In source-checkout mode, the launcher resolves exactly one checkout in this order: an explicit
`ANCHOR_SOURCE_CHECKOUT` init global or environment value; its `.assistant` parent when that
is a source checkout; or that parent's fixed sibling `odibi_anchor`. An explicit
value must be absolute and non-tilde, and an invalid explicit value never falls back.
The launcher never uses cwd, scans `/Workspace/Users`, recursively searches, infers a
username, or lists repositories through an API. If these fixed locations do not resolve,
request one exact checkout path and pass it explicitly.
Distribute the complete `.assistant` tree together with `.assistant_instructions.md`;
never copy this launcher alone and treat it as a standalone bootstrap implementation.

This is an automatic host obligation, not user-prompt boilerplate. A normal task prompt
contains only the desired outcome, target/project intent, constraints, and authority.
Never ask the user to repeat this snippet or provide Databricks API/provider code. Show
the explicit invocation only to troubleshoot a bootstrap that cannot be verified.

Use a Python cell or another stateful Python interface; running the launcher as a
standalone shell subprocess loses `anchor` when that process exits. Do not use
`exec(open(...).read())`: the launcher requires `__file__` and fails actionably before
delegation when it is unavailable.

For an exact normalized `/Workspace/...` selected target—the active managed project's target, or
the Odibi Anchor checkout when no project is active—this entrypoint automatically tries the
optional Databricks runtime SDK's read-only Workspace get-status and Repos get methods. Evidence
is retained only if that target remains the effective root. Do not paste an API executor or
repository-provider constructor. Inspect
`bootstrap["repository_evidence"]`: its `kind`, `acquisition_outcome`, and `capabilities`
distinguish `local_git`, `databricks_git_folder`, and `unavailable`. Missing SDK or
denied/unavailable reads do not invalidate orientation, but they do not authorize a
source task or prove a clean Git state.

When `kind` is `databricks_git_folder`, source work uses the existing implementation
path (with non-empty relative scope), exactly:

```python
task = anchor("task", "<description>", goal="<goal>", mode="implementation",
          work_type="change", execution_mode="source_change",
          repository_scope=["src"], accept_unknown_git_state=True,
          acceptance_criteria=["<completion check>"])
```

Use `["."]` for the repository root; absolute paths are rejected. If an older agent
does not recognize this path, refresh and rerun the current bootstrap. Do not fall back
to documentation mode for source changes.

The entrypoint honors explicit non-empty absolute, non-tilde `ANCHOR_HOME` and
`ANCHOR_MEMORY_DB`. Otherwise it
uses `.odibi_anchor_state` beside the checkout and a database beneath that home,
both outside source and `.assistant`. A new default home is a new runtime/project
namespace; supply the known external `ANCHOR_HOME` when continuity is required. An unsafe
path or any exception is bootstrap failure—correct the explicit path/config and retry;
never bypass the guard or describe locating source as successful initialization.

When no valid managed project is active, the entrypoint requests the checkout as the
fallback code target; otherwise the runtime restores the active project's recorded
target. It returns structured status/audit orientation, defers bounded memory retrieval
to task acceptance, and performs no explicit project/session/task creation.
It does not create or switch managed projects. Use `anchor("project")` afterward only when
the task requires project status or an explicitly approved routing change.

### Memory operating cycle

Odibi Anchor uses **Observe, Encode, Retrieve, Apply, Evaluate, Consolidate, Govern**.
Accepted `anchor("task")` results can include bounded `memory_context` selections derived from
the accepted task and active project/trust scope. Before source edits, review and acknowledge
only those selections: report each stable memory ID with status, source/provenance, scope,
and match reason, or explicitly report no selections. Exposure is not use or correctness;
memory remains advisory. Do not replace this bounded review with a full-store scan or force
an irrelevant selection. Optional example for actual use with supporting evidence:

```python
application = anchor("memory", "apply", selection_id="sel_...", action="...", context={...})
evaluation = anchor("memory", "evaluate", application_id=application["application_id"],
                outcome="helpful", evidence={"verification": "..."})
```

Allowed outcomes are `helpful`, `not_helpful`, `harmful`, and `superseded`. Ordinary
`anchor("memory", query=...)` retrieval remains compatible. Structured `learning triage` is the
human-attested boundary for idempotent episodic-to-semantic projection; neither exposure nor
successful execution promotes memory automatically.

Inside an explicit PortfolioV1 `work` authority, an agent-supplied, assessed, evidence-backed
`workbench` reusable observation may be projected as an advisory `all`-project candidate.
Exact-project candidates still rank first. This standing boundary does not cross databases,
personal/work authorities, or infer `cross_project` scope, and it does not activate or confirm
the candidate.

Ordinary feedback is optional. Report only supported dispositions and evaluations. If bounded retrieval
is unavailable, retain that unavailable boundary and follow the runtime's fail-closed or
degraded result without widening scope or inventing evidence. Do not manufacture this review
or a learning obligation for trivial/read-only work that has no accepted durable task.

CoALA working, episodic, semantic, and procedural memory correspond respectively to
task/session state, structured-learning evidence, curated entries, and immutable distributed
guidance. Problems, Specs, decisions, and work items retain authority. Memory cannot
grant authority, satisfy a skill, or replace verification.

Use `anchor("memory", "replay", task_window_id=..., view="inspect|verify|context")` only to
inspect hash-chained events, verify integrity, or restore a deterministic redacted context
package. It never executes recorded actions or reconstructs chain-of-thought. Use
`anchor("memory", "storage", command="inspect")` for read-only profile/path/schema/backup
diagnostics and `command="plan", destination="/absolute/path"` for a non-destructive
migration plan. Migration execution and trust-domain transfer require separate approval.

When the portfolio configures durable state, keep live SQLite and managed project artifacts on
local compute. Substantive authority writes checkpoint both. High-frequency recoverable
bookkeeping (`touched`, `skill_loaded`, `task_rebind`, `new_session`, and irrelevant memory
dispositions) flushes at the next substantive checkpoint rather than publishing one snapshot per
call. Configured retention is enforced at terminal learning or an explicit checkpoint/snapshot
instead of scanning full history on every intermediate checkpoint.
`anchor state list|snapshot|restore` provides explicit recovery; durable snapshot bytes are never
opened as live state. Databricks cold restore reads only the latest manifest and its referenced
payloads; historical payload hashes are deferred until those payloads are actually restored or
reused.

In Databricks, expose actionable failures at one logical cell boundary without swallowing them:

```python
import traceback

try:
    result = anchor(...)
    print(result)
except Exception as exc:
    print(f"{type(exc).__name__}: {exc}")
    traceback.print_exc()
    raise
```

Never print locals or environment variables, continue after failure, or retry before diagnosis.

**⚠️ ALWAYS assign anchor() results to a variable.** Bare calls get blocked by Databricks safety
guards. Use `result = anchor("status"); print(result)` instead. This applies to ALL anchor() calls.

If no managed project is active, ROOT reflects the explicit checkout target unless a
runtime recovery obligation deliberately neutralizes it.
Select once with `anchor("project", "use", "project-id")`, then rerun the retained
`bootstrap_path` and rebind its returned namespace when the result says
reinitialization is required, as shown in the managed-project lifecycle below.

Project artifacts always remain beneath Odibi Anchor. Use a managed project when
source can live there, or retain an external source tree without scattering artifacts:

**Register the intended absolute managed path.** Relative `touched` paths always mean
`target_root/path`, even in `artifact_only` mode and even if the managed artifact exists
elsewhere with the same name. They never resolve against notebook cwd or switch roots by mode.
Orientation/task artifact contracts and `project status` expose read-only discovery:

```python
project_state = anchor("project", "status", output_format="dict")
project_entry = next(
    entry for entry in project_state["artifact_contract"]["artifacts"]
    if entry["path"] == "PROJECT.md"
)
assert project_entry["path_status"] == "available", project_entry
project_path = project_entry["absolute_path"]
# Establish the required task/accepted plan BEFORE the actual edit.
# After the authorized edit (and route refresh/exact open-task rebind if required):
registration = anchor("touched", project_path, output_format="dict")
```

`absolute_path` is null when discovery cannot safely suggest a path, including symlinks.
Refresh after rebootstrap or path replacement; this observation is not a filesystem lock,
write permission, evidence of implementation, or permission to write arbitrary descendants.
`path_resolution` on a touched result explains the registration; it does not prove a byte
change. A gate can reject a mistaken target-relative registration even when that target file
does not exist. Do not clear the ledger or redirect the path silently to make it pass.
The v0.3.22 live audit that registered bare `PROJECT.md` remains historically blocked.
A terminal `safe_stop` producer cannot be rebound as an open task or qualified retroactively;
preserve its candidate and history, then use supported fresh continuation/replanning and new
qualification. This guidance does not itself recover, approve or deliver the old edit.

For installed PortfolioV1 operation, add an approved missing project to the portfolio before
bootstrap, then follow the returned `portfolio.prepare` operation. Its target must be an existing
directory but need not be Git unless source-change evidence is required. Do not bootstrap a
missing project ID first. The dispatcher calls below remain the non-portfolio compatibility path.

For an explicitly approved retention change, mutate the existing portfolio through its guarded
public API, not by editing TOML or durable storage directly:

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

The policy applies portfolio-wide. After writing it, start a fresh Python process and rerun the
managed launcher before checkpointing so the runtime receives the updated environment. The next
successful managed checkpoint enforces the age window and minimum restore-point floor. Never
delete snapshot manifests or blobs manually.

```python
result = anchor("project", "create", name="order-analytics")
result = anchor("project", "create", name="shared-service", target="/path/to/repository")
result = anchor("project", "set_target", "shared-service", target="/new/local/clone")
```

The project ID is the stable identity across environments. `target_root` is where code
tools operate; `artifact_root` owns specs, notebooks, decisions, and Problem Records.
An existing external `target=` directory is valid and expected for a referenced project.
It is not the managed project destination and is never renamed, deleted, converted, or
scaffolded by project creation. A collision exists only when
`<ANCHOR_HOME>/workspace/projects/<project-id>` already exists or is a symlink; stop there,
preserve its unknown contents, and do not manually create `PROJECT.md` or subdirectories.

A normal owner request can therefore be only:

> Create the approved Odibi Anchor managed project `python-mastery`, referencing
> the existing external target `/Workspace/.../Python-Mastery`. Preserve every existing
> target byte and stop without changes if the managed artifact destination collides.

### Managed project creation lifecycle

Create and set-target operations mutate workspace routing authority and require explicit
bounded approval plus an active write-capable task. Selection of the exact existing project
named by the user is safe orientation: call assigned `project use`, rerun the launcher when
reinitialization is required, verify the selected ID/target, and only then create the actual
work task. Do not switch to implementation mode merely to bypass a read-only block; use it
only when project creation or retargeting is the approved task.

```python
# 1. Complete orientation and start the approved setup session.
status = anchor("status", output_format="dict")
history = anchor("audit_history", output_format="dict")
session = anchor("new_session", name="create-example-project", output_format="dict")

# 2. Establish a fully specified write-capable task.
setup_task = anchor(
    "task",
    "Create the explicitly approved managed project named example-project.",
    goal="Create one self-contained non-production project without overwriting anything.",
    mode="implementation",
    constraints=["Create exactly one project.", "Stop if the name already exists."],
    acceptance_criteria=["The returned project ID is example-project.",
                         "The project is contained beneath Odibi Anchor."],
    in_scope=["Odibi Anchor managed-project scaffolding"],
    out_of_scope=["Source edits", "table writes", "project deletion"],
    known_facts=["The user explicitly approved this exact project creation."],
    deliverables=["Created paths and project status"],
    output_format="dict",
)

# 3. Perform only the approved mutation.
created = anchor("project", "create", name="example-project", output_format="dict")

# 4. Project routing changes require a fresh bootstrap and fresh orientation.
if created.get("reinitialize_required"):
    namespace = runpy.run_path(bootstrap_path)
    anchor = namespace["anchor"]
    ROOT = namespace["ROOT"]
    MANIFEST = namespace["MANIFEST"]
    orientation = namespace["ORIENTATION"]
    session = anchor("new_session", name="verify-example-project", output_format="dict")
```

After reinitialization, inspect project status before calling `project use`; creation
normally made the new project active already. Every `init()` creates fresh in-process
enforcement state, so the mandatory sequence and task must be repeated before further
work. Never delete the project without separate explicit approval.

### Reusable project-setup smoke test (task contract v3.2)

After reinitialization and orientation, run a read-only verification task and inspect
the actual nested v3.2 schema. Do not look for obsolete flat keys such as
`required_questions`, top-level `candidate_actions`, or `handoff.context_questions`.

```python
from odibi_anchor.planning.context_selection import project_context_generators

project_status = anchor("project", "status", output_format="dict")
verification = anchor(
    "task",
    "Evaluate whether the managed project was initialized correctly.",
    goal="Verify project routing and the task-aware context contract without mutations.",
    mode="analysis",
    constraints=["Read-only verification only."],
    acceptance_criteria=["Project status identifies the expected managed project.",
                         "The v3.2 context plan and handoff agree."],
    in_scope=["Project status and task contract"],
    out_of_scope=["File edits", "table writes", "cleanup"],
    known_facts=[f"Current project root: {project_status['project_root']}"],
    inputs=[{"name": "anchor project status", "value": project_status}],
    deliverables=["PASS/FAIL report with observed paths and contract fields"],
    output_format="dict",
)

questions = verification["context_plan"]["questions"]
candidates = [
    action
    for question in questions
    for action in question["candidate_actions"]
]
prompt = verification["handoff"]["prompt_brief"]

checks = {
    "task_contract_v3_2": verification["version"] == "3.2",
    "context_plan_v1": verification["context_plan"]["schema_version"] == "1.0",
    "questions_selected": bool(questions),
    "priorities_valid": all(q["priority"] in {"required", "recommended"} for q in questions),
    "actions_registered": all(a["availability"] == "registered" for a in candidates),
    "no_completion_claim": all("satisfied" not in a for a in candidates),
    "handoff_contains_questions": all(q["question"] in prompt for q in questions),
    "compatibility_projection_exact": (
        verification["discovery"]["recommended_context_generators"]
        == project_context_generators(verification["context_plan"])
    ),
}
assert all(checks.values()), checks
```

Report package source, contract version, project ID/type/root/artifact root/target root,
created structure, every check above, warnings, and manual steps. `called_this_session`
means invocation only and must never be reported as evidence completeness.

### Durable Problem Records

Durable Problem Records project the canonical proportional reasoning contract from
the global operating contract; they do not define a second reasoning method. For ambiguous,
high-impact, or multi-session work, keep one living record instead of generating separate
analysis and handoff documents:

```python
result = anchor("problem", "create", title="Reduce order export delays")
result = anchor("problem", "update", "PRB-2026-0001", issue={...}, hypothesis={...})
result = anchor("problem", "update", "PRB-2026-0001", evidence={"source": "...", ...})
result = anchor("problem", "resume", "PRB-2026-0001")
```

Use one seven-step Problem Record for `problem_solving`:

1. Define the problem, decision and boundaries.
2. Build an issue tree with stable issue IDs.
3. Prioritize branches by impact and uncertainty.
4. Create a hypothesis-driven workplan with confirming and disconfirming checks.
5. Conduct analysis and capture sourced evidence against hypotheses.
6. Synthesize findings, conflicts and residual uncertainty.
7. Communicate the recommendation, tradeoffs and reversal conditions.

Use `link_spec` only when a recommendation produces
an implementation contract; inconclusive investigations can close without a spec.

Tasks can create or resume the record directly. These are distinct tasks; close planning and prepare the implementation workflow before the second:

```python
task = anchor("task", "investigate order export latency", goal="choose a remedy",
          preset="problem_solving", create_problem=True, output_format="dict")
task = anchor("task", "implement accepted remedy", goal="reduce p95 latency",
          preset="problem_solving", problem="PRB-2026-0001", execution_mode="source_change",
          workflow_id=workflow_id, output_format="dict")
spec = anchor("spec", "from_problem", "PRB-2026-0001", name="EXPORT_THROUGHPUT")
```

Tool findings are offered as evidence candidates but are not persisted automatically.
Snapshots point to a compact resume projection. `anchor("save")` entries are tagged with the
active Problem Record rather than copying it.

Rigor is progressive: level 0 direct tasks bypass a record, level 1 analysis uses a
compact record, and level 2 high-impact/migration/multi-session work uses all stages.
The gates verify traceability only: provenance, evidence-backed hypothesis outcomes,
evidence and uncertainty behind recommendations, and critical-hypothesis disposition.
They do not score decomposition quality or require arbitrary branch counts.

To bring existing Markdown artifacts into a managed project without deleting sources:

```python
preview = anchor("project", "migrate", "project-id", target="/legacy/root")
result = anchor("project", "migrate", "project-id", target="/legacy/root", dry_run=False)
```

Migration preserves relative paths under `problems/`, `specs/`, and `decisions/`,
reports conflicts, never overwrites them, and never removes originals.

### Explicit external targets

Use `root=` only for a caller-supplied target path. Prefer a referenced managed project so
the logical project and artifacts remain stable across environments. Never infer a
private workspace path from a repository nickname.

| If task identifies... | Set `root=` to |
|---|---|
| An explicit external repository or directory | The exact caller-supplied path |
| Odibi Anchor itself | The discovered repository root |
| A bundled tool implementation | Its path beneath `tools/` in the discovered repository |
| unclear / general question | Use the active managed project; otherwise ask for an explicit target root |

## Planning & Hard Rules

See `.assistant_instructions.md` — planning requirements, readiness iteration loop, and hard rules are always active without loading a reference as a skill.

## Native skills that may apply

| When task involves... | Direct skill when materially required |
|---|---|
| Writing new code, building features, creating notebooks | Applicable repository standards |
| Explicitly writing tests or fixtures | `skills/writing-tests/SKILL.md` |
| Building production pipelines with mutation | `skills/data-operations/SKILL.md` |
| Multi-session work, task tracking, backlog management | `skills/work-item-management/SKILL.md` |
| Authoring transformers or pipeline notebooks | `skills/data-operations/SKILL.md` when mutation is material |
| Onboarding or profiling a new source | `skills/data-onboarding/SKILL.md` |
| Onboarding new data source (file, API, unfamiliar table) | `skills/data-onboarding/SKILL.md` |

## Gate Triggers — STOP and call before proceeding

| About to... | MUST call first | Why |
|---|---|---|
| Trace a row's origin through upstreams | `anchor("trace_row", output_df, keys=[...], values={...}, upstream={...})` | Composed workflow: explain_row → pre_join → case_file |
| Fix schema/type mismatches systematically | `anchor("evolve", df, target_schema=target_df, subject="name")` | Composed workflow: schema_diff → schema_migrate → coerce_fix → validate |
| Compare table versions or audit changes | `anchor("reconcile", table="catalog.schema.table", keys=["id"])` | Composed workflow: delta_diff → partition_check → watermark → schema_diff |
| Start any implementation task | `anchor("task", goal=..., mode="implementation")` | Pass the runtime readiness gate and resolve or bound material gaps proportionally |
| Make a small single-file fix | `anchor("task", "description", goal="...", mode="implementation")` | Use bounded context and focused verification; do not manufacture architecture ceremony |
| Plan a feature as a spec | `anchor("task", goal=..., mode="spec_creation")` then `anchor("spec", "persist", result)` | Persists plan to `specs/FEATURE/SPEC.md` |
| Validate a spec is still fresh | `anchor("spec", "validate", "FEATURE")` | Checks files, imports, dependencies |
| Execute a spec mechanically | `anchor("spec", "execute", "FEATURE")` | Validates first, then returns phase-by-phase plan |
| Review a spec before execution | `anchor("spec", "review", "FEATURE")` | Audits completeness, standards, test coverage (8 checks incl. skill cross-ref) |
| Register a skill as loaded | `anchor("skill_loaded", "skill-name")` | Required before each non-exempt substantive action — RuntimeError if skipped |
| Edit any code file | `anchor("map")` | Understand structure before changing it |
| Use framework functions | `anchor("lookup", "what you need")` | Prevents wrong signatures — framework has 162+ functions |
| Query unfamiliar table | `anchor("profile_table", df, subject="table")` | Shape, nulls, cardinality, grain, freshness in one call |
| Assess data quality deeply | `anchor("profile_table", df)` → `anchor("microscope")` → `anchor("case_file")` | Full investigation chain; load `skills/data-onboarding/SKILL.md` only for new-source onboarding |
| Compare two tables | `anchor("diff")` → check `value_changed` per column → `anchor("coerce_check")` on suspicious columns | diff tells WHAT changed, coerce_check tells WHY |
| Join two tables | `anchor("validate", left_df, rules=[...])` + `anchor("profile_table", right_df)` | Check key overlap, nulls, fanout risk before join |
| Write/persist data | `anchor("quality", df, subject="table", keys=[...])` | Catches duplicate keys, nulls, anomalies |
| Debug an error | `anchor("trace", "error text")` | Structured root cause extraction |
| Use unfamiliar function | `anchor("lookup", "function_name")` | Correct import path + signature |
| Modify file structure | `anchor("impact", target="file.py")` | AST-aware dependency analysis |
| Validate business rules | `anchor("validate", df, rules=[...])` | Semantic checks quality_gate doesn't cover |
| Clean/transform raw data | `anchor("transform", profile_or_ctx)` | Auto-detects profiler output; generates reviewable plan |
| Execute transform plan | `anchor("apply_transform", df, plan_ctx)` | Applies transforms with checkpoint/rollback — no exec() |
| Close session learning | Capture supported reusable Observations, or assess `nothing_reusable_learned` | Avoids fabricated learning |

## Quick Reference — Full Tool Table

| Action | Call |
|---|---|
| Map codebase | `anchor("map")` or `anchor("map", focus_file="path")` |
| Find framework function | `anchor("lookup", "description or name")` |
| Explore table | `anchor("profile_table", df, subject="catalog.schema.table")` |
| Profile table deeply | `anchor("profile_table", df, subject="name", level="deep")` |
| Full structural profiler | `anchor("profile_table", df, subject="catalog.schema.table")` |
| Column deep-dive | `anchor("microscope", df, "column_name", output_format="dict")` |
| Row investigation | `anchor("case_file", df, column="col", filter="nulls\|outliers\|top:N\|where:EXPR")` |
| Quality gate before write | `anchor("quality", df, subject="table", keys=["id"])` |
| Validate rules | `anchor("validate", df, rules=[{"type":"not_null","columns":["id"]}])` |
| Change impact | `anchor("impact", target="file.py")` |
| Error trace | `anchor("trace", "traceback text")` |
| Known error lookup | `anchor("known_error", "error text")` |
| Schema comparison | `anchor("schema_diff", old_df, new_df)` |
| Table diff (rows) | `anchor("diff", old_df, new_df, keys=["id"])` — includes null_to_value, value_to_null, value_changed per column |
| Pre-join validation | `anchor("validate", df, rules=[{"column": "id", "rule": "not_null"}, ...])` — check key nulls, duplicates, type compatibility |
| Classify value mismatches | `anchor("coerce_check", old_df, new_df, keys=["id"], columns=["col"])` — whitespace/case/unicode/numeric/date vs genuine |
| Table contract | `anchor("contract", df, subject="table", candidate_key_columns=["id"])` |
| Generate transform plan | `anchor("transform", profile_or_ctx, subject="table")` |
| Apply transform plan | `anchor("apply_transform", df, plan_ctx, checkpoint=True)` |
| Rollback transform step | `anchor("rollback", result, to="dedup")` or `anchor("rollback", result, to=3)` |
| Free Spark checkpoints | `anchor("unpersist", result)` |
| Find duplicates | `anchor("duplicate", df, ["id", "date"])` |
| Resolve imports | `anchor("import_resolve", symbol="ClassName")` |
| Convention check | `anchor("convention", action="new_function", function_name="...")` |
| Explicit bounded memory search | `anchor("memory", query="...")` when the accepted task context is insufficient |
| Full task plan | `anchor("task", "description", goal="...", mode="implementation")` |
| Preflight lint | `anchor("preflight", changed_files=[...])` |
| Test focus | `anchor("test", changed_files=[...])` |
| Run tests (pytest) | `anchor("test")` or `anchor("test", target="file.py", mark="fast")` |
| Session diff | `anchor("session_diff")` or `anchor("session_diff", stat=True)` |
| Safe edit (guardrailed) | `anchor("safe", target=file, action=..., function=...)` — auto-chains: known_bad → semantic_edit → touched → preflight → test_focus |
| AST edit | `anchor("semantic", target=file, action="add_import", ...)` |
| Check obligations | `anchor("gate")` — no args needed, derives ALL evidence from session state |
| Save knowledge | `anchor("save", entry_type="discovery", content="...", tags=[...])` |
| Review task memory | inspect bounded `task_result["memory_context"]`; query further only when insufficient |
| Memory stats (explicit memory-governance tasks only) | `anchor("memory_stats")` |
| Known-bad guardrail | `anchor("known_bad", changed_files=[...])` |
| Register file change | `anchor("touched", "path/to/file.py")` or `anchor("touched", "new.py", created=True)` |
| Register skill loaded | `anchor("skill_loaded", "writing-tests")` — register a required direct native skill after reading its SKILL.md |
| Session file list | `anchor("session_files")` |
| Trace row lineage | `anchor("trace_row", output_df, keys=["id"], values={"id": 42}, upstream={"source": df1, "dim": df2})` — composed: explain_row → pre_join → case_file |
| Schema evolution | `anchor("evolve", df, target_schema=target_df, subject="orders")` or `anchor("evolve", df, coerce_ctx=coerce_check_result)` — composed: schema_diff → schema_migrate → coerce_fix → validate |
| Reconcile table versions | `anchor("reconcile", table="catalog.schema.table", keys=["id"])` or `anchor("reconcile", old_df, new_df, keys=["id"])` — composed: delta_diff → partition_check → watermark → schema_diff |
| Anti-pattern config | `anchor("config")` — view/edit suppress settings (persists to `.anchor_config.json`) |
| Assess session learning | Real Observation IDs or `nothing_reusable_learned`; follow the global learning firewall |
| Handoff to next session | `anchor("snapshot", mode="handoff", summary="task", state="in_progress", decisions=[...])` |
| Session snapshot | `anchor("snapshot", decisions=[...], next_steps=[...])` |
| Session status | `anchor("status")` — zero-param read-only health dashboard (current-process session/task continuity, files, obligations, risk, file history) |
| Memory-governance tag audit | `anchor("memory_tags", tags=["protective"])` — only for an explicitly authorized bounded audit |
| Checkpoint | `anchor("checkpoint", label="feature", learning_assessment={"outcome": "nothing_reusable_learned"})` or capture and assess real observations |
| New session template | `anchor("new_session", name="feature_name", features=3, inline=False)` — generates a pre-structured notebook; default inline mode creates no file |

`status.runtime.task_context_present` reports only whether this process currently holds an
accepted task profile; a remembered project or task-window ID is not source authority. For drift
after a bounded Databricks task baseline, run `known_bad` for Python paths, then acknowledge each
intended path with `touched`; unrelated drift remains blocked until acknowledged.

## Valid entry_types for anchor("save")

`gotcha`, `decision`, `pattern`, `convention`, `failure_pattern`, `discovery`, `tool_call`, `preference`


## Learning closure

Use `learning capture/assess` for closure. Historical lifecycle markers with an exact task owner
are migrated to structured obligations during bootstrap; unowned markers are preserved for
forensics but cannot grant or block authority. The content-quality and non-authority firewall is
stated in the global operating contract.

## Workflow Loops

| Trigger | Sequence |
|---|---|
| Modify code | plan → map → safe(apply=True) → checkpoint | *(safe auto-chains: known_bad → edit → touched → preflight → test_focus)* |
| Build feature | plan → map → convention → implement → touched → test → checkpoint |
| Debug error | plan → trace → map → fix → test → gate |
| Compare / reconcile tables | plan → pre_join (if joining) → diff → (if value_changed > 0) coerce_check → fix coercion → diff again |
| Trace row lineage | `anchor("trace_row", output_df, keys=[...], values={...}, upstream={...})` — auto-chains: explain_row → pre_join (if multiple upstreams) → case_file (problematic upstreams) |
| Schema evolution | `anchor("evolve", df, target_schema=target_df, subject="name")` — auto-chains: schema_diff → schema_migrate → coerce_fix → validate |
| Reconcile table/version changes | `anchor("reconcile", table="...", keys=[...])` — auto-chains: delta_diff (or diff) → partition_check → watermark → schema_diff |
| Onboard new source | Load `skills/data-onboarding/SKILL.md`, then use its source-format references as needed |
| End session | close applicable gate, assess genuine learning, snapshot only resumable work |
| Orient mid-session | status | *(zero-parameter, <100ms, read-only)* |

**Tool chaining**: Every tool now emits `suggested_next_actions` with explicit `anchor()` references.
After each tool completes, read its suggestions to know the natural next step:
- `anchor("task")` → suggests `anchor("map")`, `anchor("lookup")`, `anchor("convention")` based on mode
- `anchor("map")` → suggests `anchor("known_bad")`, `anchor("convention")`, `anchor("impact")`, `anchor("lookup")`
- `anchor("trace")` → suggests `anchor("known_error")`, `anchor("map")`, then fix→touched→preflight→test→gate
- `anchor("quality")` → suggests `anchor("diff")`, `anchor("validate")`, `anchor("profile_table")`, `anchor("touched")`
- `anchor("validate")` → suggests `anchor("quality")`, `anchor("profile_table")`, `anchor("touched")`→gate
- `anchor("gate")` → creates assessment debt; close it truthfully before the next task
- `anchor("checkpoint")` → suggests next feature or fix guidance on failure
- `anchor("status")` → suggests next obligation to fulfill (MUST/SHOULD)

**Between-feature checkpoint** (STOP and verify after completing each discrete feature):

**Preferred (one command):**
```python
anchor("checkpoint", label="feature_name",
   learning_assessment={"outcome": "nothing_reusable_learned"})
# Options: skip_test=True (doc-only), test_target="tests/specific.py" (focused)
```

**Manual fallback (if checkpoint unavailable):**
```
✓ Did I orient?     → inspect structured bootstrap orientation
✓ Did I review memory? → acknowledge accepted task memory_context before source edits
✓ Did I plan?       → anchor("task") before first edit, with context proportional to the work
✓ Did I touch?      → anchor("touched", "path") after each file edit
✓ Did I preflight?  → anchor("preflight", changed_files=[...]) before moving on
✓ Did I test?       → anchor("test") confirms coverage
✓ Did I gate?       → anchor("gate") before next feature — no kwargs needed
```
If any answer is NO, go back and do it before starting the next feature.
Do NOT batch these to the end of a multi-feature session — they catch errors
between features that compound if left unchecked.

**Gate call pattern** (end of every code-modifying workflow):
```python
# Gate derives ALL evidence from session state — just call with no args
anchor("gate")
# Gate auto-detects: files_changed, files_created, actions_taken from session registry
# Do NOT pass actions_taken, files_changed, files_created, obligations_paid, or skip_timing_verification
```

**Gate hard blocks (all RuntimeError):**
- Tests must pass for .py changes — RuntimeError if tests haven't run or last test failed
- Test target cross-reference — RuntimeError if test target doesn't cover changed .py files
- Filesystem drift safety — clean unregistered changes are auto-registered; known-bad Python drift or policy-forbidden documentation paths block. Timestamp-only changes whose bytes match the SHA-256 baseline are reported, not registered; changes that cannot be content-confirmed still register
- Mode mismatch — RuntimeError if readonly mode (e.g., "analysis") but files were modified
- Ungated edit limit — max 12 file edits before gate/checkpoint; the 13th blocks
- known_bad REQUIRED before .py edits — RuntimeError if skipped
- Spec REQUIRED only when accepted task policy says so — exact linked Spec must be persisted
- Direct skills REQUIRED by accepted task intent/policy — RuntimeError if not registered via `anchor("skill_loaded")`
- Required Spec review rating must be ≥ good — RuntimeError if not reviewed

## Static Anti-Pattern Scanner (v0.5.0)

`anchor("safe")` now runs a **static anti-pattern scan** on proposed code changes post-dry-run.
25 rules across 11 categories detect common pitfalls before code is applied.

### Categories

| Category | Example patterns |
|---|---|
| performance | `.collect()`, `.toPandas()`, `.rdd`, row-at-a-time UDF, `.count()` for emptiness |
| correctness | `CAST()` without `TRY_CAST`, bare `except:`, mutable default args |
| migration | `/dbfs/`, `/mnt/` paths |
| reliability | `time.sleep()` in production, `.cache()` without unpersist |
| security | hardcoded credentials, string-concatenated SQL |
| portability | `display()` in modules |
| compatibility | `SparkContext`, `.rdd` (Spark Connect incompatible) |
| data_safety | unconditional `mode('overwrite')`, cross joins |
| maintainability | `SELECT *`, `import *`, TODO/FIXME, global state mutation |
| observability | `print()` in production (use logging) |

### Suppress Configuration

Configure via `anchor("config")` or `.anchor_config.json` at project root:

```python
# View current settings
anchor("config")

# Suppress entire category
anchor("config", suppress_category="maintainability")

# Suppress specific rule
anchor("config", suppress_id="todo_fixme_hack")

# File-level override (tests get relaxed rules)
anchor("config", file_override="tests/**", suppress_categories=["performance"])

# Remove suppression
anchor("config", unsuppress_category="maintainability")
anchor("config", unsuppress_id="todo_fixme_hack")
anchor("config", remove_override="tests/**")
```

### Config file structure (`.anchor_config.json`)

```json
{
  "anti_patterns": {
    "suppress_categories": ["maintainability"],
    "suppress_ids": ["print_instead_of_log"],
    "file_overrides": {
      "tests/**": {"suppress_categories": ["performance", "portability"]},
      "scripts/*": {"suppress_ids": ["todo_fixme_hack"]}
    }
  }
}
```

**Precedence:** Explicit kwargs > file_overrides (glob match) > project-level config.
`None` = use config defaults. `[]` = explicitly suppress nothing (overrides config).

### How it integrates with anchor("safe")

1. **Pre-edit** — `known_bad` checks memory DB for prior failure matches (file + action)
2. **Post-dry-run** — `known_bad` re-runs with `proposed_diff` for static pattern scanning
3. Static matches → `status: "warn"` (never block), surfaced in findings + risks
4. New metrics in return dict: `static_patterns_matched` (int), `content_guardrail` (sub-result)

## Session Timing & Context (v0.4.0)

Every `anchor()` call is automatically timed. Session metadata is captured at boot.

### What's captured automatically:
- **Timing**: Wall-clock milliseconds per action (via `time.perf_counter()`)
- **Session context**: DBR version, cluster name, spark version, notebook path

### Accessing session data:
```python
session = anchor("session_files", output_format="dict")

# Timing
session["timings"]        # [{action, elapsed_ms, error}, ...]
session["total_time_ms"]  # cumulative wall-clock
session["total_actions"]  # count of anchor() calls this session

# Environment
session["session_context"]  # {dbr_version, spark_version, cluster_name, notebook_path, cluster_id}
```

### AST cache integration:
`anchor("touched", "path")` now automatically calls `ast_cache_invalidate(path)`.
This means subsequent calls to `anchor("map")`, `anchor("impact")`, or `anchor("preflight")` will
re-parse the edited file instead of using stale cached AST data.

## Delta Table Metadata (v0.4.0)

`anchor("profile_table", df, subject="catalog.schema.table")` now fetches Delta metadata automatically
when the subject looks like a qualified table name (contains `.`) and Spark is available.

### What's captured:
- **DESCRIBE DETAIL**: num_files, size_bytes, partitioning, clustering, location, created_at, last_modified
- **DESCRIBE HISTORY (LIMIT 5)**: Recent operations with metrics (rowsInserted, rowsUpdated, rowsDeleted)

### Freshness enrichment:
When column-based freshness detection fails (no temporal columns), the tool falls back to
Delta log's `last_modified` timestamp — zero data scanning required.

### Output:
```python
ctx = anchor("profile_table", df, subject="catalog.schema.table", output_format="dict")
ctx["delta_metadata"]  # {format, num_files, size_bytes, partitioning, clustering, recent_operations, ...}
ctx["freshness"]       # may have source="delta_metadata" when column detection failed
```

For Pandas DataFrames or subjects without `.` in the name, `delta_metadata` is `None`.

## Task Planner Mode-Aware Suggestions (v0.4.0)

`anchor("task")` now emits mode-specific `anchor()` action references in its `suggested_next_actions`.
Instead of generic advice, each mode tells you exactly which tools to run:

| Mode | Key suggestions |
|---|---|
| `planning` | bounded `task_result["memory_context"]`, then `anchor("map")` as needed |
| `implementation` | `anchor("map")`, `anchor("lookup")`, `anchor("convention")`, `anchor("touched")`, `anchor("preflight")`, `anchor("test")`, `anchor("gate")` |
| `testing` | `anchor("profile_table")`, `anchor("validate")`, `anchor("gate")` |
| `debugging` | `anchor("trace")`, `anchor("known_error")`, `anchor("map")`, `anchor("touched")`→`anchor("gate")` |
| `review` | `anchor("map")`, `anchor("consistency")`, `anchor("impact")` |

## Enforcement Mechanisms (v0.4.1)

Three layers ensure preflight and known_bad compliance:

### Layer 1: Auto-preflight on touched (instant feedback)
`anchor("touched", "file.py")` now runs `compile()` on .py files immediately.
Returns `syntax_check: "passed"` or `"FAILED"` with error details:
```python
result = anchor("touched", "src/my_module.py")
# {'registered': '...', 'syntax_check': 'passed', ...}

result = anchor("touched", "src/broken.py")
# {'registered': '...', 'syntax_check': 'FAILED', 'syntax_error': "Line 5: invalid syntax"}
```
This catches typos instantly — no need to wait for gate.

### Layer 2: Gate obligation enforcement (blocks delivery)
`anchor("gate")` derives ALL evidence from session state. It auto-detects files changed,
files created, actions taken, and obligations paid from `_SESSION_TIMINGS`. Gate strips
any caller-supplied kwargs and rebuilds evidence from scratch. Do NOT pass `actions_taken`,
`files_changed`, `files_created`, `obligations_paid`, or `skip_timing_verification`.

`known_bad` is REQUIRED (RuntimeError) before .py edits — not optional.

### Layer 2b: Gate hard blocks (all RuntimeError)
- Tests must pass for .py changes
- Test target must cover changed .py files (cross-reference check)
- Filesystem drift reconciliation (clean drift auto-registers; unsafe known-bad/policy cases block)
- Mode mismatch (readonly mode but files were modified)
- Ungated edit limit: 12 file edits max without a successful gate/checkpoint

### Post-gate learning assessment
When gate PASSES with `files_changed > 0`, truthful learning assessment is required before
the next gate. Structured learning is a two-step route: capture genuine observation content
with `anchor("learning", "capture", ...)`, then assess the returned item IDs with
`outcome="observations_recorded"`. If no bounded reusable observation exists, assess
`nothing_reusable_learned` without IDs. `assess` never accepts observation content. Do not
fabricate content.

Apply the authority boundary before retaining a finding. Cross-project lessons belong in
learning, project-specific execution results and environmental deviations belong in managed
evidence artifacts, and reproducible source defects belong in a Problem Record or authorized
Work Item. Memory is not a replacement for project authority. After any managed-artifact
write, re-read the exact path or record in the active process before claiming persistence;
conversation history is not durable evidence of the write.

### Auto-tag enrichment (v0.6.2)
Compliance entries are automatically tagged for queryability:
- `file:<relative_path>` — one tag per changed file (query: "what happened when I touched X?")
- `task:implementation|quick-fix|testing|docs-only` — inferred from session actions
- `quality:perfect|poor` — score-based quality flag
- `had-errors`, `long-session`, `quick-session` — contextual flags

Use `anchor("audit_history")` for compliance trends. Deep inspection of compatibility-era
semantic rows requires an explicitly authorized memory-governance audit.

### Behavioral auto-tags (v0.6.3)
- **`recurring`** — Historical lifecycle status retained for snapshot compatibility.
  It is recurrence evidence only and grants no priority or lifecycle disposition.
- **`protective`** — Applied when `known_bad` matches a memory entry (the entry prevented an error).
  It is application evidence only and grants no priority or lifecycle disposition.
- **`time-sink`** — Applied when session spends >5min per feature (total_time_ms / max(1, checkpoints)).
  Identifies tasks that consistently run long — useful for workload estimation.

### Signal interpretation
Recurrence, application, exposure, and attention remain evidence or bookkeeping. Only the
explicit human-attested lifecycle may dispose a candidate; follow the global learning firewall.

### Extended checks (v0.6.2) — scoring now 0-15
In addition to original 10 compliance checks:
- **Error ratio** (>30% = thrashing, indicates wrong approach)
- **Retry loops** (same action 3+ consecutive = stuck, should pivot)
- **Tool diversity** (<3 unique actions with >2 files = editing without verifying)
- **Session duration** (>300s without orientation = drift risk)
- **First-edit latency** (edit before read/plan = cowboy coding)

### Layer 3: Hard rules (agent instruction enforcement)
Rules #11 and #12 in `.assistant_instructions.md`:
- **#11**: NEVER skip `anchor("preflight")` after editing .py files — gate will FAIL
- **#12**: ALWAYS run `anchor("touched", "path")` immediately after every file edit
- **#13**: NEVER claim `obligations_paid` without actually running the tool — gate verifies timing proof

### Layer 4: Research session enforcement
8+ `anchor()` calls without `anchor("task")` raises RuntimeError. Warning starts at 3+.

### Layer 5: Prior session learning debt
If a previous session ended with assessment debt, `anchor("task")` is blocked until real
Observation IDs or `nothing_reusable_learned` clear it. Bootstrap migrates an exact-owner
historical marker into this same structured obligation path.

### Layer 6: Per-feature planning reset
After a successful gate/checkpoint, a fresh `anchor("task")` is required for the next feature.
All planning-gated tools (safe, semantic, gate, preflight, checkpoint, touched, save,
handoff, apply_transform, reject, archive, import_md) raise RuntimeError without
an active planning gate.

### Layer 7: Spec requirement gate
A persisted Spec is required when the accepted task's current policy disposition is
`required` or formal Spec creation is explicit. Generic implementation and planning do
not alone imply a Spec.

Sequence: `anchor("task")` → `anchor("spec", "persist", result)` → then file edits are unblocked.

### Layer 8: Skill-load gate
The accepted TaskProfile/context and Spec policy disposition feed one requirements
resolver. All resulting direct skills must be loaded via
`anchor("skill_loaded", "name")` before each non-exempt substantive action proceeds.
RuntimeError if any required direct skill is missing.

| Mode | Required skills |
|---|---|
| `implementation`, `migration`, `planning`, `greenfield` | `writing-specs` only for required Spec policy or explicit formal Spec intent |
| `spec_creation` | `writing-specs` |
| `testing` | `writing-tests` only for explicit test authoring, repair, or strategy |
| `debugging` | `debugging` |
| `review` | `code-comprehension` when material; `cross-functional-pr` only for explicit PR intent |
| `analysis` | `code-comprehension` when material |
| data mutation | `data-operations`; compose with explicit onboarding or reconciliation owners |

Workflow: `anchor("skill_loaded", "name")` returns the complete resolved SKILL.md and registers
it → repeat for each required skill → apply the task-specific constraints. Preview-only
discovery does not satisfy the gate; registration proves delivery, not comprehension.

### Layer 9: Spec review gate
When accepted task policy requires a formal Spec, the exact linked Spec must be
persisted and `anchor("spec", "review")` must return rating ≥ "good" before
consequential effects proceed.

Review now includes **Check 8: standards_cross_ref** — verifies the spec references all
required skill files for its mode. Missing skill references fail the review.

## Transform Pipeline

### Full workflow (zero-friction)
```python
profile_ctx = anchor("profile_table", df, subject="bronze.invoices")
plan_ctx = anchor("transform", profile_ctx, subject="bronze.invoices")  # auto-detects profiler output
result = anchor("apply_transform", df, plan_ctx)
cleaned_df = result["df"]
```

### Key parameters

| Function | Parameter | Default | Effect |
|---|---|---|---|
| `transform_plan_context` | `include_cast` | `True` | Generate type-cast steps |
| | `include_dedup` | `True` | Generate deduplication step |
| | `include_drop_constant` | `False` | Drop all-null/constant columns |
| | `custom_overrides` | `None` | `{"col": "skip"}` excludes column from all steps |
| `apply_transform_context` | `checkpoint` | `True` | Store df state before each step for rollback |
| | `steps` | `None` | `[1, 3]` — execute only specific steps |
| | `dry_run` | `False` | Validate without mutating |
| | `min_confidence` | `0.0` | Skip steps below threshold |
| | `spark_persist` | `"cache"` | Spark checkpoint mode: `none`, `cache`, `local_checkpoint` |
| | `auto_unpersist` | `False` | Auto-release Spark checkpoints after execution (fire-and-forget) |
| | `max_checkpoints` | `None` | Limit retained checkpoints; oldest evicted (FIFO) when exceeded |

### Rollback
```python
result = anchor("apply_transform", df, plan_ctx)

# Via dispatcher
before_dedup = anchor("rollback", result, to="dedup")     # by action name
before_step3 = anchor("rollback", result, to=3)           # by step order
original     = anchor("rollback", result, to="start")     # full rollback

# Or direct import
from odibi_anchor.tables import rollback
before_dedup = rollback(result, to="dedup")
```

### Spark checkpoints
```python
# Default: cache() + count() materializes checkpoint
result = anchor("apply_transform", spark_df, plan_ctx, spark_persist="cache")

# Truncates lineage (best for long pipelines with many steps)
result = anchor("apply_transform", spark_df, plan_ctx, spark_persist="local_checkpoint")

# No materialization (lazy — recomputes on rollback)
result = anchor("apply_transform", spark_df, plan_ctx, spark_persist="none")

# Free memory when rollback is no longer needed
anchor("unpersist", result)  # releases all cached checkpoints

# Or auto-release immediately (fire-and-forget — no rollback needed)
result = anchor("apply_transform", spark_df, plan_ctx, auto_unpersist=True)
# result["df"] is ready, checkpoints already freed

# Limit checkpoint memory — keep only last 3 (oldest evicted automatically)
result = anchor("apply_transform", spark_df, plan_ctx, max_checkpoints=3)
# result["checkpoints_evicted"] lists evicted step orders
# rollback still works for retained steps; KeyError for evicted ones
```

Valid action names: `standardize_columns`, `null_cleanup`, `cast`, `boolean_cast`, `date_parse`, `drop_constant`, `dedup`.


## Architecture: Session State Singleton (v0.5.1)

`src/odibi_anchor/_utils/_session_state.py` is the shared singleton for ALL mutable session state.

### Problem (historical)
The old `exec(open('agent_init.py').read())` pattern created a namespace split: mutable state in notebook
globals was invisible to `import`-based modules. This is resolved by the import-based bootstrap
(`from odibi_anchor.bootstrap import init`).

### Solution
Session state lives in a proper package module (`_session_state.py`). The import-based bootstrap
and all other modules resolve to the **same `sys.modules` entry**. The mutable objects
(`_SESSION_FILES_CHANGED`, `_SESSION_FILES_CREATED`, `_SESSION_TIMINGS`, `_SESSION_DIFF_BASELINES`)
are truly shared.

### Key exports:
```python
from odibi_anchor._utils._session_state import (
    _SESSION_FILES_CHANGED,   # set[str] — files modified this session
    _SESSION_FILES_CREATED,   # set[str] — files created this session
    _SESSION_TIMINGS,         # list[dict] — per-action timing records
    _SESSION_DIFF_BASELINES,  # dict[str,str] — pre-edit file content for diff
    touched,                  # register file change + syntax check + baseline capture
    get_diff,                 # compute unified diff against baselines
    get_state,                # full session state snapshot
    record_timing,            # record action timing
)
```

### How `touched()` works:
1. Validates non-empty path (raises `ValueError` otherwise)
2. **Snapshots file content** into `_SESSION_DIFF_BASELINES` (BEFORE registering change)
3. Adds path to `_SESSION_FILES_CHANGED` (and `_SESSION_FILES_CREATED` if `created=True`)
4. Invalidates AST cache via `ast_cache_invalidate(path)`
5. Runs `compile()` syntax check on `.py` files → returns `syntax_check: "passed"` or `"FAILED"`

### Safe edit chain (updated):
```
anchor("safe") → known_bad → semantic_edit → _session_state.touched() → preflight → test_focus
```
`touched()` is called from `_session_state` (shared singleton), NOT a per-module copy.

## Memory Evidence Lifecycle

Legacy `sessions_seen` and `use_count` remain readable history but do not rank,
promote, or retain entries. Immutable application/evaluation evidence informs retrieval ranking;
it does not grant backlog, scope, permission, policy, implementation, or promotion authority.
Typed verifiers and governed owner activation/confirmation are the available promotion lanes;
no direct confirmation action exists.

### How it works:
1. **Candidate fetch**: reads the complete eligible active-project corpus before bounded ranking.
2. **Selection**: task acceptance records only final returned IDs in immutable lifecycle tables.
3. **Evidence**: application and evidence-backed evaluation are separate events.
4. **Correction**: excludes an entry from normal retrieval and atomically withdraws any prior
   activation/confirmation authority; owner reactivation is a distinct governed event.
5. **Progression**: successful gates add a fair bounded project-local typed-verifier sweep so
   eligible structured-learning memories do not depend only on retrieval selection.

No gate-wide or exposure-based bulk confirmation occurs.

## Environment

- **Compute**: DBR 17.3 LTS, USER_ISOLATION
- **FRAMEWORK_ROOT**: Optional reusable project/team library path. Pass it explicitly to `anchor("lookup")`; Odibi Anchor does not require a specific framework.
- **Architecture**: Medallion (bronze=string, silver=typed, gold=aggregated)
- **Memory**: SQLite + FTS5 at `.agent_memory.db` (portable single-file, 344 entries)
  - Exposure, use, evaluation, and counters never promote. Authority requires a supported
    typed verifier or separate governed owner-presence activation and confirmation requests.
    Task use remains recorded through disposition/application/evaluation.
  - Session registry: `anchor("touched")` tracks file changes, auto-feeds into `anchor("gate")`
  - `anchor("touched")` also auto-invalidates AST cache for the edited file
- **Session context**: Captured at boot — DBR version, Spark version, cluster name, notebook path
- **Timing**: Every `anchor()` call timed automatically; accessible via `anchor("session_files")`

- **Structured learning**: `anchor("learning", "close|capture|assess|safe_stop|list|show|insights|triage|export|backup", ...)`.
  Capture, gate, or closure assessment creates the task's local SQLite obligation as needed,
  so observations can be recorded when encountered. Assessment uses real Observation IDs or
  `nothing_reusable_learned`. State is local—no cloud replication.

## Agent-first workflows

Fill everything Anchor asks for and follow `next_operation`; the owner is needed only to
approve a plan, approve a delivery, decide pending lessons, or resolve a real blocker.

- Choose `preset` with `anchor("help", "preset")` instead of supplying `mode` or `work_type`. Check `preset_contract`, `mode_contract`, workflow status and `launch_requirements` before acting. Use `investigate` to draft, `change` for planned source (including repository docs) or managed artifacts (`execution_mode="artifact_only"`), `data_change` for bounded data, and `problem_solving` for full rigor. Bind implementation to the exact workflow. A data plan needs before/after evidence and rollback; it does not authorize arbitrary SQL or qualify data writes.
- `quick_change` creates its own workflow for low-risk direct work on a clean local Git branch. Provide exact relative `files` (no directories or links) and nonempty `checks` with `id`, `expected` and `method` (`pytest` with `test_targets` or `command` with `argv`). Omit `workflow_id` and `repository_scope`. Check `planned` and returned `known_bad` before edits. Register external edits with `touched`. Restore scope safely or replan at high risk with owner approval; never silently broaden it.
- Criteria: `pytest` (test targets), `command` (the plan's `argv`, run without a shell in the
  target root; measured by `anchor("test", workflow_criterion=id)` with no target), `review`
  (satisfied by the workflow review; an open finding fails it) and `artifact_sha256`. Never
  write a test file only to satisfy a workflow; use a `command` or `review` criterion.
- Environments: a criterion's `environment` names a portfolio entry
  `projects.<id>.test_environments.<host>.<name>` (`local`, `wsl` or `runtime`); evidence
  records which one ran.
- Rigor: `direct` 1 plan review, `compact` 2 with distinct angles, `full` 4 with distinct angles
  including `adversarial` and an independent delivery review.
- Planning records: a `planning` task needs no workflow; it writes only planning records. Write the Problem Record, `spec create`/`update` with `content`, and one
  work item per pull request with `depends_on`. Reviewers' verdicts go on the item with
  `work_item review` (bound to its fingerprint); `work_item next` gives the ready items;
  `work_item request_plan_approval` asks the owner for a high-risk plan once reviews satisfy the rigor.
- Workflow approval: a configured remote request may post to Slack. For `pending`, use the returned check, never duplicate the request. For `approval_required`, only a trusted host can attest an observed owner reply. Plain clients cannot submit copied challenge text. Leave the decision outstanding without a trusted channel. Stop on refusal, expiry or mismatch; never switch channels or replay a reply. After approval refresh status and follow `next_operation` within authority.
- Lessons: `gate` and `learning assess` results carry `pending_owner_decisions`. List them in the
  report with their options; record the owner's decisions with the copy-ready operations.

## Fresh workflow authority and legacy recovery

Fresh source-capable tasks require an explicitly bound managed project, an explicit
`trust_domain`, and a `workflow_id` (created inline for `quick_change`). This includes profiles permitting both source
and data writes. Substantive `artifact_only` tasks require the same authority.
The lightweight artifact path requires `risk="low"`, `rigor="direct"`, and no
material/critical assurance escalation (T2/T3). It is for genuinely bounded trivial
work, not a way to relabel substantive work. Standalone `init(root=...)` remains available for investigation,
but is not sufficient authority for new source work. Neither project nor trust
identity is inferred from a directory name, login, previous selection, or mode.

Bind the existing authorized project through the managed launcher, declare its trust
domain on the task (or through the configured `ANCHOR_TRUST_DOMAIN`), and create a
bounded workflow plan in a read-only investigation task using `anchor("workflow", "create", ...)`.
The governance event does not grant artifact or source edit permission. Close the
inquiry's applicable task obligations before accepting the producer task.
Use `anchor("help", "workflow")` for the plan schema. Before `create`, run
`anchor("workflow", "check_plan", plan=...)` and fix every listed problem; `create` and
`replan` refuse a plan that is not ready for acceptance and store nothing. Bind the returned workflow ID
on a fresh source or substantive artifact task, then accept the plan before editing. Creating a missing
project still requires separate owner approval. This migration does not authorize
plain non-Git source edits or any external delivery action.

Only high-risk workflow plans require a linked, reviewed work item and its current owner `request_plan_approval` record before `accept_plan`. Low and medium risk do not wait for workflow plan approval, even if linked. Other authority requirements still apply. Source workflow creation copies the planning task's
`work_item` into `plan.work_item`; an explicitly supplied link must agree. A producer's
task link also counts (including older workflows). Replans retain the link; a different
item or execution mode needs a separate workflow. Lower-risk workflows with no declared
item remain supported; Anchor does not infer a link from agent prose.

High-risk admission retains the existing approval ID, work-item fingerprint/dependencies, approved
plan hash, specification digest and original assurance. It creates no second approval.
Source writes, candidate collection, measurement, review, qualification and delivery
preparation recheck it. Changed material/dependencies/spec bytes, a blocking review, or
insufficient approval rigor refuse progress. A replacement approval is not silently
substituted: preserve the work, refresh the item's reviews and owner approval, replan,
close the old task where its binding changed, bind a fresh producer at a clean authorized
boundary, and accept again. Exact retries are historical receipts, not fresh checks.
Approvals recorded before specification digests were retained need renewed approval with
`spec=...` when the item links a specification. Closing an unchanged item as completed
does not invalidate an already-admitted approval; cancellation does.

The work-item approval is approval of that exact managed plan/item, not owner approval
of every later workflow packet. Semantic agreement of workflow scope/criteria with the
approved item/spec remains a review responsibility. `check_plan` checks structural
readiness only; it neither contacts the owner nor certifies current approval.

Artifact workflow creation records the exact planned `artifact_paths` as absent
or existing regular files (digest, size and modification metadata). Acceptance
compares that retained pre-plan observation before admitting implementation.
Draft output registration, changed/deleted/restored output bytes, links and stale
baselines block; unrelated planning notes remain governed ancillary artifacts.
Replaying creation never refreshes a baseline. Historical drafts/candidates that
lack admission evidence cannot be qualified by observing their current bytes.
Preserve them and recover at a safe boundary; do not rewrite immutable history.
These are bounded filesystem observations, not locks or an OS sandbox.

A `data_change` plan declares `data_paths`: target-root-relative outputs, each a
regular file or a Delta table directory, and `destination={"kind": "data_outputs"}`.
Optional `source_paths` add report or source files. `check_plan`, `create` and
`accept_plan` refuse a data plan without them. `accept_plan` records each output's
before-write state (file digest, latest `_delta_log` commit version and digest, or
absent); `implemented` records the written state, which must exist. The candidate
holds both, so the before version is the rollback point. It identifies Delta tables
by commit, not by reading rows; measure row counts and quality with criteria.
`verify_delivery` re-reads the outputs in place.

On takeover before a candidate, `replan` refuses changed artifact outputs left under a
prior admission unless the caller explicitly adopts the exact observation. Inspect the
refusal's `context.adoption`, then retry the returned operation with
`artifact_adoption_sha256`. Its digest binds prior admission/baseline, new task, new plan
and exact output observations; any intervening change requires a new observation.
The event retains this adoption and reason, without deleting bytes or claiming that the
new producer authored them. Adoption grants no passing evidence: all candidate checks,
review, gate and delivery approval are still owed.

Pytest criterion targets are relative repository paths/node IDs, never external paths
or pytest options, and must resolve inside the target root at execution. Measurements
retain exact candidate/plan and interpreter/environment identity, with before/after
checks. This is not host-attested execution: arbitrary test/command code can consult
external resources, imports, plugins or services; a zero exit code proves only the
planned invocation's observed exit. Review findings remain judgment, not proof of reviewer identity.

Producer sequence: implement and register paths, applicable focused checks and ordinary review,
then commit local Git changes with authority and run `workflow implemented` with current generation/new request ID before gate or learning.
Measure every criterion: pytest uses exact `workflow_criterion` and planned targets; command
uses `test(workflow_criterion=...)` without a target; hashes use `workflow check_artifact`.
Check the effective `review_minimum` before editing. Defaults: low/medium `separate_session_declared` (close producer, then a different session with an accepted `investigate` task bound by `workflow_id` to this candidate); high `separate_session_enforced` (trusted host reviewer assignment, not another process). High risk or full rigor always requires at least declared separation. `same_session` counts only when policy permits. A configured `human` minimum cannot be met by ordinary agent review. If unavailable, leave qualification pending. Required host exact-tree review still precedes producer gate and cannot replace workflow review.

Record workflow `review` with `verdict` (approve/reject), unique relative `files_read` including a changed file, `criteria` covering every `criterion_id` exactly once with `checked`, `result` (pass/fail) and `reasoning`, and `findings` (summary, status open/resolved, reasoning). Any open finding or failed criterion prevents approval. Even a satisfied review below minimum cannot qualify. Repeat affected checks and review on a changed candidate.

After producer closure and sufficient review, `qualify`. For qualified `local_git_ref`, verify the authorized local branch/tag via `verify_delivery` without delivery approval. This never authorizes a push. For outward delivery obtain separate owner approval for the exact candidate and destination, perform only the authorized operation, then verify destination readback. Only `delivery_verified` completes the workflow.

Observe as work proceeds, but do not capture/assess learning before candidate capture. Assess
genuine observation IDs as `observations_recorded`, or `nothing_reusable_learned`. If gate is
unavailable, assess then `learning safe_stop`; before candidate capture use direct `safe_stop`
instead. A stop never passes a gate. Gate retains evidence/learning, not destination authority.
Exact callable behavior may use machine-verifiable memory; cross-project lessons go in learning,
project runs in managed evidence, defects in Problems/Work Items. Reconcile statuses truthfully.

Returned operations use `{action, args: [positional...], kwargs: {...}}`. Preserve the
positional and named arguments, generations, request IDs and exact bindings through typed
or generic transports; use generic MCP for fields a host's typed schema cannot express.
Never strip a binding to make a typed call validate. `prepare` status `ready` is input-only
readiness (`admission_checked=false`), not evidence that the call will be admitted or run.
A missing async-test request handle leaves the original execution outcome unknown; reconcile
it with the owning host before considering a new run, rather than duplicating possibly live work.

Successful `task_rebind` diagnostics include `open_windows`, a compatibility-preserved total
across the entire runtime database (`open_windows_scope=runtime_database_all_routes`). It is
not the current actionable backlog. Do not rebind just to obtain counts. Matching uses the
current route and verified relocation evidence; a historical home path alone does not exclude
a restored task. No task closure or ownership rewrite is needed to correct this label.

Destination byte readback and reconciliation are separate proofs. Declare
`reconciliation={"requirements": [...]}` before creating or replanning a workflow.
`check_plan` checks the obligation shapes and criterion IDs. Only delivery
verification checks that the retained evidence satisfies those obligations.
Supported obligations are `{"id": "docs", "method": "qualification_criterion",
"criterion_id": "docs-check"}` (the exact retained, satisfied criterion for the
same candidate) and `{"id": "learning", "method": "producer_learning"}` (the
verified producer gate/learning closure). Use a criterion that actually proves
the named obligation; a passing unrelated test does not prove documentation or
ticket state. No ticket/decision service observer is implied. Unsupported methods
remain `unavailable`; missing criterion proof remains `unsatisfied`.

When no reconciliation is owed, declare `{"requirements": [], "reason": "<why
this bounded plan has no linked obligations>"}` explicitly. Missing historical
contracts are unavailable, never silently interpreted as an empty set. Matching
destination bytes may advance to `delivered` while reconciliation remains owed;
`completed` stays false and `delivery_verified` is blocked. The retained proof
binds workflow, plan, candidate, obligation contract and each exact evidence ref.
Resolve the obligation or recover/replan with explicit authority, never drop it
merely to obtain a green completion status.

Interrupted legacy source tasks retain exact `anchor("task_rebind")` recovery;
their original baseline and unphased history are not rewritten. A historical
handoff is not permission to create new unphased source authority. Read-only tasks
use a lightweight `read_only_unphased` projection with `completed=false` and
`delivery_verified=false`; reporting a checked answer creates no fictional
destination receipt. Task-window closure and verified workflow delivery differ.
Lightweight artifacts similarly report `lightweight_unphased`, `completed=false`
and `delivery_verified=false`. They retain normal review, gate and learning duties
where applicable. Use an explicit workflow even for small artifacts when verified
destination completion is required.

Workflow-bound accepted tasks use record format `odibi-anchor-accepted-task-v2`.
Unbound legacy tasks remain v1. The new reader preserves both valid contracts and
rejects mismatched format/binding pairs without rewriting immutable records.
v0.3.21 and older readers reject v2 rather than silently restoring write authority
without the workflow binding. Do not downgrade a runtime that owns open v2 tasks;
resume with a workflow-aware version. This is a reader compatibility boundary,
not filesystem sandboxing against arbitrary old binaries or direct tools.

Revising an implemented candidate after review does not need a replan when the plan
is unchanged. Close the producer with its review, gate and learning obligations; from
a clean worktree accept a fresh producer with the same `workflow_id` and risk, make the
revision, and run `workflow implemented`. It replaces the closed producer's candidate,
keeps the old one in history and in `superseded_candidates`, drops its measurements and
review, and still measures scope from the original plan admission. Remeasure every
criterion, close the new producer, obtain fresh separate review, then `qualify`. While the old
producer is open, rebind it and run `implemented` there instead.

Replanning invalidates the old accepted binding. Context and canonical handoff
remain readable with `binding_status="stale_plan"` and
`next_step="close_task_then_reenroll"`; they never upgrade the immutable task.
Close its existing obligations and bind a fresh task to the revised workflow at a
safe boundary. Dirty source still requires exact ownership recovery. An unknown
delivery outcome stays blocked when readback is missing, different or unavailable:
these observations do not prove the remote operation has terminated.

Plans may declare `required_children=[{"workflow_id": "wf_...", "plan_sha256": "sha256:..."}]`.
Dependencies must have the exact same project, roots and trust authority. Parent
qualification requires every child to be `delivery_verified` against the pinned
plan and retains observed candidate/verification hashes. The parent still needs
its own checks, review, approval and destination verification. Cycles, stale plans,
missing/foreign children and graphs beyond 100 children or 20 levels block progress.
Optional follow-up is not a satisfied required child. Revise the parent plan to
change requirements; never count closed task windows as delivered children.

## Temporary data-only workflow compatibility

Until a bounded data candidate collector is qualified, unbound tasks that permit
`data_write` but **do not permit `source_write`** retain existing data execution
checks. This is an owner-approved compatibility exception, not workflow completion.
The workflow projection reports `status="unphased_unsupported_collector"`,
`completed=false`, `delivery_verified=false` and
`compatibility_exception.id="temporary_data_only_legacy"`.

Eligibility follows effective profile permissions, not legacy mode names. Dual
source/data tasks are excluded. An invocation containing any source-write effect
cannot use the exception, even alongside a data-write effect. Existing skill,
Spec, scope, human authority and data safety requirements still apply. Explicitly
workflow-bound data writes remain blocked while their collector is unsupported.
Task gate/learning closure does not promote this exception to qualified, delivered
or delivery-verified status. Do not claim destination verification from it.

Remove the exception only after a bounded data collector supplies exact resource
identities and independent destination readback, scope/authority/staleness/negative
tests and supported-host qualification pass, and fresh tasks can enroll at safe
boundaries. Keep prior records visibly unphased; never backfill plan, qualification
or delivery evidence. This exception does not authorize plain non-Git source edits.

## Contract details

Procedure moved out of `.assistant_instructions.md`; the contract's rules still govern.

### Host startup specifics

Normal Databricks/Genie startup needs only the project ID. Never probe the Volume through
FUSE or run a Genie CLI subprocess; use the launcher in the stateful notebook process.

### Approved project creation

After explicit creation approval and one exact existing target, relaunch with init globals
`ANCHOR_CREATE_PROJECT=True` and `ANCHOR_PROJECT_ROOT=<exact-target>`. The managed path updates
the portfolio, registers, and checkpoints. Never edit the portfolio TOML manually.

### Notebooks, compute, and cell failures

On Databricks, keep resumable diagnostics under `artifact_root/notebooks/` and reusable source
in `target_root`. Attaching compute is external: use only a specifically approved existing
cluster; never infer selection, startup, creation, resizing, or installation. Wrap multi-step
cells in the `Exception` handler shown above (print type, message, traceback; re-raise). Never
dump locals/environment, suppress failure, continue, or retry blindly.

### Task rebind and continuation

After a restart, bootstrap once, verify the route and inspect `open_tasks`. To resume interrupted work call `anchor("task_rebind")` before `new_session`. If several exact-owner tasks are open, use
the reported `anchor("task_rebind", task_window_id="<exact-id>")`. Dirty-task adoption remains
an authenticated exception. For an intentional continuation after the prior task closed, omit
`new_session` and pass `continuation=True`; Anchor creates a fresh task window. That is
replacement-task creation, not durable rebinding.

### Close, stop, or hand off a task

Use `anchor("learning", "close", lesson="...", output_format="dict")` or replace `lesson` with `outcome="nothing_reusable_learned"` when true. It runs the required gate then assessment. Optional `memory_feedback` records supported dispositions and evaluations; missing feedback stays unknown. Use `not_consulted=True` only if every pending selection was unread and unused.

For `quick_change` or `change` source on a clean local commit with only authorized command/pytest criteria, `run_checks=True` captures the candidate, measures checks, runs preflight and self-review before gate. Supply `review` only for a genuine same-session review. Follow `review_required` for outstanding review. Check failures leave work open; inspect `task_closure` and `next_operation` before retrying because steps persist separately. Inspect `workflow trail` by `task_window_id` or `workflow_id` for retained evidence.

Saying "done" does not close a task. While a task is active, `operating_protocol.task_closure`
reports its `task_window_id`, `state` (`open` or `closed`), the `remaining` obligations, and the
exact calls for each ending:

- **Completed and closed.** A read-only task closes with `anchor("learning", "assess", outcome=...)`;
  it owes no file checks or gate. If the runtime recorded file changes under it, it cannot close
  as completed: `complete_with` is `null` and only `stop_with` applies. A write-capable task closes when `learning assess` follows a
  successful `gate`. Afterwards `task_closure.state` is `closed` with `closed_as="completed"`.
- **Blocked and left open.** When work waits on the owner, an approval, or an external fact and
  will resume, do not close it. Report `status: blocked`, the task window, its `remaining`
  obligations and `resume_with` (`anchor('task_rebind', task_window_id=...)`) in the terminal return.
- **Stopped.** When the task ends unfinished (owner cancelled it, it failed, or its scope moved
  elsewhere), use `stop_with`: `anchor("learning", "safe_stop", status="blocked" or "failed",
  reason="...")`, after `learning assess` where a learning obligation is open. A read-only task that
  never opened one stops directly; once assessed without recorded changes it is closed as completed.
  A workflow producer stopped before `workflow implemented` also stops directly (assessing it is
  refused); the workflow stays active and a fresh producer bound to it can take over. A source
  producer must first restore its own uncommitted edits (register each restore with `touched`),
  or stay open for `task_rebind`, because
  a stopped task's edits cannot be adopted. Artifact bytes it wrote stay in place. For an
  artifact-only plan the stopped producer had accepted, the new producer runs `workflow replan`
  with the unchanged plan and a reason, explicitly adopts any changed outputs using the returned
  `artifact_adoption_sha256`, then runs `accept_plan`. Later candidates still need fresh evidence.

Closing a producer, reviewer or delivery task never completes or cancels its workflow; the next
stage runs in a fresh task bound to the same `workflow_id`. On resume, `orient` lists this owner's
`open_tasks`: rebind the one that holds your work and finish, stop or report it. Never close an
open task you do not own or understand to tidy the list, and never close unfinished work as
completed. Anchor enforces the closure calls and the projection; that a final response reports
them is instruction-only.

### Reference guidance

`reference_guidance` entries are advisory; load relevant ones before technology decisions. Use
`anchor("references", "search", "query")` and `load-section` for offline depth; a match is not
loaded content or runtime/host proof.

### Machine-verifiable memory lane

Prefer this lane when a reusable codebase observation is an exact callable behavior rather than
prose. The repository must own a tracked `.odibi-anchor/memory-verifiers.json` entry fixing the
callable, inputs, and exact assertions, and the learning summary must be the canonical
`PythonCallResultV1` produced by
`odibi_anchor.codebase._memory_verifier.canonical_python_call_result_claim`. Bind the
allowlisted source path as `file` evidence. A later independent task and source snapshot can
then verify and activate it mechanically; a second independent verification can confirm it.
Never encode preferences, policy, credentials, arbitrary expressions, or claims not completely
entailed by the exact JSON-pointer assertions.

### Reconcile managed artifacts at closure

Before closing a task, bring every Spec, Problem, Work Item, and `PROJECT.md` the task linked or
touched in line with what was actually verified. A status records evidence, not intent.

- Spec: `anchor("spec", "done", "<name>")` only when its success criteria were verified;
  otherwise leave it executing and record what remains.
- Problem: `anchor("problem", "update", "<id>", status=..., next_action="...")` for progress;
  `anchor("problem", "close", "<id>", outcome="closed" or "inconclusive")` only after critical
  hypotheses are resolved, deferred, or inconclusive.
- Work Item: `anchor("work_item", "update", "<id>", ...)` for remaining work;
  `anchor("work_item", "close", "<id>", outcome="completed" or "cancelled",
  implementation_disposition=...)` with a truthful disposition and any `reopening_triggers`.
  Link its Problem at creation (`problem_record="PRB-..."`). A completed or cancelled item accepts
  only `anchor("work_item", "amend", "<id>", problem_record=..., specification=..., pr_url=...,
  reason={...})`; its status and delivery content stay unchanged.
- `PROJECT.md`: edit status text in its body in place; never replace frontmatter or the file.

Partial work stays open with the remaining work recorded; blocked work records its blocker;
use `inconclusive`, `cancelled`, `deferred`, or `superseded` when they are the truth. Never mark
an artifact done, closed, or completed to satisfy a checklist or without evidence. Register
direct edits with `anchor("touched", "<absolute_path>")`, re-read each artifact after writing it,
and list the reconciled statuses in the terminal return.
