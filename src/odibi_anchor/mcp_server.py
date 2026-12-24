"""MCP server for odibi_anchor — exposes anchor() tools via FastMCP.

Usage:
    python -m odibi_anchor.mcp_server          # stdio transport (default)
    fastmcp run odibi_anchor.mcp_server:mcp    # or via fastmcp CLI

Environment variables:
    ANCHOR_PROJECT_ID    — explicit managed project ID (preferred)
    ANCHOR_PROJECT_ROOT  — target-root hint used for exact registry discovery
    ANCHOR_ALLOW_LEGACY_SELECTOR — set to ``1`` only for legacy selector fallback
"""
from __future__ import annotations

import contextlib
import functools
import json
import os
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal, TypeAlias

# Force UTF-8 on Windows so Unicode symbols (✓, ✗, ▶, …) survive stdio transport
if sys.platform == "win32":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import BeforeValidator, StrictInt
from pydantic.json_schema import SkipJsonSchema

from odibi_anchor._dispatcher._dispatch_table import ACTION_GROUPS, DISPATCH_SIGS
from odibi_anchor._dispatcher._envelope import compact_task_result, execute_with_envelope
from odibi_anchor._dispatcher._request_adapter import (
    RequestError,
    decode_json_document,
    error_information,
    normalize_request,
)
from odibi_anchor._mcp_types import (
    LearningEvidence,
    LearningProvenance,
    WorkflowPlan,
    WorkflowReview,
)
from odibi_anchor._recovery import attach_recovery
from odibi_anchor._utils._output_hints import estimate_tokens
from odibi_anchor.planning.task_execution_context import TaskMode, TaskPriority

# ─── Server instance ─────────────────────────────────────────────────────────
mcp = FastMCP("odibi-anchor")

# ─── Bootstrap anchor() dispatcher ───────────────────────────────────────────────
_CW = None
_ROOT = None
_ROUTE_BINDING = None
_HOST_ADAPTER = None
_GATEWAY_LOCK = threading.RLock()

_TELEMETRY_STAGES = (
    "gateway_lock_wait", "bootstrap", "normalization_resolution", "dispatch",
    "response_preparation", "serialization", "connection_cleanup",
)


def _validate_response_version(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value not in (1, 2):
        raise ValueError("response_version must be 1 or 2")
    return value


def _validate_response_detail(value: Any) -> str:
    if not isinstance(value, str) or value not in {"compact", "full"}:
        raise ValueError("response_detail must be 'compact' or 'full'")
    return value


def _validate_telemetry_version(value: Any) -> int | None:
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, int) or value != 1
    ):
        raise ValueError("telemetry_version must be 1 or None")
    return value


# FastMCP 4 validates with ``strict=False``, which overrides ``StrictInt``.
# Before-validation preserves the raw provider input; direct calls reuse these helpers below.
_ResponseVersion: TypeAlias = Annotated[StrictInt, BeforeValidator(_validate_response_version)]
_ResponseDetail: TypeAlias = Annotated[str, BeforeValidator(_validate_response_detail)]
_TelemetryVersion: TypeAlias = Annotated[StrictInt, BeforeValidator(_validate_telemetry_version)]


@dataclass
class _McpTelemetry:
    """Bounded, request-local MCP server timing state."""

    started_ns: int
    stages_ms: dict[str, float | None] = field(
        default_factory=lambda: dict.fromkeys(_TELEMETRY_STAGES),
    )
    routing_status: str = "not_needed"
    routing_elapsed_ms: float | None = None

    def elapsed_ms(self, started_ns: int) -> float:
        return round((time.perf_counter_ns() - started_ns) / 1_000_000, 3)

    @contextlib.contextmanager
    def stage(self, name: str):
        started_ns = time.perf_counter_ns()
        try:
            yield
        finally:
            self.stages_ms[name] = self.elapsed_ms(started_ns)


def _close_memory_connections() -> None:
    """Release SQLite handles between persistent MCP requests."""
    from odibi_anchor.codebase._memory_db import close_all_dbs

    close_all_dbs()


def _legacy_selector_enabled() -> bool:
    """Return the explicitly requested server compatibility mode."""
    value = os.environ.get("ANCHOR_ALLOW_LEGACY_SELECTOR")
    if value is None:
        return False
    if value != "1":
        raise RuntimeError("ANCHOR_ALLOW_LEGACY_SELECTOR must be '1' when enabled")
    return True


def _resolve_server_binding(anchor_home: str, target_hint: str | None):
    """Resolve one immutable process binding before constructing the dispatcher."""
    from odibi_anchor._dispatcher._project import resolve_route_binding

    runtime_id = os.environ.get("ANCHOR_RUNTIME_INSTANCE_ID") or f"mcp:{uuid.uuid4()}"
    binding = resolve_route_binding(
        anchor_home,
        project=os.environ.get("ANCHOR_PROJECT_ID"),
        target_hint=target_hint,
        allow_legacy_selector=_legacy_selector_enabled(),
        runtime_instance_id=runtime_id,
    )
    if binding is None:
        raise RuntimeError(
            "MCP server requires ANCHOR_PROJECT_ID, a uniquely registered ANCHOR_PROJECT_ROOT, "
            "or explicit ANCHOR_ALLOW_LEGACY_SELECTOR=1 with a remembered project"
        )
    return binding


