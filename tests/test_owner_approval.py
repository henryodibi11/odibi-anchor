"""Owner approval: one challenge format, non-blocking remote requests, first valid reply wins."""
from __future__ import annotations

import importlib
import re
import sqlite3
import time

import pytest

human_input = human_input_owner = owner_approval = None


@pytest.fixture(autouse=True)
def _current_modules():
    """Bind the live modules: a bootstrap init in an earlier test purges odibi_anchor imports."""
    global human_input, human_input_owner, owner_approval
    human_input = importlib.import_module("odibi_anchor.human_input")
    human_input_owner = importlib.import_module("odibi_anchor.human_input_owner")
    owner_approval = importlib.import_module("odibi_anchor.owner_approval")


SUBJECT = {"workflow_id": "wf_1", "generation": 6, "candidate_sha256": "sha256:" + "c" * 64}


class FakeSlack:
    """A resumable remote transport whose thread replies the test controls."""

    name = "slack"
    resumable = True

    def __init__(self):
        self.delivered = []
        self.closed = []
        self.thread = []

    def deliver(self, request):
        self.delivered.append(request)
        return f"C123:{len(self.delivered)}.0"

    def replies(self, _transport_ref):
        return list(self.thread)

    def close(self, request, reason):
        self.closed.append((request.request_id, reason))
        return "C123:closed"


@pytest.fixture
def slack(tmp_path, monkeypatch):
    """Route provider selection to a fake Slack unless an in-session provider is explicit."""
    monkeypatch.setenv("ANCHOR_HUMAN_INPUT_STATE_PATH", str(tmp_path / "human-input.sqlite3"))
    transport = FakeSlack()
    real = human_input_owner.select_owner_approval_provider

    def select(*, provider=None, in_session_approval=None):
        if provider is not None:
            return real(provider=provider, in_session_approval=in_session_approval)
        return human_input_owner.OwnerApprovalProvider(
            transport=transport, expected_owner_id="UOWNER", assurance="remote_authenticated_slack_identity",
        )

    monkeypatch.setattr(human_input_owner, "select_owner_approval_provider", select)
    return transport


def request(**kwargs):
    options = {"operation": "request_delivery_approval", "subject": SUBJECT,
               "prompt": "Authorize this exact delivery.", "wait_seconds": 0}
    return owner_approval.request_owner_approval(**{**options, **kwargs})


def owner_reply(text, *, user="UOWNER", message_id="C123:2.0"):
    return human_input.HumanInputReply(text=text, user_id=user, message_id=message_id, received_at=time.time())


def test_challenge_is_bare_lowercase_hex_of_the_canonical_subject():
    hex_digest, response = owner_approval.challenge_for(SUBJECT)
    reordered = dict(reversed(list(SUBJECT.items())))

    assert re.fullmatch(r"[0-9a-f]{64}", hex_digest)
    assert response == f"APPROVE {hex_digest}"
    assert owner_approval.challenge_for(reordered) == (hex_digest, response)
    assert owner_approval.challenge_for(SUBJECT, "REVOKE") == (hex_digest, f"REVOKE {hex_digest}")
    with pytest.raises(ValueError, match="verb"):
        owner_approval.challenge_for(SUBJECT, "DELETE")


@pytest.mark.parametrize("reply", [
    "looks good", "ok", "don't approve", "approve? not yet", "revoke", "APPROVE " + "f" * 64,
    "approve sha256:" + "f" * 64, "",
])
def test_a_reply_that_does_not_approve_this_challenge_is_refused(slack, reply):
    with pytest.raises(owner_approval.OwnerApprovalMismatch):
        request(provider="chat_in_session", in_session_approval=reply)
    assert request(provider="chat_in_session")["status"] == "approval_required"


def test_chat_in_session_plain_approval_is_lower_assurance_keeps_the_note_and_is_single_use(slack):
    response = owner_approval.challenge_for(SUBJECT)[1]

    approved = request(provider="chat_in_session", in_session_approval="Approved. We wrote this plan together.\n")

    assert approved.pop("owner_reply") == "Approved. We wrote this plan together."
    assert approved["status"] == "approved"
    assert approved["approval_response"] == response
    assert approved["owner"] == "single-user-chat-session"
    assert approved["assurance"] == "lower_assurance_single_user_chat_session_assertion"
    assert approved["transport"] == "chat-in-session-owner-assertion"
    assert approved["authority_ref"] and approved["response_message_id"]
    # Consumed: asking again returns the same reply and opens nothing remote.
    assert request() == approved
    assert slack.delivered == []


