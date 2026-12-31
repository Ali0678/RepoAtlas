# PROGRESS.md

This file is the project's memory. Update it at Stage F of every step. Keep it accurate and short. The AI must read it at the start of every session.

## Current status

- Phase: 4 graph-only portfolio release complete; Phase 3 checkpointed
- Current step: P3-S01 reconciliation when AI integration resumes
- Last completed step: P4-S07
- Last updated: 2026-12-31

## Environment facts

- OS: Fedora Linux
- Editor: (fill in your editor)
- Node.js: v22.23.1
- pnpm: 12.11.2
- Python: 3.14.7
- uv: 0.13.0
- Docker: 29.8.2 / Compose v5.5.1
- Git: 2.55.0
- Git remote: https://github.com/Ali0678/RepoAtlas.git

## Working preferences

- The assistant may edit files directly and shows the changes in chat as regular code blocks with file links. Each step has exactly four implementation chunks with simple explanations.
- Record verification results from checks that ran or from Ali’s confirmation.
- Each step ends with a "Version control" section that records the commit and push to GitHub before the next step starts.

## Completed steps

| Step | Date | Summary (1 line) | Commit |
|---|---|---|---|
| P0-S01 | 2026-10-11 | Repo skeleton, .gitignore, .editorconfig, .env.example, installed pnpm and uv | bb0fdb6 |
| P0-S02 | 2026-10-14 | Next.js 16 App Router scaffold with TypeScript strict, Tailwind v4, ESLint 9, Prettier | 51e821d |
| P0-S03 | 2026-10-14 | Theme tokens, dark palette, AppShell layout, base components (Button, Input, Panel) | f089312 |
| P1-S01 | 2026-10-14 | Graph types, mock graph generator (150 nodes, 6 clusters), and getGraph() async client | d759525 |
| P1-S02 | 2026-10-14 | Responsive Landing page with hero, GitHub URL validation, and 6-card gallery | a92d043 |
| P1-S03 | 2026-10-17 | WebGL graph canvas with sigma.js, graphology, zoom/pan camera controls, and cleanup | c92a174 |
| P1-S04 | 2026-10-17 | ForceAtlas2 in Web Worker, log2 LOC node sizing, smooth damping, and play/pause | e749b10 |
| P1-S05 | 2026-10-19 | Hover/selection reducers, 1-hop neighbor highlighting, camera gliding, Zustand store | 717e5b6 |
| P1-S06 | 2026-10-20 | Details panel: metric tiles, imports/imported-by tabs, symbol list, neighbor navigation | 41a6925 |
| P1-S07 | 2026-10-21 | Search by path/symbol, cluster and language filter toggles, reducer dimming, match counter | 6810e2c |
| P1-S08 | 2026-10-21 | Pulsing edge flow, active node glow, zoom-based label rules, dev FPS meter | 903b864 |
| P1-S09 | 2026-11-08 | Collapsible chat panel, token streaming simulation, interactive citation chips | pending |
| P1-S10 | 2026-11-08 | Blast radius impact analysis: reverse BFS, depth slider, depth gradient palette, metrics | pending |
| P1-S11 | 2026-11-08 | Color modes (cluster, complexity, churn), dynamic nodeReducer recoloring, adaptive legend | pending |
| P1-S12 | 2026-11-09 | Async states, WebGL recovery, keyboard accessibility, and responsiveness; verification confirmed by Ali | pending |
| P1-S13 | 2026-11-09 | Frontend tests and demo tooling; S13 verification confirmed by Ali | pending |
| P2-S01 | 2026-11-09 | FastAPI factory, validated settings, /health confirmed by Ali; lint, formatting, mypy and 5 tests passed; ADR-016 | pending |
| P2-S02 | 2026-11-09 | Compose services, connection lifecycle, worker placeholder; 18 tests and quality checks pass; live health/shutdown confirmed by Ali | pending |
| P2-S03 | 2026-11-11 | Six PostgreSQL models, async SQLAlchemy sessions, Alembic revision 0001, and live migration and constraint checks | 03a6cb0 |
| P2-S04 | Confirmed by 2026-11-20 | GitHub OAuth, Redis sessions, current-user endpoint, logout, and trusted-origin checks | 2fddb29 |
| P2-S05 | Confirmed by 2026-11-20 | Public GitHub URL validation, default-branch SHA resolution, idempotent submission, ARQ enqueue, and status endpoint | 4efb4d4 |
| P2-S06 | 2026-11-22 | ARQ worker fetches the pinned commit, scans eligible files, and saves the inventory with its checkpoint | b692aba |
| P2-S07 | 2026-11-29 | Tree-sitter extracts symbols and import references, and the worker saves both at the parsed checkpoint | d48fd1a |
| P2-S08 | 2026-12-01 | Worker saves weighted import edges, file metrics, and directory clusters before completing the analysis | 1360d81 |
| P2-S09 | 2026-12-05 | Worker publishes progress through Redis and the authenticated API streams updates over SSE | e6e2039 |
| P2-S10 | 2026-12-05 | Authenticated API serves bounded dependency graphs and file details with conditional graph caching | 9046bbd |
| P2-S11 | 2026-12-05 | The browser submits real analyses, streams progress, and renders saved graphs with file details and impact traversal | 95b71f6 |
| P2-S12 | 2026-12-05 | Enforce submission and active-analysis limits, cover failure paths, and run API and web CI | b14c3c7 |

