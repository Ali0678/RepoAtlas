# ARCHITECTURE.md

## 1. System overview

```mermaid
flowchart LR
  U[Browser: Next.js + sigma.js] -->|REST + SSE| API[FastAPI]
  API --> PG[(PostgreSQL)]
  API --> R[(Redis)]
  API -->|enqueue job| R
  W[ARQ Worker] -->|dequeue| R
  W --> PG
  W -->|source batches| O[Ollama]
  W -->|shallow clone| GH[GitHub]
  W -->|progress events| R
  R -->|pub/sub| API
```

Components and responsibilities:

| Component | Responsibility | Never does |
|---|---|---|
| Web (Next.js) | UI, graph canvas, search, impact view, calls the API | Talks to GitHub directly |
| API (FastAPI) | Auth, validation, job creation, graph reads, SSE | Parses repositories or does heavy CPU work |
| Worker (ARQ) | Fetch snapshots, parse source, and build the graph | Serves HTTP |
| Postgres | Source of truth: users, repos, analyses, files, symbols, edges | Holds secrets in plain text |
| Redis | Job queue, progress pub/sub, sessions, caches, rate-limit counters | Is the source of truth for analysis data |

## 2. Core concepts

- **Analysis**: one processed snapshot of a repo at a specific commit SHA. Unique on `(repo_id, commit_sha)`. Idempotent: submitting the same repo at the same SHA returns the existing analysis.
- **Graph**: nodes are files, edges are file-to-file imports. Symbols (functions, classes) are stored per file for search and detail panels but are not graph nodes in the MVP.
- **Cluster**: MVP groups files by top-level directory. Louvain community detection is a stretch step.

## 3. Data flows

### 3.1 Analysis pipeline

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant R as Redis
  participant W as Worker
  participant G as GitHub
  participant D as Postgres
  B->>A: POST /api/v1/analyses {repo_url}
  A->>G: resolve default branch HEAD SHA (API call)
  A->>D: find analysis by (repo, sha)
  alt exists and complete
    A-->>B: 200 {analysis_id, status: complete}
  else new
    A->>D: insert analysis (status: queued)
    A->>R: enqueue job(analysis_id)
    A-->>B: 202 {analysis_id}
    B->>A: GET /analyses/{id}/events (SSE)
    W->>R: dequeue
    W->>G: shallow clone (limits)
    W->>W: walk files, detect language
    W->>W: tree-sitter parse: symbols + imports
    W->>W: resolve imports to edges, compute metrics
    W->>D: write files, symbols, edges
    W->>R: publish progress events throughout
    W->>D: status = complete
    A-->>B: SSE: complete
    B->>A: GET /analyses/{id}/graph
  end
```

Stages and progress events: `queued`, `cloning`, `scanning`, `parsing`, `linking`, `complete`, `failed`. Each event carries a percent and a message.

P2-S06 saves the file inventory and its `scanned` checkpoint in one transaction. At that checkpoint the status endpoint reports `running`, with parsing and graph construction still ahead.

P2-S07 reads each source blob from the pinned snapshot by Git object ID. It saves the file inventory, import references, symbols, and `parsed` checkpoint in one transaction. Resubmitting a legacy `scanned` analysis schedules parsing with a separate ARQ job key and preserves its file IDs.

### 3.2 Search indexing

After graph completion the worker enqueues a second ARQ job keyed by analysis ID with an `:index` suffix. It fetches the pinned SHA again because the first job has already cleaned up its temporary Git directory. It uses saved symbol ranges, embeds up to eight chunks per request and commits each batch separately. A retry skips the saved prefix for each file. No transaction waits on Ollama.

Graph completion and search readiness are independent. A verified count in `analyses.stats.total_chunks` means the index is ready, including zero for an empty snapshot. Retrieval must check this marker before reading chunks. Without it the index may be incomplete. Submitting that same snapshot again can enqueue missing work. Each attempt has a five-minute deadline and the worker allows up to five attempts.

### 3.3 Impact analysis

- Input: node (file) and depth N.
- Computation: reverse BFS over import edges to depth N, returning dependents with their depth.
- The browser runs the traversal on the loaded dependency graph and highlights the affected files by depth.

## 4. Data model (initial)

```
users(id, github_id, login, avatar_url, created_at)

repos(id, owner, name, url, created_at)   unique(owner, name)

analyses(id, repo_id, commit_sha, status, stage, error,
         stats jsonb, created_by, created_at, completed_at)
         unique(repo_id, commit_sha)

files(id, analysis_id, path, language, loc, complexity,
      churn, cluster, size_bytes, imports jsonb)
      index(analysis_id, path)

symbols(id, file_id, name, kind, start_line, end_line, signature)
        index(file_id), index(name)

chunks(id, analysis_id, file_id, ordinal, start_line, end_line, content,
       embedding vector(1024), search_vector tsvector)
       unique(analysis_id, file_id, ordinal), HNSW cosine and GIN text indexes

