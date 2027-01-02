"""Delivery authority is an exact human response, not a passing local gate."""

import copy
import importlib
import io
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests._dispatcher.test_workflow_evidence import approve_fixture_plan, retain_evidence
from tests.codebase.test_task_authority import result, state


@pytest.fixture
def delivery(tmp_path, monkeypatch):
    d = importlib.import_module("odibi_anchor._dispatcher._workflow_delivery")
    e = importlib.import_module("odibi_anchor._dispatcher._workflow_evidence")
    w = importlib.import_module("odibi_anchor.codebase._workflow")
    a = importlib.import_module("odibi_anchor._dispatcher._workflow_admission")
    from odibi_anchor.codebase._task_authority import persist_accepted_task
    from odibi_anchor.planning._task_profile import normalize_task_profile

    producer = state(tmp_path)
    producer.trust_domain = "personal"
    producer.active_task_profile = normalize_task_profile(legacy_mode="planning", risk="high")
    plan = {"schema_version": 1, "goal": "Deliver exact report", "risk": "high",
            "execution_mode": "artifact_only", "scope": ["report"], "artifact_paths": ["notebooks/result.md"],
            "exclusions": [], "constraints": [], "risks": [], "stop_conditions": [],
            "unresolved_decisions": [], "destination": {"kind": "managed_artifacts"},
            "reconciliation": {"requirements": [{"id": "learning", "method": "producer_learning"}]},
            "criteria": [{"id": "constant", "expected": "result is 2", "method": "pytest",
                          "test_targets": ["tests/test_constant.py"]}]}
    approve_fixture_plan(Path(producer.artifact_root), plan, monkeypatch)
    producer.linked_work_item = plan["work_item"]
    db = tmp_path / "authority.db"
    baseline = e.collect_artifact_baseline(plan, session_state=producer)
    workflow = w.create_workflow(db, owner=a.workflow_owner(producer), request_id="create", plan=plan,
                                 artifact_baseline=baseline)
    producer.workflow_binding = a.bind_workflow(db, session_state=producer, workflow_id=workflow["workflow_id"])
    accepted = persist_accepted_task(db, session_state=producer, task_stage={"trust_domain": "personal"}, task_result=result())
    w.transition_workflow(db, owner=a.workflow_owner(producer), workflow_id=workflow["workflow_id"],
                          expected_generation=0, request_id="plan", operation="accept_plan",
                          payload={"baseline": {"task_window_id": producer.task_window_id, "artifact_observation": baseline,
                                                "accepted_task_record": accepted["record_id"]},
                                   "work_item_plan_approval": a.work_item_plan_approval(
                                       workflow, session_state=producer, accepting=True),
                                   "authority_ref": "accepted_task:" + producer.task_window_id})
    artifact = Path(producer.artifact_root) / "notebooks/result.md"
    artifact.parent.mkdir()
    artifact.write_bytes(b"Result: 2\n")
    candidate = e.collect_candidate(db, session_state=producer, workflow_id=workflow["workflow_id"])
    workflow = w.transition_workflow(db, owner=a.workflow_owner(producer), workflow_id=workflow["workflow_id"],
                                     expected_generation=1, request_id="implemented", operation="implemented",
                                     payload={"candidate": candidate})
    retain_evidence((db, producer, workflow))
    workflow = e.qualify_recorded(db, session_state=producer, workflow_id=workflow["workflow_id"],
                                  expected_generation=4, request_id="qualify")
    fixture_provider = SimpleNamespace(expected_owner_id="alex", assurance="test_authenticated_owner",
                                       transport=SimpleNamespace(name="fixture"))
    owner_module = importlib.import_module("odibi_anchor.human_input_owner")
    real_select = owner_module.select_owner_approval_provider
    # The default channel is the fixture; an explicit in-session provider uses the real selection.
    monkeypatch.setattr(owner_module, "select_owner_approval_provider", lambda *, provider=None, **kwargs: (
        real_select(provider=provider, **kwargs) if provider else fixture_provider))
    monkeypatch.setenv("ANCHOR_HUMAN_INPUT_STATE_PATH", str(tmp_path / "human-input.sqlite3"))
    return SimpleNamespace(d=d, w=w, db=db, producer=producer, workflow=workflow, artifact=artifact,
                           args={"session_state": producer, "workflow_id": workflow["workflow_id"]})


