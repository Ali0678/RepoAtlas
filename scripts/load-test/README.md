# RepoAtlas load testing

The k6 workload measures the real FastAPI release API against pinned gallery snapshots stored in a disposable PostgreSQL database. Redis holds a short-lived synthetic session for authenticated requests. The worker fetches and analyzes the public repositories through the normal ingestion pipeline before measurement.

## Run locally

Requirements: Docker, uv, pnpm, Git and a Linux host. From the repository root, build the static release.

```bash
cd apps/web
REPOATLAS_EXPORT=1 NEXT_PUBLIC_API_ORIGIN='' pnpm build
cd ../..
```

Start dedicated test services and choose a temporary directory.

```bash
docker run --rm -d --name repoatlas-load-pg -p 127.0.0.1:55438:5432 \
  -e POSTGRES_PASSWORD=repotest -e POSTGRES_DB=repoatlas_loadtest pgvector/pgvector:pg18
docker run --rm -d --name repoatlas-load-redis -p 127.0.0.1:56389:6379 redis:8-alpine
export LOAD_TEST_DATABASE_URL=postgresql+asyncpg://postgres:repotest@127.0.0.1:55438/repoatlas_loadtest
export LOAD_TEST_REDIS_URL=redis://127.0.0.1:56389/0
export LOAD_TEST_DIR="$(mktemp -d -t repoatlas-load.XXXXXX)"
mkdir "$LOAD_TEST_DIR/fixture" "$LOAD_TEST_DIR/results"
cd apps/api
uv run --locked python -m tests.load_fixture seed "$LOAD_TEST_DIR/fixture/config.json"
taskset -c 0 uv run --locked python -m tests.load_fixture serve &
LOAD_API_PID=$!
cd ../..
```

Wait for `curl -fsS http://127.0.0.1:8016/health` to return successfully. The fixture file contains a short-lived local session. Keep it outside Git.

Run the warmup and measured workloads sequentially using the pinned official k6 image. Adjust CPU affinity for the host if necessary.

```bash
run_repoatlas_load() {
  docker run --rm --network host --cpuset-cpus 2-5 \
    --user "$(id -u):$(id -g)" \
    -v "$PWD/scripts/load-test:/scripts:ro" \
    -v "$LOAD_TEST_DIR/fixture:/fixture:ro" \
    -v "$LOAD_TEST_DIR/results:/results" \
    -e "LOAD_MODE=$1" -e "LOAD_VUS=$2" -e "LOAD_DURATION=$3" \
    -e "LOAD_REPORT=/results/$4.json" \
    grafana/k6@sha256:3d8e5c7f1d53ec59408c2ffbd9943602a0985ffcbd4a2430ec00f3ffca89796e \
    run --quiet /scripts/mixed.js
}

run_repoatlas_load mixed 5 5s warmup
run_repoatlas_load mixed 1 20s mixed-1
run_repoatlas_load mixed 10 20s mixed-10
run_repoatlas_load mixed 25 20s mixed-25
run_repoatlas_load mixed 10 20s mixed-10-repeat
run_repoatlas_load gallery 10 20s gallery-10
```

The mixed workload sends eight authenticated status requests, one small full graph and one large full graph per ten iterations. The anonymous gallery workload alternates between the two full graphs. Each virtual user waits for its response before sending another request. Preflight validates the snapshots and graph payloads. Each measured HTTP request must return 200. The JSON output includes endpoint-specific p50, p95, p99, request counts and error rates. The test session itself is excluded from the reports.

When finished, stop the local API and disposable services.

```bash
kill "$LOAD_API_PID"
wait "$LOAD_API_PID" || true
docker stop repoatlas-load-pg repoatlas-load-redis
```

Results from the original run are in [docs/PERFORMANCE.md](../../docs/PERFORMANCE.md). Use a fresh fixture for each benchmark session.