## Visual redesign (2026-11-09)

- Ali authorized a cartographic redesign outside the current roadmap step. Rebuilt landing page and shared typography/palette; themed workspace and graph, with matching generator colors. ADR-015 records the design.
- Lint, full TypeScript, and 56 unit tests pass after redesign. Ali subsequently confirmed S12/S13 verification.

## P2-S02 verification (2026-11-09)

- Ali implemented the Docker image, connection manager, FastAPI lifespan, worker placeholder, and Compose services.
- At Ali's request, the AI added connection/lifecycle tests and isolated database/Redis environment variables in fixtures. Runtime application code was unchanged.
- Ruff lint, formatting, strict mypy (17 files), and all 18 tests passed. New tests use simulated clients to cover startup errors, normal shutdown, cleanup failures, cancellation, and worker signal handling.
- Compose configuration validates. Ali confirmed all four services run, /health returns 200, and the worker stops cleanly. Understanding check completed: service-name addressing and health-gated startup.

## P2-S03 verification (2026-11-11)

- Initial revision 0001 was generated from the six model definitions after restoring the Alembic template. The PostgreSQL model check is in `apps/api/tests/postgres_schema_check.py`.
- Ruff, formatting, strict mypy (29 files), and all 18 unit tests passed. Alembic rendered upgrade and downgrade SQL offline. The rendered upgrade includes both composite edge foreign keys.
- Ali confirmed the disposable PostgreSQL upgrade, downgrade, and re-upgrade, live model checks, development upgrade, and /health response.

## Decisions made since the last update

- ADR-019 records browser-bound OAuth and Redis session handling.
- ADR-020 records analysis submission and queue retries keyed by analysis ID.
- ADR-021 records pinned Git fetches, tree scanning, and the transactional inventory checkpoint.
- ADR-022 defers Phase 3 and focuses the release on repository exploration and file-level impact.
- ADR-023 records the file import format and the transactional parsing checkpoint.
- ADR-024 records snapshot-based import resolution and atomic graph completion.
- ADR-025 records the progress stream and its PostgreSQL fallback.
- ADR-026 records graph and file endpoint limits and cache validation.
- ADR-027 records how the frontend tracks an analysis and recovers from missed progress events.
- ADR-028 records rate limiting and transaction-based admission.

## P2-S04/P2-S05 verification (2026-11-20)

- P2-S04 passed all 24 API tests, Ruff lint and formatting, and strict mypy. OAuth coverage uses simulated GitHub and Redis responses.
- P2-S05 passed all 34 API tests, including concurrent submission deduplication against a disposable PostgreSQL 18 database migrated to revision 0001. Ruff lint, formatting, strict mypy, and Compose config validation also passed.

## P2-S06 verification (2026-11-21)

- Ruff lint, formatting, strict mypy, and Compose configuration validation passed. All 39 API tests passed with disposable PostgreSQL and Redis, covering pinned fetches, limits, cleanup, failed jobs, and repeat deliveries.
- A real `pallets/flask` submission at `49943b5a94413a530761350f04e896f76e8d620e` reached `running / scanned` and saved 83 file rows. The Dockerized worker exited with code 0 on shutdown. Ali confirmed verification on 2026-11-22 and completed the understanding check.

## P2-S07 verification (2026-11-29)

- All 59 API tests, Ruff, formatting, strict mypy, and Alembic schema checks passed. Migration 0002 also passed an upgrade and downgrade round trip with an existing inventory.
- A live Flask analysis reached `parsed` with 83 files, 1,622 symbols, and saved imports. Resubmitting a simulated legacy `scanned` analysis preserved the analysis and file IDs while the original ARQ result was still retained. Ali confirmed verification.

## P2-S08 verification (2026-12-01)

- All 126 API tests passed with disposable PostgreSQL and Redis. Ruff, formatting, strict mypy, and Alembic upgrade passed. Ali confirmed verification and completed the understanding check.
- The Flask snapshot reached `complete` with 83 files, 176 edges, 376 unresolved import references, and 13,337 lines of code. Resubmitting a simulated legacy `parsed` analysis restored the same graph and preserved the file IDs while the original ARQ result was still in Redis.

