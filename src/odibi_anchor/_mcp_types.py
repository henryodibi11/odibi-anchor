"""Argument types for the typed MCP tools in ``mcp_server``.

This module deliberately has no ``from __future__ import annotations``. Pydantic builds a
tool's call validator on its first call and must resolve these TypedDicts' annotations;
string annotations resolve through ``sys.modules``, but bootstrap purges every
``odibi_anchor`` module from it, so string annotations failed to resolve after boot.
Evaluated annotations need no lookup.
"""
from typing import Annotated, Literal, NotRequired

from pydantic import ConfigDict, Field, with_config
from typing_extensions import TypedDict  # pydantic requires it before Python 3.12

_Forbid = ConfigDict(extra="forbid")


@with_config(_Forbid)
class PlanCriterion(TypedDict):
    """pytest: test_targets (expected_xfailed). artifact_sha256: expected_sha256. command: argv
    (cwd, timeout_seconds, expected_exit_code). review: no extra keys. pytest and command take
    an optional environment naming a portfolio test environment."""

    id: str
    expected: str
    method: Literal["pytest", "artifact_sha256", "command", "review"]
    test_targets: NotRequired[list[str]]
    expected_xfailed: NotRequired[int]
    expected_sha256: NotRequired[dict[str, str]]
    argv: NotRequired[list[str]]
    environment: NotRequired[str]
    cwd: NotRequired[str]
    timeout_seconds: NotRequired[int]
    expected_exit_code: NotRequired[int]


@with_config(_Forbid)
class PlanDestination(TypedDict):
    """Required keys by kind: managed_artifacts none; github_ref repository+ref;
    github_release repository+tag; pypi_release name+version;
    databricks_workspace_files host; local_git_ref ref (a fully qualified
    branch or tag of the target repository, for projects with no remote);
    data_outputs none (the data_change plan's data_paths, written in place)."""

    kind: Literal[
        "managed_artifacts", "github_ref", "github_release", "pypi_release",
        "databricks_workspace_files", "local_git_ref", "data_outputs",
    ]
    repository: NotRequired[str]
    ref: NotRequired[str]
    tag: NotRequired[str]
    name: NotRequired[str]
    version: NotRequired[str]
    host: NotRequired[str]


@with_config(_Forbid)
class PlanRequirement(TypedDict):
    id: str
    method: Literal["qualification_criterion", "producer_learning"]
    criterion_id: NotRequired[str]


@with_config(_Forbid)
class PlanReconciliation(TypedDict):
    requirements: list[PlanRequirement]
    reason: NotRequired[str]


@with_config(_Forbid)
class PlanRequiredChild(TypedDict):
    workflow_id: str
    plan_sha256: str


@with_config(_Forbid)
class WorkflowPlan(TypedDict):
    schema_version: Literal[1]
    goal: str
    risk: Literal["low", "medium", "high"]
    work_item: NotRequired[Annotated[str, Field(
        description="Exact linked work-item ID; preserve this structural approval binding.")]]
    execution_mode: Literal["read_only", "artifact_only", "source_change", "data_change"]
    rigor: NotRequired[Annotated[Literal["direct", "compact", "full"], Field(
        description="full requires an independent review at qualify; replan cannot lower it.")]]
    scope: NotRequired[list[str]]
    exclusions: NotRequired[list[str]]
    constraints: NotRequired[list[str]]
    risks: NotRequired[list[str]]
    stop_conditions: NotRequired[list[str]]
    unresolved_decisions: NotRequired[list[str]]
    source_paths: NotRequired[list[str]]
    artifact_paths: NotRequired[list[str]]
    data_paths: NotRequired[Annotated[list[str], Field(
        description="data_change: target-root-relative outputs, each a file or a Delta table directory.")]]
    criteria: NotRequired[list[PlanCriterion]]
    destination: NotRequired[PlanDestination]
    reconciliation: NotRequired[PlanReconciliation]
    required_children: NotRequired[Annotated[list[PlanRequiredChild], Field(
        description="Only when this plan depends on other qualified workflows; omit otherwise.")]]


@with_config(_Forbid)
class ReviewFinding(TypedDict):
    summary: str
    status: Literal["open", "resolved"]
    reasoning: Annotated[str, Field(description="Why this is (or is no longer) a problem, "
                                                "including what was looked for and not found.")]


@with_config(_Forbid)
class ReviewCriterion(TypedDict):
    criterion_id: str
    checked: Annotated[str, Field(description="What the review ran or inspected for this criterion.")]
    result: Literal["pass", "fail"]
    reasoning: str


@with_config(_Forbid)
class WorkflowReview(TypedDict):
    verdict: Literal["approve", "reject"]
    files_read: Annotated[list[str], Field(description=(
        "Relative paths the review read; at least one must be a changed candidate file."))]
    criteria: Annotated[list[ReviewCriterion], Field(description="One entry per plan criterion.")]
    findings: Annotated[list[ReviewFinding], Field(description="[] when there are none.")]


@with_config(_Forbid)
class LearningEvidence(TypedDict):
    reference_type: Literal["file", "git_commit", "problem", "spec", "test", "session"]
    reference: str
    summary: NotRequired[str]
    observed_at: NotRequired[str]


@with_config(_Forbid)
class LearningProvenance(TypedDict):
    source_action: NotRequired[str]
    source_version: NotRequired[str]
