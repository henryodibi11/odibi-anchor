"""Dispatch table metadata — signatures, groups, and help rendering.

This module contains the static configuration data for the anchor() dispatcher:
- DISPATCH_SIGS: action → usage signature string
- ACTION_GROUPS: category → list of actions (for grouped help)
- build_help_text(): renders the help output for anchor("help") and anchor("help", "action")

Extracted from agent_init.py Phase B of the Dispatcher Extraction spec.
The dispatch dict (action → callable) lives in init() as a closure by design —
it closes over ~20 session-state variables and is the natural product of init().
"""
from __future__ import annotations

import inspect
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from odibi_anchor._dispatcher._effects import BUILTIN_ACTION_NAMES

# ─── Dispatch Signatures ─────────────────────────────────────────────────────
# Each entry maps an action name to its canonical usage string.
# Used by anchor("help") to display the API reference.

_ACTION_SIGNATURES: dict[str, str] = {
    "memory":       'anchor("memory", query="...")  # or recovery action=inspect|declare_abandoned|recover',
    "context":      'anchor("context", view="compact|summary|full")  # verified read-only agent context',
    "prepare":      'anchor("prepare", operation="task.create|problem.create|problem.update|work_item.create|work_item.update|gate.qualify|handoff.prepare|learning.assess", inputs={...})',
    "concurrency":  'anchor("concurrency", command="inspect|dry_run|apply|rollback", domains=[...])',
    "map":          'anchor("map", focus_file="path/to/file.py")',
    "impact":       'anchor("impact", target="file.py")',
    "consistency":  'anchor("consistency")',
    "convention":   'anchor("convention", action="new_function")',
    "safe":         'anchor("safe", target="file.py", action="append|replace", content="...")',
    "semantic":     'anchor("semantic", target="file.py", action="...", content="...")',
    "import_resolve": 'anchor("import_resolve", symbol="MyClass")',
    "known_bad":    'anchor("known_bad", changed_files=[...])',
    "task":         'anchor("task", "description", goal="...", preset="investigate", problem="PRB-...", spec="...", work_item="WI-YYYY-NNNN")',
    "task_rebind":  'anchor("task_rebind", task_window_id="ltw_...")  # exact ID resolves interrupted-task ambiguity',
    "task_adoption": 'anchor("task_adoption", "inspect|request|withdraw", ...)  # authenticated takeover of dirty work only',
    "workflow":     'anchor("workflow", "status|list|trail|check_plan|check_claim|create|accept_plan|implemented|review|qualify|check_artifact|prepare_delivery|request_delivery_approval|prepare_revocation|revoke_delivery|verify_delivery|block|resume|cancel|replan", ...)  # trail by workflow_id or task_window_id; no destination mutation',
    "gate":         'anchor("gate")  # no args — gate derives ALL evidence from session state',
    "preflight":    'anchor("preflight")  # auto-detects changed_files from session',
    "test":         'anchor("test")  # runs tests for changed files',
    "checkpoint":   'anchor("checkpoint", label="feature_name", learning_captures=[...], learning_assessment={"outcome": "..."})',
    "spec":         'anchor("spec")  # list | show | check_plan | create | preview_update | update | status | persist | from_problem | review | execute | done',
    "problem":      'anchor("problem")  # list | create | show | check_readiness | update | resume | link_spec | close',
    "work_item":    'anchor("work_item")  # list | next | create | show | check_plan | review_subject | update | review | review_batch | request_plan_approval | preview | approve | record_publish | close | amend',
    "incident_snapshot": 'anchor("incident_snapshot", collectors=[...], problem_id="PRB-...")',
    "environment_diff": 'anchor("environment_diff", left, right)',
    "spark_diagnose": 'anchor("spark_diagnose", plan_text, query_profile={...})',
    "uc_context": 'anchor("uc_context", metadata)',
    "delta_changes": 'anchor("delta_changes", detail, history=[...], cdf_summary={...})',
    "run_diff": 'anchor("run_diff", good_run, bad_run)',
    "observe_table": 'anchor("observe_table", profile, subject="catalog.schema.table", persist=False)',
    "table_trend": 'anchor("table_trend", observations)',
    "sync":         'UNAVAILABLE — external mutation requires a separate approved deployment process',
    "profile_table": 'anchor("profile_table", "catalog.schema.table")',
    "microscope":   'anchor("microscope", df, "column_name", subject="table.col", sample_limit=20, bin_count=20)',
    "case_file":    'anchor("case_file", df, column="col", filter="nulls|null_like|outliers|duplicates|top:N|bottom:N|where:EXPR")',
    "quality":      'anchor("quality", df, subject="table", keys=[...])',
    "validate":     'anchor("validate", df, rules=[...])',
    "duplicate":    'anchor("duplicate", df, ["key_col1", "key_col2"])',
    "diff":         'anchor("diff", old_df, new_df, keys=["id"])',
    "schema_diff":  'anchor("schema_diff", old_df, new_df)',
    "contract":     'anchor("contract", df, subject="t", candidate_key_columns=[...])',
    "transform":    'anchor("transform", profile_or_ctx, subject="table")',
    "apply_transform": 'anchor("apply_transform", df, plan_ctx, checkpoint=True)',
    "apply_sql":    'anchor("apply_sql", "SELECT ...", mode="view|table", target="catalog.schema.table")',
    "rollback":     'anchor("rollback", result, to="step_name")',
    "unpersist":    'anchor("unpersist", result)',
    "coerce_check": 'anchor("coerce_check", old_df, new_df, keys=["id"], columns=["col"])',
    "coerce_fix":  'anchor("coerce_fix", df, coerce_ctx, case_target="upper", dry_run=False)',
    "known_error":  'anchor("known_error", "traceback text")',
    "trace":        'anchor("trace", "error text")',
    "lookup":       'anchor("lookup", "symbol_or_story")',
    "learning":     'anchor("learning", "close|capture|assess|safe_stop|list|show|insights|triage|export|backup", ...)',
    "save":         'anchor("save", entry_type="gotcha|convention|pattern|decision|discovery", content="...")',
    "reject":       'anchor("reject", "entry_id")',
    "memory_stats": 'anchor("memory_stats")',
    "db_migrate":  'anchor("db_migrate")  # run all schema migrations on memory DB',
    "memory_hygiene": 'anchor("memory_hygiene")  # dry-run; apply exact reviewed IDs only',
    "memory_tags":  'anchor("memory_tags", tags=["tag1", "tag2"])',
    "session_files": 'anchor("session_files")',
    "session_diff": 'anchor("session_diff", target="file.py")  # or no target for all',
    "session_delta": 'anchor("session_delta")  # full session change summary',
    "review":       'anchor("review")  # pre-gate changeset review: diffstat + untested + criteria',
    "status":       'anchor("status")',
    "audit_history": 'anchor("audit_history")',
    "config":       'anchor("config")',
    "project":      'anchor("project")  # list | create | use | status | set_target | migrate',
    "skills":       'anchor("skills")',
    "references":   'anchor("references")  # list | match | load | search | load-section',
    "tools":        'anchor("tools")',
    "register_tool": 'anchor("register_tool", name="...", callable_path="module:func")',
    "frame":        'anchor("frame")',
    "touched":      'anchor("touched", "path/to/file.py", created=False)',
    "skill_loaded": 'anchor("skill_loaded", "skill-name")',
    "snapshot":     'anchor("snapshot", decisions=[...], next_steps=[...])',
    "save_snap":    'anchor("save_snap", snapshot, path)',
    "load_snap":    'anchor("load_snap", path)',
    "archive":      'anchor("archive", max_unused_days=90)  # compatibility: mark stale, never delete',
    "export_md":    'anchor("export_md")',
    "import_md":    'anchor("import_md")',
    "dogfood":      'anchor("dogfood", current_output)',
    "log":          'anchor("log", "category", "message")',
    "session_log":  'anchor("session_log")',
    "new_session":  'anchor("new_session", name="feature_name", features=3, inline=True)  # inline=False creates a notebook',
    "orient":       'anchor("orient")  # status + audit_history; task memory is deferred',
    "quick":        'UNAVAILABLE — every task uses full planning; call anchor("task", ...) instead',
    "manifest":     'anchor("manifest")',
    "help":         'anchor("help")  # or anchor("help", "action_name") for details',
    # Registry tools (auto-discovered from tools/ directory)
    "pre_join":     'anchor("pre_join", left_df, right_df, keys=[...])',
    "pre_merge":    'anchor("pre_merge", source_df, target, keys=[...])',
    "diagnose_empty": 'anchor("diagnose_empty", result_df, upstreams={"source": df1, "dim": df2}, keys=[...], filter_expr="...")',
    "explain_row":    'anchor("explain_row", output_df, keys=["id"], values={"id": 42}, upstream={"source": df1, "dim": df2})',
    # ── Composed Workflows ──
    "reconcile":    'anchor("reconcile", table="catalog.schema.table", keys=["id"]) or anchor("reconcile", old_df, new_df, keys=["id"])',
    "investigate":  'anchor("investigate", "catalog.schema.table", columns=["amount"]) or anchor("investigate", df, subject="name", rules=[...])',
    "debug":        'anchor("debug", result_df, upstreams={"source": df1, "dim": df2}, keys=["id"], filter_expr="status = \'Active\'")',
    "trace_row":    'anchor("trace_row", output_df, keys=["id"], values={"id": 42}, upstream={"source": df1, "dim": df2})',
    "evolve":      'anchor("evolve", df, target_schema=target_df, subject="orders")',
    "chain":       'anchor("chain", workflow_result, target="evolve")',
}


# ─── Action Groups ────────────────────────────────────────────────────────────
# Categorized action lists for the grouped help overview.

