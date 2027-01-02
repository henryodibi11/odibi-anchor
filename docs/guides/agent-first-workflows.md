# Agent-first workflows (0.4.0)

Anchor is the framework agents use end to end: planning, implementation and delivery. A host
harness (OpenCode, Databricks, Amp) only maps its roles onto Anchor and supplies what Anchor
cannot observe. Every process rule below lives in Anchor, so it behaves the same on every host.

## Owner touchpoints

The owner is needed at four points only:

1. Approve a high-risk plan (spec plus its work items). Lower-risk plans retain evidence without waiting for approval.
2. Approve a delivery (push, pull request, release).
3. Decide pending lessons (open observations and candidate memories).
4. Resolve a real blocker that Anchor refuses and the agent cannot fix.

## Owner approval

For plan approval, delivery and revocation, separate requesting a decision from verifying who made it.

- The challenge is `APPROVE <64 lowercase hex>` (or `REVOKE <64 hex>`), the SHA-256 of the exact
  subject. It never carries a `sha256:` prefix, so every transport can match it.
- The owner replies `approve` (or `revoke`, or `decline`), optionally followed by a note such as
  "approve, we wrote this plan together"; the full challenge line also works. The channel binds the
  reply to its subject: Slack reads only the owner's replies in the request's own thread, and an
  in-session reply answers the subject shown in that turn. A reply that starts with any other word,
  or quotes a different challenge hash, decides nothing. An in-session approval returns the owner's
  words as `owner_reply`, and plan approval saves them.
- With authorized Slack configuration, omit `provider` to request an authenticated response. A plain CLI or MCP client can check a `pending` request without relaying the reply. Stop on decline or expiry. The default response window is 30 minutes.
- To avoid a remote post, specify `provider="chat_in_session"` or `provider="databricks_in_session"` without a reply. If Anchor returns `approval_required`, the client has no decision yet. A provider name, a notebook session and a copy of the challenge do not prove owner identity.
- Any client, including the CLI and standalone MCP servers such as Codex or Claude Code, may pass the owner's in-session reply as `in_session_approval` for plan approval, delivery approval and revocation. Pass the owner's own words only after they typed them; Anchor cannot tell a relayed reply from an invented one, so every in-session decision keeps its lower-assurance label. Use Slack when you need an authenticated decision. A client can also resume after a host records a decision in the same protected human-input store. Refresh the plan or workflow first. If still outstanding, repeat the request with the same provider, no reply and a fresh workflow request ID. Anchor checks the operation and exact subject again. A successful check can apply the approval, never the delivery itself.
- If the host cannot verify replies and no authenticated channel is available, leave the decision outstanding. Separate machines do not share decisions automatically. Never copy the approval database between trust domains. Memory promotion retains its own exact-reply requirement.
- A challenge is single use. The first accepted reply consumes it; Anchor closes the other
  channel (Slack gets a thread reply saying the request was answered elsewhere) and rejects
  late replies.

Interface (`odibi_anchor.owner_approval`, used by delivery, revocation and plan approval):

- `challenge_for(subject, verb="APPROVE") -> (hex, "VERB <hex>")`.
- `request_owner_approval(*, operation, subject, prompt, verb="APPROVE", provider=None,
  in_session_approval=None, wait_seconds=0, timeout_minutes=30)` returns `status`
  `approved` (with `owner`, `assurance`, `transport`, `authority_ref`,
  `response_message_id`), `pending` (a Slack request is open; `channels`, `expires_at`),
  `approval_required` (no remote channel; only an in-session reply can answer), `expired` or
  `declined`. Every result carries `approval_response` and `challenge_sha256`. A reply that
  does not approve this challenge raises `OwnerApprovalMismatch`, naming the failed checks.
- Workflow `request_delivery_approval` and `revoke_delivery` accept `provider`,
  `in_session_approval` and `wait_seconds`. Anything but `approved` returns a
  `workflow_owner_approval` packet with `next_operation`/`available_operations`, changes
  nothing and is not stored for replay; only an approved reply transitions.

### Configure one installation

