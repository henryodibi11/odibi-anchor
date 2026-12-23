"""Read-only projections. These declarations never issue roles or authorize operations."""

from __future__ import annotations

import os
from collections.abc import Mapping

from odibi_anchor.human_input import _default_state_path, approval_settings
from odibi_anchor.human_input_slack import LEGACY_SLACK_ENVIRONMENT_VARIABLES, approval_environment, slack_environment_variables


def workflow_requirements(environment: Mapping[str, str] | None = None) -> dict[str, str]:
    """Describe prerequisites before edits, without probing a transport or opening a store."""
    env = os.environ if environment is None else environment
    channel_env = approval_environment(env)
    names = slack_environment_variables(channel_env)
    configured = sum(bool(channel_env.get(key)) for key in names)
    receipt = env.get("ANCHOR_IMPLEMENTATION_RECEIPT")
    return {
        "scope": "requirements_only",
        "candidate_capture": "fresh_host_receipt_required" if receipt == "required" else "host_policy_unverified",
        "before_edits": (
            "Confirm the supervisor can issue an exact implementation receipt or arrange a handoff."
            if receipt == "required" else "Check host restrictions before relying on candidate capture."
        ),
        "measurement": "requires_captured_candidate",
        "producer_closure": "measure_then_review_gate_and_assess_learning",
        "independent_review": "review_record_meeting_project_minimum",
        "review_minimum": _review_minimum(env),
        "in_session_approval": "trusted_host_required",
        "slack": ("configured_unverified" if configured == len(names) else "incomplete" if configured else "absent"),
        "slack_source": "legacy" if names == LEGACY_SLACK_ENVIRONMENT_VARIABLES else "anchor",
        "decision_store_source": "installation" if approval_settings() else next((key for key in ("ANCHOR_HUMAN_INPUT_STATE_PATH", "XDG_STATE_HOME")
                                       if env.get(key)), "user_default"),
        "delivery": "requires_qualification_and_exact_owner_approval_except_local_git_ref",
    }


def _review_minimum(env: Mapping[str, str]) -> dict[str, str] | str:
    """The configured minimum review method per risk, or why it cannot be read."""
    import json

    from odibi_anchor._dispatcher._workflow_evidence import DEFAULT_REVIEW_MINIMUM, REVIEW_MINIMUM_ENV

    try:
        return {**DEFAULT_REVIEW_MINIMUM, **json.loads(env.get(REVIEW_MINIMUM_ENV) or "{}")}
    except (TypeError, ValueError):
        return "invalid"


def compare_approval_environments(parent: Mapping[str, str], child: Mapping[str, str]) -> dict[str, object]:
    """Compare local launches under the same account and cwd. Never return paths or credentials."""
    return {
        "same_decision_path": _default_state_path(parent).absolute() == _default_state_path(child).absolute(),
        "parent_slack": workflow_requirements(parent)["slack"],
        "child_slack": workflow_requirements(child)["slack"],
    }