_ACTION_GROUP_MEMBERS: dict[str, list[str]] = {
    "Codebase & Memory": [
        "memory", "context", "map", "impact", "consistency", "convention",
        "safe", "semantic", "import_resolve", "known_bad",
    ],
    "Planning & Workflow": [
        "task", "task_rebind", "task_adoption", "workflow", "prepare", "gate", "preflight",
        "test", "checkpoint", "spec", "problem", "work_item",
    ],
    "Data & Profiling": [
        "profile_table", "microscope", "case_file",
        "quality", "validate", "duplicate", "diff", "schema_diff",
        "contract", "transform", "apply_transform", "rollback", "unpersist",
        "apply_sql",
        "coerce_check", "coerce_fix", "pre_join", "pre_merge", "diagnose_empty",
        "explain_row",
    ],
    "Operational Evidence": [
        "incident_snapshot", "environment_diff", "spark_diagnose", "uc_context",
        "delta_changes", "run_diff", "observe_table", "table_trend",
    ],
    "Debugging & Learning": [
        "known_error", "trace", "lookup", "learning", "save", "reject",
    ],
    "Session & Snapshots": [
        "snapshot", "save_snap", "load_snap", "archive", "export_md", "import_md",
    ],
    "Diagnostics": [
        "concurrency", "memory_stats", "memory_tags", "db_migrate", "memory_hygiene", "session_files", "session_diff",
        "session_delta", "review", "status", "audit_history", "config",
        "project", "skills", "references", "tools", "register_tool", "frame", "manifest",
        "help", "sync", "orient", "quick",
    ],
    "File Tracking": ["touched", "skill_loaded", "log", "session_log"],
    "Session Notebooks": ["new_session"],
    "Testing": ["dogfood"],
    "Composed Workflows": ["reconcile", "investigate", "debug", "trace_row", "evolve", "chain"],
}


@dataclass(frozen=True)
class PublicActionMetadata:
    """One canonical public action classification consumed by help and transports."""

    name: str
    usage: str
    category: str
    kind: str


_PACKAGED_TOOL_ACTION_NAMES = frozenset({
    "coerce_fix", "diagnose_empty", "explain_row", "pre_join", "pre_merge",
})


def _public_action_metadata() -> MappingProxyType[str, PublicActionMetadata]:
    expected = BUILTIN_ACTION_NAMES | _PACKAGED_TOOL_ACTION_NAMES
    grouped = [action for actions in _ACTION_GROUP_MEMBERS.values() for action in actions]
    duplicates = sorted({action for action in grouped if grouped.count(action) > 1})
    if duplicates:
        raise AssertionError(f"public actions occur in multiple help groups: {duplicates}")
    if set(_ACTION_SIGNATURES) != expected or set(grouped) != expected:
        raise AssertionError(
            "public action metadata differs from runtime contracts: "
            f"signature_missing={sorted(expected - set(_ACTION_SIGNATURES))}, "
            f"signature_extra={sorted(set(_ACTION_SIGNATURES) - expected)}, "
            f"group_missing={sorted(expected - set(grouped))}, "
            f"group_extra={sorted(set(grouped) - expected)}"
        )
    categories = {
        action: category
        for category, actions in _ACTION_GROUP_MEMBERS.items()
        for action in actions
    }
    return MappingProxyType({
        action: PublicActionMetadata(
            name=action,
            usage=_ACTION_SIGNATURES[action],
            category=categories[action],
            kind="registered_tool" if action in _PACKAGED_TOOL_ACTION_NAMES else "builtin",
        )
        for action in grouped
    })


PUBLIC_ACTION_METADATA = _public_action_metadata()
DISPATCH_SIGS = {name: metadata.usage for name, metadata in PUBLIC_ACTION_METADATA.items()}
ACTION_GROUPS = {
    category: [
        name for name, metadata in PUBLIC_ACTION_METADATA.items()
        if metadata.category == category
    ]
    for category in _ACTION_GROUP_MEMBERS
}


_INTENT_MAP: dict[str, dict[str, str | list[str]]] = {
    # ── Token cost / output size ──
    "reduce token cost": {
        "use": ["map", "orient"],
        "tip": "Large reads accept output_format='toon' (compact) and some accept "
               "detail='summary'. e.g. anchor('map', detail='summary', output_format='toon'). "
               "anchor('orient') aggregates status+audit_history; task memory arrives after acceptance.",
    },
    # ── Pre-action safety checks ──
    "before a join": {
        "use": ["pre_join"],
        "tip": "Run BEFORE any join to catch null keys, cardinality mismatches, and coverage gaps.",
    },
    "before a merge": {
        "use": ["pre_merge"],
        "tip": "Run BEFORE MERGE INTO to catch duplicate keys and schema incompatibility.",
    },
    "before writing": {
        "use": ["quality", "gate"],
        "tip": "Run BEFORE writing a DataFrame to catch duplicates, nulls, and schema drift.",
    },
    "before editing code": {
        "use": ["map", "lookup", "skill_loaded"],
        "tip": "map to understand structure, lookup for correct signatures, skill_loaded to register skills.",
    },
    # ── Data exploration & profiling ──
    "new data": {
        "use": ["profile_table"],
        "tip": "profile_table for full stats (shape, nulls, cardinality, grain, freshness). Use level='quick' for a fast overview.",
    },
    "unknown table": {
        "use": ["profile_table", "investigate"],
        "tip": "profile_table for a quick look, investigate(mode='onboard') for full profiling + quality + contract.",
    },
    "profile a column": {
        "use": ["microscope"],
        "tip": "Deep column analysis: histograms, patterns, top values, outlier detection.",
    },
    "understand a table": {
        "use": ["profile_table", "contract"],
        "tip": "profile_table for full stats (shape, types, grain, freshness), contract for schema expectations.",
    },
    # ── Data quality & validation ──
    "validate data": {
        "use": ["quality", "validate"],
        "tip": "quality for automated checks (nulls, duplicates, anomalies), validate for custom rule lists.",
    },
    "duplicate keys": {
        "use": ["duplicate", "pre_join"],
        "tip": "duplicate for grain violations, pre_join also catches duplicates in join context.",
    },
    "null values": {
        "use": ["profile_table", "case_file", "quality"],
        "tip": "profile_table shows null counts, case_file isolates null rows, quality gates on null thresholds.",
    },
    "data quality": {
        "use": ["quality", "validate", "contract"],
        "tip": "quality for automated checks, validate for rule lists, contract for schema + key expectations.",
    },
    # ── Troubleshooting & debugging ──
    "something looks wrong": {
        "use": ["diagnose_empty", "known_error", "debug"],
        "tip": "diagnose_empty if 0 rows, known_error/trace for exceptions, debug for full investigation.",
    },
    "empty results": {
        "use": ["diagnose_empty", "debug"],
        "tip": "diagnose_empty traces why a query returned 0 rows through upstream DataFrames.",
    },
    "isolate bad rows": {
        "use": ["case_file"],
        "tip": "Filter by nulls, null_like, outliers, duplicates, top:N, bottom:N, or where:EXPR.",
    },
    "error in code": {
        "use": ["known_error", "trace"],
        "tip": "known_error for known-failure lookup, trace for structured root-cause extraction from tracebacks.",
    },
    "find a function": {
        "use": ["lookup", "import_resolve"],
        "tip": "lookup for function signatures/docs, import_resolve to find correct import paths.",
    },
    # ── Comparison & drift ──
    "compare tables": {
        "use": ["diff", "schema_diff", "reconcile"],
        "tip": "diff for row-level changes, schema_diff for column changes, reconcile for full audit.",
    },
    "data looks different today": {
        "use": ["diff", "reconcile", "schema_diff"],
        "tip": "diff for row changes, reconcile for full delta+watermark audit, schema_diff if columns shifted.",
    },
    "schema changes": {
        "use": ["schema_diff", "evolve"],
        "tip": "schema_diff to see what changed, evolve to auto-generate migration + coercion fixes.",
    },
    "values don't match": {
        "use": ["coerce_check", "coerce_fix"],
        "tip": "coerce_check classifies mismatches (case/whitespace/unicode/genuine), coerce_fix applies fixes.",
    },
    # ── Row-level investigation ──
    "trace a row": {
        "use": ["explain_row", "trace_row"],
        "tip": "explain_row for one row, trace_row for full upstream trace with pre_join + case_file.",
    },
    "why does this row look wrong": {
        "use": ["explain_row", "case_file", "microscope"],
        "tip": "explain_row traces upstream, case_file isolates similar rows, microscope profiles the column.",
    },
    # ── Data transformation ──
    "fix data quality": {
        "use": ["transform", "apply_transform", "rollback"],
        "tip": "transform generates a plan from profile output, apply_transform executes with rollback support.",
    },
    "clean data": {
        "use": ["transform", "apply_transform"],
        "tip": "transform auto-detects issues from profile output and generates a reviewable cleanup plan.",
    },
    "undo a transform": {
        "use": ["rollback", "unpersist"],
        "tip": "rollback reverts to a named step, unpersist frees Spark checkpoints from memory.",
    },
    # ── Bronze layer / ingestion ──
    "onboard a source": {
        "use": ["investigate"],
        "tip": "investigate(mode='onboard') runs the full chain: profile_table → quality → contract. Use for any new data source.",
    },
    "bronze troubleshooting": {
        "use": ["profile_table", "quality", "case_file"],
        "tip": "profile_table for shape+stats, quality for checks, case_file to isolate bad rows.",
    },
    "check a load": {
        "use": ["reconcile", "diff", "quality"],
        "tip": "reconcile for full delta+watermark audit, diff to compare versions, quality for post-load checks.",
    },
    # ── Planning & workflow ──
    "plan a task": {
        "use": ["task"],
        "tip": "Full readiness scoring with gaps and hints. Must reach 100% before writing code.",
    },
    "start working": {
        "use": ["orient", "task", "skill_loaded"],
        "tip": "orient, accept the task, review its bounded memory_context, then load required skills.",
    },
    "write a spec": {
        "use": ["spec"],
        "tip": 'anchor("task", mode="spec_creation") to plan, anchor("spec", "persist", result) to save.',
    },
    # ── Session management ──
    "check my session": {
        "use": ["status"],
        "tip": "Shows files changed, obligations pending, risk level, and action count.",
    },
    "what changed": {
        "use": ["session_diff", "session_delta", "session_files"],
        "tip": "session_diff for diffs, session_delta for summary, session_files for file list.",
    },
    "end of session": {
        "use": ["review", "gate", "checkpoint"],
        "tip": "review shows changeset, gate checks obligations, checkpoint saves progress with learnings.",
    },
    "save my work": {
        "use": ["checkpoint", "save", "snapshot"],
        "tip": "checkpoint for session progress, save for knowledge entries, snapshot for full state capture.",
    },
    "hand off work": {
        "use": ["snapshot"],
        "tip": "snapshot(mode='handoff') generates a transfer brief and captures session state for the next agent.",
    },
    # ── Code & codebase ──
    "understand the code": {
        "use": ["map", "impact", "lookup"],
        "tip": "map for codebase structure, impact for dependency analysis, lookup for function details.",
    },
    "edit code safely": {
        "use": ["safe", "semantic", "touched"],
        "tip": "safe for guardrailed edits (auto-chains checks), semantic for AST ops, touched to register changes.",
    },
    "check code quality": {
        "use": ["preflight", "test", "review"],
        "tip": "preflight for lint, test for pytest, review for pre-gate changeset review.",
    },
    # ── Memory & knowledge ──
    "remember something": {
        "use": ["learning"],
        "tip": "Capture only supported reusable observations; nothing_reusable_learned is valid.",
    },
    "find past knowledge": {
        "use": ["memory", "memory_tags", "memory_stats"],
        "tip": "Review bounded task memory first; query further only if insufficient, and reserve tag-wide scans for authorized governance audits.",
    },
}