def approve(delivery, monkeypatch, **overrides):
    human = importlib.import_module("odibi_anchor.human_input")
    prepared = delivery.d.prepare_delivery(delivery.db, **delivery.args)
    reply = {"response": prepared["approval_response"], "response_user_id": "alex",
             "transport": "fixture", "request_id": "request:1", "response_message_id": "response:1"}
    reply.update(overrides)
    monkeypatch.setattr(human, "request_human_input_record", lambda *a, **k: SimpleNamespace(**reply))
    return delivery.d.request_delivery_approval(delivery.db, **delivery.args, request_id="approve")


def test_prepare_is_not_authority_and_exposes_exact_review_limit(delivery):
    prepared = delivery.d.prepare_delivery(delivery.db, **delivery.args)
    subject = prepared["subject"]
    assert prepared["authority_granted"] is False
    assert subject["candidate_sha256"] == delivery.w.digest(delivery.workflow["candidate"])
    assert subject["qualification_sha256"] == delivery.w.digest(delivery.workflow["qualification"])
    assert subject["destination"] == {"kind": "managed_artifacts"}
    assert subject["review_method"] == "separate_session_enforced"
    assert subject["review_minimum"] == "separate_session_enforced"
    with pytest.raises(delivery.d.WorkflowError, match="retained approval"):
        delivery.d.observe_destination(delivery.db, **delivery.args)


def test_historical_qualification_without_producer_closure_cannot_authorize(delivery, monkeypatch):
    historical = copy.deepcopy(delivery.workflow)
    del historical["qualification"]["producer_terminal_record_sha256"]
    monkeypatch.setattr(delivery.d, "read_workflow", lambda *a, **k: historical)
    with pytest.raises(delivery.d.WorkflowError, match="exact producer terminal proof"):
        delivery.d.prepare_delivery(delivery.db, **delivery.args)


@pytest.mark.parametrize("overrides", [{"response": "looks good"}, {"response_user_id": "other"},
                                      {"transport": "forged"}, {"response_message_id": None}])
def test_wrong_human_response_cannot_authorize(delivery, monkeypatch, overrides):
    with pytest.raises(delivery.d.WorkflowError, match="exact challenge and owner"):
        approve(delivery, monkeypatch, **overrides)
    retained = delivery.w.read_workflow(delivery.db, owner=delivery.workflow["owner"],
                                        workflow_id=delivery.workflow["workflow_id"])
    assert retained["progress"] == "qualified"
    assert retained["approval"] is None


def test_changed_bytes_during_approval_cannot_authorize(delivery, monkeypatch):
    human = importlib.import_module("odibi_anchor.human_input")
    prepared = delivery.d.prepare_delivery(delivery.db, **delivery.args)

    def reply(*args, **kwargs):
        delivery.artifact.write_bytes(b"Different result\n")
        return SimpleNamespace(response=prepared["approval_response"], response_user_id="alex",
                               transport="fixture", request_id="request:1", response_message_id="response:1")

    monkeypatch.setattr(human, "request_human_input_record", reply)
    with pytest.raises(delivery.d.WorkflowError, match="changed after qualification"):
        delivery.d.request_delivery_approval(delivery.db, **delivery.args, request_id="approve")


def test_exact_artifact_readback_is_measurement_not_automatic_completion(delivery, monkeypatch):
    approved = approve(delivery, monkeypatch)
    observation = delivery.d.observe_destination(delivery.db, **delivery.args)
    assert observation["status"] == "satisfied"
    assert observation["method"] == "readback"
    assert observation["observed_identity"] == delivery.workflow["candidate"]["identity"]
    assert observation["observed"]["files"]["notebooks/result.md"]["size"] == 10
    retained = delivery.w.read_workflow(delivery.db, owner=delivery.workflow["owner"],
                                        workflow_id=delivery.workflow["workflow_id"])
    assert retained == approved
    assert retained["completed"] is False
    delivery.artifact.write_bytes(b"Result: 9\n")
    with pytest.raises(delivery.d.WorkflowError, match="changed after qualification"):
        delivery.d.observe_destination(delivery.db, **delivery.args)


def chat_approve(delivery):
    prepared = delivery.d.prepare_delivery(delivery.db, **delivery.args)
    return delivery.d.request_delivery_approval(
        delivery.db, **delivery.args, request_id="approve", provider="chat_in_session",
        in_session_approval=prepared["approval_response"],
    )


