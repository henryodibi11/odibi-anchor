# Reading memory diagnostics

Use `anchor("memory", "diagnostics", output_format="dict")` in the active project
to see what happened after task retrieval. This is a read-only report over recorded
history, not a test of whether memory improved the work. If `schema_status` is
`uninitialized`, the lifecycle data is unavailable, not a measured zero.

## Did anyone consider the selections?

When `schema_status` is `ready`, `counts.selections` counts selection records,
not unique memories or tasks. Three counts add up to that total:

| Count | Recorded fact |
| --- | --- |
| `pending` | No disposition, including unresolved historical selections. This is not a list of current obligations. |
| `not_consulted` | Explicitly marked `not_consulted`. |
| `explicitly_considered` | Marked `applied`, `irrelevant`, `suspect`, or `superseded`. This is a reported judgment, not proof of attention. |

`rates.retrieval_to_disposition` includes `not_consulted`. For example, if six of
ten selections were marked `not_consulted`, three `irrelevant`, and one remains
pending, disposition coverage is 9/10 but `selection_to_consideration` is 3/10
and `selection_to_not_consulted` is 6/10.

## What was applied and evaluated?

`counts.applied_selections` counts selections with at least one application.
An application does not itself supply a disposition. `selection_to_application`
uses all selections as its denominator, while `disposition_to_application` asks
how many `applied` dispositions have a matching application.

One selection may have multiple `applications`. Compare `application_to_evaluation`
(evaluations / applications) with `evaluation_to_helpful` (`helpful` / evaluations)
and check `counts.outcomes` for the full breakdown. If only one of ten applications
was evaluated and it was helpful, that is 1/1 helpful with 1/10 coverage. The other
nine outcomes are unknown. Each rate includes its numerator and denominator;
the rate is `null` when the denominator is zero.

## Which IDs recur?

`bounded_ids.repeatedly_ignored` lists memories marked `not_consulted` in at least
two distinct selection task windows. Neither silence nor `irrelevant` qualifies.
`bounded_ids.repeatedly_useful` requires `helpful` evaluations in at least two
distinct selection task windows. Multiple actions in one window count once here.
Each list shows up to 50 memory IDs, most qualifying windows first, then ascending
ID. The lists can overlap. They expose no memory text, queries, reasons, actions,
or evidence. Use them to decide what to review, not to infer causality or promote
or retire memories automatically.

The inventory includes shared (`all`) memories, but selection history for a shared
memory counts only when the recorded query identifies this project. Older local
selections without a recorded project use the memory's owner. `never_selected`
therefore means no attributable selection here, not necessarily none elsewhere.