# Keywords that map to intent keys for fuzzy matching
_INTENT_KEYWORDS: list[tuple[tuple[str, ...], str]] = [
    # Pre-action safety
    (("join", "joining", "left join", "inner join"), "before a join"),
    (("merge", "merging", "upsert", "merge into"), "before a merge"),
    (("write", "writing", "persist", "saving", "insert", "overwrite"), "before writing"),
    (("before edit", "before coding", "before changing"), "before editing code"),
    # Exploration & profiling
    (("new data", "unfamiliar", "first time", "never seen"), "new data"),
    (("unknown table", "catalog table", "what is this table"), "unknown table"),
    (("column", "histogram", "distribution", "column stats"), "profile a column"),
    (("understand", "what does this", "explain table"), "understand a table"),
    # Quality & validation
    (("validate", "rules", "check data"), "validate data"),
    (("duplicate", "grain", "key violation", "primary key"), "duplicate keys"),
    (("null", "missing", "empty column", "blank"), "null values"),
    (("data quality", "dq", "quality check"), "data quality"),
    # Troubleshooting
    (("wrong", "broken", "unexpected", "weird"), "something looks wrong"),
    (("empty", "zero rows", "no results", "nothing returned"), "empty results"),
    (("bad rows", "isolate", "filter rows", "outlier", "anomaly"), "isolate bad rows"),
    (("error", "fail", "exception", "traceback", "stack trace"), "error in code"),
    (("find function", "where is", "import", "signature"), "find a function"),
    # Comparison & drift
    (("compare", "diff", "before after", "side by side"), "compare tables"),
    (("different today", "changed since", "drift", "shifted"), "data looks different today"),
    (("schema", "ddl", "migration", "columns changed", "type change"), "schema changes"),
    (("mismatch", "don't match", "dont match", "coerce", "case sensitive", "whitespace"), "values don't match"),
    # Row investigation
    (("trace row", "lineage", "upstream", "where did", "origin"), "trace a row"),
    (("row looks wrong", "bad value", "investigate row"), "why does this row look wrong"),
    # Transformation
    (("fix quality", "clean up", "remediate"), "fix data quality"),
    (("clean", "transform", "normalize", "standardize"), "clean data"),
    (("undo", "revert", "rollback", "go back"), "undo a transform"),
    # Bronze / ingestion
    (("investigate", "new source", "ingest", "land"), "onboard a source"),
    (("bronze", "raw layer", "landing", "ingestion"), "bronze troubleshooting"),
    (("load", "etl", "pipeline output", "after load"), "check a load"),
    # Planning & workflow
    (("plan", "task", "ready", "start task"), "plan a task"),
    (("start", "begin", "kick off", "new task"), "start working"),
    (("spec", "specification", "design doc"), "write a spec"),
    # Session
    (("status", "session health", "where am i"), "check my session"),
    (("what changed", "my changes", "files changed", "session diff"), "what changed"),
    (("done", "finish", "end session", "wrap up"), "end of session"),
    (("save work", "checkpoint", "preserve"), "save my work"),
    (("snapshot", "hand off", "pass to", "transfer"), "hand off work"),
    # Code
    (("code structure", "codebase", "architecture"), "understand the code"),
    (("edit safely", "safe change", "guardrail"), "edit code safely"),
    (("lint", "test", "code review", "preflight"), "check code quality"),
    # Memory
    (("remember", "save knowledge", "store", "learned"), "remember something"),
    (("recall", "past knowledge", "search memory", "what did we learn"), "find past knowledge"),
]


# ─── Examples ─────────────────────────────────────────────────────────────────
# Concrete usage examples shown in anchor("help", "action_name") detail view.