## P2-S09 verification (2026-12-05)

- All 127 API tests passed with disposable PostgreSQL and Redis. Ruff, formatting, strict mypy, and Alembic upgrade passed. The HTTP test covers authentication, reconnects, missed Redis notifications, and subscription cleanup. Ali confirmed verification and chose to skip the understanding check.
- A signed-in `curl -N` request followed a fresh Flask analysis through `queued`, `cloning`, `scanning`, `parsing`, `linking`, and `complete`. The stream closed after the final event.

## P2-S10 verification (2026-12-05)

- All 134 API tests passed with disposable PostgreSQL and Redis. Ruff, formatting, strict mypy, and the Alembic schema check passed. Migration 0003 preserved an existing analysis through upgrade, downgrade, and re-upgrade.
- A fresh Flask analysis returned 83 nodes and 176 edges. The file detail endpoint returned 41 symbols for `src/flask/app.py`, and a matching ETag returned HTTP 304 with an empty body.

## P2-S11 verification (2026-12-05)

- Frontend lint, type checking, 59 Vitest tests, both Chromium tests, and the production build passed. The build passed after updating Next.js from 16.4.0 to 16.5.0.
- Chromium submitted Flask using the real API and a seeded test session, received live progress, rendered the finished graph, and highlighted 63 files that depend on `src/flask/helpers.py` within two hops. The Chromium fixture also verified file signatures from the details endpoint.

## P2-S12 verification (2026-12-05)

- All 142 API tests passed with disposable PostgreSQL and Redis. Ruff, formatting, strict mypy, and the migration round trip passed. Tests cover the Redis request budgets, concurrent admission, duplicate or failed queue submissions, and retries from unfinished worker stages.
- Frontend lint, type checking, 59 unit tests, the production build, and both Chromium tests passed locally. The CI workflow runs the same API and web checks on GitHub Actions.

## Phase 1 and 2 graph corrections

The signed-in production explorer displayed the FastAPI template with 152 files but only 91 edges. Replaying the pinned FastAPI and Flask commits reproduced both original edge sets. Project-aware resolution added 282 edges to FastAPI and 9 to Flask while preserving all previous links. See ADR-032.

The canvas uses brighter edges, stable initial positions and exact node repulsion up to 500 files. Choosing a result clears the text search so neighbors remain visible. The camera frames related files, and choosing a dependent exits the previous impact view.

Local checks passed with disposable PostgreSQL and Redis (160 API tests), 63 frontend tests, a production build and two Chromium scenarios. Ruff, strict mypy, Alembic check, ESLint and TypeScript passed. ARQ still warns about its Redis shutdown method.

Railway is pinned to `abd973a`. Both existing production graphs were repaired in one transaction and matched the local replays by path, direction and weight. FastAPI `7578e89` has 373 edges and 130 connected files out of 152. Flask `49943b5` has 185 edges and 78 connected files out of 83. A separate local Chromium replay used the FastAPI graph with a simulated session and confirmed 23 dependents within two hops of `backend/app/core/config.py`.

## P4-S05 release verification

