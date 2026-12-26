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
checked for containers, networks or volumes whose name starts with `lf<id>-`,
and the workspace root is checked for a file or folder whose name mentions
the lab id. One leftover fails the round.

## Running it on the Mac

```bash
cd /path/to/LabForge
# One-time:
cd scripts/e2e && npm install --no-save && cd ../..
# Then:
LABFORGE_WORKSPACE_ROOT=/tmp/labforge-e2e-ws \
  LABFORGE_DATABASE_URL=sqlite:////tmp/labforge-e2e.sqlite \
  node scripts/e2e/electron_lab.js --slug account-compromise-chain --rounds 2
```

Add `--break stop-container` to stop one container before Prove it runs.
The test must exit non-zero: this is how we prove the test can catch a bad lab.

## What is dropped on exit

The test records the PIDs of LabForge-shaped processes (`uvicorn ...labforge_core.api.main:app`,
`next start`, `next-server`) that existed before it opened the Electron window.
After `electron.close()` it waits 3 s, then SIGTERMs anything new that is still
alive, waits 5 s and SIGKILLs anything that survives. Only its own
processes are touched.

## Artifacts

- `run-report.json` (or `--out <path>`) carries one entry per round:
  lab id, verdict, break mode, Docker leftovers, workspace leftovers.
- Screenshots go to `./screens` (or `--screenshots <dir>`), one per step per
  round.