_EXAMPLES: dict[str, str | list[str]] = {
    # Codebase & Memory
    "memory":       [
        'anchor("memory", query="how do we handle nulls")  # accepted task context was insufficient',
        'anchor("memory", memory_id="...")  # resolve an id handed to you by a blocking message',
        'anchor("memory", "promotion", command="request_owner_activation", memory_id="...")',
        'anchor("memory", "promotion", command="request_owner_activation", memory_id="...", provider="databricks_in_session")',
        'anchor("memory", "promotion", command="request_owner_confirmation", memory_id="...")',
        'anchor("memory", "promotion", command="supersede", memory_id="...", replacement_id="...", reason={"why": "incomplete"}, provider="chat_in_session")',
        'anchor("memory", "recovery", action="inspect")',
        'anchor("memory", "recovery", action="declare_abandoned", selection_id="...", prior_task_window_id="...", reason={...}, evidence={...})',
        'anchor("memory", "recovery", action="recover", selection_id="...", prior_task_window_id="...", reason={...}, evidence={...})',
    ],
    "map":          'anchor("map", focus_file="src/pipeline.py")',
    "impact":       'anchor("impact", target="src/utils/helpers.py")',
    "consistency":  'anchor("consistency")',
    "convention":   'anchor("convention", action="new_function", function_name="process_orders")',
    "safe":         'anchor("safe", target="src/etl.py", action="replace", function="load_orders", content="...")',
    "semantic":     'anchor("semantic", target="src/etl.py", action="add_import", content="from pathlib import Path")',
    "import_resolve": 'anchor("import_resolve", symbol="DeltaTable")',
    "known_bad":    'anchor("known_bad", changed_files=["src/etl.py", "src/utils.py"])',
    # Planning & Workflow
    "task":         'anchor("task", "investigate null handling in bronze orders", goal="plan a bounded correction", mode="analysis")',
    "snapshot":     [
        'anchor("snapshot", mode="handoff", summary="bronze fix complete, silver layer next", state="in_progress", decisions=["used coalesce for nulls"])',
        'anchor("snapshot", decisions=["used SCD2 for dim_customer"], next_steps=["build fact_orders"])',
    ],
    "gate":         'anchor("gate")  # auto-checks all obligations',
    "preflight":    'anchor("preflight")  # auto-detects changed files',
    "test":         'anchor("test", target="tests/test_orders.py", mark="fast")',

    "checkpoint":   'anchor("checkpoint", label="bronze_fix", learning_captures=[...], learning_assessment={"outcome": "observations_recorded"})',
    "spec":         [
        'anchor("spec")  # list all specs',
        'anchor("spec", "persist", task_result)  # save task plan as spec',
        'anchor("spec", "create", name="FEATURE_NAME", content="# Feature\\n...")  # write the full spec',
        'anchor("spec", "show", "FEATURE_NAME", output_format="dict")  # exact saved body/hash; no substring selection',
        'anchor("spec", "check_plan", "FEATURE_NAME", output_format="dict")  # pure saved criteria inspection, not future file existence',
        'anchor("spec", "preview_update", "FEATURE_NAME", content="...", write_version=2, expected_sha256="<saved hash>", replacement=True)',
        'anchor("spec", "update", "FEATURE_NAME", content="...", write_version=2, expected_sha256="<saved hash>", replacement=True)  # full replacement; allow_destructive=True explicitly permits section removal',
        'anchor("spec", "review", "FEATURE_NAME")  # writes a Review section, not a pure read',
        'anchor("spec", "execute", "FEATURE_NAME")  # begin execution',
        'anchor("spec", "done", "FEATURE_NAME")  # mark complete',
    ],
    "problem":      [
        'anchor("problem", "create", title="Choose an export scaling strategy")',
        'anchor("problem", "check_readiness", "PRB-2026-0001", stage="recommendation", output_format="dict")',
        'anchor("problem", "update", "PRB-2026-0001", hypothesis={"hypothesis": "Workers are undersized"}, write_version=2, expected_revision=1)',
        'anchor("problem", "resume", "PRB-2026-0001")',
        'anchor("problem", "link_spec", "PRB-2026-0001", "EXPORT_SCALING", write_version=2, expected_revision=3, output_format="dict")',
    ],
    "work_item":    [
        'anchor("work_item", "create", title="Ship export scaling", outcome="Reduce processing delay", problem_record="PRB-2026-0001", depends_on=["WI-2026-0001"])',
        'anchor("work_item", "check_plan", "WI-2026-0002", rigor="compact", output_format="dict")  # saved content addressing, reviews and dependencies; no owner contact or write',
        'anchor("work_item", "review_subject", "WI-2026-0002", output_format="dict")  # plan subject bound to project, material, dependencies and exact linked spec',
        'Strict updates use write_version=2 with expected_revision or expected_sha256; strict reviews use expected_subject from review_subject and expected_fingerprint. '
        'reviewer_ref is a caller claim, not authenticated provenance. Plan review needs validation intent, not implemented tests or a real PR. Implementation review uses workflow bind_review/review.',
        'anchor("work_item", "amend", "WI-2026-0002", pr_url="https://github.com/org/repo/pull/7", reason={"why": "PR link missed at close"})  '
        '# completed or cancelled items only: problem_record, specification and pr_url may change (an existing Problem/Spec, an https URL, or "" to clear); '
        'status, scope, acceptance criteria and outcome stay fixed; the revision records the reason, task and invalidated reviews/approvals',
        'anchor("work_item", "review", "WI-2026-0002", angle="adversarial", verdict="approve", findings=[], reviewer_ref="task-123", expected_fingerprint="sha256:...")',
        'Review findings require summary and status (open|resolved); optional severity is blocking (default) or minor. '
        'Open minor findings are nonblocking only in approving reviews, and remain visible in show and plan approval. '
        'changes_requested and reject verdicts still block. '
        'Example finding: {"summary": "Add a follow-up example", "status": "open", "severity": "minor"}.',
        'Pass response_detail="compact" with output_format="dict" to receive a work_item_review_receipt: the exact saved review, '
        'artifact identity, envelope and warnings, without the unchanged review history, approval projection or snapshot manifest. '
        'The full record is saved either way; read omitted sections with work_item show, never by repeating the review.',
        'anchor("work_item", "review_batch", reviews=[{"work_item_id": "WI-2026-0002", "angle": "adversarial", "verdict": "approve", '
        '"findings": [], "reviewer_ref": "task-123", "expected_fingerprint": "sha256:...", "expected_subject": {...}}], write_version=2, output_format="dict")  '
        '# records up to 64 completed, subject-bound reviews; one bad entry refuses the batch before any write; '
        'writes are per item, not one transaction: results list recorded, already_recorded or not_written per entry, '
        'and retrying the same batch never duplicates a saved review',
        'anchor("work_item", "next")  # open items whose dependencies are completed',
        'anchor("work_item", "request_plan_approval", work_items=["WI-2026-0001", "WI-2026-0002"], spec="FEATURE_NAME", rigor="compact")',
        'anchor("work_item", "preview", "WI-2026-0001", provider="asana", operations=["create_tasks"])',
        'anchor("work_item", "approve", "WI-2026-0001", provider="asana", operations=["create_tasks"], expected_fingerprint="sha256:...", approver="...", source="explicit user message")',
    ],
    # Data & Profiling
    "profile_table": 'anchor("profile_table", "catalog.bronze.sales_orders")',
    "microscope":   'anchor("microscope", orders_df, "order_amount", subject="orders.amount", bin_count=25)',
    "case_file":    [
        'anchor("case_file", df, column="customer_id", filter="nulls")',
        'anchor("case_file", df, column="amount", filter="outliers")',
        'anchor("case_file", df, column="status", filter="top:5")',
        'anchor("case_file", df, column="date", filter="where:date > \'2026-01-01\'")',
    ],
    "quality":      'anchor("quality", orders_df, subject="silver.orders", keys=["order_id"])',
    "validate":     'anchor("validate", df, rules=[{"type": "not_null", "columns": ["id", "date"]}, {"type": "unique", "columns": ["id"]}])',
    "duplicate":    'anchor("duplicate", orders_df, ["order_id", "order_date"])',
    "diff":         'anchor("diff", yesterday_df, today_df, keys=["order_id"])',
    "schema_diff":  'anchor("schema_diff", old_df, new_df)',
    "contract":     'anchor("contract", orders_df, subject="silver.orders", candidate_key_columns=["order_id"])',
    "transform":    'anchor("transform", profile_result, subject="bronze.orders")',
    "apply_transform": 'anchor("apply_transform", orders_df, plan_ctx, checkpoint=True)',
    "rollback":     [
        'anchor("rollback", result, to="dedup")  # rollback to named step',
        'anchor("rollback", result, to=3)  # rollback to step number',
    ],
    "unpersist":    'anchor("unpersist", transform_result)  # free Spark checkpoints',
    "coerce_check": 'anchor("coerce_check", source_df, target_df, keys=["id"], columns=["name", "status"])',
    "coerce_fix":   'anchor("coerce_fix", df, coerce_result, case_target="upper", dry_run=True)',
    "pre_join":     'anchor("pre_join", orders_df, customers_df, keys=["customer_id"])',
    "pre_merge":    'anchor("pre_merge", staging_df, "catalog.silver.orders", keys=["order_id"])',
    "diagnose_empty": 'anchor("diagnose_empty", result_df, upstreams={"orders": orders_df, "customers": cust_df}, keys=["id"])',
    "explain_row":  'anchor("explain_row", output_df, keys=["order_id"], values={"order_id": 42}, upstream={"orders": raw_df, "dim": dim_df})',
    # Debugging & Learning
    "known_error":  'anchor("known_error", "AnalysisException: Column \'order_id\' does not exist")',
    "trace":        'anchor("trace", traceback_text)',
    "lookup":       'anchor("lookup", "schema_diff_context")',
    "learning":     [
        'anchor("learning", "close", outcome="nothing_reusable_learned")',
        'anchor("learning", "close", lesson="Check both counts before accepting the export.")',
        'anchor("learning", "capture", observation_type="reusable_practice", summary="...", signal_key="...")',
        'anchor("learning", "assess", outcome="observations_recorded", observation_ids=["lrn_..."])',
        'anchor("learning", "triage", decision="derive_lesson", actor_kind="human", source_item_ids=["lrn_..."], expected_source_versions={"lrn_...": 1}, ...)',
        'anchor("learning", "triage", decision="dismiss", item_id="lrn_...", expected_version=1, actor_kind="human", actor_ref="owner", decision_source="chat", rationale="duplicate of lrn_...")',
        'anchor("learning", "safe_stop", status="blocked", reason="required evidence unavailable")',
    ],
    "save":         'anchor("save", entry_type="gotcha", content="Delta MERGE fails silently on null keys", tags=["delta", "merge"])',
    "reject":       'anchor("reject", "entry_abc123")  # reject a pending memory entry',
    # Session & Snapshots
    "save_snap":    'anchor("save_snap", snapshot_result, "snapshots/bronze_fix.json")',
    "load_snap":    'anchor("load_snap", "snapshots/bronze_fix.json")',
    "archive":      'anchor("archive", max_unused_days=90)  # compatibility: mark stale, never delete',
    "export_md":    'anchor("export_md")  # export memory to markdown',
    "import_md":    'anchor("import_md")  # import memory from markdown',
    # Diagnostics
    "memory_stats": 'anchor("memory_stats")  # overview of memory DB',
    "memory_tags":  'anchor("memory_tags", tags=["bronze", "null-handling"])',
    "session_files": 'anchor("session_files")  # list all files touched this session',
    "session_diff": 'anchor("session_diff", target="src/etl.py")  # or no target for all changes',
    "session_delta": 'anchor("session_delta")  # full session change summary',
    "review":       'anchor("review")  # pre-gate changeset review: diffstat + untested + criteria',
    "status":       'anchor("status")  # zero-param health dashboard',
    "audit_history": 'anchor("audit_history")  # past gate audit results',
    "config":       'anchor("config")  # view/edit anti-pattern suppress settings',
    "project":      'anchor("project", "create", name="order-analytics")  # list/create/use/status managed projects',
    "skills":       'anchor("skills")  # list registered skills',
    "references":   'anchor("references", "search", "altair selection")  # search/load offline sections',
    "tools":        'anchor("tools")  # list registered tools',
    "register_tool": 'anchor("register_tool", name="my_checker", callable_path="my_module:check_func")',
    "frame":        'anchor("frame")  # show current context frame',
    "manifest":     'anchor("manifest")  # show boot manifest for drift detection',
    # File Tracking
    "touched":      [
        'anchor("touched", "src/etl.py")  # register file as changed',
        'anchor("touched", "src/new_module.py", created=True)  # register new file',
    ],
    "log":          'anchor("log", "pipeline", "bronze orders loaded 6454 rows")',
    "session_log":  'anchor("session_log")  # view session notes',
    # Session Notebooks
    "new_session":  'anchor("new_session", name="bronze_orders_fix", features=3)',
    # Testing
    "dogfood":      'anchor("dogfood", profile_result)  # self-test anchor output quality',
    # Composed Workflows
    "investigate":  [
        'anchor("investigate", "catalog.bronze.sales_orders", mode="onboard")  # by table name',
        'anchor("investigate", df, subject="sales_orders", mode="onboard")  # by DataFrame',
        'anchor("investigate", "catalog.bronze.orders", columns=["amount", "status"])',
        'anchor("investigate", df, subject="orders", rules=[{"type": "not_null", "columns": ["id"]}])',
    ],
    "reconcile":    [
        'anchor("reconcile", table="catalog.silver.orders", keys=["order_id"])  # Delta table',
        'anchor("reconcile", old_df, new_df, keys=["order_id"])  # two DataFrames',
    ],
    "debug":        'anchor("debug", result_df, upstreams={"orders": raw_df, "dim": dim_df}, keys=["id"], filter_expr="status = \'Active\'")',
    "trace_row":    'anchor("trace_row", output_df, keys=["order_id"], values={"order_id": 42}, upstream={"raw": raw_df, "dim": dim_df})',
    "evolve":       [
        'anchor("evolve", df, target_schema=target_df, subject="orders")  # from target schema',
        'anchor("evolve", df, coerce_ctx=coerce_result)  # from coerce_check output',
    ],
    "chain":        'anchor("chain", workflow_result, target="evolve")  # pipe one workflow into another',
    "help":         [
        'anchor("help")  # full API overview',
        'anchor("help", "profile_table")  # detailed help for one action',
        'anchor("help", "before a join")  # intent-based: what to use for a problem',
        'anchor("help", "workflow")  # common multi-step workflows',
    ],
    "sync":         'UNAVAILABLE — do not call; use a separately approved deployment process',
    "skill_loaded": 'anchor("skill_loaded", "skill-name")  # use each direct skill returned by the accepted task',
}


# ─── Workflows ────────────────────────────────────────────────────────────────
# Common multi-step patterns shown via anchor("help", "workflow").