def test_real_delivery_and_revoke_challenges_match_the_windows_transport(delivery):
    """Regression: the challenge carried a sha256: prefix the Windows transport could never match."""
    windows = importlib.import_module("odibi_anchor.human_input_windows")
    prepared = delivery.d.prepare_delivery(delivery.db, **delivery.args)
    assert windows._APPROVAL_PATTERN.search("Authorize.\nReply exactly: " + prepared["approval_response"])
    approved = chat_approve(delivery)
    assert approved["progress"] == "approved_for_delivery"
    revocation = delivery.d.prepare_revocation(delivery.db, **delivery.args)
    assert windows._APPROVAL_PATTERN.search("Withdraw.\nReply exactly: " + revocation["approval_response"])


@pytest.mark.parametrize('revoke', [False, True])
def test_workflow_waits_then_accepts_a_decision_recorded_elsewhere(delivery, revoke):
    from odibi_anchor.owner_approval import request_owner_approval

    if revoke:
        chat_approve(delivery)
    prepare = delivery.d.prepare_revocation if revoke else delivery.d.prepare_delivery
    request = delivery.d.request_delivery_revocation if revoke else delivery.d.request_delivery_approval
    prepared = prepare(delivery.db, **delivery.args)
    waiting = request(delivery.db, **delivery.args, request_id='ask', provider='databricks_in_session')
    assert not waiting['state_changed'] and prepare(delivery.db, **delivery.args) == prepared
    complete, = waiting['available_operations']
    # Any client may relay the owner's reply; the operation never carries a ready-made approval.
    assert complete['kwargs']['provider'] == 'databricks_in_session'
    assert complete['kwargs']['in_session_approval'] == "<the owner's reply>"
    decision = request_owner_approval(operation='revoke_delivery' if revoke else 'request_delivery_approval',
                                      subject=prepared['subject'], verb='REVOKE' if revoke else 'APPROVE',
                                      prompt='Review exact candidate', provider='chat_in_session',
                                      in_session_approval=prepared['approval_response'])
    state = request(delivery.db, **delivery.args, request_id='recheck', provider='databricks_in_session')
    assert state['progress'] == ('qualified' if revoke else 'approved_for_delivery')
    if not revoke:
        assert state['approval']['authority_ref'] == decision['authority_ref']


def test_windows_without_slack_asks_in_session_and_never_opens_a_dialog(delivery, monkeypatch):
    owner = importlib.import_module("odibi_anchor.human_input_owner")
    windows = importlib.import_module("odibi_anchor.human_input_windows")
    shown = []
    provider = owner.OwnerApprovalProvider(
        transport=windows.LocalWindowsOwnerTransport("windows-account:Alex"),
        expected_owner_id="windows-account:Alex", assurance="interactive_local_windows_account_presence",
    )
    real_select = owner.select_owner_approval_provider
    monkeypatch.setattr(owner, "select_owner_approval_provider", lambda **kw: (
        real_select(**kw) if kw.get("provider") else provider))
    monkeypatch.setattr(windows, "_message_box", lambda message, _timeout: shown.append(message) or 6)

    asked = delivery.d.request_delivery_approval(delivery.db, **delivery.args, request_id="approve")

    assert asked["kind"] == "workflow_owner_approval" and asked["status"] == "approval_required"
    assert asked["state_changed"] is False and shown == []
    approved = chat_approve(delivery)
    assert approved["progress"] == "approved_for_delivery" and shown == []


def test_chat_in_session_reply_completes_delivery_with_lower_assurance(delivery, monkeypatch):
    prepared = delivery.d.prepare_delivery(delivery.db, **delivery.args)
    assert re.fullmatch(r"APPROVE [0-9a-f]{64}", prepared["approval_response"])
    with pytest.raises(delivery.d.WorkflowError, match="exact challenge and owner") as mismatch:
        delivery.d.request_delivery_approval(
            delivery.db, **delivery.args, request_id="approve", provider="chat_in_session",
            in_session_approval="approve sha256:" + "f" * 64,
        )
    assert mismatch.value.error_code == "delivery_approval_mismatch"

    approved = chat_approve(delivery)

    assert approved["progress"] == "approved_for_delivery"
    assert approved["approval"]["owner"] == "single-user-chat-session"
    assert approved["approval"]["owner_assurance"] == "lower_assurance_single_user_chat_session_assertion"


