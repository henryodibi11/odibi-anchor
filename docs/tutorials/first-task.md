# Investigate a unit and recover the evidence

Use the [verified demo project](first-project.md). The question is small: **what unit does `flow.txt` declare?** The `investigate` preset permits read-only inquiry. Anchor still writes its own records. You won't edit source, run a delivery workflow or request approval.

## 1. Keep one session open

Restore step 5 of your OS guide. In PowerShell run `& $anchor @route shell`; in Bash run `"$anchor" "${route[@]}" shell`. The shell waits for JSON, generally without a prompt. Unlike separate `exec` calls it keeps the same session between lines. Paste **one line at a time** and check the reply before continuing. Do not type terminal commands into this shell.

```jsonl
{"action":"orient"}
{"action":"new_session","name":"flow_unit","inline":true}
{"action":"task","args":["Check flow units"],"goal":"Identify the unit in flow.txt","preset":"investigate","risk":"low","trust_domain":"work","rigor":"direct","in_scope":["flow.txt"],"constraints":["No source edits"],"acceptance_criteria":["Quote the unit and its source"]}
```

`orient` must report `example`. `new_session` starts the work period. `task` defines what counts as an answer; `work` matches the scaffold's trust domain even though the authority is named `personal`. Copy `result.task_window_id` including `ltw_`. Expect `preset_contract.workflow` to say `read only`. Check `required_skills`: the clean demo has none to load. If yours lists a required file, read it before acknowledging the exact skill via the supplied `next_operation`. Stop on a different project or rejected task.

## 2. Inspect, then record what you saw

Open `anchor-demo/repo/flow.txt` in a text editor without saving. Line 1 should be `Flow unit: m3/h`, meaning cubic metres per hour. If it differs, don't record the example claim. The log below is **your observation**, not independent verification by Anchor.

```jsonl
{"action":"log","args":["inspection","Read flow.txt line 1: Flow unit: m3/h"]}
{"action":"gate"}
{"action":"learning","args":["close"],"lesson":"In the demo, flow.txt declares m3/h. Check it before interpreting a flow value."}
```

`gate` reports the work it saw. A read-only inquiry doesn't require a change gate. `learning close` records the lesson and terminal task record. Check `ok`, `result.envelope.outcome`, `warnings` and `terminal_task_record.task_window_id`. A recorded observation isn't approved guidance. For routine work with no lesson, use an honest `nothing_reusable_learned` assessment instead of inventing one.

**0.4.30 caveat:** On Windows and Linux this example returned `succeeded_with_warnings` on close: `forensic_journal` reported `event_id already identifies different content`. The terminal record and observation were recoverable. This is degraded journal evidence, not a clean audit. Don't repeat the write to clear the warning. Save the ID and verify below. If the record is absent, stop and investigate.

## 3. Prove a new process can find it

Exit with Ctrl+Z then Enter on Windows, or Ctrl+D on Linux. Replace `ltw_REPLACE` with your actual ID. Use the same route in a new process:

```powershell
'{"args":["trail"],"task_window_id":"ltw_REPLACE"}' | & $anchor @route exec workflow --request-file -
```

```bash
"$anchor" "${route[@]}" exec workflow '{"args":["trail"],"task_window_id":"ltw_REPLACE"}'
```

Match `result.project_id`, `tasks[0].task_window_id`, `preset: investigate`, `terminal.outcome: observations_recorded` and the entry under `learning_observations`. The trail summarizes linked records. It isn't a transcript or proof of a code review. Next, [add a second project](adding-another-project.md) or [connect your client](../getting-started.md#connect-an-agent).
