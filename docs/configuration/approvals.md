# Choose where owner decisions go

For a local trial, choose **chat** if you don't want Anchor to post approval requests to Slack. This selects how to ask, not who can answer. A plain CLI or MCP client cannot turn a pasted reply into an authenticated owner decision.

Start with the private environment from [Windows](../setup/windows.md) or [Linux and WSL](../setup/linux.md). The checks below list decisions without requesting, approving or delivering anything.

## 1. Identify the installation and the store

Anchor 0.4.30 looks for `anchor-approvals.toml` in the running Python environment's `sys.prefix`, **beside `pyvenv.cfg`**. In the demo that's `anchor-demo/venv/anchor-approvals.toml`, not `host/anchor.toml`, `repo`, `Scripts` or `bin`. All clients using that installation share the setting. Confirm which environment starts each client.

If that file already exists, don't overwrite it. If you already have decisions, identify their existing private database before changing settings. A different path can make pending requests appear to vanish. Store selection, first match wins:

1. The installation file's absolute `decision_store`.
2. `ANCHOR_HUMAN_INPUT_STATE_PATH` if no file exists.
3. `odibi-anchor/human-input.sqlite3` under `XDG_STATE_HOME`, otherwise under the user's `.local/state` directory.

Without the file, channel selection also uses the environment. It is **not** a guarantee of chat-only operation. Keep separate trust domains in separate installations and stores. Never copy a decision database across them.

## 2. Pin a local channel (optional, owner only)

For a new demo, create the file above with a text editor. Use **one** example, replacing the sample account and directory with your actual absolute path. Single quotes preserve Windows backslashes. TOML does not expand `$HOME`, `%USERPROFILE%` or `~` here.

**Windows**

```toml
channel = 'chat'
decision_store = 'C:\Users\alex\anchor-demo\state\decisions.sqlite3'
```

**Linux**

```toml
channel = 'chat'
decision_store = '/home/alex/anchor-demo/state/decisions.sqlite3'
```

Use exactly these two keys. Keep the parent directory private to the owner, outside version control, and don't use a symlink for the database. Restart clients after a change. Reapply the setting deliberately if you replace the venv; the decision database lives outside it.

| `channel` | What it selects |
| --- | --- |
| `chat` | No automatic Slack request. A trusted host must observe and verify the actual owner reply. Without one, leave the decision outstanding. |
| `slack` | Requires `ANCHOR_SLACK_BOT_TOKEN`, `ANCHOR_SLACK_CHANNEL_ID` and `ANCHOR_SLACK_USER_ID` in the launching process. Use an authorized private, workspace-only channel and the owner's member ID. |
| `windows_user` | Windows only. Reads those same three names from the current user's `Environment` registry key instead of the process. |

Never put tokens in TOML, examples, diagnostics or chat. An explicitly selected Slack source requires complete settings. With no installation file, legacy `CW_SLACK_*` names are a fallback only when no current Slack values are set; the two sets aren't combined.

## 3. Check without sending a request

**PowerShell**

```powershell
$base = Join-Path $HOME 'anchor-demo'
$anchor = "$base\venv\Scripts\anchor.exe"
& $anchor doctor --fresh-compute --config "$base\host\anchor.toml" --host local --project example
& $anchor approvals
```

**Bash**

```bash
base="$HOME/anchor-demo"
anchor="$base/venv/bin/anchor"
"$anchor" doctor --fresh-compute --config "$base/host/anchor.toml" --host local --project example
"$anchor" approvals
```

In doctor's `result.current_process_requirements`, expect `decision_store_source: installation` and `slack: absent` for the chat file. `configured_unverified` means inputs exist, not that Slack, the channel or the owner was verified. Run this check in the actual launch environment.

`approvals` can initialize the local database. It lists unexpired pending challenges for the **installation**, not just `example`. A clean inbox returns `{"ok":true,"result":[]}`. That's not evidence that anything was approved. Keep request messages and challenges private.

## 4. Handle a real decision

High-risk workflow plans need current owner approval. Lower-risk plans don't wait for it. Outward delivery (for example, a push) needs its own approval for the exact candidate and destination. A qualified `local_git_ref` uses readback instead; this does not authorize a push. [Review](review-policies.md) is a separate check.

- **`pending`**: an authenticated remote request is open. Check the exact operation, destination and subject before answering in the authorized channel. The default window is 30 minutes. Don't duplicate the request. Continue unrelated work if appropriate.
- **`approval_required`**: no decision yet. A trusted host can record the observed reply. A provider name, challenge text or a new session alone proves nothing. If no trusted channel is available, stop at that boundary.
- **`declined`, `expired` or a mismatch**: stop. Don't switch channels or replay an old response. Ask the owner to resolve the refusal. A changed subject needs its own decision.
- **`approved`**: refresh the plan or workflow and follow its next operation. The first accepted reply consumes the challenge. Approval doesn't perform delivery; verify the destination separately.

If the inbox is unexpectedly empty, compare the venv, OS account, store selection and expiry on both sides. For a configuration error, check the two keys, absolute path, permissions and channel prerequisites before restarting. See [owner approval and resumption](../guides/agent-first-workflows.md#owner-approval), the [store reader](../../src/odibi_anchor/human_input.py) and [Slack selection](../../src/odibi_anchor/human_input_slack.py).