def _initialize_dispatcher(*, reset: bool) -> Any:
    """Initialize MCP routing from the currently selected Odibi Anchor project.

    Args:
        reset: Whether to clear the prior process session before initialization.

    Returns:
        Newly initialized Odibi Anchor dispatcher.
    """
    global _CW, _ROOT, _ROUTE_BINDING

    from odibi_anchor._dispatcher._boot import (
        _installed_boot_authority,
        resolve_boot_environment,
        resolve_installed_project_bootstrap,
    )
    from odibi_anchor._utils._session_state import (
        reset_session_state,
        uninstall_write_guard,
    )

    if reset:
        reset_session_state()
    # Release process-global resources before init() evicts package modules.
    _close_memory_connections()
    uninstall_write_guard()
    _CW = None
    _ROOT = None
    _table_cache.clear()

    from odibi_anchor.bootstrap import init, init_host

    project_root = os.environ.get("ANCHOR_PROJECT_ROOT")
    boot_environment = resolve_boot_environment()
    runtime_paths = boot_environment["runtime_paths"]
    installed_bootstrap = None
    if not runtime_paths.source_checkout and project_root is not None:
        installed_bootstrap = resolve_installed_project_bootstrap(project_root, os.environ)
        installed_bootstrap.runtime_paths.anchor_home.mkdir(parents=True, exist_ok=True)
        installed_bootstrap.memory_db.parent.mkdir(parents=True, exist_ok=True)
        anchor_home = str(installed_bootstrap.runtime_paths.anchor_home)
        target_hint = str(installed_bootstrap.canonical_target)
    else:
        anchor_home = str(runtime_paths.anchor_home)
        target_hint = project_root
    if _ROUTE_BINDING is None:
        _ROUTE_BINDING = _resolve_server_binding(anchor_home, target_hint)
    restored_environment: dict[str, str | None] = {}
    if installed_bootstrap is not None:
        validated_environment = {
            "ANCHOR_PROJECT_ROOT": str(installed_bootstrap.canonical_target),
            "ANCHOR_HOME": str(installed_bootstrap.runtime_paths.anchor_home),
            "ANCHOR_MEMORY_DB": str(installed_bootstrap.memory_db),
            "_CW_BOOT_CONFIG_ROOT": str(installed_bootstrap.canonical_target),
        }
        restored_environment = {
            name: os.environ.get(name) for name in validated_environment
        }
        os.environ.update(validated_environment)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            if _HOST_ADAPTER is None:
                candidate_cw, candidate_root, _ = init(route_binding=_ROUTE_BINDING, output_format="dict")
            else:
                dispatcher, candidate_root, _, host = init_host(route_binding=_ROUTE_BINDING, output_format="dict")
                candidate_cw = _HOST_ADAPTER(dispatcher, host, _ROUTE_BINDING)
        if installed_bootstrap is not None:
            runtime = candidate_cw("status", output_format="dict")["runtime"]
            from odibi_anchor._dispatcher._boot import _ENV as effective_environment

            expected_home = installed_bootstrap.runtime_paths.anchor_home
            expected_artifact_root = Path(_ROUTE_BINDING.artifact_root)
            effective_runtime_paths = effective_environment["runtime_paths"]
            if (
                Path(candidate_root).resolve(strict=False) != installed_bootstrap.canonical_target
                or Path(runtime["artifact_root"]).resolve(strict=False)
                != expected_artifact_root
                or Path(runtime["target_root"]).resolve(strict=False)
                != installed_bootstrap.canonical_target
                or effective_runtime_paths.source_checkout
                != installed_bootstrap.runtime_paths.source_checkout
                or Path(effective_runtime_paths.resource_root).resolve(strict=False)
                != installed_bootstrap.runtime_paths.resource_root
                or Path(effective_runtime_paths.instructions_file).resolve(strict=False)
                != installed_bootstrap.runtime_paths.instructions_file
                or Path(effective_runtime_paths.skills_dir).resolve(strict=False)
                != installed_bootstrap.runtime_paths.skills_dir
                or Path(effective_runtime_paths.tools_dir).resolve(strict=False)
                != installed_bootstrap.runtime_paths.tools_dir
                or Path(effective_runtime_paths.anchor_home).resolve(strict=False) != expected_home
                or Path(effective_environment["skills_dir"]).resolve(strict=False)
                != installed_bootstrap.runtime_paths.skills_dir
                or Path(effective_environment["tools_dir"]).resolve(strict=False)
                != installed_bootstrap.runtime_paths.tools_dir
                or Path(effective_environment["memory_db"]).expanduser().resolve(strict=False)
                != installed_bootstrap.memory_db
                or _installed_boot_authority(effective_environment)
                != installed_bootstrap.authority
            ):
                raise RuntimeError(
                    "installed orb bootstrap effective runtime does not match validated paths"
                )
        _CW, _ROOT = candidate_cw, candidate_root
    except Exception:
        _CW = None
        _ROOT = None
        _close_memory_connections()
        raise
    finally:
        for name, value in restored_environment.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    _close_memory_connections()
    return _CW


def _boot() -> Any:
    """Lazily bootstrap the anchor dispatcher on first tool call.

    The anchor *bootstrap* prints a banner to stdout. On the stdio MCP transport
    stdout IS the JSON-RPC channel, so we redirect that banner to stderr during
    init(). We do NOT wrap every anchor() call in redirect_stdout: that globally
    swaps sys.stdout for the duration of the call, which races/deadlocks with
    FastMCP's stdio transport writing the response (manifests as the tool call
    hanging with no reply). anchor() actions return data rather than printing, so the
    one-time boot redirect is sufficient to keep the protocol stream clean.
    """
    if _CW is None:
        # A server process may be reused after an in-process client/test. Reset
        # exactly once at MCP boot; subsequent calls intentionally share a
        # session until anchor("new_session") rotates its identity.
        _initialize_dispatcher(reset=True)
    return _CW


# ─── DataFrame resolver ─────────────────────────────────────────────────────
# MCP callers cannot send DataFrames, so the gateway resolves table references, but
# only for parameters that an action takes as a table. Every other argument reaches
# the dispatcher unchanged, as it does in-process and through the CLI (issue #28).
_DATA_FILE_EXTENSIONS = (".csv", ".parquet", ".json")
_TABLE = "table"  # must arrive as a DataFrame: data file via pandas, dotted name via Spark
_TABLE_OR_NAME = "table_or_name"  # the action reads table names itself: data files only
_TABLE_MAPPING = "table_mapping"  # name -> table reference, each resolved as _TABLE

