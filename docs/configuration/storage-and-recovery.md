# Back up Anchor and rehearse recovery

The [Windows](../setup/windows.md) and [Linux](../setup/linux.md) demos keep working state on local disk. Losing that disk can lose the history even if your Git checkout is safe. This exercise takes a snapshot and restores it to **new paths**, without changing which copy the agent uses.

## Know what to protect

| Demo path under `anchor-demo` | What it holds | Covered by this snapshot? |
| --- | --- | --- |
| `state/.agent_memory.db` | Live SQLite database | Yes |
| `state/workspace/projects` | Managed project records, including `example/PROJECT.md` | Yes, when you supply `--artifacts` as below |
| `repo` | Working files and project instructions | No. Protect source and uncommitted work separately. |
| `host` | Portfolio, binding and installed host files | No. Preserve the portfolio and matching binding together privately. |
| `venv` and any separate decision database | Installed software, optional approval settings and owner decisions | No. Reinstall software as needed; protect [decision settings and records](approvals.md) separately within their trust domain. |

Snapshots cover the **authority**, not just the selected project. Treat them as private data. Use one active writer per authority. Stop clients and background jobs before the drill. Don't point a live SQLite database at shared storage or a sync folder.

## 1. Check the source and make a snapshot

Use a prepared, disposable `example` project with the [verified route](portfolio.md) and authority ID `personal`. Confirm the database and projects directory already exist. If either is missing, stop and investigate. A manual snapshot can record database ownership; don't use it to test an unknown or legacy database.

Choose one shell and keep it open. The new `backup` folder is a **practice destination on the same disk**, not protection against disk loss. For a real backup use approved, independently protected storage. Stop on errors, including if the practice directory already exists.

**PowerShell**

```powershell
$base = Join-Path $HOME 'anchor-demo'
$anchor = "$base\venv\Scripts\anchor.exe"
$db = "$base\state\.agent_memory.db"
$projects = "$base\state\workspace\projects"
$backup = "$base\backup"
if (!(Test-Path $db -PathType Leaf) -or !(Test-Path $projects -PathType Container)) { throw 'Check the prepared route' }
New-Item -ItemType Directory -Path $backup -ErrorAction Stop | Out-Null
& $anchor state snapshot --database $db --artifacts $projects --durable-root $backup --authority personal
& $anchor state list --durable-root $backup --authority personal
```

**Bash**

```bash
base="$HOME/anchor-demo"
anchor="$base/venv/bin/anchor"
db="$base/state/.agent_memory.db"
projects="$base/state/workspace/projects"
backup="$base/backup"
test -f "$db" && test -d "$projects" && mkdir -m 700 "$backup" &&
  "$anchor" state snapshot --database "$db" --artifacts "$projects" --durable-root "$backup" --authority personal &&
  "$anchor" state list --durable-root "$backup" --authority personal
```

Expect `ok: true`, `result.action: created` for the first snapshot, and an `intact` descriptor for `example`. Check that the listing names `personal` and has a nonempty `snapshots` array with artifact information. Use the **parent** `backup` as `--durable-root`: Anchor adds `personal/snapshots` itself. Don't rename or edit the stored files.

## 2. Restore the latest snapshot to a new directory

Create the **parents**, not the database or final `projects` directory. Anchor needs both destinations absent to claim them safely. Use a new `recovered` directory for this exercise; never delete an existing directory to make the command work.

**PowerShell**

```powershell
$dest = "$base\recovered"
New-Item -ItemType Directory -Path $dest -ErrorAction Stop | Out-Null
New-Item -ItemType Directory -Path "$dest\workspace" -ErrorAction Stop | Out-Null
& $anchor state restore --database "$dest\.agent_memory.db" --artifacts "$dest\workspace\projects" --durable-root $backup --authority personal
Test-Path "$dest\.agent_memory.db" -PathType Leaf
Test-Path "$dest\workspace\projects\example\PROJECT.md" -PathType Leaf
```

**Bash**

```bash
dest="$base/recovered"
mkdir -m 700 "$dest" "$dest/workspace" &&
  "$anchor" state restore --database "$dest/.agent_memory.db" --artifacts "$dest/workspace/projects" --durable-root "$backup" --authority personal &&
  test -f "$dest/.agent_memory.db" && test -f "$dest/workspace/projects/example/PROJECT.md" && echo 'Both files present'
```

Look for `result.status: restored`, the expected descriptor integrity and two `True` values or `Both files present`. Restore verifies the selected payloads locally and publishes the database last. A successful listing alone isn't a recovery test. The [portfolio](portfolio.md) still points at `state`. Don't start a second writer from `recovered`.

## 3. Decide how future recovery will work

The commands above don't enable automatic snapshots. Without a host `durable_root`, preparation reports `not_configured` when initializing new local state. For a new installation the owner can include `--durable-root` with an absolute, existing, private directory during `portfolio scaffold`. Don't scaffold over an existing portfolio.

With durability configured, substantive writes checkpoint the database and managed artifacts. Some bookkeeping waits for the next checkpoint. All snapshots are kept by default; use the [guarded retention example](../guides/portfolio-and-durable-state.md#create-a-portfolio) for an owner-approved limit. Never prune files by hand.

After actual loss, stop writers, preserve any surviving files and verify the mount, authority, latest snapshot and checkout separately. Run [doctor before preparing](portfolio.md#inspect-the-route-without-writing). With a verified lineage and absent destinations, preparation can restore the latest snapshot. With local state present, it doesn't replace it with a newer backup. Confirm the restored route and project before reopening one client.

## If recovery stops

| Result | What to do |
| --- | --- |
| Missing destination parent, existing database or `restore_destination_conflict` | Check the two paths. For a drill choose a fresh directory and create only the parents. Preserve existing data. |
| `no_lineage` when you expected history | Stop. A wrong subdirectory or an empty mount point can look like first use. Check the storage and authority before initializing anything. |
| `durable_root_unavailable` or `durable_lineage_missing` | Restore access or investigate missing snapshots with the storage owner. Don't remove the marker or create a new empty lineage. |
| `restore_incomplete` | Keep the ownership marker. Review the returned operations. `state resume` verifies the recorded snapshot and fills missing entries. If that isn't safe, owner-authorized `state abandon` moves the incomplete tree aside rather than deleting it. Don't run both in sequence. |

For exact recovery conditions, remote storage and legacy database-only snapshots, see [durable state lifecycle](../guides/portfolio-and-durable-state.md#durable-state-lifecycle) and [restore ownership and recovery](../guides/portfolio-and-durable-state.md#restore-ownership-and-recovery).
