# Add a second project without losing the first

Use the same private [demo](first-project.md) and step 5 shell variables. This exercise registers a new empty folder named `meters`. Only do this for a new project you intend to create. If a known project is missing, [check recovery](../configuration/storage-and-recovery.md) first. Finish the first task and close other writers before changing the portfolio.

## 1. Check the map and guard the edit

Read `portfolio show`. Verify `example` is present, `meters` absent and the host is `local`. Use the returned `sha256` from that read. Anchor compares it at write time so a concurrent edit can't silently invalidate your decision. Stop if the new folder exists or any command fails.

```powershell
$second = Join-Path $base 'meters'
$map = & $anchor portfolio show --config $config | ConvertFrom-Json
$map.result
if (-not $map.ok -or !$map.result.sha256) { throw 'Missing portfolio fingerprint' }
New-Item -ItemType Directory -Path $second -ErrorAction Stop
& $anchor portfolio add-project --config $config --host local --project meters --target-root $second --expected-sha256 $map.result.sha256
```

```bash
second="$base/meters"
map=$("$anchor" portfolio show --config "$config")
printf '%s\n' "$map"
before=$(printf '%s' "$map" | "$python" -c 'import json,sys; print(json.load(sys.stdin)["result"]["sha256"])')
mkdir "$second"
"$anchor" portfolio add-project --config "$config" --host local --project meters --target-root "$second" --expected-sha256 "${before:?missing fingerprint}"
```

Expect `status: written`. If the fingerprint changed, read the new map and compare it before deciding whether to retry. Don't repeat `mkdir`, remove the guard or run `scaffold` again.

## 2. Register and verify both routes

Check the resolved target before `prepare`, which creates project records. Use the original route for the second orientation so you can see that adding a project hasn't redirected it.

```powershell
& $anchor portfolio resolve --config $config --host local --project meters
& $anchor portfolio prepare --config $config --host local --project meters
& $anchor --portfolio $config --host-id local --project-id meters exec orient
& $anchor @route exec orient
```

```bash
"$anchor" portfolio resolve --config "$config" --host local --project meters
"$anchor" portfolio prepare --config "$config" --host local --project meters
"$anchor" --portfolio "$config" --host-id local --project-id meters exec orient
"$anchor" "${route[@]}" exec orient
```

Expect `ready`, then `result.envelope.state.project` equal to `meters` and finally `example`. Try replacing `meters` with `missing` in **only the orientation command**. Expect `project is not configured`, never a fallback to the first project.

## 3. Decide how the client will discover it

Registration doesn't install instructions into `meters`. The demo host still looks in `repo`. For CLI work, use an explicit route per process. For an agent, plan an [instruction root](../guides/host-home.md) it actually reads, configure a distinct server route for the new ID and target, then [test the binding](../integrations/generic-mcp.md) with those values. Don't point two writers at the same project. Projects sharing a state directory are not separate security boundaries.
