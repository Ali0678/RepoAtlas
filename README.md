# RepoAtlas

An interactive dependency map for public GitHub repositories. Explore files and imports, find complexity hotspots, and trace the impact of a change.

## Performance

A reproducible local k6 benchmark used real Flask and FastAPI dependency graphs, with the API process pinned to a single logical CPU and PostgreSQL and Redis running locally.

| Concurrent virtual users | Mixed requests/sec | Large graph p95 | Errors |
|---|---:|---:|---:|
| 1 | 43.9 | 206 ms | 0 |
| 10 | 50.1 (repeat 46.5) | 505 ms (repeat 599 ms) | 0 |
| 25 | 51.2 | 997 ms | 0 |

The workload was 80% status reads and 20% full graph reads. The larger graph contains 1,261 files and 1,878 edges. A separate anonymous graph-only workload at 10 virtual users achieved 10.5 requests/sec with large-graph p95 of 2.14 seconds. Across five measured runs, all 4,168 requests succeeded. These are local benchmark results.

[Full measurements and test conditions](docs/PERFORMANCE.md) · [Reproduce the benchmark](scripts/load-test/README.md)
