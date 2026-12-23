# Follow a saved evidence trail

Use the evidence trail to answer **which candidate was checked, who reviewed it,
and was delivery verified?** It reads saved records for the active project,
trust domain and runtime roots. It does not need the original session or access
to the destination.

Supply exactly one ID. Use `workflow_id` for the current saved plan and its
bound tasks, or `task_window_id` for one accepted task and its workflow context.
For example, given a saved workflow ID, inspect the candidate's `producer`,
then use that value as `task_window_id` to isolate the producer's learning and
terminal record. A session name, work item or matching filename is not a task link.

## Read the result

- `workflow` identifies the generation, plan digest, work item and retained
  plan approval where available. `tasks` keeps each accepted task's problem,
  spec and work item IDs separate from those recorded at closure.
- Match `candidate.candidate_sha256` against `measurements` and `reviews`.
  These are the receipts retained for the saved candidate, not every attempt.
  A failed check remains a failure. A review task binding alone is not a review.
- `qualification.producer_terminal_record_sha256` identifies the producer's
  terminal record when recorded. `learning_observations` lists captures from
  the exact task obligation whose scope includes the project or workbench.
  A capture without an `assessment_id` does not show assessment.
- `artifacts` distinguishes candidate snapshots from task records. `sha256`
  refers to content; `fact_sha256` identifies a recorded fact, not file bytes.
  A redacted path is not reconstructed.
- `delivery.verified` reflects saved completion. Approval, a delivery receipt
  or passing checks alone do not establish verified delivery.

An empty list or `null` means no corresponding evidence is shown. An unbound
task has no inferred workflow. If a replan or candidate replacement invalidated
a binding, `workflow.binding_current` is `false` and the newer evidence is not
attributed to that task. For an unavailable record, check the ID and exact
project and trust context rather than substituting another task.

The result is a read-only projection, not authorization or a freshness check.
It omits raw commands, environments, test output, review prose, observation
text and destination details. It never reruns a check, reads current artifact
bytes, contacts a provider or advances the workflow.
