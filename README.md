# RepoAtlas

**Explore the architecture of public GitHub repositories through interactive dependency maps.**

RepoAtlas turns an unfamiliar codebase into a visual map of files and imports. Search for a file or symbol, inspect its dependencies, and trace the potential impact of a change.

[**Try the live gallery**](https://repoatlas-production-147429ef.up.railway.app/#field-notes) · [60-second demo](docs/artifacts/repoatlas-demo.mp4) · [Performance report](docs/PERFORMANCE.md) · [GitHub Actions](https://github.com/Ali0678/RepoAtlas/actions)

[![RepoAtlas dependency graph and file explorer](docs/artifacts/repoatlas-demo-poster.jpg)](docs/artifacts/repoatlas-demo.mp4)

## Features

- **Public gallery.** Explore six pre-analyzed repositories, including Flask, FastAPI, Express and Axios. No account is required.
- **Repository analysis.** Submit a public GitHub URL after signing in with GitHub. Each analysis is pinned to a commit SHA, and repeated submissions reuse existing results.
- **Interactive graph.** Zoom, pan, filter by cluster or language, and search file paths or symbols. View syntax-based complexity as a color overlay.
- **File details.** Inspect import relationships, source-level symbols, signatures and metrics.
- **Impact analysis.** Highlight direct and indirect dependents at up to three hops using reverse breadth-first search.
- **Live progress.** Follow background ingestion through server-sent events (SSE), with polling for recovery.

## Architecture

```mermaid
flowchart LR
    B["Next.js browser UI<br/>Sigma.js + Graphology"] <-->|REST + SSE| A["FastAPI"]
    A <-->|"OAuth and commit SHA"| G["GitHub"]
    A <-->|"Sessions, rate limits, jobs, progress"| R[("Redis")]
    A <-->|"Queries and analysis records"| P[("PostgreSQL")]
    R -->|"ARQ job"| W["ARQ worker<br/>Tree-sitter + import resolution"]
    W -->|"Fetch pinned snapshot"| G
    W -->|"Files, symbols, weighted edges"| P
    W -->|"Progress events"| R
```

1. FastAPI validates the repository URL, resolves its default-branch commit and creates or retrieves the analysis.
2. ARQ consumes the Redis job. The worker fetches the exact Git commit and parses supported source files with Tree-sitter. Repository content is handled as untrusted data.
3. PostgreSQL stores file nodes, symbols, metrics and directed import edges. The unique repository/commit constraint makes analysis creation idempotent.
4. Redis Pub/Sub and SSE deliver progress. The graph endpoint returns the completed snapshot, and the browser renders it with Sigma.js and a worker-based ForceAtlas2 layout. Impact traversal runs in the browser.

The deployed version serves the exported Next.js frontend and FastAPI from one Railway container with a supervised ARQ worker. PostgreSQL is hosted on Neon, and Redis runs as a separate private Railway service.

| Layer | Technology |
|---|---|
| Frontend | Next.js, TypeScript, Tailwind CSS, TanStack Query, Zustand |
| Graph visualization | Sigma.js, Graphology, ForceAtlas2 |
| API | FastAPI, Pydantic, async SQLAlchemy |
| Data | PostgreSQL, Alembic, Redis |
| Background processing | ARQ, Git, Tree-sitter |
| Verification | pytest, Vitest, Playwright, k6, GitHub Actions |

## Run locally

**Prerequisites:** Git, Docker with Compose, Node.js 22, pnpm 12.11.2. The Docker images supply Python 3.14 for the backend.

Clone the project and configure the environment.

```bash
git clone https://github.com/Ali0678/RepoAtlas.git
cd RepoAtlas
cp .env.example .env
```

Start the database and queue, apply migrations, then start the API and worker with gallery seeding enabled.

```bash
docker compose up -d postgres redis
docker compose run --rm --build api alembic upgrade head
GALLERY_SEED=true docker compose up -d api worker
```

In another terminal, start the frontend.

```bash
cd apps/web
pnpm install --frozen-lockfile
pnpm dev
```

Open [http://localhost:3000](http://localhost:3000). The API health endpoint is [http://localhost:8000/health](http://localhost:8000/health), and the interactive OpenAPI documentation is at [http://localhost:8000/docs](http://localhost:8000/docs).

The gallery appears as its pinned snapshots finish processing. Follow the worker with `docker compose logs -f worker` or inspect [the gallery API](http://localhost:8000/api/v1/gallery). The worker reuses completed snapshots on restart.

### Optional GitHub sign-in

The public gallery works without OAuth credentials. To submit new repositories, create a dedicated local OAuth App in [GitHub Developer Settings](https://github.com/settings/developers).

| Field | Value |
|---|---|
| Homepage URL | `http://localhost:3000` |
| Authorization callback URL | `http://localhost:8000/api/v1/auth/github/callback` |

Set `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` in your local `.env`, then recreate the API with `docker compose up -d api`. Keep the secret in the ignored environment file.

Stop the stack from the repository root with `docker compose down`. The database and queue volumes persist.

## Testing

GitHub Actions runs API lint, formatting, strict type checking, migrations and tests, plus the frontend build and browser suites.

- Backend, from `apps/api` with [uv](https://docs.astral.sh/uv/) and Python 3.14 installed

  ```bash
  uv sync --locked
  uv run --locked ruff check .
  uv run --locked mypy
  uv run --locked pytest -q
  ```

  Database and Redis integration tests require isolated migrated test services. See the [CI workflow](.github/workflows/ci.yml) for its environment.

- Frontend, from `apps/web`

  ```bash
  pnpm check
  pnpm exec playwright install chromium
  pnpm test:e2e
  ```

  The separate [full-stack browser suite](docs/FRONTEND_VERIFICATION.md#p4-s03-full-stack-browser-tests) uses real PostgreSQL, Redis, ARQ, Git ingestion and application endpoints with deterministic GitHub responses.

Verified release checks include 161 API tests, 64 web unit tests and five Chromium browser scenarios.

## Performance

A reproducible local k6 benchmark used real Flask and FastAPI graphs, with one API process pinned to a single logical CPU and PostgreSQL and Redis running locally.

| Concurrent virtual users | Mixed requests/sec | Large graph p95 | Errors |
|---:|---:|---:|---:|
| 1 | 43.9 | 206 ms | 0 |
| 10 | 50.1 (repeat 46.5) | 505 ms (repeat 599 ms) | 0 |
| 25 | 51.2 | 997 ms | 0 |

The mixed workload was 80% status reads and 20% full graph reads. The larger graph contains 1,261 files and 1,878 edges. A separate anonymous graph-only workload at 10 virtual users achieved 10.5 requests/sec with large-graph p95 of 2.14 seconds. Across five measured runs, all 4,168 requests succeeded. These measurements reflect the local benchmark environment.

[Full results and test conditions](docs/PERFORMANCE.md) · [Reproduce the benchmark](scripts/load-test/README.md)

## Project structure

```text
apps/
  api/          FastAPI, database models, ingestion worker, tests
  web/          Next.js explorer, graph features, browser tests
docs/           Architecture, decisions, roadmap and measured evidence
scripts/        Benchmark and demo tooling
.github/        CI workflow
```

## Scope and safeguards

RepoAtlas currently supports Python, JavaScript and TypeScript public GitHub repositories. The graph models static file imports, including common project roots and configured path aliases. Runtime-generated imports, arbitrary build plugins and unsupported languages may leave some relationships unresolved.

The worker uses shallow pinned fetches without executing repository code, with limits of 100 MB per clone, 5,000 eligible source files, 1 MB per source file and five minutes per analysis. OAuth sessions, rate limits, bounded graph responses and per-user active-job limits protect the API. Incremental indexing, Git history/churn and AI features are planned extensions.

## Further reading

[Architecture](docs/ARCHITECTURE.md) · [Design decisions](docs/DECISIONS.md) · [Roadmap](docs/ROADMAP.md) · [Portfolio notes](docs/PORTFOLIO.md)
