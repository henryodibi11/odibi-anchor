"""Measure a declared pytest comparison without checking out over the user's files."""

from __future__ import annotations

import hashlib
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

from odibi_anchor.codebase._workflow import WorkflowError
from odibi_anchor.pytest_runner import named_environment, run_pytest


def compare_baseline(root, state, criterion, environment, timeout):
    strategy = criterion["baseline"]
    observation = state.get("source_baseline") or state["admission"]["baseline"].get("source_observation", {})
    head = observation.get("head_sha")
    if state["candidate"]["kind"] != "git" or not re.fullmatch(r"[0-9a-f]{40,64}", head or ""):
        raise WorkflowError("unavailable", "baseline comparison requires an admitted clean Git commit")
    target = criterion["test_targets"][0]
    relative = target.split("::", 1)[0]
    source = root / relative
    if source.resolve() != source or not source.is_file() or not source.is_relative_to(root):
        raise WorkflowError("out_of_scope", "comparison requires one regular test file inside the target")
    test_bytes = source.read_bytes()
    with tempfile.TemporaryDirectory(prefix="anchor-compare-") as temporary:
        checkout = Path(temporary) / "baseline"
        checkout.mkdir()
        archive = checkout.parent / "source.tar"
        subprocess.run(["git", "archive", "--format=tar", "-o", str(archive), head], cwd=root,
                       capture_output=True, timeout=60, check=True)
        with tarfile.open(archive) as tree:
            for item in tree:
                if not (item.isfile() or item.isdir()):
                    raise WorkflowError("unavailable", "baseline contains unsupported links or special files")
                tree.extract(item, checkout, filter="data")
        test = checkout / relative
        if strategy == "preserved":
            if not test.is_file() or test.read_bytes() != test_bytes:
                raise WorkflowError("stale_evidence", "preserved control must be unchanged from the baseline")
        else:
            test.parent.mkdir(parents=True, exist_ok=True)
            test.write_bytes(test_bytes)
        name = criterion.get("environment")
        summary, _ = run_pytest([target, "-q"], cwd=checkout, capture_output=True, timeout=timeout,
                                python=environment["executable"], environment=named_environment(name) if name else None)
        if test.read_bytes() != test_bytes:
            raise WorkflowError("stale_evidence", "comparison changed the test file")
    expected = (1, 0, 1) if strategy == "regression" else (0, 1, 0)
    observed = (summary["exit_code"], summary["passed"], summary["failed"])
    satisfied = observed == expected and not any(summary[k] for k in (
        "errors", "skipped", "xfailed", "xpassed", "timed_out"))
    return {"strategy": strategy, "head": head, "target": target, "summary": summary,
            "test_sha256": hashlib.sha256(test_bytes).hexdigest(), "satisfied": satisfied}
