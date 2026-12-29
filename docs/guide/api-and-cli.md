# API and command line

Run these from the `LabForge` folder, after [installing](install.md).

## API

Start the API on its own:

```bash
pnpm dev:api
```

Every address starts with `/api/v1/`. The full list is at <http://127.0.0.1:8000/docs> while it runs.

| Request | What it does |
|---|---|
| `GET /api/v1/templates` | List the labs |
| `POST /api/v1/topologies/validate` | Check a lab file |
| `POST /api/v1/generate` | Get the lab's build files as a zip |
| `GET /api/v1/cves/search?q=...` | Search the NVD for CVEs |
| `GET /api/v1/labs` | List your labs and their state |
| `POST /api/v1/labs/build` | Build a lab in the background |

## Command line

The command line builds labs with Vagrant, so use it for the VMware labs. Keep the API running in another terminal while you list or pull a lab.

```bash
uv run --project apps/api labforge templates list
uv run --project apps/api labforge templates pull basic-ad --output basic-ad.json
uv run --project apps/api labforge run basic-ad.json --name basic-ad
uv run --project apps/api labforge status
uv run --project apps/api labforge destroy basic-ad
```

## Open the app with one command

Link the launcher once, and `labforge` opens the app from any folder:

```bash
cd apps/desktop
pnpm link --global     # pnpm 9 and earlier
# or
pnpm add -g link:.     # pnpm 10 and later (newer pnpm dropped `link --global`)
```

From then on:

```bash
labforge                # open the window with both services
labforge --attach       # open the window and attach to services already running
labforge --api-only     # FastAPI on :8100, nothing else
labforge --no-ui        # run both services headless (prints the URL)
labforge -h             # full flag list
```

Closing the terminal, or pressing Ctrl-C, stops everything it started.
