# API and command line

## API

All routes under `/api/v1/`. Live OpenAPI at <http://127.0.0.1:8000/docs>.

Common endpoints:

```
GET    /api/v1/templates
POST   /api/v1/topologies/validate
POST   /api/v1/generate            → zip with Vagrantfile + provisioners
GET    /api/v1/cves/search?q=…     → NVD search
GET    /api/v1/labs                → provisioned-lab state
POST   /api/v1/labs/build          → kick off a build in the background
```

---

## CLI

```bash
labforge templates pull basic-ad --output basic-ad.json
labforge run basic-ad.json
labforge status basic-ad
labforge destroy basic-ad
```

## Open the app with one command

The desktop shell ships with a `labforge` launcher that starts the services and opens a window
in one command. Link it on PATH once:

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

Closing the terminal (or Ctrl-C) stops every subprocess it started. The launcher is
`apps/desktop/bin/labforge.js`.