def test_slack_pending_changes_nothing_then_chat_supersedes_it(delivery, monkeypatch):
    from tests.test_owner_approval import FakeSlack

    owner = importlib.import_module("odibi_anchor.human_input_owner")
    slack = FakeSlack()
    real = owner.select_owner_approval_provider
    monkeypatch.setattr(owner, "select_owner_approval_provider", lambda *, provider=None, in_session_approval=None: (
        real(provider=provider, in_session_approval=in_session_approval) if provider else
        owner.OwnerApprovalProvider(transport=slack, expected_owner_id="UOWNER",
                                    assurance="remote_authenticated_slack_identity")))

    pending = delivery.d.request_delivery_approval(delivery.db, **delivery.args, request_id="approve",
                                                   wait_seconds=0)

    assert pending["kind"] == "workflow_owner_approval" and pending["status"] == "pending"
    assert pending["state_changed"] is False and pending["channels"] == ["slack", "chat_in_session"]
    assert [op["kwargs"].get("provider") for op in pending["available_operations"]] == [None, "chat_in_session"]
    assert pending["available_operations"][1]["kwargs"]["in_session_approval"] == "<the owner's reply>"
    retained = delivery.w.read_workflow(delivery.db, owner=delivery.workflow["owner"],
                                        workflow_id=delivery.workflow["workflow_id"])
    assert retained["progress"] == "qualified" and retained["generation"] == pending["generation"]

    approved = chat_approve(delivery)

    assert approved["progress"] == "approved_for_delivery"
    assert len(slack.delivered) == 1 and len(slack.closed) == 1


def test_unavailable_owner_transport_does_not_grant(delivery, monkeypatch):
    owner = importlib.import_module("odibi_anchor.human_input_owner")

    def unavailable():
        raise RuntimeError("owner transport unavailable")

    monkeypatch.setattr(owner, "select_owner_approval_provider", unavailable)
    with pytest.raises(RuntimeError, match="owner transport unavailable"):
        delivery.d.request_delivery_approval(delivery.db, **delivery.args, request_id="approve")


def test_unknown_outcome_can_be_read_without_reauthorizing_or_retrying_effect(delivery, monkeypatch):
    approved = approve(delivery, monkeypatch)
    blocked = delivery.w.transition_workflow(
        delivery.db, owner=approved["owner"], workflow_id=approved["workflow_id"],
        expected_generation=approved["generation"], request_id="uncertain", operation="block",
        payload={"kind": "outcome_unknown", "reason": "host receipt lost"},
    )
    with pytest.raises(delivery.d.WorkflowError, match="active retained qualification"):
        delivery.d.prepare_delivery(delivery.db, **delivery.args)
    observation = delivery.d.observe_destination(delivery.db, **delivery.args)
    assert observation["status"] == "satisfied"
    retained = delivery.w.read_workflow(delivery.db, owner=approved["owner"], workflow_id=approved["workflow_id"])
    assert retained == blocked
    assert retained["status"] == "blocked"


def test_json_redirects_are_not_followed(delivery):
    assert delivery.d._NoRedirect().redirect_request(None, None, 302, "redirect", {}, "https://foreign") is None


@pytest.mark.parametrize("destination", [{"kind": "unknown"}, {"kind": "managed_artifacts", "root": "/other"},
                                         {"kind": "pypi_release", "name": "../other", "version": "1"}])
def test_destination_contract_rejects_unknown_authority(delivery, destination):
    with pytest.raises(delivery.d.WorkflowError):
        delivery.d._destination({"plan": {"destination": destination}}, delivery.producer)


def remote_state(delivery, monkeypatch, destination, candidate):
    """Isolate remote readers from already-covered SQLite/qualification mechanics."""
    retained = copy.deepcopy(delivery.workflow)
    retained.update(progress="approved_for_delivery", candidate=candidate)
    retained["plan"]["destination"] = destination
    retained["approval"] = {"destination": destination,
                            "operation": delivery.d._OPERATIONS[destination["kind"]],
                            "qualification_sha256": delivery.w.digest(retained["qualification"])}
    monkeypatch.setattr(delivery.d, "_fresh", lambda *a, **k: copy.deepcopy(retained))
    return retained


