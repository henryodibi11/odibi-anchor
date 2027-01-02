"""One owner-approval rule for plan approval, delivery, revocation and memory promotion.

The challenge is ``VERB <64 lowercase hex>``: the SHA-256 of the exact canonical subject.
The channel binds a reply to its challenge, so the owner may reply with the verb alone
(``approve``, optionally with a note) instead of typing the hash; see :func:`reply_verdict`.
Channels open together and the first valid reply wins:

- Slack (remote, authenticated) is posted once per challenge and polled for at most
  ``wait_seconds``; until a reply arrives the result is ``pending``.
- In-session chat (``provider="chat_in_session"``) or Databricks in-session completes the
  same challenge with the reply the owner typed, superseding an open Slack request.
- Without Slack the result is ``approval_required``. A trusted host must verify the reply.
  Plain clients can check the same decision without a reply or a local dialog.

A challenge is single use: once one channel records the exact reply, later replies on any
channel are refused and the same approved record is returned again.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from odibi_anchor import human_input, human_input_owner
from odibi_anchor.human_input import (
    MAX_TIMEOUT_MINUTES,
    HumanInputConfigurationError,
    HumanInputError,
    HumanInputRequest,
    HumanInputTimeout,
)
from odibi_anchor.human_input_slack import approval_environment, slack_environment_variables

DEFAULT_WAIT_SECONDS = 0
MAX_WAIT_SECONDS = 120
DEFAULT_TIMEOUT_MINUTES = 30
CHAT_IN_SESSION = "chat_in_session"
DATABRICKS_IN_SESSION = "databricks_in_session"
VERBS = ("APPROVE", "REVOKE")
DECLINE = "DECLINE"
_LOCAL_WINDOWS_TRANSPORT = "local-windows-owner-presence"
ASSURANCE_BY_TRANSPORT = {
    "slack": "remote_authenticated_slack_identity",
    "local-windows-owner-presence": "interactive_local_windows_account_presence",
    "databricks-in-session-owner-assertion": "lower_assurance_single_user_databricks_in_session_assertion",
    "chat-in-session-owner-assertion": "lower_assurance_single_user_chat_session_assertion",
}
_SUPERSEDED_NOTICE = (
    "This request was answered in another channel. It is closed; later replies here are ignored."
)


class OwnerApprovalMismatch(HumanInputError):
    """A reply did not match the exact challenge, owner or transport. Nothing was approved.

    ``mismatches`` names each failed check without echoing the received reply text.
    """

    def __init__(self, approval_response: str, mismatches: list[dict[str, Any]]) -> None:
        self.approval_response = approval_response
        self.mismatches = mismatches
        failed = "; ".join(item["check"] for item in mismatches)
        super().__init__(f"owner reply does not match the exact challenge (failed: {failed})")


def challenge_for(subject: dict, verb: str = "APPROVE") -> tuple[str, str]:
    """Return ``(hex, "VERB <hex>")`` for the SHA-256 of the canonical subject JSON."""
    if verb not in VERBS:
        raise ValueError(f"verb must be one of {', '.join(VERBS)}")
    if not isinstance(subject, dict) or not subject:
        raise ValueError("subject must be a non-empty JSON object")
    encoded = json.dumps(subject, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    hex_digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    return hex_digest, f"{verb} {hex_digest}"


def reply_verdict(text: str, approval_response: str) -> str | None:
    """Read an owner reply to one challenge: ``"approve"``, ``"decline"`` or ``None``.

    The channel, not the text, binds a reply to its subject: Slack reads only the owner's
    replies in the request's own thread, and an in-session reply answers the subject shown
    in that turn. So the owner may answer with the verb alone (``approve``, ``Approved.``),
    optionally followed by a note, or with the full challenge line. A reply that quotes a
    different challenge hash, or starts with any other word, decides nothing.
    """
    verb, hex_digest = approval_response.split(" ", 1)
    words = text.strip().split()
    if not words:
        return None
    first = words[0].lower().rstrip(".,!:;")
    if first in {verb.lower(), verb.lower() + "d"}:
        quoted = re.findall(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text.lower())
        return None if any(value != hex_digest for value in quoted) else "approve"
    if first in {DECLINE.lower(), DECLINE.lower() + "d"}:
        return "decline"
    return None


class _PlainReplies:
    """Present each owner reply to the store as the exact challenge line or ``DECLINE``.

    The store consumes a challenge by recording it verbatim, so single use and the
    recorded-decision recheck keep working for plain replies.
    """

    def __init__(self, transport: Any, approval_response: str) -> None:
        self._transport = transport
        self._approval_response = approval_response

    def __getattr__(self, name: str) -> Any:
        return getattr(self._transport, name)

    def replies(self, transport_ref: str) -> list[Any]:
        canonical = {"approve": self._approval_response, "decline": DECLINE}
        return [replace(reply, text=canonical.get(reply_verdict(reply.text, self._approval_response), reply.text))
                for reply in self._transport.replies(transport_ref)]


def _text_mismatch(received: str, approval_response: str) -> list[dict[str, Any]]:
    if reply_verdict(received, approval_response) == "approve":
        return []
    return [{
        "check": "reply_text",
        "detail": f"the reply must start with {approval_response.split()[0].lower()} "
                  "(a note may follow) or be the challenge line",
        "received_length": len(received), "expected_length": len(approval_response),
    }]


def reply_mismatches(record: Any, approval_response: str, *, expected_owner_id: str,
                     transport_name: str) -> list[dict[str, Any]]:
    """Name every check a reply record fails; an empty list means it is the exact approval."""
    received = record.response if isinstance(getattr(record, "response", None), str) else ""
    mismatches = _text_mismatch(received, approval_response)
    if getattr(record, "response_user_id", None) != expected_owner_id:
        mismatches.append({"check": "owner", "detail": "the reply came from a different user than the configured owner",
                           "expected_owner_id": expected_owner_id})
    if getattr(record, "transport", None) != transport_name:
        mismatches.append({"check": "transport", "detail": "the reply arrived through a different transport",
                           "expected_transport": transport_name})
    if not getattr(record, "request_id", None) or not getattr(record, "response_message_id", None):
        mismatches.append({"check": "message_ids", "detail": "the reply is missing its request or message id"})
    return mismatches


def _databricks_runtime() -> bool:
    return not human_input_owner._is_windows() and bool(os.environ.get("DATABRICKS_RUNTIME_VERSION"))


def _in_session_channels() -> list[str]:
    return [DATABRICKS_IN_SESSION, CHAT_IN_SESSION] if _databricks_runtime() else [CHAT_IN_SESSION]


def _expires_at(record: HumanInputRequest) -> str:
    return datetime.fromtimestamp(record.deadline_at, UTC).isoformat()


def _approved(record: Any, base: dict[str, Any], assurance: str | None) -> dict[str, Any]:
    assurance = assurance or ASSURANCE_BY_TRANSPORT.get(record.transport)
    if assurance is None:
        raise HumanInputConfigurationError(f"No owner assurance is defined for transport {record.transport!r}")
    return {"status": "approved", **base, "owner": record.response_user_id, "assurance": assurance,
            "transport": record.transport, "authority_ref": record.request_id,
            "response_message_id": record.response_message_id}


def _consumed(approval_response: str, operation: str) -> HumanInputRequest | None:
    """Return the request that already consumed this challenge, if any."""
    for record in human_input.find_human_input_requests(approval_response):
        if (record.status == "answered" and record.response == approval_response
                and record.operation == operation and record.owner_id and record.response_user_id == record.owner_id):
            return record
    return None


def _supersede(approval_response: str, *, except_request_id: str | None) -> None:
    """Close every other open request for this challenge; Slack gets a thread reply."""
    if not any(record.status in {"created", "pending"} and record.request_id != except_request_id
               for record in human_input.find_human_input_requests(approval_response)):
        return
    try:
        transport = human_input_owner.select_owner_approval_provider().transport
    except HumanInputError:
        transport = None
    human_input.supersede_human_input_requests(
        approval_response, reason=_SUPERSEDED_NOTICE, except_request_id=except_request_id,
        transport=transport if getattr(transport, "resumable", False) else None,
    )


def _validate(operation: str, prompt: str, provider: str | None, in_session_approval: str | None,
              wait_seconds: int, timeout_minutes: int) -> None:
    if not isinstance(operation, str) or not operation.strip():
        raise ValueError("operation must be a non-empty string")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string")
    if provider not in (None, CHAT_IN_SESSION, DATABRICKS_IN_SESSION):
        raise ValueError("provider must be omitted, 'chat_in_session' or 'databricks_in_session'")
    if in_session_approval is not None and not isinstance(in_session_approval, str):
        raise ValueError("in_session_approval must be the owner's reply string")
    if type(wait_seconds) is not int or not 0 <= wait_seconds <= MAX_WAIT_SECONDS:
        raise ValueError(f"wait_seconds must be an integer from 0 to {MAX_WAIT_SECONDS}")
    if type(timeout_minutes) is not int or not 1 <= timeout_minutes <= MAX_TIMEOUT_MINUTES:
        raise ValueError(f"timeout_minutes must be an integer from 1 to {MAX_TIMEOUT_MINUTES}")


def request_owner_approval(
    *,
    operation: str,
    subject: dict,
    prompt: str,
    verb: str = "APPROVE",
    provider: str | None = None,
    in_session_approval: str | None = None,
    wait_seconds: int = DEFAULT_WAIT_SECONDS,
    timeout_minutes: int = DEFAULT_TIMEOUT_MINUTES,
) -> dict:
    """Ask the owner to approve one exact subject without blocking for long.

    Returns a dict whose ``status`` is ``approved`` (with ``owner``, ``assurance``,
    ``transport``, ``authority_ref`` and ``response_message_id``), ``pending`` (a remote
    request is open), ``approval_required`` (only an in-session reply can answer),
    ``expired`` or ``declined``. Every result carries ``approval_response`` (the exact
    challenge line) and ``challenge_sha256``. Raises :class:`OwnerApprovalMismatch` for an
    in-session or local reply that does not approve this challenge.
    """
    _validate(operation, prompt, provider, in_session_approval, wait_seconds, timeout_minutes)
    challenge_sha256, approval_response = challenge_for(subject, verb)
    # The subject, not this text, is what the challenge binds, so a long prompt (for example
    # many open minor findings) is shortened to fit the human-input message limit.
    reply_line = f"\nReply {verb.lower()} (a note may follow) or decline. Challenge: {approval_response}"
    text = prompt.strip()
    if len(text) + len(reply_line) > human_input.MAX_MESSAGE_LENGTH:
        marker = "\n[shortened; the approval subject holds the full detail]"
        text = text[: human_input.MAX_MESSAGE_LENGTH - len(reply_line) - len(marker)].rstrip() + marker
    message = text + reply_line
    base = {"approval_response": approval_response, "challenge_sha256": challenge_sha256}

    def queue(channels):
        store = human_input._RequestStore()
        request_id = store.enqueue(approval_response, operation, message, timeout_minutes)
        return {"status": "approval_required", **base, "channels": channels,
                "request_id": request_id, "expires_at": _expires_at(store.get(request_id))}

    if provider is not None or in_session_approval is not None:
        if provider is None:
            if not _databricks_runtime():
                raise HumanInputConfigurationError(
                    "in_session_approval requires provider='chat_in_session' (or 'databricks_in_session' "
                    "on Databricks)"
                )
            provider = DATABRICKS_IN_SESSION
        owner_reply = in_session_approval
        if owner_reply is not None:
            mismatches = _text_mismatch(owner_reply, approval_response)
            if mismatches:
                raise OwnerApprovalMismatch(approval_response, mismatches)
            # The store records the challenge line; the result keeps the owner's own words.
            in_session_approval = approval_response
        consumed = _consumed(approval_response, operation)
        if consumed is not None:
            return _approved(consumed, base, None)
        if in_session_approval is None:
            return queue([provider])
        selected = human_input_owner.select_owner_approval_provider(
            provider=provider, in_session_approval=in_session_approval,
        )
        record = human_input.open_human_input_request(
            message, timeout_minutes, challenge=approval_response, operation=operation,
            owner_id=selected.expected_owner_id, transport=selected.transport,
        )
        record = human_input.poll_human_input_request(
            record.request_id, transport=selected.transport,
            accept=lambda reply: reply.text == approval_response,
        )
        if record.status != "answered":
            consumed = _consumed(approval_response, operation)
            if consumed is None:
                raise HumanInputError(f"In-session approval could not be recorded (status {record.status})")
            return _approved(consumed, base, None)
        _supersede(approval_response, except_request_id=record.request_id)
        approved = _approved(record, base, selected.assurance)
        return approved if owner_reply == approval_response else {**approved, "owner_reply": owner_reply.strip()}

    consumed = _consumed(approval_response, operation)
    if consumed is not None:
        return _approved(consumed, base, None)
    try:
        selected = human_input_owner.select_owner_approval_provider()
    except HumanInputConfigurationError:
        env = approval_environment()
        if any(env.get(name) for name in slack_environment_variables(env)):
            raise
        return queue(_in_session_channels())

    if getattr(selected.transport, "resumable", False):
        record = human_input.open_human_input_request(
            message, timeout_minutes, challenge=approval_response, operation=operation,
            owner_id=selected.expected_owner_id, transport=selected.transport,
        )
        record = human_input.poll_human_input_request(
            record.request_id, transport=_PlainReplies(selected.transport, approval_response),
            wait_seconds=wait_seconds,
            accept=lambda reply: reply.text.strip() in {approval_response, DECLINE},
        )
        if record.status == "answered" and record.response == approval_response:
            _supersede(approval_response, except_request_id=record.request_id)
            return _approved(record, base, selected.assurance)
        if record.status == "answered":
            return {"status": "declined", **base}
        if record.status == "expired":
            return {"status": "expired", **base}
        consumed = _consumed(approval_response, operation)
        if consumed is not None:
            return _approved(consumed, base, None)
        if record.status != "pending":
            raise HumanInputError(f"Owner approval request ended as {record.status}")
        return {"status": "pending", **base, "channels": [selected.transport.name, *_in_session_channels()],
                "expires_at": _expires_at(record), "request_id": record.request_id}

    if selected.transport.name == _LOCAL_WINDOWS_TRANSPORT:
        # The local dialog would hold the agent's call and pop up on the desktop; without a
        # remote channel the owner answers in the session instead.
        return queue(_in_session_channels())

    try:
        record = human_input.request_human_input_record(
            message, timeout_minutes=timeout_minutes, transport=_PlainReplies(selected.transport, approval_response),
            challenge=approval_response, operation=operation, owner_id=selected.expected_owner_id,
        )
    except HumanInputTimeout:
        return {"status": "expired", **base}
    if record.response == DECLINE and record.response_user_id == selected.expected_owner_id:
        return {"status": "declined", **base}
    mismatches = reply_mismatches(record, approval_response, expected_owner_id=selected.expected_owner_id,
                                  transport_name=selected.transport.name)
    if mismatches:
        raise OwnerApprovalMismatch(approval_response, mismatches)
    _supersede(approval_response, except_request_id=record.request_id)
    return _approved(record, base, selected.assurance)


__all__ = [
    "ASSURANCE_BY_TRANSPORT",
    "CHAT_IN_SESSION",
    "DATABRICKS_IN_SESSION",
    "DEFAULT_TIMEOUT_MINUTES",
    "DEFAULT_WAIT_SECONDS",
    "OwnerApprovalMismatch",
    "challenge_for",
    "reply_mismatches",
    "request_owner_approval",
]
