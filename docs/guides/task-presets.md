# Choose the smallest task that covers the work

Use `anchor("help", "preset")` before choosing. Pass `preset` instead of `mode` and `work_type`.
The accepted task returns `preset_contract`, including the project review minimum when bound.
The underlying task profile still controls permissions. Older clients can still send profiles.

| Preset | When to use it | Evidence to leave |
| --- | --- | --- |
| `investigate` | Read-only question or plan drafting. Supply a workflow ID only to review its candidate. | Question, sources, conclusion or a structured review. |
| `quick_change` | Low-risk, exact files in a clean local Git checkout. | Local commit, measured checks, candidate review. |
| `change` | Planned source or managed artifacts. Supply the draft `workflow_id`; for artifacts set `execution_mode="artifact_only"`. | Accepted plan, checks and review. |
| `data_change` | Bind a data workflow for bounded data work. | Record the target, before/after results and rollback instructions. Core lacks an exact data candidate collector: it cannot authorize arbitrary SQL or qualify data writes. |
| `problem_solving` | Full rigor with `problem` or `create_problem=True`. Choose `execution_mode` for implementation and bind its workflow. | Seven-step Problem Record, evidence and synthesis. |

## A small local correction

After orientation and a new session in a managed project with a trust domain, declare the files and a real test:

```python
task = anchor("task", "Correct the export header", goal="Emit the documented CSV header",
              preset="quick_change", files=["export.py"], checks=[{
                  "id": "header", "method": "pytest", "test_targets": ["tests/test_export.py"],
                  "expected": "The CSV starts with the documented header",
              }], output_format="dict")
```

Inspect the workflow, known issues, selected memories and required skills. The plan must be `planned` before editing. Read and register relevant required skills. Edit `export.py`, call `anchor("touched", "export.py")` for an external edit and commit locally. Never broaden the scope silently: restore the original scope or replan at high risk for owner approval.

```python
closed = anchor("learning", "close", run_checks=True, outcome="nothing_reusable_learned",
                output_format="dict")
trail = anchor("workflow", "trail", task_window_id=task["task_window_id"], output_format="dict")
```

Use that outcome only when true. Otherwise pass `lesson="..."` instead. Resolve memory selections honestly; `not_consulted=True` applies only if all pending selections went unread. `run_checks=True` explicitly runs the plan's commands or pytest targets. Check failures leave the task open. Correct the code, commit and retry. Rebind the task after reconnecting.

Closing the producer does not qualify the workflow. Pass `review` to close only for a real same-session review (verdict, files read, each criterion's check, result and reasoning, and findings). If `review_required` is true, use a qualified reviewer on that candidate. Follow workflow status for qualification and local verification. No push, external delivery or owner decision is implied.

See [evidence trails](evidence-trail.md) and [memory diagnostics](memory-effectiveness.md).
