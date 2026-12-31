# DECISIONS.md

Architecture Decision Records. Each decision gets a short entry. Initial decisions are `Accepted (initial)`. Ali can change any of them. A change requires a new ADR that supersedes the old one, never a silent edit.

Template:

```
## ADR-NNN: Title
Status: Proposed | Accepted | Superseded by ADR-NNN
Context: why a decision is needed
Decision: what was chosen
Alternatives: what else was considered and why not
Consequences: trade-offs and follow-ups
```

---

## ADR-001: Two apps in one repository
Status: Accepted (initial)
Context: Frontend and backend are developed together by one person and share a contract (the OpenAPI schema).
Decision: One git repository with `apps/web` and `apps/api`. No monorepo build tool.
Alternatives: Two repositories (harder to keep in sync, double CI setup). Turborepo or Nx (unneeded complexity with one JS package).
Consequences: One place for docs and issues. CI runs both apps with path filters.

## ADR-002: Next.js App Router with TypeScript strict
Status: Accepted (initial)
Context: Need a modern, widely used full-stack frontend framework that employers recognize.
Decision: Next.js with the App Router, React, TypeScript strict mode, Tailwind CSS.
Alternatives: Vite + React (simpler, but weaker on the hiring signal and deployment story). Remix, SvelteKit (smaller job market).
Consequences: Server and client component boundaries must be understood. The graph canvas is a client component.

## ADR-003: sigma.js and graphology for the graph
Status: Accepted (initial)
Context: Graphs can reach thousands of nodes and need smooth interaction.
Decision: sigma.js (WebGL) with graphology for the data structure and layout algorithms.
Alternatives: d3-force with SVG (slows down past a few hundred nodes). Cytoscape.js (canvas, heavier styling model). react-force-graph (less control over reducers and layout).
Consequences: Highlighting is done through reducers. The canvas lives outside React's render cycle.

## ADR-004: FastAPI with Python for the backend
Status: Accepted (initial)
Context: AI tooling, parsing libraries, and the author's skills all favor Python.
Decision: FastAPI, async, Pydantic v2, SQLAlchemy 2 async.
Alternatives: Node/Express or NestJS (a single language across the stack, but weaker AI ecosystem).
Consequences: Two languages in the repo. The OpenAPI schema becomes the typed bridge to the frontend.

## ADR-005: PostgreSQL with pgvector instead of a dedicated vector database
Status: Accepted (initial)
Context: Vectors, relational data, and full-text search are all needed and are always filtered by analysis.
Decision: One Postgres instance with pgvector and `tsvector`.
Alternatives: Pinecone, Qdrant, Weaviate (extra service, extra cost, more moving parts, no transactional consistency with the rest of the data).
Consequences: Hybrid search lives in SQL. Revisit only if a single analysis outgrows what one index handles well.

## ADR-006: ARQ for background jobs
Status: Accepted (initial)
Context: Analysis is slow and CPU and I/O heavy and must not block the API.
Decision: ARQ with Redis.
Alternatives: Celery (more features, heavier, sync-first). RQ (sync only). Dramatiq.
Consequences: Async-native workers, Redis is already in the stack. Fewer features than Celery, enough for this project.

## ADR-007: tree-sitter for parsing
Status: Accepted (initial)
Context: Need symbols and imports across languages without running code.
Decision: tree-sitter with Python and TypeScript/JavaScript grammars.
Alternatives: Python `ast` module (Python only). Regex (fragile). Language servers (heavy, may execute project tooling).
Consequences: Grammar and binding versions must be pinned and verified. Adding a language means adding a grammar and a query set.

## ADR-008: SSE for streaming, with POST for the ask endpoint
Status: Accepted (initial)
Context: Progress updates and token streams flow server to client only.
Decision: Server-Sent Events. Progress uses GET with `EventSource`. Q&A uses POST returning `text/event-stream`, read with `fetch` streaming because `EventSource` is GET-only.
Alternatives: WebSockets (bidirectional, unneeded here, harder to scale and proxy).
Consequences: A small stream parser on the client for the POST case.

## ADR-009: Hybrid retrieval with Reciprocal Rank Fusion
Status: Accepted (initial)
Context: Code queries mix exact identifiers (keyword wins) and concepts (semantic wins).
Decision: Full-text plus vector search merged with RRF (k = 60), optional rerank measured by the eval harness.
Alternatives: Vector only (misses exact names). Keyword only (misses concepts).
Consequences: Two queries per question. Fusion logic is unit-testable.

