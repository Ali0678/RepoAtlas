# STACK.md

Use the current stable version of each tool at install time. After installing, record the resolved versions in the "Resolved versions" table at the bottom. Never code against remembered APIs: read the installed version's docs.

## 1. Stack by layer

### Frontend (`apps/web`)

| Concern | Choice |
|---|---|
| Framework | Next.js (App Router), React |
| Language | TypeScript, `strict: true` |
| Styling | Tailwind CSS |
| Animation (UI) | Framer Motion |
| Graph rendering | sigma.js (WebGL) + graphology |
| Graph layout | graphology-layout-forceatlas2 (run in a Web Worker) |
| Client state | Zustand (selection, filters, color mode, panels) |
| Server state | TanStack Query |
| API types | Generated from the backend OpenAPI schema with `openapi-typescript` |
| Validation | Zod where untrusted data enters the client |
| Unit tests | Vitest + Testing Library |
| E2E tests | Playwright |
| Lint and format | ESLint, Prettier |
| Package manager | pnpm |
| Runtime | Node.js current LTS |

### Backend (`apps/api`)

| Concern | Choice |
|---|---|
| Language | Python (current stable 3.12 or newer), fully type-hinted |
| Framework | FastAPI, async |
| Validation and settings | Pydantic v2, pydantic-settings |
| ORM | SQLAlchemy 2.x (async) with asyncpg |
| Migrations | Alembic |
| Database | PostgreSQL |
| Cache, queue broker, pub/sub, sessions | Redis |
| Background jobs | ARQ |
| Code parsing | tree-sitter (Python bindings) with Python and TypeScript/JavaScript grammars |
| Git operations | `git` CLI via subprocess with strict arguments (no shell), or a vetted library chosen in an ADR |
| HTTP client | httpx |
| Auth | GitHub OAuth, server-side session in Redis, httpOnly cookie |
| Tests | pytest, pytest-asyncio, httpx test client |
| Lint, format, types | ruff, mypy (or pyright, decided in P2-S01) |
| Package manager | uv |
| Load testing | Locust or k6 (decided in P4) |

### Infrastructure

| Concern | Choice |
|---|---|
| Local dev | Docker Compose: postgres (pgvector image), redis, api, worker |
| CI | GitHub Actions: lint, types, tests, build |
| Deploy: web | Vercel |
| Deploy: api, worker | Render or Fly.io (decided in P4-S05) |
| Deploy: database | Managed PostgreSQL, selected in P4-S05 |
| Deploy: redis | Managed Redis free tier (verify at deploy time) |

## 2. Repository layout

```
repoatlas/
  CLAUDE.md
  README.md
  docker-compose.yml
  .env.example
  .github/workflows/
  docs/
    PROJECT_BRIEF.md  STACK.md  ARCHITECTURE.md
    ROADMAP.md  PROGRESS.md  DECISIONS.md
  apps/
    web/
      src/
        app/                 # Next.js routes
        components/          # shared UI components
        features/
          graph/             # sigma setup, layout worker, reducers
          impact/            # impact analysis UI
          repo/              # submit repo, progress
        lib/                 # api client, utils
        mocks/               # mock graph JSON (Phase 1 only)
        store/               # Zustand stores
        types/               # shared TS types (generated + hand-written)
    api/
      app/
        main.py
        core/                # config, security, logging, limits
        db/                  # models, session, base
        api/v1/              # routers
        schemas/             # Pydantic request/response models
        services/            # analysis, graph, search, llm, agent
        workers/             # ARQ tasks
      alembic/
      tests/
  scripts/
```

## 3. Conventions