@pytest.mark.parametrize("change", [None, "head", "repository", "dirty", "draft", "moved_tag"])
def test_github_release_requires_exact_repo_clean_head_and_published_tag(delivery, monkeypatch, change):
    destination = {"kind": "github_release", "repository": "acme/app", "tag": "v1.2"}
    candidate = {"kind": "git", "identity": "qualified-content", "snapshot": {"head_sha": "a" * 40}}
    remote_state(delivery, monkeypatch, destination, candidate)

    def git(root, *args):
        if args[0] == "remote":
            return "https://github.com/" + ("other/app" if change == "repository" else "acme/app") + ".git"
        if args[0] == "status":
            return " M source.py" if change == "dirty" else ""
        assert args[0] == "check-ref-format"
        return ""

    calls = []

    def read(service, path):
        calls.append((service, path))
        if "/commits/" in path:
            wrong = change == "head" or (change == "moved_tag" and len(calls) == 3)
            return {"sha": ("b" if wrong else "a") * 40}
        return {"tag_name": "v1.2", "draft": change == "draft", "published_at": "2026-01-01", "id": 42}

    monkeypatch.setattr(delivery.d, "_git", git)
    monkeypatch.setattr(delivery.d, "_get_json", read)
    if change:
        with pytest.raises(delivery.d.WorkflowError):
            delivery.d.observe_destination(delivery.db, **delivery.args)
        if change in {"repository", "dirty"}:
            assert calls == []
    else:
        observed = delivery.d.observe_destination(delivery.db, **delivery.args)
        assert observed["observed"] == {"repository": "acme/app", "ref": "refs/tags/v1.2",
                                        "sha": "a" * 40, "release_id": 42}
        assert calls == [("github", "/repos/acme/app/commits/refs%2Ftags%2Fv1.2"),
                         ("github", "/repos/acme/app/releases/tags/v1.2"),
                         ("github", "/repos/acme/app/commits/refs%2Ftags%2Fv1.2")]


@pytest.mark.parametrize("change", [None, "behind", "missing", "dirty", "short_ref"])
def test_local_git_ref_reads_the_target_repository_ref(delivery, monkeypatch, tmp_path, change):
    import subprocess

    repo = tmp_path / "local-repo"
    repo.mkdir()

    def git(*args):
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@e",
                               *args], check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    (repo / "a.txt").write_text("one\n")
    git("add", "a.txt")
    git("commit", "-q", "-m", "one")
    git("switch", "-q", "-c", "task/x")
    (repo / "a.txt").write_text("two\n")
    git("commit", "-q", "-am", "two")
    head = git("rev-parse", "HEAD")
    if change != "behind":
        git("branch", "-f", "main", head)  # the owner integrated the qualified commit
    if change == "dirty":
        (repo / "a.txt").write_text("three\n")
    ref = {"missing": "refs/heads/absent", "short_ref": "main"}.get(change, "refs/heads/main")
    destination = {"kind": "local_git_ref", "ref": ref}
    candidate = {"kind": "git", "identity": "qualified-content", "snapshot": {"head_sha": head}}
    remote_state(delivery, monkeypatch, destination, candidate)
    monkeypatch.setattr(delivery.producer, "target_root", str(repo))
    if change:
        with pytest.raises(delivery.d.WorkflowError):
            delivery.d.observe_destination(delivery.db, **delivery.args)
    else:
        observed = delivery.d.observe_destination(delivery.db, **delivery.args)
        assert observed["observed"] == {"ref": "refs/heads/main", "sha": head}