_WORKFLOWS: dict[str, dict[str, str | list[str]]] = {
    "Bronze troubleshooting": {
        "when": "A bronze/raw table looks wrong or has unexpected data.",
        "steps": [
            'anchor("profile_table", "catalog.bronze.table")  # shape, nulls, types, full stats',
            'anchor("quality", df, subject="bronze.table", keys=["id"])  # automated checks',
            'anchor("case_file", df, column="problem_col", filter="nulls")  # isolate bad rows',
        ],
    },
    "Pre-join safety": {
        "when": "About to join two tables — check for issues first.",
        "steps": [
            'anchor("pre_join", left_df, right_df, keys=["id"])  # overlap, nulls, fanout',
            'anchor("coerce_check", left_df, right_df, keys=["id"], columns=["name"])  # value mismatches',
            'anchor("coerce_fix", df, coerce_result, dry_run=True)  # preview fixes',
            '# Now safe to join',
        ],
    },
    "New data source onboarding": {
        "when": "First time seeing a table or file — full investigation.",
        "steps": [
            'anchor("investigate", df, subject="source_name", mode="onboard")  # runs profile → quality → contract',
            '# Or step by step:',
            'anchor("profile_table", "catalog.schema.table")  # full stats',
            'anchor("quality", df, subject="source_name", keys=["id"])  # quality gate',
            'anchor("contract", df, subject="source_name", candidate_key_columns=["id"])  # schema contract',
        ],
    },
    "Compare table versions": {
        "when": "Something changed between loads — find out what.",
        "steps": [
            'anchor("schema_diff", old_df, new_df)  # column additions/removals/type changes',
            'anchor("diff", old_df, new_df, keys=["id"])  # row-level changes',
            'anchor("reconcile", old_df, new_df, keys=["id"])  # full audit: delta + watermark + partition + schema',
        ],
    },
    "Schema migration": {
        "when": "Source schema changed and you need to fix downstream.",
        "steps": [
            'anchor("schema_diff", old_df, new_df)  # see what changed',
            'anchor("evolve", df, target_schema=target_df, subject="table")  # auto-generate migration',
            '# evolve chains: schema_diff → schema_migrate → coerce_fix → validate',
        ],
    },
    "Data cleanup": {
        "when": "Profile showed issues — generate and apply a cleanup plan.",
        "steps": [
            'profile = anchor("profile_table", df, subject="table")  # identify issues',
            'plan = anchor("transform", profile, subject="table")  # generate cleanup plan',
            'result = anchor("apply_transform", df, plan, checkpoint=True)  # apply with rollback',
            'anchor("rollback", result, to="dedup")  # undo if needed',
            'anchor("unpersist", result)  # free Spark checkpoints when done',
        ],
    },
    "Row investigation": {
        "when": "A specific row has wrong values — trace it back to the source.",
        "steps": [
            'anchor("explain_row", output_df, keys=["id"], values={"id": 42}, upstream={"raw": raw_df})  # trace one row',
            'anchor("trace_row", output_df, keys=["id"], values={"id": 42}, upstream={"raw": raw_df, "dim": dim_df})  # full trace with pre_join + case_file',
            'anchor("microscope", df, "problem_column")  # deep-dive the column',
            'anchor("case_file", df, column="col", filter="where:id = 42")  # isolate the row',
        ],
    },
    "Debug empty results": {
        "when": "A query or join returned 0 rows — find out why.",
        "steps": [
            'anchor("diagnose_empty", result_df, upstreams={"src": src_df, "dim": dim_df}, keys=["id"])  # automated diagnosis',
            'anchor("debug", result_df, upstreams={"src": src_df, "dim": dim_df}, keys=["id"])  # full investigation workflow',
        ],
    },
    "Implementation task": {
        "when": "Starting a code change — full planning-to-completion flow.",
        "steps": [
            '# Managed bootstrap orientation already includes status + audit_history; do not repeat them',
            'anchor("new_session", name="feature_name", inline=True)',
            'task_result = anchor("task", "description", goal="intended outcome", mode="implementation", acceptance_criteria=["completion check"])',
            '# Review task_result["memory_context"]; acknowledge bounded selections or none',
            '# Read and register every direct skill in task_result["required_skills"]',
            '# Persist and review a Spec only when the accepted task policy requires one',
            'anchor("known_bad", changed_files=[...])  # before Python edits',
            '# Edit, verify, and register every changed path with anchor("touched", "path")',
            'anchor("preflight")  # required for Python changes',
            'anchor("test")  # required for Python changes',
            'anchor("review")  # required for changed files',
            'anchor("gate")  # check all obligations before finishing',
            'anchor("learning", "assess", outcome="nothing_reusable_learned")  # or assess real Observation IDs',
        ],
    },
    "End of session": {
        "when": "Wrapping up work — save progress and hand off.",
        "steps": [
            'anchor("review")  # check changeset: diffstat + untested + criteria',
            'anchor("gate")  # verify all obligations met',
            'anchor("checkpoint", label="session_end", learning_captures=[...], learning_assessment={"outcome": "observations_recorded"})',
            'anchor("snapshot", mode="handoff", summary="work done", state="in_progress")  # if continuing later',
        ],
    },
}