### General
- Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`, `refactor:`).
- Branch per roadmap step: `step/P1-S03-graph-canvas`.
- `.env` is never committed. `.env.example` documents every variable.
- Every new dependency is justified in the step brief.

### TypeScript
- `strict: true`, no `any` without a comment explaining why.
- Components are function components. One component per file. Name file after the component.
- React owns UI chrome. sigma owns the canvas. Sync them through the Zustand store and sigma's `nodeReducer` and `edgeReducer`, not by re-rendering React per frame.
- Data fetching only through TanStack Query hooks in `lib/` or `features/*`. No fetch calls inside components.
- Prefer named exports. Default exports only where Next.js requires them.

### Python
- Layering: `api` (HTTP only) -> `services` (business logic) -> `db` (persistence). Routers contain no business logic.
- All I/O is async. CPU-bound parsing runs in the worker, not in request handlers.
- No bare `except`. Raise typed domain errors, translate them at the API layer.
- Pydantic models for all request and response bodies. Never return ORM objects directly.
- Database access only through sessions from a FastAPI dependency.

### Testing
- Unit tests for pure logic (parsing, graph building, impact traversal).
- Integration tests for API plus database using a test database.
- Frontend: Vitest for logic and hooks, Playwright for key flows.
- A step that adds logic is not done until its tests exist and pass.

## 4. Environment variables (initial list, extend as needed)

```
DATABASE_URL=
REDIS_URL=
GITHUB_CLIENT_ID=
GITHUB_CLIENT_SECRET=
SESSION_SECRET=
WEB_ORIGIN=http://localhost:3000
API_ORIGIN=http://localhost:8000
```

## 5. Local ports

| Service | Port |
|---|---|
| web | 3000 |
| api | 8000 |
| postgres | 5432 |
| redis | 6379 |

## 6. Resolved versions (fill in during P0 and later steps)

| Tool | Version | Recorded in step |
|---|---|---|
| Node.js | 22.23.1 | P0-S01 |
| pnpm | 12.11.2 | P0-S01 |
| Next.js | 16.5.0 | P2-S11 |
| React | 19.3.0 | P0-S02 |
| TanStack Query | 5.108.4 | P2-S11 |
| openapi-typescript | 7.13.0 | P2-S11 |
| Tailwind CSS | 4.3.3 | P0-S02 |
| sigma | 3.0.3 | P1-S03 |
| graphology | 0.26.0 | P1-S03 |
| graphology-layout-forceatlas2 | 0.10.1 | P1-S04 |
| zustand | 5.0.15 (lockfile) | checked 2026-11-09 |
| Python | 3.14.7 | P0-S01 |
| uv | 0.13.0 | P0-S01 |
| FastAPI | 0.162.2 | P2-S01 |
| Pydantic | 2.14.3 | P2-S01 |
| SQLAlchemy | 2.1.8 | P2-S03 |
| Alembic | 1.20.1 | P2-S03 |
| ARQ | 0.28.0 | P2-S05 |
| tree-sitter | 0.26.1 | P2-S07 |
| tree-sitter-python | 0.25.0 | P2-S07 |
| tree-sitter-javascript | 0.25.0 | P2-S07 |
| tree-sitter-typescript | 0.23.2 | P2-S07 |
| PostgreSQL | | |
| Redis | | |

Frontend test tooling update (2026-11-09): `playwright` is declared at ^1.62.1 and imports its bundled runner from `playwright/test`. Version 1.62.1 and runner APIs were checked against the available runtime source; project dependency installation and lockfile resolution remain pending. Vitest, jsdom, and Testing Library retain the declarations from the interrupted S13 work; their resolved versions must be recorded after installation. Lighthouse is invoked with `pnpm dlx lighthouse` for a local audit, not shipped in the app.

Installed test versions reported by Ali on 2026-11-09: Playwright 1.65.0, Vitest 2.1.9, jsdom 25.0.1, Testing Library React 16.3.3. `allowBuilds.esbuild: true` permits esbuild's platform binary setup. GraphCanvas uses a browser-only Next dynamic import because sigma accesses WebGL globals at module initialization.

P2-S01 resolved tools (2026-11-09): Python 3.14.8, pydantic-settings 2.16.2, Uvicorn 0.54.0, Ruff 0.17.4, mypy 2.4.1, pytest 9.2.0, pytest-asyncio 1.4.1.post1, httpx 0.28.1. Backend typing uses strict mypy with pydantic.mypy (ADR-016).

P2-S02 clients: asyncpg 0.32.0, asyncpg-stubs 0.32.0, redis Python client 8.1.0. Container tags: python:3.14-slim-trixie, ghcr.io/astral-sh/uv:0.13.0, pgvector/pgvector:pg18, redis:8-alpine. Tags can move; exact PostgreSQL/pgvector/Redis server patch versions and image digests have not been captured. PostgreSQL 18 data is persisted at /var/lib/postgresql.

P2-S04 made httpx 0.28.1 a runtime dependency for GitHub OAuth. P2-S05 pins ARQ 0.28.0 and resolves the Python Redis client to 5.3.1 for ARQ compatibility.

P2-S06 installs Git and TLS certificates in the backend image. The verified worker build used Git 2.47.3. ARQ 0.28.0 emits a deprecation warning when it calls the Redis client's legacy `close()` method during shutdown.


## Graph-only deployment (P4-S05)

Railway runs the root Dockerfile from the verified graph-only gallery commit `04342d7` on `step/P4-S06-public-gallery`. The default GitHub branch contains the completed portfolio release. The Render Blueprint is inactive. FastAPI serves the exported frontend and same-origin API routes. The entrypoint runs migrations and supervises the API and a single-slot ARQ worker. If either exits unexpectedly, the container exits so the host can restart it.

Set `PORT=10000` and set `RENDER_EXTERNAL_URL` to the public Railway HTTPS origin. The release script uses this variable for both web and API origins. Configure the following through Railway variables and keep credentials out of Git.

- `DATABASE_URL` uses the direct Neon endpoint in Frankfurt at migration 0004. Keep the AI development database at 0005 separate.
- `REDIS_URL` points to the private, password-protected `queue` service running `redis:8-alpine` with a 96 MB memory limit and `noeviction`.
- `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` come from the GitHub OAuth app. Register `https://repoatlas-production-147429ef.up.railway.app/api/v1/auth/github/callback` as the production callback.

Verify /health, sign in, submit a small repository, check live progress, and reload the graph and file details. Check recovery after sleep. Redis is ephemeral, so a restart can clear sessions and outstanding jobs. Investigate abandoned running analyses before retrying. Deploys are manual. Keep the prior working image available for rollback and review migration compatibility before reverting code.