## ADR-010: File-level graph nodes
Status: Accepted (initial)
Context: Symbol-level graphs are noisy and expensive to resolve correctly across languages.
Decision: Nodes are files, edges are imports. Symbols are stored per file for search and detail.
Alternatives: Symbol-level call graph (stretch goal).
Consequences: Impact analysis is file-level in the MVP. Symbol-level caller lookup is heuristic and labeled approximate.

## ADR-011: Embedding model
Status: Proposed (decide in P3-S01)
Context: Anthropic does not provide an embedding model. Need one that handles code reasonably, with a fixed dimension.
Decision: To be made in P3-S01 after comparing options on cost, quality on code, dimension, and latency. Default candidate: a local open-source embedding model.
Alternatives: Voyage AI, OpenAI embeddings, other hosted providers.
Consequences: The vector dimension in the `chunks` table depends on this. Changing models later requires re-embedding.

## ADR-012: Authentication with GitHub OAuth and Redis-backed sessions
Status: Accepted (initial)
Context: Users are developers, GitHub identity is natural, and the API and web app are separate origins in development.
Decision: GitHub OAuth, a server-side session stored in Redis, an httpOnly cookie holding only the session ID.
Alternatives: JWT access and refresh tokens (stateless, but revocation and rotation add complexity, and a Redis session teaches more about the infrastructure already in use).
Consequences: Logout and revocation are immediate. CSRF protection is required. Revisit JWT only if a non-browser client appears.

## ADR-013: Model usage tiers
Status: Proposed (decide in P3-S04)
Context: Cost and quality differ by task.
Decision: To be made in P3-S04 using the current model list in the official Anthropic docs. Direction: smaller model for summaries and bulk work, stronger model for Q&A and agent.
Consequences: Model IDs live in config, never hardcoded in logic.

## ADR-014: Separate component checks from real graph browser checks
Status: Accepted
Context: jsdom cannot prove sigma WebGL, worker layout, camera navigation, or responsive browser focus behavior.
Decision: Vitest covers pure graph/store logic, async UI states, and keyboard handling; Playwright Chromium covers the real canvas, citation selection, search, and mobile drawer/chat. Use the runner exported by `playwright/test`. Record a passing desktop smoke test as the short demo. Keep one sidebar instance across viewport sizes so hidden duplicate panels do not run effects.
Alternatives: Mock sigma in every test (misses integration failures); render WebGL in jsdom (not a real browser); two mounted sidebar copies (duplicates IDs, effects, and focus targets).
Consequences: Browser checks require a Chromium install and production build. A Lighthouse accessibility report and manual keyboard review remain separate evidence. S12/S13 stay in progress until those checks run and Ali confirms.

## ADR-015: Cartographic frontend identity
Status: Accepted (Ali authorized the visual redesign on 2026-11-09)
Context: The frontend lacked a distinctive identity connected to repository exploration.
Decision: Treat RepoAtlas as a survey atlas: deep green surfaces, warm paper text, vermilion actions, mineral cluster colors, Fraunces display typography, Manrope UI typography, and IBM Plex Mono annotations. The landing illustration uses the mock graph itself. Keep complexity/churn risk colors semantically distinct. Label mock functionality explicitly.
Alternatives: Generic dashboard cards (weak connection to the product); ornamental 3D backgrounds (rendering cost without helping navigation).
Consequences: Shared tokens theme existing panels. Generator and mock graph palettes stay synchronized. Fonts remain served through next/font/google and need network access at build time. Visual browser and mobile review remain pending; lint, full TypeScript, and all 56 unit tests pass.

## ADR-016: Strict mypy with Pydantic integration
Status: Accepted
Context: The backend requires static type checking, including Pydantic Settings constructor arguments such as _env_file.
Decision: Use mypy in strict mode with the pydantic.mypy plugin. Run checks over app and tests. Set pytest-asyncio's default fixture loop scope explicitly to function.
Alternatives: Pyright is capable but would add a different tooling ecosystem. Suppressing call-arg errors would hide useful errors rather than model the library correctly.
Consequences: Backend models and tests remain type-checked. Confirm plugin compatibility during dependency upgrades. P2-S01 passed lint, formatting, mypy, and all five tests after configuration changes.