@pytest.mark.parametrize("provider", ["chat_in_session", "databricks_in_session"])
def test_portable_recheck_uses_only_the_recorded_decision(slack, provider):
    asked = request(provider=provider)
    assert asked["status"] == "approval_required"
    assert not slack.delivered
    approved = request(provider="chat_in_session", in_session_approval=asked["approval_response"])
    assert request(provider=provider) == approved
    assert request(provider=provider, subject={**SUBJECT, "generation": 7})["status"] == "approval_required"
    assert request(provider=provider, operation="other")["status"] == "approval_required"
    assert not slack.delivered


def test_long_prompt_is_shortened_so_approval_still_records(slack):
    long_prompt = "Approve the plan.\n" + "\n".join(f"- finding {i}: " + "x" * 300 for i in range(12))
    response = owner_approval.challenge_for(SUBJECT)[1]

    approved = request(prompt=long_prompt, provider="chat_in_session", in_session_approval=response)
    assert approved["status"] == "approved"

    other = {**SUBJECT, "generation": 7}
    assert request(subject=other, prompt=long_prompt)["status"] == "pending"
    message = slack.delivered[-1].message
    assert len(message) <= human_input.MAX_MESSAGE_LENGTH
    assert message.startswith("Approve the plan.")
    assert message.endswith("Challenge: " + owner_approval.challenge_for(other)[1])


def test_slack_pending_is_idempotent_then_chat_supersedes_and_late_slack_reply_is_ignored(slack):
    response = owner_approval.challenge_for(SUBJECT)[1]

    first = request()
    second = request()

    assert first["status"] == second["status"] == "pending"
    assert first["channels"] == ["slack", "chat_in_session"]
    assert first["request_id"] == second["request_id"]
    assert first["expires_at"]
    assert len(slack.delivered) == 1
    assert slack.delivered[0].message.endswith(
        "\nReply approve (a note may follow) or decline. Challenge: " + response)
    slack.thread = [owner_reply("looks fine"), owner_reply("approve " + "f" * 64, message_id="C123:4.0"),
                    owner_reply("approve", user="USOMEONE", message_id="C123:3.0")]
    assert request()["status"] == "pending"

    approved = request(provider="chat_in_session", in_session_approval=response)

    assert approved["status"] == "approved" and approved["transport"] == "chat-in-session-owner-assertion"
    assert slack.closed == [(first["request_id"], owner_approval._SUPERSEDED_NOTICE)]
    slack.thread = [owner_reply(response)]
    late = human_input.poll_human_input_request(first["request_id"], transport=slack)
    assert late.status == "superseded" and late.response is None
    assert request() == approved
    assert len(slack.delivered) == 1


@pytest.mark.parametrize(("text", "status"), [
    ("  {response}\n", "approved"), ("approve", "approved"), ("Approved, thanks", "approved"),
    ("DECLINE", "declined"), ("decline", "declined"),
])
def test_first_valid_slack_reply_decides(slack, text, status):
    response = owner_approval.challenge_for(SUBJECT)[1]
    slack.thread = [owner_reply(text.format(response=response))]

    result = request()

    assert result["status"] == status
    if status == "approved":
        assert result["owner"] == "UOWNER"
        assert result["assurance"] == "remote_authenticated_slack_identity"
        assert result["transport"] == "slack"
        assert request(provider="databricks_in_session") == result
    else:
        assert request(provider="databricks_in_session")["status"] == "approval_required"
    assert len(slack.delivered) == 1


def test_pending_slack_request_expires_after_its_deadline(slack, tmp_path):
    pending = request()
    with sqlite3.connect(tmp_path / "human-input.sqlite3") as connection:
        connection.execute("UPDATE human_input_requests SET deadline_at = ? WHERE request_id = ?",
                           (time.time() - 1, pending["request_id"]))

    expired = request()

    assert expired == {"status": "expired", "approval_response": pending["approval_response"],
                       "challenge_sha256": pending["challenge_sha256"]}
    assert human_input.get_human_input_request(pending["request_id"]).status == "expired"
    # A later request opens a fresh remote request.
    assert request()["request_id"] != pending["request_id"]
    assert len(slack.delivered) == 2