@pytest.mark.parametrize("kind", ["local_git_ref", "github_ref"])
def test_only_a_local_ref_is_read_back_from_qualified_work_without_approval(delivery, monkeypatch, kind):
    destination = ({"kind": "local_git_ref", "ref": "refs/heads/main"} if kind == "local_git_ref"
                   else {"kind": "github_ref", "repository": "acme/app", "ref": "refs/heads/main"})
    candidate = {"kind": "git", "identity": "qualified-content", "snapshot": {"head_sha": "a" * 40}}
    retained = remote_state(delivery, monkeypatch, destination, candidate)
    retained.update(progress="qualified", approval=None)
    monkeypatch.setattr(delivery.d, "_fresh", lambda *a, **k: copy.deepcopy(retained))
    monkeypatch.setattr(delivery.d, "_git", lambda root, *args: (
        "https://github.com/acme/app.git" if args[0] == "remote" else "" if args[0] in {"status", "check-ref-format"}
        else "a" * 40))
    monkeypatch.setattr(delivery.d, "_get_json", lambda service, path: {"sha": "a" * 40})
    if kind == "github_ref":
        with pytest.raises(delivery.d.WorkflowError, match="retained approval"):
            delivery.d.observe_destination(delivery.db, **delivery.args)
        assert delivery.d.prepare_delivery(delivery.db, **delivery.args)["subject"]["operation"] == "push"
    else:
        assert delivery.d.observe_destination(delivery.db, **delivery.args)["observed"] == {
            "ref": "refs/heads/main", "sha": "a" * 40}
        with pytest.raises(delivery.d.WorkflowError, match="needs no owner approval"):
            delivery.d.prepare_delivery(delivery.db, **delivery.args)


@pytest.mark.parametrize("change", [None, "hash", "size", "yanked", "missing", "duplicate", "version", "name"])
def test_package_readback_requires_exact_release_and_each_file(delivery, monkeypatch, change):
    destination = {"kind": "pypi_release", "name": "acme-app", "version": "1.2"}
    candidate = {"kind": "managed_artifacts", "identity": "qualified-wheel", "snapshot": {
        "notebooks/acme_app-1.2.whl": {"sha256": "a" * 64, "size": 731},
    }}
    remote_state(delivery, monkeypatch, destination, candidate)
    entry = {"filename": "acme_app-1.2.whl", "yanked": change == "yanked",
             "digests": {"sha256": ("b" if change == "hash" else "a") * 64},
             "size": 732 if change == "size" else 731}
    response = {"info": {"name": "other" if change == "name" else "acme_app",
                         "version": "1.3" if change == "version" else "1.2"},
                "urls": [] if change == "missing" else [entry, entry] if change == "duplicate" else [entry]}
    calls = []

    def read(service, path):
        calls.append((service, path))
        return response

    monkeypatch.setattr(delivery.d, "_get_json", read)
    if change:
        with pytest.raises(delivery.d.WorkflowError):
            delivery.d.observe_destination(delivery.db, **delivery.args)
    else:
        observed = delivery.d.observe_destination(delivery.db, **delivery.args)
        assert observed["observed"] == candidate["snapshot"]
    assert calls == [("pypi", "/pypi/acme-app/1.2/json")]


@pytest.mark.parametrize("change", [None, "host", "bytes", "notebook", "absent"])
@pytest.mark.parametrize("configured", [False, True])
def test_workspace_readback_uses_exact_host_file_path_and_bytes(delivery, monkeypatch, change, configured):
    import hashlib

    destination = {"kind": "databricks_workspace_files", "host": "https://workspace.example"}
    candidate = {"kind": "databricks_git_folder", "identity": "qualified-file", "snapshot": {
        "workspace_path": "/Repos/user/project", "content_changes": {"source.py": {
            "final_sha256": None if change == "absent" else hashlib.sha256(b"VALUE = 2\n").hexdigest(),
            "final_size": 10,
        }},
    }}
    remote_state(delivery, monkeypatch, destination, candidate)
    calls = []

    def status(path):
        calls.append(("status", path))
        return SimpleNamespace(object_type="NOTEBOOK" if change == "notebook" else "FILE")

    def download(path):
        calls.append(("download", path))
        return io.BytesIO(b"VALUE = 9\n" if change == "bytes" else b"VALUE = 2\n")

    client = SimpleNamespace(config=SimpleNamespace(host="https://other" if change == "host" else destination["host"]),
                             workspace=SimpleNamespace(get_status=status, download=download))
    options = {"workspace_client": client}
    if configured:
        delivery.args["session_state"].repository_provider = SimpleNamespace(
            api_executor=SimpleNamespace(workspace_client=client),
        )
        options = {}
    if change:
        with pytest.raises(delivery.d.WorkflowError):
            delivery.d.observe_destination(delivery.db, **delivery.args, **options)
        if change == "host":
            assert calls == []
    else:
        observed = delivery.d.observe_destination(delivery.db, **delivery.args, **options)
        assert observed["observed"]["source.py"]["size"] == 10
        assert calls == [("status", "/Repos/user/project/source.py"), ("download", "/Repos/user/project/source.py")]
