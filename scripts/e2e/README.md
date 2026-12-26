# Electron end-to-end: scripts/e2e

Drives the real LabForge window through Templates, build, Prove it, Stop and
Destroy with real clicks. Test files only. Nothing in `apps/`, `packages/` or
`packages/schema/templates` is touched.

## What it clicks

1. `/templates` — type the template id into the search box, then click **Use template** on the card that is left.
2. **Launch** in the `UseTemplateDialog`, which goes to `/build/generate`.
3. **Launch lab** in the Launch validate screen, which opens the Launch dialog.
4. **Start lab** in the dialog, which navigates to `/monitor/<lab_id>`.
5. Wait until the monitor shows the Prove it card (status running or partial).
6. **Run the checks** in the Prove it card, read the verdict badge.
7. **Stop** in the header, accept the `window.confirm()`.
8. **More lab actions** → **Destroy lab**, accept the `window.confirm()`.

The verdict must be **Proven** for a round to pass. After Destroy, Docker is
checked for containers, networks and volumes whose
`com.docker.compose.project` label matches **this lab's exact compose
project**, read from the workspace's `.labforge-project` file (the same
source the build runner writes to — `lf<id>-<install_tag>-<slug>`). One
leftover fails the round.

Before the test starts, it also snapshots the full Docker state. After the
test, anything that was there before and is missing fails the run (a
cleanup bug that stops another install's resources is a failure, not a
success). Networks are compared by name, not id, so an engine restart's
new id for `bridge` is not a false negative. If any Docker command fails
during either snapshot, the test fails: a broken snapshot never silently
passes.

## Running it on the Mac

```bash
cd /path/to/LabForge
cd scripts/e2e && npm install --no-save && cd ../..
LABFORGE_WORKSPACE_ROOT=/tmp/labforge-e2e-ws \
  LABFORGE_DATABASE_URL=sqlite:////tmp/labforge-e2e.sqlite \
  node scripts/e2e/electron_lab.js --slug account-compromise-chain --rounds 2
```

Add `--break lab` to break the lab before Prove it runs (each lab names its
own break in `steps/<id>.json`). The run passes only if Prove it notices.

## Several labs in a row

```bash
node scripts/e2e/run_labs.js --run-dir runs frr-smoke-lab honeypot-demo-lab
```

Each lab gets two rounds with its exercise and one round with its break. A
failed lab does not stop the list. The table is in `runs/summary.txt`.

`play_steps.js` plays a lab's exercise: the template's walkthrough steps, then
the extra ones in `steps/<id>.json`. Every step has a check that must pass.

`--leak <when>` creates a volume labelled with this lab's own compose
project either `before-destroy` or `after-destroy`:
- `before-destroy`: LabForge's teardown (`docker_runtime._force_remove`)
  must remove it, and the run must pass. Proves the teardown really does
  drop everything with the lab's project label.
- `after-destroy`: the volume is created after Destroy has finished but
  before the leftover check; nothing will clean it, so the check must
  catch it and the run must exit 1.

`--run-dir <dir>` writes everything from this invocation (run.json,
screens, the desktop log) into `<dir>/<YYYYMMDDTHHmmss>-<slug>[-leak-...][-break-...]/`.
A retry gets its own folder, so the first failure's artifacts survive.

## What is dropped on exit

Playwright gives us the Electron main PID. Just before close the test
records every descendant of that PID with its (pid, start-time, command
line) tuple and requires both an API (`labforge_core.api.main:app`) and
a web server (`next-server`, `next start`, or node loading
`next/dist/bin/next`). If either is missing the run fails: a
"nothing-to-clean-up" result that never found anything in the first place
is a false pass. After `electron.close()` the test waits 6 s, then any
recorded (pid, start) pair still alive is a straggler. SIGTERM, wait 5 s,
SIGKILL anything stubborn. Unrelated processes with similar names (a
teammate's `next start` on another port, VS Code's Electron, etc.) are
never touched because they are not descendants.

## Artifacts

With `--run-dir`, each run's folder holds:
- `run.json` — one entry per round (lab id, project, verdict, break mode,
  leaked-volume name, Docker leftovers, workspace leftovers, every process
  we recorded, the api/web presence check, and any straggler).
- `screens/` — one screenshot per step.
- `labforge-desktop.log` — copied from Electron's user-data dir if present.

Without `--run-dir`, `--out` names a single report file and `--screenshots`
a single folder; a retry overwrites them, so avoid it for anything you
might need to look at twice.