_ACTION_DETAILS: dict[str, list[str]] = {
    "problem": [
        '`link_spec`: link an implementation spec to the record\'s captured recommendation. '
        'Positional: anchor("problem", "link_spec", "<problem ID>", "<spec name>", ...); or keywords '
        'problem_id="<problem ID>", spec="<spec name>". Optional recommendation_revision (positive int, '
        'default the record revision). With write_version=2 pass expected_revision (or expected_sha256) from '
        '`show`. Precondition: the record passes check_readiness stage="recommendation": a nonblank '
        'recommendation, recommendation_evidence citing existing evidence IDs (E1, E2), and uncertainty. '
        'If not, `update` those fields first. Relinking the same spec writes nothing.',
    ],
    "project": [
        '`status` returns `artifact_contract.artifacts`: select an entry by `path` (for example '
        '`PROJECT.md`) and use its `absolute_path` only when `path_status="available"`. '
        'Bound-runtime discovery follows the active immutable project, not the legacy selector.',
        'These are read-only, point-in-time paths, not edit authority. Symlinked paths are unavailable; '
        'refresh discovery after rebootstrap or path replacement. Directory entries do not authorize arbitrary descendants.',
        '`artifacts` lists saved files through that registry; `read_artifact`, path="specs/NAME_SPEC.md", reads exact saved UTF-8 content. '
        'Lists use limit 1..200; text uses limit 1..32000 characters and next_offset plus expected_sha256=content_sha256. '
        'artifact_contract.native_contracts derives writer fields and readiness versions from core. '
        'Without runtime admission use anchor artifacts --home <home> --project <id>, anchor readiness, or anchor artifact-schema; '
        'Python APIs are odibi_anchor.artifacts.inspect_artifacts, inspect_readiness and inspect_artifact_contracts.',
    ],
    "touched": [
        'Relative paths always resolve against `target_root`, never `artifact_root` or the notebook cwd, '
        'regardless of execution mode. `path_resolution` reports the supplied and absolute registration path. '
        'Registration is not proof that bytes changed.',
        'For a managed artifact, read `anchor("project", "status", output_format="dict")` '
        '`artifact_contract.artifacts`, find its logical `path`, check `path_status="available"`, '
        'and call `anchor("touched", entry["absolute_path"], output_format="dict")`. '
        'Do not guess a user/host directory or silently redirect relative paths.',
        'Discovery and registration do not grant write authority, admit draft edits, or satisfy a gate. '
        'Preserve rejected registration and terminal history; a blocked closed task requires supported '
        'fresh continuation/replanning, not ledger clearing or retroactive qualification.',
    ],
    "workflow": [
        '`trail`: supply workflow_id or task_window_id for linked task, problem, specification, '
        'artifact, measurement, review, learning and delivery references. Saved evidence only.',
        '`list`: read-only discovery of saved workflows for the exact runtime project, roots and '
        'trust domain, including workflows whose producer has closed. Use offset (default 0) and '
        'limit (1-200, default 100); follow next_offset until null. Each returned summary verifies '
        'its saved event chain. Missing storage/domain is unavailable, not an empty history. '
        'Read the complete state with status(workflow_id=...). Without an ID, status describes '
        'only the current task; read_only_unphased never means no saved workflow exists. '
        'Discovery and status never bind, approve, qualify or grant authority.',
        '`create`: requires an accepted task in an explicit managed project/trust domain, `plan` '
        'and `request_id`. Start in read-only analysis. The draft grants no edit permission. '
        'Close the inquiry, then bind its `workflow_id` on a fresh producer task.',
        '`plan`: schema_version=1, goal, risk (low/medium/high), execution_mode. `create` and '
        '`replan` also require nonempty scope, explicit exclusions/constraints/risks/stop_conditions '
        'arrays, unresolved_decisions=[], destination, criteria and reconciliation. Declare exact source_paths '
        'or artifact_paths for candidate collection. A data_change plan declares data_paths: '
        'target-root-relative outputs, each a regular file or a Delta table directory (identified by its '
        'latest _delta_log commit), with destination {"kind": "data_outputs"}; optional source_paths '
        'add report or source file bytes. accept_plan records each output\'s before-write state '
        '(absent allowed) and `implemented` the written state. Optional required_children pin workflow_id '
        'and plan_sha256; required children must finish before parent qualification. '
        '`check_plan` (read-only, plan only, stores nothing) returns {ready, problems} with every '
        'problem accept_plan would refuse. `create` and `replan` refuse an unready plan with the '
        'same problems and store nothing, so a bound producer never goes stale on a fixing replan: '
        'fix them all with check_plan first. Draft create, replan and status results '
        'also carry acceptance_check {ready, problems}. A producer task that states no risk '
        'inherits the plan risk; an explicit lower risk is refused.',
        'Linked source plans retain plan.work_item from the planning task (or an explicit matching '
        'WI-YYYY-NNNN). accept_plan reuses the item\'s current request_plan_approval record, '
        'including exact fingerprint/dependencies, spec digest and assurance; no parallel approval. '
        'Replan retains the link. Source writes and candidate/evidence collection recheck freshness. '
        'On stale approval preserve work, refresh reviews/owner approval, replan and accept again '
        'from a fresh producer where the task binding changed. Unlinked standalone plans remain '
        'supported. check_plan is structural only; it does not certify owner approval.',
        'Artifact drafts retain a pre-plan byte/metadata baseline. Changed planned outputs '
        'cannot be admitted or laundered by registering them later. Ancillary planning notes '
        'remain writable; historical missing baselines require recovery, not backfilling. '
        'A takeover replan of changed prior-producer outputs requires explicit '
        'artifact_adoption_sha256 from the refusal context after inspecting its exact observations. '
        'Adoption retains prior admission, task, files and reason; it never grants passing evidence.',
        '`criteria`: unique id, expected and method. For method="pytest", test_targets is an '
        'exact list of relative paths/node IDs resolving inside the target root, never options '
        'or external paths; measure with anchor("test", target=[...], workflow_criterion="id", '
        'output_format="dict"). A pytest criterion qualifies only with zero failed, errors, '
        'skipped and xpassed; optional expected_xfailed (nonnegative int, default 0) declares the '
        'exact xfailed count. For method="artifact_sha256", expected_sha256 maps every '
        'artifact path to its expected hash; use check_artifact with criterion_id. Caller-authored '
        'results, grants and receipts are not accepted.',
        'method="command" (source_change, artifact_only, data_change): {"id", "method", "expected", '
        '"argv": [...], "environment"?, "cwd"?, "timeout_seconds"? (1-3600, default 600), '
        '"expected_exit_code"? (default 0)}. Measure with anchor("test", workflow_criterion="id", '
        'output_format="dict") and no target: argv runs once without a shell in the target root (or '
        'cwd under it); a leading "python" is the environment\'s interpreter. Satisfied when it '
        'exits with expected_exit_code before the timeout; evidence keeps the exit code, a redacted '
        'output tail, output SHA-256 and the environment. No test file is needed. method="review" '
        '{"id", "method", "expected"} is satisfied at qualify by the recorded workflow review; an '
        'open finding fails it. "environment" (pytest and command) names this host\'s portfolio '
        'projects.<id>.test_environments.<host>.<name>; without it the project test_python or '
        'Anchor\'s interpreter runs. With only artifact_sha256 file evidence, digests must cover '
        'every artifact path. Optional plan rigor (direct, compact, full): replan cannot lower or remove it.',
        'Producer order: edit, touched, preflight, test, review, commit, workflow `implemented`, '
        'measure each criterion, gate, learning assess, then hand off for workflow `review` and `qualify`. A gate '
        'before `implemented` (the gate response warns) leaves the task unable to produce a '
        'candidate; recover by replanning and binding a fresh producer. '
        'Check launch_requirements before editing. Plan readiness does not verify host capabilities.',
        'Workflow `review` takes review={"verdict": "approve"|"reject", "files_read": [relative paths], '
        '"criteria": [{"criterion_id", "checked", "result": "pass"|"fail", "reasoning"} for every plan '
        'criterion], "findings": [{"summary", "status": "open"|"resolved", "reasoning"}]}. Anchor checks '
        'every criterion is addressed, every cited file exists, at least one changed candidate file was '
        'read, and an approving verdict has no open finding or failed criterion. Anchor records the '
        'method it observed: same_session (the producer), separate_session_declared (a separate '
        'read-only review task in another session) or separate_session_enforced (a host-assigned '
        'reviewer). A reject verdict fails the review.',
        'Writes require output_format="dict"; transitions require the observed expected_generation '
        'and a unique request_id. Exact retries return historical acknowledgements, not new '
        'observations. Read status to refresh generation. A changed candidate never reuses evidence.',
        'Rework after review (avoids a dirty-worktree refusal): commit or keep nothing uncommitted and '
        'close the producer (review, gate, learning assess). With a clean worktree open a fresh '
        'producer with the same workflow_id and risk (no replan or accept_plan while the plan is '
        'unchanged), edit, touched, preflight, test, review, then `implemented`: it replaces the '
        'closed producer\'s candidate, drops its measurements and review (listed in '
        'superseded_candidates) and still measures scope from plan admission. Remeasure each '
        'criterion, close this producer, obtain a new independent workflow `review`, then `qualify`. A plan '
        'change still needs replan. While the old producer is open, rebind it instead.',
        '`implemented` freezes the observed candidate; qualify requires exact measured criteria, '
        'workflow review and producer gate/learning closure. The review method must meet the '
        'project\'s minimum for the plan risk (portfolio projects.<id>.review_minimum; default '
        'separate_session_declared for low and medium, separate_session_enforced for high). High-risk '
        'and full-rigor work never accept same_session. A review below the minimum stays recorded '
        'and qualify reports the shortfall.',
        '`prepare_delivery` grants no authority. request_delivery_approval obtains explicit human '
        'candidate-and-destination approval; verify_delivery independently reads that destination. '
        'A local_git_ref destination needs no approval: once qualified, update the ref and run '
        'verify_delivery. Only delivery_verified is complete. No command pushes, merges, publishes or deploys.',
        '`reconciliation`: declare requirements with unique id and method: qualification_criterion '
        'plus criterion_id, or producer_learning. Empty requirements need an explicit reason. '
        'Missing/unsupported contracts stay unavailable; missing evidence stays unsatisfied. '
        'Destination bytes alone never discharge these obligations; delivered is not completed.',
        '`destination`: managed_artifacts; github_ref with repository/ref; github_release with '
        'repository/tag; pypi_release with name/version; databricks_workspace_files with host; '
        'local_git_ref with ref (fully qualified branch or tag of the target repository, for a '
        'project with no remote; verify_delivery reads that local ref); data_outputs for a data_change '
        'plan (verify_delivery re-reads its data_paths in place). '
        'Only supported exact candidate/readback combinations qualify; workspace FILE bytes only, '
        'not arbitrary notebooks, jobs or tables. GitHub origin must match.',
        'Recovery: block(reason=..., blocker_kind=...) preserves evidence. outcome_unknown requires '
        'positive destination reconciliation, never blind retry. Revoke unused approval through '
        'human authority before replan/cancel; stale bindings remain inspectable. Rebind an '
        'interrupted task exactly with task_rebind. A handoff does not grant authority.',
        'Copy each plan criterion\'s `expected` text (or its id) into the producer task\'s '
        'acceptance_criteria: `review` then reports that criterion\'s workflow measurement status '
        'instead of a diff-keyword UNVERIFIED CRITERION finding.',
        'Planned work: in a bound source_change producer with an accepted plan, `touched` paths '
        'listed in the plan\'s exact source_paths do not count against the per-checkpoint file cap '
        'or the ungated-edit limit; unplanned paths still do. A checkpoint closes the producer '
        'before `implemented`, so add a missing path through replan, not checkpoint.',
        '`request_delivery_approval` and `revoke_delivery` accept `timeout_minutes`, an integer '
        'from 1 to 240 (default 30): the owner\'s response window. It grants no authority; a '
        'non-default value is part of the request identity for exact retries.',
        'Owner approval: the challenge is `APPROVE <64 hex>` (`REVOKE <64 hex>` to revoke). With '
        'Slack configured the request posts once, waits at most `wait_seconds` (0-120, default 0) '
        'and otherwise returns a `workflow_owner_approval` packet with `status: "pending"` and '
        'a check operation. Use a new request_id. Only a host-assigned owner can submit '
        '`in_session_approval` with `provider="chat_in_session"` or `databricks_in_session`. '
        'Plain clients recheck a recorded decision without submitting the challenge text. '
        'Without a remote channel the status is `approval_required`; after `timeout_minutes` it is '
        '`expired`: stop and report that approval is waiting. The first valid reply wins, the '
        'challenge is single use, and only an approved reply changes the workflow.',
        'Base moved (rebase or integration-branch update): the candidate is diffed from the '
        'producer\'s start HEAD and cannot be carried across. Supported procedure: (1) keep the old '
        'commits on a side branch (rebased onto the new base if useful) and move the worktree '
        'cleanly to the new base. (2) Replan from an accepted task bound to this workflow: the '
        'still-open producer, or, if it is closed or lost, a fresh source_change task with this '
        'workflow_id and explicit risk (replan never runs from a read-only or unbound task); an old '
        'task whose authority can no longer be restored closes with anchor("task_rebind", '
        'task_window_id=..., abandon=True, reason=...). (3) Close that task with review, gate, then '
        'learning assess (a source_change task closes only after its gate), or learning '
        'safe_stop(status="blocked", reason=...). (4) new_session, a fresh producer with the same '
        'workflow_id and explicit risk, accept_plan, known_bad, re-apply the change (for example '
        'git cherry-pick), touched every path, then continue the producer order above.',
    ],
    "task_rebind": [
        'Restores an interrupted open task. The result\'s `continuity` reports process state '
        'restored for that exact task window: touched registrations, the known_bad check, skill '
        'registrations and the spec link, each only where the current bytes equal the bytes '
        'recorded by this task. Anything not restored is listed with a reason and a copy-ready '
        'operation in `required_next_operations`. Restoration never grants authority.',
        '`diagnostics.open_windows` is a database-wide durable-open total across all routes, '
        'not the current actionable backlog; see open_windows_scope/open_windows_description. '
        'Different historical home identity alone does not exclude a legitimately restored task: '
        'exact-owner matching uses verified relocation evidence. Do not rebind merely to count tasks.',
        '`abandon=True` with `task_window_id` and a non-empty `reason` closes an exact-owner open '
        'task whose authority can no longer be restored (for example after its base was '
        'rewritten) and records it as `abandoned`. It needs no owner approval, restores nothing, '
        'refuses the current task and refuses any task that can still be rebound.',
    ],
    "test": [
        '`wait_seconds` opts into start-then-check: a finite number from 0 through 90. '
        'Pytest runs in a subprocess; if not finished within the wait, status and envelope.outcome '
        'are `running` (not passing test evidence). Copy `next_operation.copy_ready` to poll: '
        'it retains the same arguments and request_id and adds `poll=True`. The final poll '
        'records workflow measurement and session evidence in the caller, never a background thread. '
        'The wait can change between polls; test arguments and file bytes cannot. Without '
        'wait_seconds, test remains synchronous. A request_id is generated if omitted.',
        '`poll=True` only observes an existing request. After dispatcher restart or result eviction, '
        'the prior execution outcome is unknown. No rerun operation is supplied: reconcile the '
        'original execution with its owning host before considering a fresh run. A missing handle '
        'does not prove the original process stopped. In-flight duplicates never start another run. '
        'Keep the dispatcher alive and poll to completion; process-local results are not durable. '
        'The existing per-test and 600-second suite limits still apply.',
        '`request_id` (string, at most 128 characters) retains the completed result in this '
        'process. If a client times out, the server-side run continues; retry the identical call '
        'with the same request_id to receive the stored result (`request.replayed=True`) without '
        'rerunning. Changed arguments or changed-file bytes are rejected; use a new request_id. A '
        'workflow measurement is also retained in workflow status.',
        'Skipped tests report bounded `samples.skip_reasons`. A strict workflow criterion that '
        'fails on skips names `workflow_measurement.missing_dependencies` when the skips are '
        'missing optional modules.',
        '`workflow_criterion` naming a command criterion takes no target: the plan\'s argv runs '
        'synchronously (no wait_seconds or poll) and returns kind `command_run`. A criterion\'s '
        '`environment` selects a portfolio test environment (local, wsl or runtime) for pytest '
        'and command criteria; an unknown name is refused before anything runs.',
    ],
    "task": [
        'Choose preset="investigate", "quick_change", "change", "data_change" or "problem_solving". '
        'See anchor("help", "preset"). For quick_change give files and checks (workflow criteria), '
        'then commit locally and use learning close with run_checks=True. Inspect preset_contract and '
        'workflow review_minimum; workflow trail takes workflow_id or task_window_id.',
        'Refusals retain their original first message and error type and add `context.problems`: '
        'independent field/prerequisite failures with a problem and fix. `context.prerequisite_order` '
        'names missing startup steps in order. Preparation supplies shared field/readiness rules; '
        'missing intent, modes and authority are never fabricated in a corrected call.',
        '`scope`: one optional prose string describing the work boundary; it becomes the first '
        '`in_scope` entry. Use `in_scope=[...]` for lists and `repository_scope=[...]` for paths.',
        '`continuation=True` creates a fresh task window after the prior task in this process '
        'closed; it conflicts only with a `new_session` called since that closure.',
        '`workflow_id`: required with explicit managed project and trust_domain for fresh '
        'source-capable or substantive artifact tasks. Create a workflow draft during read-only '
        'analysis, close that task, bind a fresh producer, then accept_plan before edits. '
        'Low-risk direct artifacts without material assurance escalation stay lightweight_unphased; '
        'data-only unsupported collectors stay visibly unphased. Neither is delivery_verified.',
        '`memory_limit`: optional integer from 1 through 20 controlling how many ranked memories '
        'are selected at task acceptance (default 5). Feedback on ordinary selections is optional.',
        '`mode`: one of `analysis`, `data`, `debugging`, `decision`, `documentation`, `etl`, '
        '`greenfield`, `handoff`, `implementation`, `migration`, `pipeline`, `planning`, '
        '`reconciliation`, `refresh`, `retrospective`, `review`, `spec_creation`, or `testing`. '
        'The mode sets the execution mode and therefore what the task may change: '
        '`implementation`, `migration` and `pipeline` are `source_change`; `data`, `etl` and '
        '`refresh` are `data_change`; `documentation`, `decision`, `greenfield`, `handoff`, '
        '`planning`, `retrospective` and `spec_creation` are `artifact_only`; `analysis`, '
        '`debugging`, `reconciliation`, `review` and `testing` are `read_only`. A `source_change` '
        'mode requires a clean initial Git worktree. `pipeline` covers pipeline and configuration '
        'work (YAML, pipeline config) proven by command criteria; documentation in a repository '
        'is `documentation` with `execution_mode="source_change"`.',
        'Each mode is a contract: `anchor("help", "mode", "<mode>")` returns the fields to fill, '
        'the records to write, the accepted criteria, the review the rigor requires and the owner '
        'touchpoints; `anchor("help", "mode")` lists every mode. An accepted task carries the '
        'same contract for its profile as `mode_contract`; fill everything it asks for and follow '
        '`next_operation`.',
        '`repository_scope`: optional non-empty list of repository-relative path strings. It is '
        'not a prose string.',
    ],
    "learning": [
        '`close`: run the required gate, then assess. Supply outcome="nothing_reusable_learned" '
        'or lesson=plain prose or a capture object (session and task evidence linked automatically). '
        'For quick_change or change on a clean Git commit, run_checks=True explicitly runs the accepted '
        'plan’s command and pytest criteria, preflight and self-review. Separate review rules still apply. '
        'Optional `memory_feedback` runs ordered memory commands after the gate, before capture: '
        '`[{"command":"disposition", "memory_id":"...", "disposition":"applied", '
        '"reason":{"basis":"guided verification"}, "action":"checked scope"}, '
        '{"command":"evaluate", "memory_id":"...", "outcome":"helpful", '
        '"evidence":{"test":"scope check passed"}}]`. '
        'Pass not_consulted=True only if every remaining pending memory was unused and not consulted. '
        'Steps commit separately; inspect '
        'task_closure on refusal. This closes a task, not workflow delivery.',
        'Capture refusals collect independent payload and evidence-item defects in `context.problems` '
        'before any write, preserving the first message, error type and existing recovery schema. '
        'Fix all listed fields together; missing observations and evidence are never invented.',
        '`capture`: provide `observation_type` (`friction`, `blocker`, `near_miss`, '
        '`reusable_practice`, or `evidence_gap`), non-empty `summary` and `signal_key`; optional '
        '`impact` (`low`, `medium`, `high`, or `critical`, default `medium`), '
        '`applicability_scope` (`project_local`, `workbench`, or `cross_project`, default '
        '`workbench`), references, provenance, and `retry_latest=True`. `evidence` is required '
        'and must be a non-empty list of objects with `reference_type` and `reference`; each may '
        'also include `summary` and UTC `observed_at` ending in `Z`.',
        '`capture` `project_refs` cardinality follows `applicability_scope`: `workbench` '
        '(the default) takes none, `project_local` requires exactly one, and `cross_project` '
        'requires at least two. A single-project observation belongs in `workbench`.',
        '`capture` `evidence[].reference_type` must be one of `file`, `git_commit`, `problem`, '
        '`spec`, `test`, or `session`, and `reference` must match that type\'s form: `file` is a '
        'repo-relative path with an optional `#L12` or `#L12-L20` suffix; `git_commit` is a full '
        '40- or 64-character hex SHA; `problem` is `PRB-YYYY-NNNN`; `spec` is upper-case letters, '
        'digits and underscores; `test` is a `tests/...py` path with optional `::node` selectors; '
        '`session` is a slug of letters, digits, dots, colons and hyphens. None of these accept '
        'spaces, so put prose in the entry\'s `summary`.',
        '`capture` `provenance` is an object accepting only `source_action` and `source_version`.',
        '`capture` returns the new observation id at the top level as `observation_id`, and also '
        'at `item.item_id`. `deduped` is `True` when an existing observation matched instead. '
        'Collect `observation_id` from each capture and pass the list to `assess`.',
        '`assess`: provide `outcome="observations_recorded"` with `observation_ids`, or '
        '`outcome="nothing_reusable_learned"` without them; optional `notes`, `actor_kind` '
        '(`agent` or `human`), `actor_ref`, and `retry_latest=True`. The result explains each '
        'semantic projection decision and supplies the next managed operation.',
        '`assess` and `close`: ordinary memory dispositions and evaluations are optional. '
        'Missing feedback stays unknown, never inferred as not_consulted. Mandatory guidance '
        'and safety checks still apply. To record feedback separately, use '
        '`anchor("memory", "disposition", memory_id="...", disposition="applied|irrelevant|'
        'not_consulted|suspect|superseded", reason={...})`, where `reason` is an object, not a string. When all '
        'pending selections are irrelevant, use a single call with `all_pending=True` rather than '
        'looping.',
        '`triage`: cross-project widening is human-only. Follow the assessed observation\'s '
        '`next_operation`, preserve its expected source version and evidence; never create '
        'memory through SQLite. Every decision requires `actor_kind="human"`, `actor_ref`, '
        '`decision_source`, and a non-empty `rationale`.',
        'Triage derive decisions (`derive_lesson`, `derive_watch`, `derive_improvement`) take '
        '`source_item_ids`, `expected_source_versions`, `summary`, `evidence` and optional '
        '`impact`, `applicability_scope`, `project_refs`, `work_package_refs`, '
        '`environment_refs`, `provenance`. They create one linked lesson, watch item, or '
        'improvement candidate and retire each open or deferred source observation with an '
        'event citing the derived item, so it leaves the open queue; `source_transitions` '
        'reports the new source versions. An exact replay returns `deduped=True`.',
        'Triage status decisions take one `item_id` with its `expected_version` and create no '
        'item: `dismiss` records "do not promote" for an open or deferred observation (for '
        'example a duplicate) as status `rejected`; `defer` and `reopen` park and restore an '
        'item; `reject` and `retire` close any item and withdraw its semantic projection. '
        'Evidence, lineage, and event history are kept. An unsupported decision or field is '
        'refused with `context.problems` naming the field and the allowed values.',
        '`safe_stop`: after the learning assessment has closed, terminate an accepted task with '
        'keyword-only `status` (`blocked` or `failed`) and a non-empty `reason`; optional '
        '`unavailable_evidence` is a list of strings. A successful gate cannot be safe-stopped.',
    ],
    "memory": [
        '`query`: use existing filters with `limit` and `offset` to page the final relevance-ranked '
        'matches. The response metrics include `total_matches`, `returned_count`, `offset`, '
        '`next_offset`, and `has_more`.',
        '`memory_id`: retrieve one exact record with `anchor("memory", memory_id="...")`. Use it '
        'when a blocking message or an assess projection decision hands you an id: a free-text '
        '`query` for that id finds nothing, because the id is not part of the entry content. '
        'This is a lookup, not a search: it is not relevance-ranked. It resolves only within '
        'your authorized scope — the active project plus shared (`all`) memories, and only '
        'retrievable statuses (`candidate`, `active`, `confirmed`). An id belonging to another '
        'project, or to a retired or archived entry, reports as not found rather than crossing '
        'that boundary. The result is '
        '`{"kind": "memory_entry", "found": bool, "entries": [...], "count": int}`; an unknown id '
        'returns `found=False` with empty `entries` and a `reason`, never an unrelated match.',
        '`apply`: identify one task selection with `selection_id` or `memory_id`; '
        'provide non-empty `action` and optional JSON-object `context`.',
        '`disposition`: identify one pending selection with `selection_id` or `memory_id`; '
        'provide `disposition` (`applied`, `irrelevant`, `not_consulted`, `suspect`, or `superseded`) and a '
        'non-empty JSON-object `reason`. An `applied` disposition also records `action` and '
        'optional `context`. Use `all_pending=True` only with `irrelevant` or `not_consulted`.',
        '`evaluate`: identify one unevaluated application with `application_id`, or the unique '
        'one for `memory_id`; provide `outcome` (`helpful`, `not_helpful`, `harmful`, or '
        '`superseded`) and a non-empty JSON-object `evidence`.',
        '`diagnostics`: inspect lifecycle counts and rates within the active project.',
        '`promotion`: use `command="inspect|evaluate|verify|attest|request_owner_activation|'
        'request_owner_confirmation|withdraw|quarantine|retire|supersede"`. On Databricks, explicitly set '
        '`provider="databricks_in_session"` to choose the lower-assurance two-step challenge '
        'even when Slack is configured; omitted `provider` preserves the default provider order. '
        'On any host, `provider="chat_in_session"` runs the same two-step challenge for a reply '
        'the owner typed in the chat session (lower assurance).',
        'For a candidate with no promotion event, reject it directly with '
        '`anchor("reject", "<memory_id>")`; `withdraw` and `quarantine` only reverse an existing '
        'promotion event. A Databricks approval result includes the exact second call under '
        '`next_operation.copy_ready`, mapping `approval_response` to `in_session_approval`.',
        'To correct or retire inaccurate guidance, including a legacy active or confirmed memory '
        'with no promotion history, ask the owner: `command="retire"` with `memory_id` and a '
        'non-empty JSON-object `reason` sets status `retired`; `command="supersede"` also takes '
        '`replacement_id`, a retrievable memory in the same project, and sets status '
        '`superseded` with `superseded_by` linking the replacement. Both use the same owner '
        'challenge and `provider`/`in_session_approval` flow as owner promotion, record an '
        'immutable owner receipt (listed by `inspect` under `owner_retirements`), append a '
        'safety withdrawal event when promotion history exists, and stop the memory from being '
        'selected into new tasks. A replay after success returns `status="existing"`.',
        '`project="all"` means relevance-ranked eligibility across managed projects, not '
        'unconditional injection into every task. Owner promotion of such shared memories is '
        'bound to the boot-verified portfolio work authority.',
        'Lifecycle `reason`, `context`, and `evidence` values are JSON objects, not strings.',
        '**Lifecycle examples:**',
        '`anchor("memory", "apply", memory_id="...", action="used convention", '
        'context={"file": "src/job.py"})`',
        '`anchor("memory", "disposition", memory_id="...", disposition="irrelevant", '
        'reason={"reason": "not applicable"})`',
        '`anchor("memory", "disposition", all_pending=True, disposition="irrelevant", '
        'reason={"reason": "none applied"})  # one call; never loop all-irrelevant selections`',
        '`anchor("memory", "evaluate", memory_id="...", outcome="helpful", '
        'evidence={"test": "passed"})`',
    ],
}