## ADR-017: Local Compose service boundaries
Status: Accepted
Context: API and worker need reproducible local PostgreSQL and Redis connections and reliable startup/shutdown.
Decision: Use one backend image with separate API and worker commands. Address dependencies by Compose service names, gate startup on their health checks, and publish only API port 8000 on host loopback. Use named volumes for PostgreSQL and Redis, PostgreSQL 18 with pgvector available, and Redis append-only persistence. Verify connections during process startup and close them with bounded shutdown waits.
Alternatives: Host-installed services (less reproducible); startup order without health checks (can race service initialization); separate worker image (duplicates the current runtime).
Consequences: The worker remains a placeholder until the queue implementation. Host-run API requires reachable service addresses; default Compose does not publish database/Redis ports. SQLAlchemy resource management will replace direct database pool management in P2-S03. Live Compose operation was confirmed by Ali; connection and lifecycle failure paths are covered by automated tests.

## ADR-018: Async database sessions and schema integrity
Status: Accepted
Context: Repository analyses need a versioned schema and database-enforced ownership of graph data.
Decision: Use typed SQLAlchemy models, a bounded async engine per API or worker process, and an API session factory. Apply schema changes explicitly through Alembic. Give rows UUIDs, store analysis statistics as JSONB, enforce unique repository snapshots and file paths, and use composite foreign keys to keep both endpoints of an edge within its analysis.
Alternatives: Automatic table creation at application startup or application-only enforcement of analysis boundaries.
Consequences: Migration execution is an explicit deployment step. Revision 0001 creates six tables. The disposable PostgreSQL check verifies valid inserts, defaults, duplicate rejection, and cross-analysis edge rejection. Ali confirmed the migration round trip and development upgrade.

## ADR-019: Browser-bound OAuth and revocable sessions

**Status** Accepted

The GitHub OAuth flow uses PKCE and a one-time state bound to a browser cookie. The API consumes the state atomically in Redis and upserts the GitHub user in PostgreSQL. An opaque session ID goes in an HttpOnly cookie, and Redis stores the user ID under a hash of the session ID. Logout deletes that entry. Trusted-origin checks protect state-changing routes. This implements the server-side session choice in ADR-012 and makes Redis availability necessary for authenticated requests.

## ADR-020: Idempotent analysis submission and enqueue retries

**Status** Accepted

An analysis represents one public repository at an exact commit. The API resolves the default branch SHA through GitHub and gets or creates the analysis row in a PostgreSQL transaction. It enqueues a job after the transaction commits and uses the analysis ID as the ARQ job ID. If enqueueing fails, the API returns 503 and a later submission can retry the same queued row. Enqueueing only on insert would strand that row. P2-S06 adds the job consumer.

## ADR-021: Scan the pinned Git tree and commit the inventory atomically

**Status** Accepted

The ARQ worker reads the saved commit SHA and fetches that exact snapshot into a temporary bare Git directory. It streams tracked file metadata from the Git tree, skips unsupported and oversized entries, and cleans up the directory when the job exits. Scanning a bare tree avoids materializing symlinks and other entries from a checkout.

The worker replaces the inventory and sets the `scanned` checkpoint in one PostgreSQL transaction. A retry can rebuild unfinished work. A repeat delivery after the commit sees the checkpoint and preserves the saved file IDs. The analysis remains `running` at this checkpoint so later pipeline stages can finish it.

## ADR-022: Ship repository exploration before AI integration

**Status** Accepted

Ali reduced the release scope on 2026-11-28. Ship public GitHub ingestion, the interactive dependency graph, file and symbol search, file-level impact analysis, and the public gallery. Reuse the frontend's reverse dependency traversal on the real graph in P2-S11.

Defer P3-S01 through P3-S10 and the AI-specific parts of ADR-005, ADR-008, ADR-009, ADR-011, and ADR-013. Keep SSE for ingestion progress and use standard PostgreSQL for deployment. P2-S11 removes the mock chat and its entry points from the release UI. Phase 4 tests and documentation focus on graph workflows and performance.

## ADR-023: Store import references with the file inventory

**Status** Accepted

The parser stores symbols in `symbols` and unresolved import references in each file's `imports` JSONB array. The graph builder can read the inventory and its references together. The worker reads source blobs by object ID, writes parse results in batches, and commits them with the `parsed` checkpoint. A legacy `scanned` analysis uses a separate ARQ job key on resubmission so a retained scan result cannot block parsing.