# Request locations, as named by normalize_request, that accept tables per action.
_TABLE_PARAMETERS: dict[str, dict[str, str]] = {
    "profile_table": {"args[0]": _TABLE_OR_NAME},
    "investigate": {"args[0]": _TABLE_OR_NAME},
    "microscope": {"args[0]": _TABLE},
    "case_file": {"args[0]": _TABLE},
    "quality": {"args[0]": _TABLE, "kwargs.df": _TABLE},
    "validate": {"args[0]": _TABLE, "kwargs.df": _TABLE},
    "duplicate": {"args[0]": _TABLE, "kwargs.df": _TABLE},
    "contract": {"args[0]": _TABLE, "kwargs.df": _TABLE},
    "apply_transform": {"args[0]": _TABLE, "kwargs.df": _TABLE},
    "coerce_fix": {"args[0]": _TABLE, "kwargs.df": _TABLE},
    "suggest_rules": {"args[0]": _TABLE, "kwargs.df": _TABLE},
    "diff": {"args[0]": _TABLE, "args[1]": _TABLE, "kwargs.old_df": _TABLE, "kwargs.new_df": _TABLE},
    "schema_diff": {"args[0]": _TABLE, "args[1]": _TABLE, "kwargs.old_df": _TABLE, "kwargs.new_df": _TABLE},
    "coerce_check": {"args[0]": _TABLE, "args[1]": _TABLE, "kwargs.old_df": _TABLE, "kwargs.new_df": _TABLE},
    "reconcile": {"args[0]": _TABLE, "args[1]": _TABLE},
    "evolve": {"args[0]": _TABLE, "args[1]": _TABLE, "kwargs.df": _TABLE},
    "pre_join": {"args[0]": _TABLE, "args[1]": _TABLE, "kwargs.left_df": _TABLE, "kwargs.right_df": _TABLE},
    "pre_merge": {
        "args[0]": _TABLE, "kwargs.source_df": _TABLE,
        "args[1]": _TABLE_OR_NAME, "kwargs.target": _TABLE_OR_NAME,
    },
    "watermark": {
        "args[0]": _TABLE_OR_NAME, "args[1]": _TABLE_OR_NAME,
        "kwargs.source": _TABLE_OR_NAME, "kwargs.target": _TABLE_OR_NAME,
    },
    "diagnose_empty": {"args[0]": _TABLE, "kwargs.result_df": _TABLE, "kwargs.upstreams": _TABLE_MAPPING},
    "debug": {
        "args[0]": _TABLE, "kwargs.result_df": _TABLE, "kwargs.upstreams": _TABLE_MAPPING,
        "kwargs.target": _TABLE_OR_NAME,
    },
    "explain_row": {"args[0]": _TABLE, "kwargs.output_df": _TABLE, "kwargs.upstream": _TABLE_MAPPING},
    "trace_row": {"args[0]": _TABLE, "kwargs.output_df": _TABLE, "kwargs.upstream": _TABLE_MAPPING},
}

# path -> ((st_mtime_ns, st_size, st_ino), DataFrame); a stat change forces a re-read.
_table_cache: dict[str, tuple[tuple[int, int, int], Any]] = {}


def _read_data_file(path: str, ext: str) -> Any:
    """Read a csv/parquet/json file with pandas, reusing it while its stat identity holds."""
    try:
        stat = os.stat(path)
    except OSError:
        identity = None  # remote URL or missing file: read uncached and let pandas report
    else:
        identity = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        cached = _table_cache.get(path)
        if cached is not None and cached[0] == identity:
            return cached[1]
    import pandas as pd

    readers = {".csv": pd.read_csv, ".parquet": pd.read_parquet, ".json": pd.read_json}
    df = readers[ext](path)
    if identity is not None:
        _table_cache[path] = (identity, df)
    return df


def _resolve(table_ref: str) -> Any:
    """Resolve a reference that must reach the action as a DataFrame.

    A data-file extension is read with pandas (no pyspark import); otherwise a dotted
    ``catalog.schema.table`` name is read from an active SparkSession. Spark tables are
    not cached because they carry no file identity to validate.
    """
    ext = os.path.splitext(table_ref)[1].lower()
    if ext in _DATA_FILE_EXTENSIONS:
        return _read_data_file(table_ref, ext)
    if "." in table_ref:
        try:
            from pyspark.sql import SparkSession

            spark = SparkSession.getActiveSession()
            if spark is not None:
                return spark.table(table_ref)
        except Exception:
            pass
    raise ValueError(
        f"Cannot resolve '{table_ref}': extension '{ext}' is not csv/parquet/json, "
        "and no active Spark table matches."
    )


def _resolve_or_passthrough(table_ref: str) -> Any:
    """Read a data-file reference; pass any other reference (e.g. a Delta table name)
    through unchanged for actions that read table names themselves."""
    ext = os.path.splitext(table_ref)[1].lower()
    if ext in _DATA_FILE_EXTENSIONS:
        return _read_data_file(table_ref, ext)
    return table_ref


def _resolve_upstreams(mapping: dict[str, Any]) -> dict[str, Any]:
    """Resolve a dict of name → table_ref into name → DataFrame."""
    return {name: _resolve(ref) if isinstance(ref, str) else ref for name, ref in mapping.items()}


def _resolve_request_value(action: str, value: Any, location: str) -> Any:
    """Resolve allowlisted table parameters for ``action``; pass everything else through."""
    kind = _TABLE_PARAMETERS.get(action, {}).get(location)
    if kind is None:
        return value
    try:
        if kind == _TABLE_MAPPING:
            return _resolve_upstreams(value) if isinstance(value, dict) else value
        if not isinstance(value, str):
            return value
        if kind == _TABLE_OR_NAME:
            return _resolve_or_passthrough(value)
        return _resolve(value)
    except ValueError:
        return value
    except ImportError as exc:
        parameter = location.removeprefix("kwargs.")
        missing = exc.name or "a reader dependency"
        raise attach_recovery(
            RuntimeError(
                f"Table parameter '{parameter}' of action '{action}' names a data file, but "
                f"reading it requires {missing}, which is not importable in this Anchor "
                f"environment ({exc}). Classification: missing optional dependency; the "
                "request was not dispatched. Install the missing module in the Anchor "
                "environment (pandas is provided by the odibi-anchor[pandas] extra), or "
                "pass a table reference the action can read without it."
            ),
            error_code="table_input_dependency_unavailable",
            context={
                "action": action,
                "parameter": parameter,
                "location": location,
                "value": value if isinstance(value, str) else None,
                "missing_module": exc.name,
                "classification": "missing_optional_dependency",
            },
        ) from exc