def build_help_text(
    target: str | None,
    action_funcs: Mapping[str, Callable[..., Any]] | None = None,
) -> str:
    """Build the help text for anchor("help") or anchor("help", "action_name").

    Supports four modes:
        anchor("help")                  -- grouped overview of all actions
        anchor("help", "action_name")   -- detailed signature + example for one action
        anchor("help", "before a join") -- intent-based lookup (what do I use for X?)
        anchor("help", "workflow")      -- common multi-step workflows

    Args:
        target: Action name, intent phrase, "workflow", or None for overview.
        action_funcs: Mapping of action->underlying callable for signature
            introspection. Pass None to skip signature details.

    Returns:
        Formatted help text string.
    """
    if not target:
        return _build_overview()
    if target == "workflow":
        return _build_action_detail(target, action_funcs) + "\n\n" + _build_workflows()
    # An exact action/tool name always gets its own detail page — check both the
    # documented signatures AND the introspectable callables (registered tools
    # like suggest_rules live only in action_funcs). This must precede intent
    # matching, else a real tool name fuzzy-matches an unrelated intent page.
    if target in DISPATCH_SIGS or (action_funcs and target in action_funcs):
        return _build_action_detail(target, action_funcs)
    intent_result = _match_intent(target)
    if intent_result:
        return intent_result
    return _build_action_detail(target, action_funcs)