## ADR-024: Resolve imports within the snapshot and commit the finished graph atomically

**Status** Accepted

Resolve Python imports against conventional repository roots and JavaScript and TypeScript relative imports against the pinned file inventory. Count references that cannot be resolved and combine repeated references between the same file pair into one weighted edge. Group files by top-level directory, with `/` for root files. Tree-sitter counts nonblank code lines and estimates file complexity as one plus the number of decision points for files with code.

Save files, symbols, edges, and the `complete` status in one PostgreSQL transaction. A repeat job for a completed analysis leaves the saved graph intact. Resubmitting a legacy `parsed` analysis uses a `:graph` ARQ job suffix and rereads the pinned snapshot to fill the metrics while preserving file IDs.

## ADR-025: Stream committed analysis progress over SSE

**Status** Accepted

The worker commits each stage to PostgreSQL before publishing to a Redis channel for that analysis. Parsing saves the file data and `linking` checkpoint in one transaction. A second transaction saves the graph and `complete` together.

The authenticated SSE endpoint subscribes before refreshing the current stage. Redis notifications prompt a PostgreSQL read, and a check every 10 seconds covers missed notifications. A reconnect starts from the saved stage. The stream closes at `complete` or `failed` and releases its subscription on disconnect.

## ADR-026: Bound graph reads and revalidate cached snapshots

**Status** Accepted

Authenticated graph and file detail requests require a completed analysis. The graph matches the frontend's `RepoGraph` keys and includes symbol names and line ranges for search. File details include import references and symbol signatures for a file scoped to that analysis. New analyses record the branch used for SHA resolution. Legacy analyses return an empty branch string.

The graph enforces limits on files, edges, symbols, and stored text. File details enforce symbol and text limits. Over-limit requests return HTTP 409 so callers receive a clear error rather than a partial graph. The graph uses a private, revalidated weak ETag derived from the analysis ID, commit SHA, and representation version. A matching request still checks the session, analysis status, and graph limits before returning HTTP 304.

## ADR-027: Key browser requests by analysis ID

**Status** Accepted

The browser uses generated OpenAPI types for JSON requests and TanStack Query for session, analysis, graph, and file data. The analysis ID in the workspace URL identifies the pinned snapshot and scopes progress and graph requests. The selected file ID further scopes the file detail request. Changing analyses resets graph selections, filters, and impact state.

The browser subscribes to credentialed SSE while an analysis runs and checks its status every five seconds as a fallback. It closes the stream on a terminal event or when leaving the analysis. The saved graph uses the existing canvas and reverse dependency traversal. The release workspace has no mock chat entry points.

## ADR-028: Limit submission rate and serialize new analysis admission

**Status** Accepted

Signed-in analysis submissions use two Redis counters, one for the account and one for the server-provided client IP. Each counter expires 60 seconds after its first request. A Redis transaction increments the counters and sets the initial expiry together. Exceeding a rate limit returns 429 with `Retry-After`. If Redis cannot check the rate, submissions return 503 before calling GitHub.

PostgreSQL locks the submitter's user row before checking the active analysis count and inserting a new snapshot. The limit is two queued or running analyses created by that user. A duplicate snapshot still returns the existing analysis, and the same ARQ job ID can retry a failed enqueue. A composite index supports the count, and terminal analyses release their slots.


## ADR-029: Restore Phase 3 before release polish

**Status** Superseded for release order by ADR-030

Ali restored P3-S01 through P3-S10 ahead of Phase 4. Start with searchable source chunks and embeddings. Use PostgreSQL with pgvector for the AI layer as described in ADR-005. P3-S01 records the embedding model choice in ADR-011.

Build on the existing graph, progress stream, and browser impact traversal. Phase 3 adds grounded answers and citations for public GitHub snapshots. Analyzed repository code remains read-only data.

## ADR-030: Deploy the graph first on free hosting

**Status** Accepted for release scope. Hosting choice superseded by ADR-031.

Ali requested a free graph-only deployment before further AI integration. Sleep is acceptable. Start P4-S05 from P2-S12 at `6a50b22`. Keep the P3-S01 implementation on `step/P3-S01-chunking-embeddings` at `7cae8ff` for later integration. Use a separate release database at migration 0004. Preserve the AI development database at 0005.

