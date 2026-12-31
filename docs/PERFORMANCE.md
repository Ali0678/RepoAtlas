# RepoAtlas performance benchmark

Measured on 2026-12-31 using Grafana k6 2.4.0. See [reproduction instructions](../scripts/load-test/README.md) and [raw reports](artifacts/load-test/).

## Environment and data

- Local Intel Core i7-1185G7 laptop, 4 physical cores, 8 logical CPUs and approximately 31 GiB RAM.
- One Uvicorn process pinned to logical CPU 0 using Python 3.14.11 and the FastAPI static release factory.
- Local PostgreSQL 18.6 and Redis 8.10.3 Docker containers. k6 runs on logical CPUs 2–5 over loopback.
- Database snapshots were produced by the real ingestion worker before testing. No GitHub fetching, parsing, or queue work was included in the timed requests.
- Five-second warmup, followed by separate 20-second closed-loop workloads. Requests use persistent HTTP connections and consume the response body. There is no think time or conditional ETag request.
- The load generator discards response bodies after receiving them during measurement. Preflight checks validate the full graph payloads and commit identities. Every measured request is checked for HTTP 200.
- p50 is the median request duration. p95 is the duration within which 95% of requests completed. The endpoint trends exclude preflight, and RPS uses the k6 iteration counter divided by actual test duration, including startup and graceful completion overhead.

| Snapshot | Commit | Files | Import edges | Symbols |
|---|---|---:|---:|---:|
| Flask | `49943b5` | 83 | 185 | 1,622 |
| FastAPI | `f36b866` | 1,261 | 1,878 | 7,703 |

## Results

The mixed workload sends 80% authenticated status requests, 10% Flask full graph requests and 10% FastAPI full graph requests. The gallery-only workload sends 50% small and 50% large anonymous full graph requests.

All latency columns show **p50 / p95 in milliseconds**.

| Workload | Concurrent VUs | Requests | RPS | Status p50 / p95 | Flask graph p50 / p95 | FastAPI graph p50 / p95 | Errors |
|---|---:|---:|---:|---:|---:|---:|---:|
| Mixed | 1 | 889 | 43.9 | 3.5 / 5.1 | 33.1 / 84.4 | 143.7 / 205.7 | 0 |
| Mixed | 10 | 1,023 | 50.1 | 162.5 / 367.4 | 216.4 / 436.3 | 341.2 / 505.4 | 0 |
| Mixed, repeat | 10 | 963 | 46.5 | 182.9 / 377.5 | 264.0 / 585.4 | 344.6 / 599.0 | 0 |
| Mixed | 25 | 1,068 | 51.2 | 424.1 / 842.0 | 507.9 / 903.8 | 644.6 / 996.8 | 0 |
| Anonymous gallery | 10 | 225 | 10.5 | — | 682.2 / 1,474.2 | 1,143.7 / 2,135.3 | 0 |

**Total measured requests:** 4,168, all successful. The warmup and final script smoke runs are excluded from the measured total.

## Interpretation

- Request throughput plateaued around 50 RPS in the mixed workload between 10 and 25 virtual users. The repeat at 10 users achieved 46.5 RPS, so the exact values fluctuate with host load.
- At 25 virtual users, large-graph p95 stayed near one second and no requests failed in the measured interval.
- Graph-heavy traffic is more expensive. At 10 anonymous virtual users requesting full graphs continuously, large-graph p95 was 2.14 seconds.
- This benchmark establishes a baseline for stored graph serving and status reads. Browser rendering time, hosted network latency, cold starts, ingestion throughput, and maximum sustained capacity were outside its scope. Production uses a free-tier cloud environment with different compute and database networking characteristics.

## Portfolio wording

Benchmarked a FastAPI/Redis/PostgreSQL application at 25 concurrent virtual users using k6, achieving 51.2 mixed requests per second and approximately 1-second p95 for a 1,261-file dependency graph in an isolated local test, with zero failed requests in that run.

## Evidence

Individual k6 summaries, fixture metadata and exact tool/database image identifiers are stored in [artifacts/load-test](artifacts/load-test/). The complete suite processed the original pinned snapshots with normal ingestion and did not modify production.