edges(id, analysis_id, source_file_id, target_file_id, kind, weight)
      index(analysis_id, source_file_id), index(analysis_id, target_file_id)

```

## 5. API surface (v1)

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/api/v1/auth/github/login` | Start OAuth |
| GET | `/api/v1/auth/github/callback` | Finish OAuth, set session cookie |
| POST | `/api/v1/auth/logout` | End session |
| GET | `/api/v1/me` | Current user |
| POST | `/api/v1/analyses` | Create or fetch analysis for a repo URL |
| GET | `/api/v1/analyses/{id}` | Status and stats |
| GET | `/api/v1/analyses/{id}/events` | SSE progress |
| GET | `/api/v1/analyses/{id}/graph` | Nodes, edges, clusters |
| GET | `/api/v1/analyses/{id}/files/{file_id}` | File details and symbols |
| GET | `/api/v1/gallery` | Pre-analyzed repos (public, no auth) |

Rules: all request and response bodies are Pydantic models. OpenAPI schema is the contract. The frontend types are generated from it.

## 6. Frontend architecture

- **Ownership split**: React renders UI chrome (panels, search, filters, impact view). sigma owns the canvas. They communicate through a Zustand store: `selectedNodeId`, `hoveredNodeId`, `highlightedNodeIds`, `colorMode`, `filters`, `impactDepth`.
- **Highlighting** uses sigma `nodeReducer` and `edgeReducer` reading from the store, so highlight changes do not rebuild the graph.
- **Layout**: ForceAtlas2 runs in a Web Worker so the UI thread stays responsive. Positions are cached after convergence.
- **Phase 1** uses a mock `RepoGraph` JSON behind the same data-access functions the real API will use, so Phase 2 swaps the source without touching components.
- **Types**: `GraphNode`, `GraphEdge`, `RepoGraph` are defined in P1-S01 and later replaced by generated types with identical shape.

## 7. File and symbol search

The browser filters the loaded graph by file path, symbol name, folder, and language.

## 8. Verification

Use fixture repositories with known imports to check graph edges and impact traversal. Use browser tests for the public gallery, repository submission, and graph exploration.

## 9. Limits (defaults, configurable in `core/limits.py`)

| Limit | Default |
|---|---|
| Repo clone size | 100 MB |
| Clone timeout | 60 s |
| Files parsed per analysis | 5,000 |
| Single file size parsed | 1 MB |
| Analysis total timeout | 5 min |
| Queued or running analyses created per user | 2 |
| Analysis submissions per user | 10 per 60 seconds |
| Analysis submissions per client IP | 60 per 60 seconds |

The worker skips individual source files over the single-file limit. Exceeding the clone size, eligible file count, or ingestion time limit sets a clear `failed` status with a human-readable reason.

## 10. Security

- Only public `github.com` HTTPS URLs are accepted. Reject everything else (SSRF protection). Parse and validate the URL, then build the clone URL yourself.
- Never run, import, build, or install anything from a cloned repo. Parse only.
- Clone into an isolated temporary directory, delete after parsing. Disable git hooks and submodule recursion. Pass arguments as a list, never through a shell.
- Session cookie: httpOnly, secure in production, SameSite set deliberately. CSRF protection on state-changing routes.
- Secrets only from environment variables. Never log tokens or repository contents at info level.
- Rate limit signed-in analysis submissions by user and client IP before contacting GitHub. The API uses the client address supplied by the server. Configure trusted proxy addresses at the server when deploying behind a proxy.

## 11. Caching

- Analysis results cached by `(repo, sha)`.

## 12. Observability

- Structured JSON logs with a request ID and analysis ID on every line.
- Metrics (Phase 4): request latency histograms, queue depth, and job duration.

## 13. Failure modes and handling

| Failure | Handling |
|---|---|
| Worker crashes mid-job | ARQ can redeliver jobs retained in Redis. The worker can restart from an unfinished stage, including `linking`, and repeats preserve completed graphs. If the queue is lost or a process is killed on every attempt, operators must reconcile abandoned analyses. |
| Clone fails or times out | Analysis marked `failed` with reason. No retry for permanent errors (404, too large). |
| Duplicate submissions | A unique constraint on `(repo_id, commit_sha)` reuses the analysis row. A queued row can be submitted again after an enqueue failure. The API uses its analysis ID as the ARQ job ID to deduplicate enqueue attempts. |
| Redis unavailable | New authenticated requests can return 503 because Redis holds sessions, rate counters, and the queue. Open progress streams can refresh from PostgreSQL. A queued row can be submitted again after an enqueue failure. |

## 14. Scaling story (interview material)

- API is stateless. Scale horizontally behind a load balancer. Sessions live in Redis.
- Workers scale independently by queue depth. Backpressure through bounded queue and per-user concurrency limits.
- Reads of finished graphs are served from Postgres with indexed lookups and can be cached at the edge (immutable per SHA).