Place `anchor-approvals.toml` beside the virtual environment's `pyvenv.cfg`, outside project checkouts. Reapply it when replacing that environment. For example:

```toml
channel = 'chat'
decision_store = '/home/me/.odibi-anchor/decisions.sqlite3'
```

Use an absolute, owner-private path, pointing to your existing decision database if you have one. `chat` avoids remote requests. `slack` reads `ANCHOR_SLACK_*` from the process; `windows_user` reads the same settings from the Windows user's Environment registry key. Never put tokens in this file. Without the file, the existing environment-based selection applies. `anchor approvals` lists unexpired requests without answering them. Continue unrelated work while a decision is pending.

### Close a task

Use `anchor("learning", "close", lesson="Compare the exported count against the source count.")` or `anchor("learning", "close", outcome="nothing_reusable_learned")`. Optional `memory_feedback` accepts an ordered list of `disposition` and `evaluate` commands. Add `not_consulted=True` only if you did not consult any remaining selections. Omitted feedback stays unknown. Mandatory safety instructions still apply.

For a `change` or `quick_change` producer on a clean local Git commit, pass `run_checks=True` to submit the candidate and run its accepted pytest or command criteria, preflight and self-review. Check the commands before opting in. On reconnect, orient and rebind the exact task. Inspect `continuity` for restored checks, refreshed path checks and evidence that needs repeating. Anchor still requires explicit `touched` registration for unregistered edits. Closure runs or reuses the gate and records the assessment. Check the returned closure status. Workflow review and delivery remain separate.

## Modes are contracts

Each task mode publishes a contract: the fields to fill, the evidence that counts, the review
its rigor requires, and where the owner approves. `anchor("help", "mode", "<mode>")` returns it,
and an accepted task carries `mode_contract`. Agents fill everything the contract asks for and
follow `next_operation`.

Rigor scales the ceremony:

| Rigor | Plan reviews before owner approval | Delivery review |
|---|---|---|
| direct | 1 independent approving review | independent review required |
| compact | 2 independent approving reviews, distinct angles | independent review required |
| full | 4 independent approving reviews, distinct angles, one `adversarial` | independent review required |

Any task that can save records, such as a `planning` task, may review a plan; no host role is
needed. Anchor records the task window of each plan write and each review, and `check_plan`
labels every current review with what it observed: `host_assigned`, `separate_task` (a task that
never wrote the plan), `self`, or `unknown` (recorded before task windows were captured). Only
`host_assigned` and `separate_task` reviews count as independent. `separate_task` does not prove a
different person or a fresh model context.

A missing independent review is a `review_shortfall`, not a blocking problem. `request_plan_approval`
shows the shortfall in the owner's prompt and binds it into the approval subject, so the saved
approval says exactly what the owner accepted. Real defects still block: missing plan content, open
blocking findings, rejecting verdicts, dependency order and an unbound specification.

Documentation in a repository is a `documentation` task with `execution_mode="source_change"`
and command or review criteria. Pipeline and configuration work (YAML, pipeline config) uses
the `pipeline` mode.

## Finish work without granting permission to deliver

`workflow accept_plan` acknowledges an execution contract. It cannot approve a work item or authorize delivery. The producer captures `workflow implemented`, measures the planned criteria, inspects the diff with `review`, runs the gate and closes learning. After a disconnect, use `task_rebind` with the exact task window. It checks the latest handoff and restores still-valid checks for a bound Git candidate. A handoff never grants a role.

A separate host-assigned reviewer accepts a read-only review task for the workflow, inspects the candidate and records findings with `workflow review`. After qualification, call `anchor("workflow", "check_claim", workflow_id=...)`. `done=true` with `pending=["owner_approval"]` means technical work is complete and the next authorized task can start. Never deliver from a claim. Use the existing exact-subject owner challenge and verify the destination separately.

