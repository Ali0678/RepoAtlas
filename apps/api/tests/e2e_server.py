"""Loopback-only test server using real app routes, Redis, PostgreSQL and Git.

Only external GitHub responses and transport are replaced by deterministic fixtures.
"""

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast
from uuid import UUID

import httpx
import pytest
import uvicorn
from arq.connections import ArqRedis
from arq.worker import Worker, func
from fastapi import FastAPI
from pydantic import AnyHttpUrl, PostgresDsn, RedisDsn, SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.models import Analysis, Repo
from app.release import release_app
from app.services import gallery, github_oauth, github_repos, repository_clone
from app.services.analysis_progress import progress_channel
from app.services.gallery import GalleryRepository, gallery_analyses, seed_gallery
from app.workers.main import analyze_repository

ORIGIN = "http://127.0.0.1:8015"
SOURCE = "https://github.com/repoatlas-fixture/workspace"
EXAMPLE = "https://github.com/repoatlas-fixture/gallery"
ROOT = Path(__file__).resolve().parents[2]


def fixture_settings() -> Settings:
    database = PostgresDsn(os.environ["E2E_DATABASE_URL"])
    redis = RedisDsn(os.environ["E2E_REDIS_URL"])
    if (
        database.scheme != "postgresql+asyncpg"
        or database.path != "/repoatlas_e2e"
        or len(database.hosts()) != 1
        or database.hosts()[0]["host"] != "127.0.0.1"
        or redis.host != "127.0.0.1"
        or redis.path != "/0"
    ):
        raise ValueError("E2E tests require dedicated loopback PostgreSQL and Redis services")
    return Settings(
        _env_file=None,
        database_url=database,
        redis_url=redis,
        web_origin=AnyHttpUrl(ORIGIN),
        api_origin=AnyHttpUrl(ORIGIN),
        github_client_id="fixture",
        github_client_secret=SecretStr("fixture"),
        gallery_seed=False,
    )


def create_fixture(directory: Path) -> str:
    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-c", f"core.hooksPath={os.devnull}", *args],
            cwd=directory,
            env=repository_clone.GIT_ENVIRONMENT,
            text=True,
            timeout=10,
        ).strip()

    git("init", "--quiet", "--template=", "--object-format=sha1", "-b", "main")
    git("config", "user.name", "RepoAtlas fixture")
    git("config", "user.email", "fixture@example.invalid")
    files = {
        "backend/pyproject.toml": '[project]\nname = "fixture"\n',
        "backend/app/config.py": "def settings():\n    return 1\n",
        "backend/app/service.py": "from app.config import settings\n",
        "backend/app/main.py": "from app import service\n",
        "frontend/tsconfig.json": '{"compilerOptions":{"paths":{"@/*":["src/*"]}}}',
        "frontend/src/button.ts": "export const button = 1;\n",
        "frontend/src/view.ts": 'import { button } from "@/button";\n',
    }
    for path, content in files.items():
        target = directory / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    git("add", ".")
    git("commit", "--quiet", "-m", "Pinned fixture")
    pinned = git("rev-parse", "HEAD")
    (directory / "later.py").write_text("NEW = True\n")
    git("add", "later.py")
    git("commit", "--quiet", "-m", "Move branch")
    return pinned