Deployed `a289635` to [RepoAtlas](https://repoatlas-production-147429ef.up.railway.app) on Railway with private Redis and Neon PostgreSQL at migration 0004. Both services reported success. The API connected to PostgreSQL and Redis, and the worker registered `analyze_repository`. The homepage, explorer and health endpoint returned 200. A signed-out request to `/api/v1/me` returned 401 as expected. The homepage passed the Flask URL to the explorer, which prompted for sign-in. The login route redirected to GitHub.

The root Dockerfile built the static frontend and FastAPI/ARQ release. Under a 512 MB memory limit, the container applied migrations through 0004 on a disposable PostgreSQL database, started both processes and passed the two Chromium fixtures. The OAuth redirect was tested with dummy credentials. Ali signed in and submitted the FastAPI template in production, confirming the OAuth and live ingestion flow. Both corrected graphs were verified against production PostgreSQL. The public health and signed-out protected graph response passed again at the start of P4-S06. 144 API tests and 59 web unit tests passed. The Render Blueprint passed JSON schema validation.

## P4-S06 gallery verification

Six pinned repository snapshots completed locally using ARQ and ordinary ingestion. All six graphs were read successfully, and a second seed queued zero jobs. Public endpoints list only completed allowlisted snapshots. Anonymous graph and file detail access passed, including mismatched file and non-gallery ID rejection. The existing protected graph route still returned 401.

Local checks passed (161 API tests, 64 web unit tests, three Chromium scenarios, lint, types and build). Deployed commit `04342d7` on Railway. All six production graphs and file details returned 200 without a session. Flask (83 files, 185 edges), Express (148, 159), FastAPI (1,261, 1,878), HTTPX (60, 122), Axios (299, 419), FastAPI template (152, 373). Individual warm graph HTTP requests took 500–1,120 ms during this smoke check. The protected analysis route returned 401 and an unknown gallery ID returned 404. In the live browser, the landing page displayed all six cards and Flask opened with search, real file details and impact analysis accessible anonymously.

## P4-S03 end-to-end verification

The new full-stack Chromium suite uses a static release build and real local API, PostgreSQL, Redis, ARQ and Git ingestion. Two scenarios passed locally in 10.6 seconds. Anonymous gallery, file details and two-hop impact traversal work with worker-generated data. The signed-in flow verifies a real OAuth callback and session using simulated GitHub responses, a 202 submission, SSE queued/running and complete events, pinned commit ingestion, reload, idempotent 200 resubmission, logout and access control. The fixture's later branch commit is excluded.

All 161 API tests, 64 web unit tests, and three existing browser tests passed. Lint, type checks, migrations and both web builds passed. Both browser suites passed in GitHub Actions, along with the API job, for commit `2f8e092`. [CI run](https://github.com/Ali0678/RepoAtlas/actions/runs/52995160325).

## P4-S04 load testing

k6 2.4.0 exercised the authenticated status/graph endpoints and anonymous gallery graph endpoints with precomputed real Flask and FastAPI snapshots. All 4,168 measured requests succeeded across five 20-second runs. Mixed throughput at 1, 10 and 25 VUs was 43.9, 50.1 (repeat 46.5) and 51.2 RPS respectively. At 25 VUs, FastAPI's 1,261-file graph had p50 644.6 ms and p95 996.8 ms. Anonymous graph-only traffic at 10 VUs achieved 10.5 RPS with large-graph p95 2,135.3 ms. Results are local, with one API process pinned to a single logical CPU and local PostgreSQL/Redis. Both k6 modes passed final smoke runs. See [full report](PERFORMANCE.md).

## P4-S07 portfolio release

The README now includes the live demo and gallery, architecture diagram, reproducible setup, verified performance and testing instructions. A fresh isolated Compose project completed Alembic migrations, started both services and seeded all six public gallery snapshots. The actual local browser submitted a new public repository (`pallets/click`) with a synthetic signed-in session. The normal worker completed 145 files and 215 edges, and the video shows the queued job, progress and resulting graph.

The [60-second demo](artifacts/repoatlas-demo.mp4) (H.264, 1600×900) combines a real anonymous production gallery walkthrough with the isolated local submission. Frame samples and FFmpeg decoding passed. The [portfolio notes](PORTFOLIO.md) include resume bullets, demo reproduction steps and interview prompts. The previous P4-S04 GitHub Actions run succeeded.

The default branch is to be fast-forwarded to the tested portfolio release. Production remains on the verified gallery version; P4-S07 changes documentation, recording tooling and local Compose configuration.

## Next step

- The graph-only portfolio release is complete. When resuming AI, reconcile the saved P3-S01 branch with the current release before advancing Phase 3.
- P3-S01 was checkpointed at 7cae8ff with 165 passing API tests. Resume after release. Keep the local AI volume at migration 0005 separate from release testing at 0004.

## Known issues and tech debt

- Ali confirmed frontend verification and authorized closing S12/S13. Earlier build and installation blockers are historical; the WebGL import and esbuild permission fixes are implemented.
- The saved Lighthouse report records 100/100 accessibility for `/explore` on 2026-11-09. The recorded desktop smoke-test demo is in `docs/artifacts/frontend-demo.webm`.
- The graph layout stops on a timer. Position caching remains open.


## Metrics log (real numbers for resume and README)

| Metric | Value | Measured in step | Date |
|---|---|---|---|
| Indexing: LOC per minute | | | |
| Time to analyze 100k LOC | | | |
| Graph API p50 / p95 latency | 143.7 / 205.7 ms (1 VU, 1,261-file graph); 644.6 / 996.8 ms (25 VUs) | P4-S04, local k6 | 2026-12-31 |
| Status API p50 / p95 latency | 3.5 / 5.1 ms (1 VU); 424.1 / 842.0 ms (25 VUs) | P4-S04, local k6 | 2026-12-31 |
| Load test: RPS / p95 | 51.2 mixed RPS, large graph p95 996.8 ms at 25 VUs, 0 errors | P4-S04, local k6 | 2026-12-31 |
| Backend test coverage | | | |

## Session handoff block

When Ali says `handoff`, the AI replaces this section with a block in this exact format so a fresh session can resume without the chat history:

```
HANDOFF
Date:
Current step: <ID>, stage <A to F>, chunk <n of m>
What was just done:
What is half-done (files touched, uncommitted changes):
Next action:
Decisions made this session (ADR numbers):
Things the next session must not forget:
Commands to verify the current state:
```

Current handoff:

- none
