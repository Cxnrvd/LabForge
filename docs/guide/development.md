# Development

## What's inside

| Path                 | What                                                              |
|----------------------|-------------------------------------------------------------------|
| `apps/web/`          | Next.js 15 dashboard, canvas builder, and live monitor            |
| `apps/api/`          | FastAPI backend (validate · NVD · Vagrantfile/Compose generator)  |
| `packages/schema/`   | Shared topology schema (Zod + Pydantic)                           |
| `packages/agent/`    | `labforge` CLI that drives `vagrant up` / `docker compose up`     |

The CLI is optional: everything you can do from the web UI you can do
from the API.

For working on LabForge itself, run the API and the web interface separately:

```bash
pnpm install
pip install uv && uv venv
pnpm run setup        # API + agent Python deps via uv
pnpm dev              # → API on :8000, web on :3000, concurrently
# or, in two terminals:
pnpm dev:api
pnpm dev:web
```

Open <http://127.0.0.1:3000>.

```bash
pnpm typecheck                        # web + schema
pnpm --filter @labforge/web dev

# Backend
cd apps/api && uv run pytest
cd apps/api && uv run ruff check .
```

The Zod schema (`packages/schema/src/index.ts`) and Pydantic schema
(`packages/schema/python/labforge_schema/topology.py`) must stay in sync.
