# Development

## What's inside

| Path                 | What                                                              |
|----------------------|-------------------------------------------------------------------|
| `apps/web/`          | Next.js 15 dashboard, canvas builder, and live monitor            |
| `apps/api/`          | FastAPI backend (validate · NVD · Vagrantfile/Compose generator)  |
| `packages/schema/`   | Shared topology schema (Zod + Pydantic)                           |
| `packages/agent/`    | `labforge` CLI that drives `vagrant up` / `docker compose up`     |

Install [what you need](install.md) first. Then run the API and the web interface:

```bash
git clone https://github.com/Cxnrvd/LabForge.git
cd LabForge
pnpm install
pnpm run setup        # Python packages for the API
pnpm dev              # API on :8000, web on :3000
```

Open <http://127.0.0.1:3000>.

Run the tests before you send a change:

```bash
pnpm typecheck
pnpm lint
pnpm test:web
cd apps/api
uv run pytest
uv run ruff check .
```

The Zod schema (`packages/schema/src/index.ts`) and Pydantic schema
(`packages/schema/python/labforge_schema/topology.py`) must stay in sync.