def _fmt(result: Any) -> str:
    """Format a anchor() result for MCP text output.

    Compact JSON (no indent): the consumer is an LLM, so pretty-print whitespace
    is pure token cost — it roughly doubled the payload (a composed workflow blew
    past the response limit on whitespace alone) and made the engine's
    ``output_tokens_estimate`` (computed on compact JSON) read ~2x low versus the
    transported string. Compact output keeps the two in agreement.
    """
    if isinstance(result, dict):
        return json.dumps(result, default=str, separators=(",", ":"))
    return str(result)


def _passthrough(kwargs: dict[str, Any], **named: Any) -> dict[str, Any]:
    """Build kwargs dict from named args, skipping None values."""
    for key, val in named.items():
        if val is not None:
            kwargs[key] = val
    return kwargs


def _refresh_after_project_change(
    action: str, result: Any, telemetry: _McpTelemetry | None = None,
) -> Any:
    """Refresh MCP-local routing after a successful project mutation.

    Args:
        action: Dispatcher action that produced the result.
        result: Complete dispatcher result.

    Returns:
        Original result unless project routing changed; otherwise a copy that
        reports the completed MCP-local refresh.
    """
    if action != "project" or not isinstance(result, dict):
        return result
    if result.get("reinitialize_required") is not True:
        return result

    global _CW, _ROOT

    refresh_started_ns = time.perf_counter_ns() if telemetry is not None else None
    try:
        _initialize_dispatcher(reset=False)
    except Exception as exc:
        if telemetry is not None:
            assert refresh_started_ns is not None
            telemetry.routing_status = "failed"
            telemetry.routing_elapsed_ms = telemetry.elapsed_ms(refresh_started_ns)
        _CW = None
        _ROOT = None
        _table_cache.clear()
        raise RuntimeError(
            "Project change persisted, but MCP routing refresh failed. "
            "The next request will retry initialization."
        ) from exc
    if telemetry is not None:
        assert refresh_started_ns is not None
        telemetry.routing_status = "succeeded"
        telemetry.routing_elapsed_ms = telemetry.elapsed_ms(refresh_started_ns)
    refreshed = dict(result)
    refreshed["reinitialize_required"] = False
    refreshed["routing_refreshed"] = True
    refreshed["routing_stale"] = False
    refreshed["task_state_reset"] = True
    refreshed["orientation_required"] = True
    refreshed["fresh_task_required"] = True
    refreshed["suggested_next_actions"] = [
        "Task authorization was reset. Run anchor('orient'), then start a fresh task in the selected project."
    ]
    refreshed.pop("operating_protocol", None)
    refreshed.pop("agent_context", None)
    # Read a projection directly from the refreshed runtime. Never invoke a
    # lifecycle action merely to decorate a transport response.
    snapshot = getattr(_CW, "_operating_protocol_snapshot", None)
    if callable(snapshot):
        try:
            protocol = snapshot()
        except Exception:
            protocol = None
        if isinstance(protocol, dict):
            refreshed["operating_protocol"] = protocol
    context_snapshot = getattr(_CW, "_agent_context_snapshot", None)
    if callable(context_snapshot):
        try:
            agent_context = context_snapshot()
        except Exception:
            agent_context = None
        if isinstance(agent_context, dict):
            refreshed["agent_context"] = agent_context
    return refreshed


def _compact_task_result(result: dict[str, Any]) -> dict[str, Any]:
    """Project a full task result to the budgeted decision-critical contract.

    Args:
        result: Complete task execution context returned by the dispatcher.

    Returns:
        Compact projection (within ``COMPACT_TASK_TOKEN_BUDGET`` estimated tokens) that
        always keeps the result envelope and lists every omitted section.
    """
    return compact_task_result(result)


def _prepare_response(
    action: str,
    result: Any,
    response_detail: str,
    telemetry: _McpTelemetry | None = None,
) -> Any:
    """Apply MCP-only routing and output behavior to a core dispatcher result.

    Args:
        action: Dispatcher action that produced the result.
        result: Complete core dispatcher result.
        response_detail: Requested transport detail, `compact` or `full`.

    Returns:
        Transport-ready result without changing the core action contract.
    """
    prepared = _refresh_after_project_change(action, result, telemetry)
    if action == "task" and response_detail == "compact" and isinstance(prepared, dict):
        return _compact_task_result(prepared)
    return prepared





# ─── Consolidated Gateway Tools ──────────────────────────────────────────────
# Universal gateway for every registered anchor() action, plus typed tools (below) for
# the frequent structured actions