# Parameters the dispatcher supplies itself. Help must not list them: agents copy
# help's signature, and a caller-supplied value is refused ("got multiple values
# for argument 'path'") or silently discarded (gate builds its evidence from the
# session).
_SERVER_SUPPLIED: Mapping[str, frozenset[str]] = MappingProxyType({
    "workflow": frozenset({"path", "session_state"}),
    "work_item": frozenset({"artifact_root", "_task_window_id"}),
    "gate": frozenset({
        "actions_taken", "files_changed", "files_created", "obligations_paid",
        "verification_record", "skip_timing_verification", "_timings_override",
    }),
})


def _build_action_detail(
    target: str,
    action_funcs: Mapping[str, Callable[..., Any]] | None,
) -> str:
    """Build detailed help for a single action."""
    has_sig = bool(action_funcs and target in action_funcs)
    if target not in DISPATCH_SIGS and not has_sig:
        return f"Unknown action: '{target}'. Run anchor(\"help\") for all actions."

    lines = [f'## anchor("{target}")\n']
    if target in DISPATCH_SIGS:
        lines.append(f"**Usage:** `{DISPATCH_SIGS[target]}`\n")

    # Try to get the underlying function's full signature
    if action_funcs and target in action_funcs:
        try:
            hidden = {"self", "root"} | _SERVER_SUPPLIED.get(target, frozenset())
            sig = inspect.signature(action_funcs[target])
            sig = sig.replace(parameters=[p for p in sig.parameters.values() if p.name not in hidden])
            lines.append(
                f"**Full signature:** `{action_funcs[target].__name__}{sig}`\n"
            )
            # Extract parameter docs
            params = []
            for name, param in sig.parameters.items():
                if name == "output_format":
                    continue
                default = (
                    f" = {param.default!r}"
                    if param.default is not inspect.Parameter.empty
                    else ""
                )
                kind = (
                    "required"
                    if param.default is inspect.Parameter.empty
                    and param.kind
                    not in (param.VAR_POSITIONAL, param.VAR_KEYWORD)
                    else "optional"
                )
                params.append(f"  - `{name}`{default} ({kind})")
            if params:
                lines.append("**Parameters:**\n" + "\n".join(params))
        except (ValueError, TypeError):
            lines.append("*(signature not introspectable)*")

    if target in _ACTION_DETAILS:
        lines.append("\n**Subcommands:**\n")
        for detail in _ACTION_DETAILS[target]:
            lines.append(f"  - {detail}")

    if target in {"problem", "work_item", "spec"}:
        from odibi_anchor._dispatcher._managed_record_schema import native_artifact_contracts

        contracts = native_artifact_contracts()
        lines.append("\n**Saved-record contract:** Text fields take strings; tables take a list of objects "
                     "whose keys are the listed columns. Discovery and readiness grant no write authority.")
        lines.append("```json\n" + json.dumps({
            "schema_version": contracts["schema_version"],
            "record": contracts["records"][target],
            "fields": contracts.get(target, {}),
            "writes": contracts["writes"],
            "readiness": contracts["readiness"],
        }, indent=2) + "\n```")

    # Add examples if available
    if target in _EXAMPLES:
        example = _EXAMPLES[target]
        if isinstance(example, list):
            lines.append("\n**Examples:**\n")
            for ex in example:
                lines.append(f"  - `{ex}`")
        else:
            lines.append(f"\n**Example:** `{example}`")

    return "\n".join(lines)


def _match_intent(query: str) -> str | None:
    """Match a free-text query against the intent map.

    Tries exact match first, then keyword matching.
    Returns formatted help text or None.
    """
    query_lower = query.lower().strip()

    # Exact intent match
    if query_lower in _INTENT_MAP:
        return _format_intent(query_lower, _INTENT_MAP[query_lower])

    # Keyword match -- collect all matching intents
    matches: list[str] = []
    for keywords, intent_key in _INTENT_KEYWORDS:
        if any(kw in query_lower for kw in keywords) and intent_key not in matches:
            matches.append(intent_key)

    if not matches:
        return None

    if len(matches) == 1:
        return _format_intent(matches[0], _INTENT_MAP[matches[0]])

    # Multiple matches -- show all
    lines = [f'# What to use for: "{query}"\n']
    for intent_key in matches:
        entry = _INTENT_MAP[intent_key]
        actions = entry["use"]
        lines.append(f"**{intent_key}**")
        for act in actions:
            sig = DISPATCH_SIGS.get(act, f'anchor("{act}")')
            lines.append(f"  - `{sig}`")
        lines.append(f"  {entry['tip']}\n")
    return "\n".join(lines)


def _format_intent(intent_key: str, entry: dict) -> str:
    """Format a single intent match as help text."""
    actions = entry["use"]
    lines = [f'# What to use for: "{intent_key}"\n']
    lines.append(f"**Tip:** {entry['tip']}\n")
    lines.append("**Actions:**\n")
    for act in actions:
        sig = DISPATCH_SIGS.get(act, f'anchor("{act}")')
        lines.append(f"  - `{sig}`")
    lines.append("")
    lines.append('Run `anchor("help", "action_name")` for full signature.')
    return "\n".join(lines)


def _build_overview() -> str:
    """Build the grouped overview of all actions."""
    lines = ["# anchor() API Reference\n"]
    lines.append('Tip: `anchor("help", "before a join")` -- ask what to use for a problem.')
    lines.append('     `anchor("help", "action_name")` -- detailed signature + example for one action.')
    lines.append('     `anchor("help", "workflow")` -- common multi-step workflows.\n')
    for group_name, actions in ACTION_GROUPS.items():
        lines.append(f"## {group_name}\n")
        for act in actions:
            sig = DISPATCH_SIGS.get(act, f'anchor("{act}")')
            lines.append(f"- `{sig}`")
        lines.append("")
    return "\n".join(lines)


def _build_workflows() -> str:
    """Build the workflow reference showing common multi-step patterns."""
    lines = ["# anchor() Common Workflows\n"]
    lines.append("Multi-step patterns for common data engineering tasks.\n")
    for name, workflow in _WORKFLOWS.items():
        lines.append(f"## {name}\n")
        lines.append(f"**When:** {workflow['when']}\n")
        lines.append("```python")
        for step in workflow["steps"]:
            lines.append(step)
        lines.append("```\n")
    return "\n".join(lines)
