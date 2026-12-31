# RepoAtlas portfolio notes

[Live gallery](https://repoatlas-production-147429ef.up.railway.app/#field-notes) · [Source code](https://github.com/Ali0678/RepoAtlas) · [60-second demo](artifacts/repoatlas-demo.mp4)

## Resume bullet options

- Built and deployed a full-stack GitHub repository explorer using Next.js, FastAPI, PostgreSQL and Redis, with Tree-sitter ingestion, commit-pinned analysis and interactive WebGL dependency maps.
- Implemented idempotent background analysis with ARQ, GitHub OAuth, SSE progress and static import resolution across Python and TypeScript/JavaScript. Published six anonymous gallery snapshots, including FastAPI with 1,261 files and 1,878 dependency edges.
- Benchmarked 25 concurrent virtual users with k6, reaching 51.2 mixed requests/sec and 997 ms p95 for the 1,261-file graph with zero request failures in that local run.
- Added 161 backend tests, 64 frontend unit tests and five Chromium browser scenarios covering authentication, ingestion, pinned commits, progress, idempotency and graph exploration in GitHub Actions.

Choose the bullets that fit the role and space available. The benchmark conditions and repeat results are documented in [PERFORMANCE.md](PERFORMANCE.md).

## Demo outline

The first section records the deployed public gallery. The final submission section uses a disposable local release with a synthetic signed-in session and real public GitHub ingestion. This keeps the demo repeatable and avoids additional production work. The video is edited for viewing length. The local submission analyzed `pallets/click` into 145 files and 215 edges. The video is H.264 MP4, 1600×900, exactly 60 seconds, with captions and no audio.

| Time | Feature |
|---|---|
| 0–6 s | Landing page |
| 6–12 s | Public gallery |
| 12–22 s | Real dependency graph |
| 22–28 s | Complexity heatmap |
| 28–38 s | Search and source details |
| 38–46 s | Impact analysis and traversal depth |
| 46–60 s | Local repository submission, worker progress and completed map |

## Interview prompts

- Why do we pin a commit SHA before enqueuing work?
- Why run repository parsing and graph layout in workers?
- How do PostgreSQL constraints and ARQ job IDs enforce idempotency?
- How does Redis Pub/Sub support live progress, and what happens if an event is missed?
- How does reverse BFS identify the files that might be affected by a change?
- Why does throughput plateau when concurrent users increase? Discuss the graph-heavy benchmark and the difference between local measurements and hosted latency.

## Demo recording workflow

The source is in [record-portfolio-demo.mjs](../apps/web/scripts/record-portfolio-demo.mjs) and [render-portfolio-demo.mjs](../apps/web/scripts/render-portfolio-demo.mjs). The recorder uses a new anonymous browser context for the deployed gallery and a separate context for the local submission. FFmpeg assembles captioned scenes with fixed durations.

Use a fresh disposable local Compose stack and the local frontend on port 3000, with a public repository that is not already analyzed in that local database. To reproduce, install Chromium via `pnpm exec playwright install chromium` in `apps/web` and make FFmpeg and FFprobe available. Prepare a private temporary directory with `session.json` containing the local origin and an opaque synthetic Redis session. The helper below creates the test session inside the local API container; it must only be used on the disposable demo stack.

```bash
export DEMO_WORK_DIR="$(mktemp -d -t repoatlas-demo.XXXXXX)"
docker compose exec -T api python - <<'PY' > "$DEMO_WORK_DIR/session.json"
import asyncio
import json
import secrets
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.api.v1.auth import save_github_user, session_key
from app.core.config import Settings
from app.core.connections import connected_services
from app.services.github_oauth import GitHubProfile

async def create_demo_session():
    settings = Settings()
    if str(settings.api_origin).rstrip("/") != "http://localhost:8000":
        raise ValueError("Use the local demo stack")
    async with connected_services(settings) as (engine, redis):
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        user = await save_github_user(sessions, GitHubProfile(id=999999, login="local-demo"))
        token = secrets.token_urlsafe(32)
        assert await redis.set(session_key(token), str(user), ex=1800, nx=True)
        print(json.dumps({"origin": "http://localhost:3000", "session": token}))

asyncio.run(create_demo_session())
PY
chmod 600 "$DEMO_WORK_DIR/session.json"
cd apps/web
node scripts/record-portfolio-demo.mjs
```

If the default Click snapshot is already analyzed locally, choose another unanalyzed, supported public repository using `DEMO_REPOSITORY`. Raw captures and the temporary session stay outside the repository. To re-edit the same recordings, run `node scripts/render-portfolio-demo.mjs` with the same `DEMO_WORK_DIR`.