def _decode_args(args: str | dict[str, Any]) -> dict[str, Any]:
    """Decode ``args`` given as a JSON object string or as an already structured object.

    Some MCP clients emit a structured object even when the schema asks for a string, so an
    object is re-encoded and decoded through the same strict decoder as a string.
    """
    if isinstance(args, dict):
        try:
            args = json.dumps(args, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise RequestError("args object must contain only JSON values") from exc
    return decode_json_document(args)


# Memory subcommands whose own arguments include ``command``, e.g.
# anchor("memory", "promotion", command="request_owner_activation", memory_id=...).
_MEMORY_NESTED_COMMAND_SUBCOMMANDS = frozenset({"promotion", "seed", "storage"})


def _normalize_typed_positional_alias(payload: dict[str, Any]) -> None:
    """Accept the first-argument names published by the four typed tools."""
    action = payload["action"].strip()
    key = {"workflow": "command", "learning": "command", "memory": "command", "task": "task"}.get(action)
    keywords = payload.get("kwargs", {})
    if key is None or key not in keywords:
        return
    positional = payload.get("arg0")
    if positional is None and isinstance(payload.get("args"), list) and payload["args"]:
        positional = payload["args"][0]
    if (
        action == "memory"
        and isinstance(positional, str)
        and positional.strip().lower() in _MEMORY_NESTED_COMMAND_SUBCOMMANDS
    ):
        return  # ``command`` belongs to the subcommand, not the arg0 alias.
    if "arg0" in payload or "args" in payload:
        raise RequestError(
            f"{key} is an alias for arg0 for {payload['action']}; do not supply both. "
            f'Use {{"action": "{payload["action"]}", "args": {{"arg0": "<value>"}}}} '
            f"or the anchor_{payload['action'].strip()} tool."
        )
    payload["arg0"] = keywords.pop(key)


@mcp.tool()
def anchor_execute(
    action: str,
    args: str | dict[str, Any] | None = None,
    response_version: _ResponseVersion = 1,
    response_detail: _ResponseDetail = "compact",
    telemetry_version: _TelemetryVersion | None = None,
) -> str:
    """Execute any odibi_anchor anchor() action.

    This is a universal gateway to all registered anchor() actions. Call anchor_help() first
    to see available actions organized by category.

    Args:
        action: Action name (e.g. 'profile_table', 'quality', 'task', 'gate', 'memory')
        args: Keyword arguments as a JSON object, or as a string containing one.
              Example: '{"arg0": "catalog.schema.table", "level": "quick"}'
              For actions with positional args, use special keys like "arg0", "arg1".
              The typed tools' first-argument names are also accepted: command for
              learning/workflow/memory, and task for task. Do not combine an alias
              with arg0 or an args array, except that memory promotion, seed and
              storage take their own nested command:
              '{"arg0": "promotion", "command": "inspect"}'.
              Only the table parameters of data actions (e.g. quality ``df``) turn a
              csv/parquet/json path or catalog name into a DataFrame; every other value,
              such as a touched path, reaches the action unchanged.
        response_version: Response envelope version, 1 or 2.
        response_detail: `compact` returns decision-critical task fields; `full`
            returns the complete task result. Non-task actions are unchanged.
        telemetry_version: Explicit telemetry schema version. Version 1 requires
            response_version 2.

    Examples:
        # Data profiling
        anchor_execute("profile_table", '{"arg0": "main.default.orders", "level": "quick"}')

        # Planning task
        anchor_execute("task", '{"arg0": "Fix null handling", "goal": "...", "mode": "implementation"}')

        # Quality gate
        anchor_execute("quality", '{"df": "staging.clean.users", "keys": ["user_id"]}')

        # Capture and assess evidence-backed reusable learning
        anchor_execute("learning", '{"arg0":"capture","observation_type":"reusable_practice","summary":"...","signal_key":"example.signal","evidence":[...]}')

        # Session status
        anchor_execute("status", None)

        # Get help
        anchor_execute("help", '{"arg0": "profile_table"}')

    Returns:
        Compact JSON string with anchor() action result (findings, risks, metrics, suggestions).
    """
    # Some hosts send a missing argument object as the text "None", "null" or "".
    if isinstance(args, str) and args.strip() in {"", "None", "null"}:
        args = None
    response_version = _validate_response_version(response_version)
    response_detail = _validate_response_detail(response_detail)
    telemetry_version = _validate_telemetry_version(telemetry_version)
    if telemetry_version == 1 and response_version != 2:
        raise ValueError("telemetry_version=1 requires response_version=2")
    if telemetry_version == 1:
        return _cw_execute_with_telemetry(action, args, response_detail)
    with _GATEWAY_LOCK:
        try:
            try:
                anchor = _boot()
                payload: dict[str, Any] = {"action": action}
                if args is not None:
                    parsed = _decode_args(args)
                    explicit_kwargs = parsed.pop("kwargs", {})
                    if not isinstance(explicit_kwargs, dict):
                        raise ValueError("kwargs must be a JSON object")
                    keyword_args = dict(explicit_kwargs)
                    for key in list(parsed):
                        if key in {"schema_version", "args"} or (
                            key.startswith("arg") and key[3:].isdigit()
                        ):
                            payload[key] = parsed.pop(key)
                    for key, value in parsed.items():
                        if key in keyword_args:
                            raise ValueError(f"duplicate keyword representation: {key}")
                        keyword_args[key] = value
                    payload["kwargs"] = keyword_args
                _normalize_typed_positional_alias(payload)
                request = normalize_request(
                    payload, resolver=functools.partial(_resolve_request_value, action.strip()),
                )
            except Exception as exc:
                if response_version == 2:
                    return _fmt({"ok": False, "error": error_information(exc)})
                raise
            if response_version == 2:
                envelope = execute_with_envelope(anchor, request)
                if envelope["ok"]:
                    try:
                        envelope["result"] = _prepare_response(
                            request.action, envelope["result"], response_detail,
                        )
                    except Exception as exc:
                        envelope = {"ok": False, "error": error_information(exc)}
                return _fmt(envelope)
            try:
                result = anchor(request.action, *request.args, **request.kwargs)
            except Exception as exc:
                error = error_information(exc)
                if "error_code" not in error and "next_operation" not in error:
                    raise
                raise ToolError(_fmt({"ok": False, "error": error})) from exc
            return _fmt(_prepare_response(request.action, result, response_detail))
        finally:
            _close_memory_connections()


def _cw_execute_with_telemetry(
    action: str, args: str | dict[str, Any] | None, response_detail: str,
) -> str:
    """Execute the explicit v2 telemetry path without changing the legacy path."""
    started_ns = time.perf_counter_ns()
    telemetry = _McpTelemetry(started_ns)
    lock_started_ns = time.perf_counter_ns()
    with _GATEWAY_LOCK:
        telemetry.stages_ms["gateway_lock_wait"] = telemetry.elapsed_ms(lock_started_ns)
        base_text: str
        try:
            try:
                if _CW is None:
                    with telemetry.stage("bootstrap"):
                        anchor = _boot()
                else:
                    anchor = _CW
                with telemetry.stage("normalization_resolution"):
                    payload: dict[str, Any] = {"action": action}
                    if args is not None:
                        parsed = _decode_args(args)
                        explicit_kwargs = parsed.pop("kwargs", {})
                        if not isinstance(explicit_kwargs, dict):
                            raise ValueError("kwargs must be a JSON object")
                        keyword_args = dict(explicit_kwargs)
                        for key in list(parsed):
                            if key in {"schema_version", "args"} or (
                                key.startswith("arg") and key[3:].isdigit()
                            ):
                                payload[key] = parsed.pop(key)
                        for key, value in parsed.items():
                            if key in keyword_args:
                                raise ValueError(f"duplicate keyword representation: {key}")
                            keyword_args[key] = value
                        payload["kwargs"] = keyword_args
                    _normalize_typed_positional_alias(payload)
                    request = normalize_request(
                        payload,
                        resolver=functools.partial(_resolve_request_value, action.strip()),
                    )
            except Exception as exc:
                envelope = {"ok": False, "error": error_information(exc)}
            else:
                with telemetry.stage("dispatch"):
                    envelope = execute_with_envelope(anchor, request)
                if envelope["ok"]:
                    try:
                        with telemetry.stage("response_preparation"):
                            envelope["result"] = _prepare_response(
                                request.action, envelope["result"], response_detail, telemetry,
                            )
                    except Exception as exc:
                        envelope = {"ok": False, "error": error_information(exc)}
            with telemetry.stage("serialization"):
                base_text = _fmt(envelope)
        finally:
            with telemetry.stage("connection_cleanup"):
                _close_memory_connections()

        total_ms = telemetry.elapsed_ms(started_ns)
        enriched = dict(envelope)
        enriched["telemetry"] = {
            "schema_version": 1,
            "clock": "monotonic",
            "scope": "mcp_server",
            "server_total_ms": total_ms,
            "stages_ms": telemetry.stages_ms,
            "routing_reinitialization": {
                "status": telemetry.routing_status,
                "elapsed_ms": telemetry.routing_elapsed_ms,
            },
            "response": {
                "basis": "v2_envelope_without_telemetry",
                "utf8_bytes": len(base_text.encode("utf-8")),
                "estimated_tokens": estimate_tokens(base_text),
            },
            "excludes": [
                "telemetry_encoding", "fastmcp_transport", "network", "client_harness",
            ],
        }
        return _fmt(enriched)


@mcp.tool()
def anchor_help(category: str | None = None, action: str | None = None, mode: TaskMode | None = None) -> str:
    """Get comprehensive help for all anchor() actions.

    This tool provides discovery for all anchor() actions available through anchor_execute().
    Use it to find the right action for your task and learn its parameters.

    Args:
        category: Filter by category (optional). Available categories:
                  - "Codebase & Memory" — memory, map, impact, safe, semantic
                  - "Planning & Workflow" — task, gate, preflight, test, checkpoint, spec, problem, work_item
                  - "Data & Profiling" — profile_table, microscope, quality, validate, transform
                  - "Debugging & Learning" — known_error, trace, lookup, learn, save
                  - "Session & Snapshots" — snapshot, save_snap, load_snap, archive
                  - "Diagnostics" — memory_stats, session_files, status, config, project, frame
                  - "File Tracking" — touched, log, session_log
                  - "Session Notebooks" — new_session
                  - "Testing" — dogfood
                  - "Composed Workflows" — reconcile, investigate, debug, trace_row, evolve, chain
        action: Get detailed help for a specific action (optional).
                Example: "profile_table", "quality", "task". "mode" lists every task mode.
        mode: Return this task mode's contract: fields to fill, records, accepted criteria,
              review requirement and owner touchpoints (optional).

    Returns:
        - If action specified: Detailed signature and usage for that action
        - If category specified: All actions in that category with signatures
        - If neither specified: Complete action catalog organized by category

    Examples:
        # Get full action catalog
        anchor_help()

        # Get all data profiling actions
        anchor_help(category="Data & Profiling")

        # Get detailed help for specific action
        anchor_help(action="profile_table")
    """
    with _GATEWAY_LOCK:
        try:
            anchor = _boot()

            if mode:
                return _fmt(anchor("help", "mode", mode))
            # If specific action requested, use anchor("help", action)
            if action:
                return _fmt(anchor("help", action))

            # Otherwise return ACTION_GROUPS catalog
            if category:
                # Filter by category
                actions = ACTION_GROUPS.get(category, [])
                if not actions:
                    available = ", ".join(ACTION_GROUPS.keys())
                    return _fmt({
                        "error": f"Unknown category: {category}",
                        "available_categories": list(ACTION_GROUPS.keys()),
                        "tip": f"Available categories: {available}"
                    })
                result = {
                    "category": category,
                    "action_count": len(actions),
                    "actions": {a: DISPATCH_SIGS.get(a, "No signature available") for a in actions}
                }
            else:
                # Return full catalog
                result = {
                    "summary": f"odibi_anchor has {sum(len(acts) for acts in ACTION_GROUPS.values())} anchor() actions across 10 categories",
                    "usage": "Call anchor_execute(action, args) to run any action; anchor_task, anchor_workflow, anchor_learning and anchor_memory take typed arguments for those actions. Use anchor_help(category=...) to filter.",
                    "categories": {
                        cat: {
                            "count": len(actions),
                            "actions": {a: DISPATCH_SIGS.get(a, "") for a in actions}
                        }
                        for cat, actions in ACTION_GROUPS.items()
                    },
                    "total_actions": sum(len(actions) for actions in ACTION_GROUPS.values())
                }

            return _fmt(result)
        finally:
            _close_memory_connections()


# Typed tools for the frequent structured actions. Hosts convert some models' tool calls
# (XML-style arguments) to JSON using the published schema; under the untyped
# anchor_execute ``args`` object, numbers, booleans, lists and nested objects arrived as
# strings or ``{"item": ...}`` wrappers. These flat, union-free schemas give every field
# its JSON type. Each tool forwards to anchor_execute, so dispatch, governance and
# errors are identical; rarer subcommands and fields stay on anchor_execute.

# Accept an omitted or null argument but publish only the real type: a nullable
# anyOf hid list types from host converters, which then sent empty lists as "".
_Unset: TypeAlias = SkipJsonSchema[None]


def _forward(action: str, arg0: str, fields: dict[str, Any]) -> str:
    """Forward typed fields to anchor_execute, omitting unset ones.

    An empty string counts as unset: models fill unused optional text fields with "" (GLM
    5.3 sent adoption_approval_id=""), and Anchor refuses empty text. Empty lists and objects
    are real values (a plan's ``exclusions: []``) and are forwarded.
    """
    args = {"arg0": arg0, **{
        key: value for key, value in fields.items() if value is not None and value != ""
    }}
    try:
        return anchor_execute(action, args)
    except ToolError:
        raise
    except Exception as exc:
        # Keep legacy success bytes and MCP's error signal, but retain the same
        # redacted recovery metadata as v2 without dispatching the action again.
        raise ToolError(_fmt({"ok": False, "error": error_information(exc)})) from exc


@mcp.tool()
def anchor_workflow(
    command: Literal[
        "status", "list", "trail", "check_plan", "check_claim", "create", "accept_plan", "implemented", "review", "qualify",
        "check_artifact", "prepare_delivery", "request_delivery_approval",
        "prepare_revocation", "revoke_delivery", "verify_delivery", "block", "resume",
        "cancel", "replan",
    ],
    workflow_id: str | _Unset = None,
    task_window_id: str | _Unset = None,
    request_id: str | _Unset = None,
    expected_generation: int | _Unset = None,
    plan: WorkflowPlan | _Unset = None,
    review: WorkflowReview | _Unset = None,
    reason: str | _Unset = None,
    blocker_kind: Literal[
        "missing_evidence", "unavailable", "unsafe", "awaiting_authority",
        "replan_required", "recovery_required", "conflict", "outcome_unknown",
    ] | _Unset = None,
    resolution: str | _Unset = None,
    criterion_id: str | _Unset = None,
    timeout_minutes: int | _Unset = None,
    provider: Literal["chat_in_session", "databricks_in_session"] | _Unset = None,
    in_session_approval: str | _Unset = None,
    wait_seconds: int | _Unset = None,
    offset: int | _Unset = None,
    limit: int | _Unset = None,
) -> str:
    """Run anchor("workflow", command, ...) with typed arguments.

    Same behavior as anchor_execute("workflow", ...); see anchor_help(action="workflow").
    Send only the fields the command uses.

    Args:
        command: the workflow subcommand.
        workflow_id: status can read an exact saved workflow without binding it; omitted
            status describes only the current task, not saved project history. Discover IDs
            with list. Not accepted by list, create or check_plan.
        request_id: create and every transition: a new unique ID (reuse one only to retry the
            identical call).
        expected_generation: every transition except create: the generation from the latest
            workflow status.
        plan: check_plan, create and replan only. Send check_plan first: it lists every
            problem accept_plan would refuse and stores nothing. create and replan refuse
            a plan with any of those problems.
        review: review only: the review record. Anchor checks every plan criterion is
            addressed, cited files exist, at least one changed file was read and an approving
            verdict has no open finding or failed criterion, then labels how the review ran.
        reason: replan, block and cancel only.
        blocker_kind: block only.
        resolution: resume only.
        criterion_id: check_artifact only.
        timeout_minutes: request_delivery_approval and revoke_delivery only: the owner's
            response window, 1 to 240 minutes (default 30).
        provider: request_delivery_approval and revoke_delivery only: "chat_in_session" (or
            "databricks_in_session") to check for a recorded decision without opening a remote request.
        in_session_approval: host-assigned owner only, with provider and the exact verified reply.
        wait_seconds: request_delivery_approval and revoke_delivery only: how long to wait for a
            Slack reply before returning status "pending", 0 to 120 (default 0).
        offset: list only: nonnegative page offset, default 0. Follow next_offset until null.
        limit: list only: 1 to 200 workflows per page, default 100. Lists exact project, roots
            and trust-domain history including closed producers; grants no task authority.
    """
    return _forward("workflow", command, {k: v for k, v in locals().items() if k != "command"})


@mcp.tool()
def anchor_task(
    task: str,
    preset: Literal["investigate", "quick_change", "change", "data_change", "problem_solving"] | _Unset = None,
    files: list[str] | _Unset = None,
    checks: list[dict[str, Any]] | _Unset = None,
    goal: str | _Unset = None,
    mode: TaskMode | _Unset = None,
    work_type: Literal[
        "investigate", "decide", "design", "change", "verify", "operate", "communicate",
    ] | _Unset = None,
    execution_mode: Literal["read_only", "artifact_only", "source_change", "data_change"] | _Unset = None,
    risk: Literal["low", "medium", "high"] | _Unset = None,
    rigor: Literal["direct", "compact", "full"] | _Unset = None,
    priority: TaskPriority | _Unset = None,
    trust_domain: str | _Unset = None,
    workflow_id: str | _Unset = None,
    continuation: bool | _Unset = None,
    scope: str | _Unset = None,
    repository_scope: list[str] | _Unset = None,
    in_scope: list[str] | _Unset = None,
    out_of_scope: list[str] | _Unset = None,
    constraints: list[str] | _Unset = None,
    acceptance_criteria: list[str] | _Unset = None,
    stop_conditions: list[str] | _Unset = None,
    risks: list[str] | _Unset = None,
    deliverables: list[str] | _Unset = None,
    known_facts: list[str] | _Unset = None,
    assumptions: list[str] | _Unset = None,
    open_questions: list[str] | _Unset = None,
    desired_outcome: str | _Unset = None,
    background: str | _Unset = None,
    current_state: str | _Unset = None,
    problem: str | _Unset = None,
    create_problem: bool | _Unset = None,
    spec: str | _Unset = None,
    work_item: str | _Unset = None,
    accept_unknown_git_state: bool | _Unset = None,
    memory_limit: int | _Unset = None,
    adoption_approval_id: str | _Unset = None,
) -> str:
    """Run anchor("task", task, ...) with typed arguments.

    Same behavior as anchor_execute("task", ...); see anchor_help(action="task").
    scope is one prose string; in_scope and repository_scope are lists (repository_scope
    holds relative paths). For task fields not listed here, use anchor_execute("task", ...).

    Args:
        task: the task text.
        trust_domain: explicit authorized trust domain for this task; otherwise uses
            ANCHOR_TRUST_DOMAIN. Workflow creation and producer binding require it.
            The managed project comes from runtime startup, not this field.
        workflow_id: producer task only: the draft workflow to bind.
        continuation: true only to continue in this startup without a new session.
        problem: only to link an existing Problem Record.
        create_problem: only when asked to open a Problem Record.
        spec: only to link an existing Specification.
        work_item: only to link an existing work item (WI-YYYY-NNNN).
        accept_unknown_git_state: only when Anchor's refusal asks for it.
        memory_limit: memories to select, 1 to 20 (default 5).
        adoption_approval_id: only when Anchor's refusal asks for one.
    """
    return _forward("task", task, {k: v for k, v in locals().items() if k != "task"})


@mcp.tool()
def anchor_learning(
    command: Literal["capture", "assess", "close"],
    run_checks: bool | _Unset = None,
    review: dict[str, Any] | _Unset = None,
    lesson: str | _Unset = None,
    not_consulted: bool | _Unset = None,
    memory_feedback: list[dict[str, Any]] | _Unset = None,
    observation_type: Literal[
        "blocker", "evidence_gap", "friction", "near_miss", "reusable_practice",
    ] | _Unset = None,
    summary: str | _Unset = None,
    signal_key: str | _Unset = None,
    impact: Literal["low", "medium", "high", "critical"] | _Unset = None,
    applicability_scope: Literal["project_local", "workbench", "cross_project"] | _Unset = None,
    project_refs: list[str] | _Unset = None,
    work_package_refs: list[str] | _Unset = None,
    environment_refs: list[str] | _Unset = None,
    provenance: LearningProvenance | _Unset = None,
    evidence: list[LearningEvidence] | _Unset = None,
    retry_latest: bool | _Unset = None,
    outcome: Literal["observations_recorded", "nothing_reusable_learned"] | _Unset = None,
    observation_ids: list[str] | _Unset = None,
    notes: str | _Unset = None,
    actor_kind: Literal["agent", "human"] | _Unset = None,
    actor_ref: str | _Unset = None,
) -> str:
    """Run anchor("learning", "capture"|"assess"|"close", ...) with typed arguments.

    Same behavior as anchor_execute("learning", ...); see anchor_help(action="learning").
    Other learning subcommands use anchor_execute("learning", ...).

    Args:
        command: capture, assess, or close (gate if required, optionally capture and assess).
        lesson: close only: reusable practice in plain prose, linked to current session and task.
        run_checks: close only: run accepted command or pytest checks for a committed quick_change or change.
        memory_feedback: close only: optional ordered anchor_memory arguments, each with command
            disposition or evaluate. Unanswered feedback stays unknown.
        not_consulted: close only: true confirms every remaining pending selection was not consulted.
        observation_type: capture only (required).
        summary: capture only (required): plain prose, at most 1000 characters.
        signal_key: capture only (required): stable lowercase key [a-z0-9._:-].
        impact: capture only (default medium).
        applicability_scope: capture only (default workbench); project_refs count must match:
            workbench 0, project_local 1, cross_project 2 or more.
        project_refs: capture only.
        work_package_refs: capture only.
        environment_refs: capture only.
        provenance: capture only.
        evidence: capture only (required): nonempty list of {reference_type, reference}.
        retry_latest: capture or assess: retry against the latest closed obligation.
        outcome: assess or close (required unless lesson supplied).
        observation_ids: assess or close: the lrn_ IDs from capture, only with observations_recorded.
        notes: assess or close: at most 500 characters.
        actor_kind: assess or close (default agent).
        actor_ref: assess or close.
    """
    return _forward("learning", command, {k: v for k, v in locals().items() if k != "command"})


@mcp.tool()
def anchor_memory(
    command: Literal["disposition", "evaluate"],
    selection_id: str | _Unset = None,
    memory_id: str | _Unset = None,
    disposition: Literal["applied", "irrelevant", "not_consulted", "suspect", "superseded"] | _Unset = None,
    reason: dict[str, Any] | _Unset = None,
    replacement_memory_id: str | _Unset = None,
    action: str | _Unset = None,
    context: dict[str, Any] | _Unset = None,
    all_pending: bool | _Unset = None,
    application_id: str | _Unset = None,
    outcome: Literal["helpful", "not_helpful", "harmful", "superseded"] | _Unset = None,
    evidence: dict[str, Any] | _Unset = None,
) -> str:
    """Run anchor("memory", "disposition"|"evaluate", ...) with typed arguments.

    Same behavior as anchor_execute("memory", ...); see anchor_help(action="memory").
    Memory queries and other subcommands use anchor_execute("memory", ...).

    Args:
        command: disposition (judge a selected memory) or evaluate (judge an applied one).
        selection_id: disposition: the selection to judge (or use memory_id).
        memory_id: disposition or evaluate: the memory to judge.
        disposition: disposition only (required): how the memory bore on this task.
        reason: disposition only (required): why, as a nonempty object, e.g. {"summary": "..."}.
        replacement_memory_id: disposition superseded only: the memory that replaces it.
        action: disposition applied only: what you used the memory for.
        context: disposition applied only: optional object with details.
        all_pending: irrelevant or not_consulted only: true to dispose every pending selection.
        application_id: evaluate: the application to judge (or use memory_id).
        outcome: evaluate only (required): whether applying the memory helped.
        evidence: evaluate only (required): what shows it, as a nonempty object.
    """
    return _forward("memory", command, {k: v for k, v in locals().items() if k != "command"})


# ─── Entry point ─────────────────────────────────────────────────────────────

def serve(*, host_adapter=None):
    """Start stdio. Only the embedding process can install a trusted dispatcher adapter."""
    global _HOST_ADAPTER
    if _CW is not None:
        raise RuntimeError("configure the host before starting the dispatcher")
    _HOST_ADAPTER = host_adapter
    # Boot the anchor dispatcher EAGERLY, before the stdio transport starts, and warm
    # the heavy lazy imports the data tools pull in (pandas + the table_profiler
    # tool modules). Doing these the first time INSIDE a tool handler — while
    # FastMCP is mid-request over stdio — swallowed that first response (the call
    # hung; every later call worked). Warming them here keeps every tool call,
    # including the first data call, a clean fast dispatch. All under
    # redirect_stdout so any import chatter never touches the protocol stream.
    with contextlib.redirect_stdout(sys.stderr):
        _boot()
        try:
            import pandas  # noqa: F401

            import tools.table_profiler_tool.lib.case_file
            import tools.table_profiler_tool.lib.microscope
            import tools.table_profiler_tool.lib.profiler  # noqa: F401
        except Exception:
            pass
    mcp.run()


if __name__ == "__main__":
    serve()
