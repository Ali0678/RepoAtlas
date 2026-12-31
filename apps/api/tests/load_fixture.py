"""Prepare real pinned gallery snapshots and a synthetic local session for k6."""

import argparse
import asyncio
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

import uvicorn
from arq.connections import ArqRedis
from arq.worker import Worker
from pydantic import AnyHttpUrl, PostgresDsn, RedisDsn
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.v1.auth import save_github_user, session_key
from app.core.config import Settings
from app.core.connections import connected_services
from app.db.models import Repo
from app.release import release_app
from app.services.analysis_graph import read_analysis_graph
from app.services.gallery import gallery_analyses, seed_gallery
from app.services.github_oauth import GitHubProfile
from app.workers.main import analyze_repository

ORIGIN = "http://127.0.0.1:8016"
ROOT = Path(__file__).resolve().parents[2]


def fixture_settings() -> Settings:
    database = PostgresDsn(os.environ["LOAD_TEST_DATABASE_URL"])
    redis = RedisDsn(os.environ["LOAD_TEST_REDIS_URL"])
    if (
        database.scheme != "postgresql+asyncpg"
        or database.path != "/repoatlas_loadtest"
        or len(database.hosts()) != 1
        or database.hosts()[0]["host"] != "127.0.0.1"
        or redis.host != "127.0.0.1"
        or redis.path != "/0"
    ):
        raise ValueError("Use dedicated local load test services")
    return Settings(
        _env_file=None,
        database_url=database,
        redis_url=redis,
        web_origin=AnyHttpUrl(ORIGIN),
        api_origin=AnyHttpUrl(ORIGIN),
        gallery_seed=False,
        worker_concurrency=1,
    )


async def prepare(settings: Settings, output: Path) -> None:
    if output.exists():
        raise FileExistsError(output)

    async with connected_services(settings) as (engine, queue):
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as session:
            if await session.scalar(select(Repo.id).limit(1)) is not None:
                raise RuntimeError("Start with a fresh load-test database")
        if await queue.dbsize() != 0:
            raise RuntimeError("Start with a fresh load-test Redis instance")

        await seed_gallery(sessions, queue)
        worker = Worker(
            functions=[analyze_repository],
            redis_pool=ArqRedis.from_url(str(settings.redis_url)),
            ctx={"session_factory": sessions},
            max_jobs=1,
            burst=True,
            handle_signals=False,
            job_timeout=315,
        )
        try:
            await worker.async_run()
            if worker.jobs_failed:
                raise RuntimeError(f"{worker.jobs_failed} gallery jobs failed")
        finally:
            await worker.close()

        snapshots = {}
        async with sessions() as session:
            analyses = await gallery_analyses(session)
            labels = {"pallets/flask": "small", "fastapi/fastapi": "large"}
            for (owner, name, sha), analysis in analyses.items():
                key = f"{owner}/{name}"
                if key not in labels:
                    continue
                graph = await read_analysis_graph(session, analysis)
                snapshots[labels[key]] = {
                    "repo": key,
                    "commit": sha,
                    "analysis_id": str(analysis.id),
                    "files": len(graph.nodes),
                    "edges": len(graph.edges),
                    "symbols": graph.stats.total_symbols,
                }

        if set(snapshots) != {"small", "large"}:
            raise RuntimeError("Both benchmark graphs must be complete")

        user_id = await save_github_user(
            sessions, GitHubProfile(id=999_999, login="local-benchmark")
        )
        token = secrets.token_urlsafe(32)
        if not await queue.set(session_key(token), str(user_id), ex=3600, nx=True):
            raise RuntimeError("Could not create the benchmark session")
        config = {"origin": ORIGIN, "session": token, "snapshots": snapshots}
        descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as file:
            json.dump(config, file)
        print(json.dumps(snapshots, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    seed = subparsers.add_parser("seed")
    seed.add_argument("output", type=Path)
    subparsers.add_parser("serve")
    args = parser.parse_args()
    settings = fixture_settings()
    if args.command == "seed":
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            env={**os.environ, "DATABASE_URL": str(settings.database_url)},
            check=True,
            timeout=60,
        )
        asyncio.run(prepare(settings, args.output))
    else:
        app = release_app(ROOT / "web" / "out", settings)
        uvicorn.run(app, host="127.0.0.1", port=8016, access_log=False)


if __name__ == "__main__":
    main()