def configure_github(directory: Path, sha: str, patch: pytest.MonkeyPatch) -> None:
    # The production Git reader still fetches and verifies the pinned object.
    repository_clone.GIT_ENVIRONMENT.update(
        GIT_ALLOW_PROTOCOL="file",
        GIT_CONFIG_COUNT="2",
        GIT_CONFIG_KEY_0=f"url.{directory.as_uri()}.insteadOf",
        GIT_CONFIG_VALUE_0=f"{SOURCE}.git",
        GIT_CONFIG_KEY_1=f"url.{directory.as_uri()}.insteadOf",
        GIT_CONFIG_VALUE_1=f"{EXAMPLE}.git",
    )

    async def fixture_response(
        client: httpx.AsyncClient,
        method: str,
        url: str,
        *,
        data: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> bytes:
        del client
        prefix = "https://api.github.com/repos/repoatlas-fixture/workspace"
        if method == "GET" and url == prefix:
            return (
                b'{"full_name":"repoatlas-fixture/workspace",'
                b'"private":false,"default_branch":"main"}'
            )
        if method == "GET" and url == f"{prefix}/commits/heads%2Fmain":
            return sha.encode("ascii")
        if method == "POST" and url == github_oauth.TOKEN_URL:
            assert data is not None and data["code"] == "fixture-code"
            assert data["client_id"] == "fixture" and len(data["code_verifier"]) == 43
            return b'{"access_token":"fixture-token"}'
        if method == "GET" and url == github_oauth.PROFILE_URL:
            assert headers == {"Authorization": "Bearer fixture-token"}
            return b'{"id":123456,"login":"fixture"}'
        request = httpx.Request(method, url)
        raise httpx.HTTPStatusError(
            "Unknown fixture URL", request=request, response=httpx.Response(404, request=request)
        )

    patch.setattr(github_oauth, "read_response", fixture_response)
    patch.setattr(github_repos, "read_response", fixture_response)
    patch.setattr(
        gallery,
        "GALLERY",
        (
            GalleryRepository(
                "repoatlas-fixture",
                "gallery",
                sha,
                "main",
                "Python / TypeScript",
                "Prepared fixture.",
            ),
        ),
    )


def test_app(settings: Settings) -> FastAPI:
    application = release_app(ROOT / "web" / "out", settings)
    lifespan = application.router.lifespan_context

    @asynccontextmanager
    async def test_lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with lifespan(app):
            sessions: async_sessionmaker[AsyncSession] = app.state.session_factory
            queue: ArqRedis = app.state.redis_client
            async with sessions() as session:
                if await session.scalar(select(Repo.id).limit(1)) is not None:
                    raise RuntimeError("E2E database must be empty")
            if await queue.dbsize() != 0:
                raise RuntimeError("E2E Redis must be empty")

            async def observed_analysis(ctx: dict[str, object], analysis_id: str) -> None:
                async with sessions() as session:
                    analysis = await session.get_one(Analysis, UUID(analysis_id))
                if analysis.created_by is not None:
                    # Wait for the browser to subscribe to SSE before starting the fast fixture.
                    redis = cast(ArqRedis, ctx["redis"])
                    async with asyncio.timeout(20):
                        while not (await redis.pubsub_numsub(progress_channel(analysis.id)))[0][1]:
                            await asyncio.sleep(0.05)
                await analyze_repository(ctx, analysis_id)

            await seed_gallery(sessions, queue)
            worker = Worker(
                functions=[func(observed_analysis, name="analyze_repository")],
                redis_pool=ArqRedis.from_url(str(settings.redis_url)),
                ctx={"session_factory": sessions},
                max_jobs=1,
                handle_signals=False,
            )
            running = asyncio.create_task(worker.async_run())
            try:
                async with asyncio.timeout(30):
                    while True:
                        async with sessions() as session:
                            if await gallery_analyses(session):
                                break
                        if running.done():
                            running.result()
                            raise RuntimeError("E2E worker stopped during initialization")
                        await asyncio.sleep(0.1)
                yield
            finally:
                running.cancel()
                with suppress(asyncio.CancelledError):
                    await running
                await worker.close()

    application.router.lifespan_context = test_lifespan
    return application


if __name__ == "__main__":
    settings = fixture_settings()
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        env={**os.environ, "DATABASE_URL": str(settings.database_url)},
        check=True,
        timeout=60,
    )
    with TemporaryDirectory(prefix="repoatlas-e2e-") as path, pytest.MonkeyPatch.context() as patch:
        directory = Path(path)
        configure_github(directory, create_fixture(directory), patch)
        uvicorn.run(test_app(settings), host="127.0.0.1", port=8015, access_log=False)