The trusted Python host calls `bootstrap.init_host` instead of `init` and retains its fourth result. After authenticating the principal and checking the accepted task, it calls `host.issue(principal=..., role=...)`. Pass only the dispatcher to the agent. Call `host.revoke()` when the assignment ends. Roles are process-local, scoped to the current route, session and task, and do not survive reconnects. Plain CLI and standalone MCP calls have no privileged assignment. A host must protect the issuer and state: this API does not isolate arbitrary Python running as the same operating-system user. Provision projects through host registration before agent startup.

For shared MCP, start `mcp_server.serve(host_adapter=adapter)` in the host process. The adapter receives `(dispatcher, host, route)` and returns the wrapped dispatcher. Never leave a reviewer assignment on a shared connection. For a verified child operation, call `host.dispatch_child(call_id=..., consume=...)`. The host callback must atomically consume the exact pending operation from its protected ledger, after checking the child launch, parent, route, task, and result against the invocation. Never use tool arguments as the receipt store.

The receipt contains `project_id`, `task_window_id`, `parent`, `child`, `call_id`, `kind`, `action`, `command` and `kwargs`. For `production`, include all contributing child IDs in `children` with `child` first. For `review`, relay one reviewer's exact findings on the current subject. Anchor records `same_account_child_session` and the receipt digest, excludes known producers from review, and discards the assignment even if the operation fails. This proves what the host observed, not isolation between OS accounts.

## Criteria

A workflow criterion names how it is measured:

| method | Measured by | Evidence |
|---|---|---|
| `pytest` | `anchor("test", target=[...], workflow_criterion=id)` | counts, environment |
| `command` | `anchor("test", workflow_criterion=id)` runs the plan's `argv` | exit code, output digest and tail, environment |
| `review` | the workflow review | the review verdict and findings |
| `artifact_sha256` | `workflow check_artifact` | expected and observed digests |

For a clean Git source change, declare `"baseline": "regression"` on a pytest criterion with one exact node such as `tests/test_rate.py::test_zero_flow`. Anchor runs that test against a temporary export of the admitted commit and requires one failure there and one pass on the candidate. `"baseline": "preserved"` requires identical test bytes and a pass on both. Collection errors and skips never count as failures. Inspect the failure reason before attributing it to the defect. Omit comparison for candidate-only checks such as a new facility with no prior behavior.

A command criterion is `{"id", "method": "command", "expected", "argv": [...],
"environment"?, "cwd"?, "timeout_seconds"?, "expected_exit_code"?}`. `argv` runs without a
shell, in the target root (or `cwd` under it). No test file is needed for work that has no tests.

## Test environments

`projects.<id>.test_environments.<host>.<name>` in the portfolio names where criteria run:

```toml
[projects."odibi-agent".test_environments.win-desktop.windows]
kind = "local"
python = "C:\\Users\\me\\.venvs\\odibi-dev\\Scripts\\python.exe"

[projects."odibi-agent".test_environments.win-desktop.wsl-spark]
kind = "wsl"
distro = "Ubuntu"
python = "/home/me/venvs/odibi-spark/bin/python"
```

`kind = "runtime"` uses Anchor's own interpreter (for example on Databricks). A criterion's
`environment` selects one; without it, the project's `test_python` or Anchor's interpreter
runs as before. Evidence records the environment name and kind.

## Planning records

The planner writes Anchor records directly instead of a separate plans folder. A `planning`
task needs no workflow: without one it may write only planning records (problems, specs,
work items, decisions), and the owner's plan approval governs them.

- Problem Record: the investigation (`problem create/update`).
- Spec: the shared design (`spec create` with `content`, `spec update`).
- Work items: one pull request each, with `depends_on` (work item IDs).
- Reviews: `work_item review` records the angle, verdict, findings and reviewer, bound to the
  work item's fingerprint. A later edit makes the review stale.
- `work_item next` returns the items whose dependencies are completed.
- `work_item request_plan_approval` asks the owner to approve the spec and its work items
  once the reviews satisfy the rigor; the approval binds their exact fingerprints.

## Lessons

`gate` and `learning assess` results carry `pending_owner_decisions`: open observations and
candidate memories, each with its options (activate, reject, defer, derive) and the copy-ready
operation for each. The agent shows them in its report; the owner decides; the agent records
the decision through Anchor.
