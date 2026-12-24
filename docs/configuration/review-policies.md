# Choose a workflow review policy

Before starting a change, check whether your host can provide the reviewer the project requires. A producer checking their diff, a reviewer judging the proposed change (the **candidate**), and an [owner authorizing delivery](approvals.md) are different decisions. Passing tests doesn't substitute for any of them.

## Start with the defaults

Anchor 0.4.30 uses `projects.example.review_minimum` in the [portfolio](portfolio.md) for project `example` on **all** its hosts. No table is needed for these defaults. Missing risk levels keep their default.

| Plan risk | Default minimum | Arrange before work starts |
| --- | --- | --- |
| `low` | `separate_session_declared` | A reviewer in a different session with an accepted read-only verification task for the same workflow and candidate. |
| `medium` | `separate_session_declared` | The same separation as low risk. |
| `high` | `separate_session_enforced` | A trusted host that can assign a reviewer. A second CLI process alone isn't an assignment. |

The methods rank from weakest to strongest:

1. `same_session`: the review ran in the producer's session. A new task in that session doesn't prove separation.
2. `separate_session_declared`: Anchor sees a different session and the bound review task. That alone doesn't authenticate a different person.
3. `separate_session_enforced`: the host supplies the reviewer assignment. Arrange this with the host operator, not through a field in the review text.
4. `human`: accepted by the policy schema, but the ordinary 0.4.30 workflow review path records the first three methods. Don't select this assuming an owner reply or a CLI flag can supply it.

**High risk or full rigor always requires at least `separate_session_declared`.** For example, even a low-risk policy of `same_session` can't authorize same-session review of a full-rigor plan. The high-risk default is stronger than this floor. Other host or repository requirements still apply.

## Inspect first

Use the installation from [Windows](../setup/windows.md) or [Linux and WSL](../setup/linux.md). Keep this shell open for the optional example below.

**PowerShell**

```powershell
$base = Join-Path $HOME 'anchor-demo'
$anchor = "$base\venv\Scripts\anchor.exe"
$python = "$base\venv\Scripts\python.exe"
$config = "$base\host\anchor.toml"
& $anchor portfolio schema
& $anchor portfolio resolve --config $config --host local --project example
```

**Bash**

```bash
base="$HOME/anchor-demo"
anchor="$base/venv/bin/anchor"
python="$base/venv/bin/python"
config="$base/host/anchor.toml"
"$anchor" portfolio schema
"$anchor" portfolio resolve --config "$config" --host local --project example
```

Find `review_minimum` in the schema. In the resolved result, verify `target_root` and look for `environment.ANCHOR_REVIEW_MINIMUM`. It's a JSON string of **overrides**, not the complete policy. Its absence is normal for a fresh demo. Don't set it by hand. In the actual workflow check `review_minimum` for the plan; a diagnostic in a different process may only show defaults.

## Optional: require a host-assigned reviewer for medium risk

Only the owner should make this change, between workflows, after confirming the host can meet it. Skip it for a standalone trial. Back up the portfolio and binding privately first. This example rewrites the demo portfolio using Anchor's writer; it is **not** a preview.

Start a fresh demo Python interpreter (`& $python` in PowerShell or `"$python"` in Bash). Paste this block and press Enter on a blank line at the end. It changes just the medium-risk rule and refuses to overwrite a file changed since it was read.

```python
from pathlib import Path
from odibi_anchor.portfolio import load_portfolio_document, validate_portfolio, write_portfolio

path = Path.home() / 'anchor-demo' / 'host' / 'anchor.toml'
doc = load_portfolio_document(path)
portfolio = doc['portfolio']
project = portfolio['projects']['example']
project.setdefault('review_minimum', {})['medium'] = 'separate_session_enforced'
check = validate_portfolio(portfolio, host_id='local')
if check['status'] != 'valid':
    raise ValueError(check['required_missing'])
else:
    result = write_portfolio(path, portfolio, expected_sha256=doc['sha256'])
    print(result['status'], result['validation_status'])
```

Expect `written valid`. On any error stop, review the current document and reconcile changes with the owner; never drop the digest check. Exit Python with `exit()`, repeat `portfolio resolve` and look for `medium` set to `separate_session_enforced`. Restart the client so it binds the new policy. This doesn't issue a reviewer assignment.

## When qualification refuses a review

- **`review_required`**: compare the recorded `method` with `review_minimum`. A weaker review can remain on record, even as `satisfied`, without qualifying the work. Arrange a fresh review at the required level. If the host cannot provide it, leave qualification pending; don't lower the policy to clear a refusal.
- **Incomplete review**: cite files actually read, including a changed file. Address every plan criterion exactly once with what was checked, result and reasoning. Report findings. An approving verdict cannot have open findings or failed criteria.
- **`stale_evidence`**: compare the current plan and candidate with the ones reviewed. Rebind to current work and repeat affected measurements and review rather than reusing the old verdict.

See the [host role and handoff guide](../guides/agent-first-workflows.md#finish-work-without-granting-permission-to-deliver), [method ordering and floor](../../src/odibi_anchor/codebase/_workflow.py), [review checks](../../src/odibi_anchor/_dispatcher/_workflow_evidence.py) and [host assignment handling](../../src/odibi_anchor/_dispatcher/_workflow_runtime.py).