def test_no_remote_channel_requires_the_in_session_reply(tmp_path, monkeypatch):
    monkeypatch.setenv("ANCHOR_HUMAN_INPUT_STATE_PATH", str(tmp_path / "human-input.sqlite3"))
    monkeypatch.setattr(human_input_owner, "_is_windows", lambda: False)
    monkeypatch.delenv("DATABRICKS_RUNTIME_VERSION", raising=False)

    result = request()

    assert result["status"] == "approval_required"
    assert result["channels"] == ["chat_in_session"]
    monkeypatch.setenv("DATABRICKS_RUNTIME_VERSION", "serverless")
    assert request()["channels"] == ["databricks_in_session", "chat_in_session"]


def test_installation_inbox_across_processes(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys

    store = tmp_path / "owner.sqlite3"
    (tmp_path / "anchor-approvals.toml").write_text(
        f"channel = 'chat'\ndecision_store = '{store.as_posix()}'\n", encoding="utf-8")
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    monkeypatch.setenv("ANCHOR_HUMAN_INPUT_STATE_PATH", str(tmp_path / "ignored.db"))
    monkeypatch.setenv("ANCHOR_SLACK_USER_ID", "ignored")
    first = request(provider="chat_in_session")
    assert request(provider="chat_in_session")["request_id"] == first["request_id"]
    second = request(subject={**SUBJECT, "generation": 8})
    assert [r["request_id"] for r in human_input.pending_approvals()] == [first["request_id"], second["request_id"]]
    approved = request(provider="chat_in_session", in_session_approval=first["approval_response"])
    code = '''
import sys, json
from odibi_anchor import human_input, owner_approval
sys.prefix = sys.argv[1]
print(json.dumps([owner_approval.request_owner_approval(operation='request_delivery_approval',
    prompt='Read decision', subject=%r, provider='chat_in_session')['authority_ref'],
    [r['request_id'] for r in human_input.pending_approvals()]]))
''' % SUBJECT
    import json
    result = subprocess.check_output([sys.executable, "-c", code, str(tmp_path)], text=True,
                                     env={**os.environ, "ANCHOR_HUMAN_INPUT_STATE_PATH": str(tmp_path / "other.db")})
    assert json.loads(result) == [approved["authority_ref"], [second["request_id"]]]
    assert store.exists() and not (tmp_path / "other.db").exists() and not (tmp_path / "ignored.db").exists()


def test_installation_refuses_relative_decision_store(tmp_path, monkeypatch):
    import sys

    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    (tmp_path / "anchor-approvals.toml").write_text("channel='chat'\ndecision_store='relative.db'")
    with pytest.raises(human_input.HumanInputConfigurationError, match="absolute"):
        request(provider="chat_in_session")


def test_store_migrates_an_existing_database_additively(tmp_path):
    path = tmp_path / "human-input.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE human_input_requests (request_id TEXT PRIMARY KEY, message TEXT NOT NULL, "
            "status TEXT NOT NULL, created_at REAL NOT NULL, deadline_at REAL NOT NULL, delivered_at REAL, "
            "transport TEXT NOT NULL, transport_ref TEXT, response TEXT, response_user_id TEXT, "
            "response_message_id TEXT UNIQUE, responded_at REAL, last_error TEXT)"
        )
        connection.execute(
            "INSERT INTO human_input_requests VALUES ('old', 'Question', 'answered', 1, 2, 1, 'slack', "
            "'C1:1.0', 'yes', 'U1', 'C1:2.0', 1.5, NULL)"
        )

    store = human_input._RequestStore(path)

    old = store.get("old")
    assert old.response == "yes" and old.challenge is None and old.owner_id is None
    created = store.create("Question", 1, "slack", time.time(), challenge="APPROVE " + "a" * 64,
                           operation="test", owner_id="U1")
    assert store.find("APPROVE " + "a" * 64) == [created]