Proposed deployment uses one Render Free web service for the exported frontend, API and a supervised worker, Render Free Key Value for ephemeral Redis data and Neon Free for PostgreSQL. This reduces idle resource use and keeps the UI and API on one origin. Cold starts, shared memory and loss of queued work on Redis restart require explicit testing. No paid fallback.

## ADR-031: Host the graph release on Railway and Neon

**Status** Accepted

Render required payment details even for the free configuration (HTTP 402). Use Railway's trial credits for the app and private Redis service, with a separate Neon Free database in Frankfurt. Keep the frontend, API and single-slot worker in one container. Redis is ephemeral. A restart can lose sessions and queued analyses. Monitor credit consumption and allow downtime if the free allowance runs out. No paid fallback.

## ADR-032: Resolve imports in the importing file's project

**Status** Accepted, extends ADR-024

Use the pinned Git tree to locate Python project markers (`pyproject.toml`, `setup.py`, `setup.cfg`) and read regular `tsconfig.json` and `jsconfig.json` blobs. Keep configuration JSON out of the file graph. Never execute repository configuration. Limit reads to 128 configuration blobs of at most 64 KiB each.

Resolve absolute Python imports in the nearest project and its `src` directory first. If neither matches, try the repository and its `src` directory so nested examples can import the main library. Leave ambiguous matches unresolved. Relative imports stay inside the package boundary.

For JavaScript and TypeScript, use the nearest configuration's inline `paths` and `baseUrl`. Prefer TypeScript config in the same directory, exact matches before wildcards, then the longest prefix. Accept only files in the snapshot. Config inheritance, bundler plugins and runtime import hooks remain outside this static analysis.

The graph ETag includes a format version, snapshot identity and edge count. When correcting a saved graph, compare the pinned inventory and original weighted edges first. Preserve analysis and file IDs. Bump the version for changes that can leave the count unchanged.

## ADR-033: Public gallery of pinned snapshots

**Status** Accepted

Keep the gallery allowlist in source control with exact repository owner, name and commit SHA. Separate anonymous read-only endpoints from authenticated submissions and job progress. Publish only completed snapshots in the allowlist. Use the existing bounded graph and file-detail readers and leave analysis identity and ownership unchanged.

The release worker schedules missing curated snapshots through the ordinary ARQ queue at startup. It uses the existing unique repository/commit constraints and analysis UUID job IDs. Completed snapshots are reused on restart. Local development opts in with `GALLERY_SEED=true`. No new service, migration or dependency is needed.

## ADR-034: Deterministic browser integration tests

**Status** Accepted

Keep the existing mocked browser scenarios and add a full-stack Playwright suite for the static release build. Use the real FastAPI endpoints, PostgreSQL, Redis, ARQ worker, Tree-sitter and graph construction. The test-only launcher replaces external GitHub responses and routes the pinned Git fetch to a local fixture. The browser exercises the real login response, callback and session with fixture-only credentials. The fixture moves the branch after creating its pinned commit to catch incorrect HEAD handling.

Use fresh loopback-only database and queue services in CI. The worker waits for SSE subscription before processing a submitted fixture so the test can assert actual progress and completion events, independent of fixture speed. No test launcher or external mocks are shipped in the production Docker image.

## ADR-035: Reproducible local load benchmark

**Status** Accepted

Measure the release API with Grafana k6 in closed-loop constant virtual-user scenarios. Seed real pinned gallery snapshots with the existing worker, issue a temporary synthetic Redis session and use dedicated loopback-only database services. Run mixed authenticated status/graph traffic and anonymous graph-only traffic. Record each endpoint's p50 and p95, aggregate iterations per second and failure rate. Keep image identifiers, raw summaries and actual test conditions in the repository. Measure the baseline locally because the deployed free-tier services have a limited trial allowance.

## ADR-036: Close and publish the graph-only portfolio release

**Status** Accepted

Publish the completed graph-only history on GitHub's default branch using a fast-forward while retaining the per-step branches. Document the live gallery, architecture, tested local setup, performance and a 60-second captioned demo. The demo's anonymous section records production and its fresh submission uses an isolated local deployment with a synthetic session and ordinary public GitHub ingestion.

Defer optional P4-S01 incremental indexing and P4-S02 history/churn because the graph-only release meets its portfolio goals without them. Phase 3 remains checkpointed separately until AI integration resumes. Preserve the graph release at database migration 0004.
