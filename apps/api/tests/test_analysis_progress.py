import asyncio
import os
import secrets
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import httpx
import pytest
import uvicorn
from pydantic import PostgresDsn, RedisDsn
from redis.asyncio import Redis
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.v1.auth import SESSION_COOKIE, session_key
from app.core.config import Settings
from app.db.models import Analysis, Repo, User
from app.db.session import create_database_engine
from app.main import create_app
from app.schemas.analysis import AnalysisProgressEvent
from app.services.analysis_progress import (
    build_progress_event,
    progress_channel,
    publish_analysis_progress,
)


@asynccontextmanager
async def live_client(settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings), log_level="warning", timeout_graceful_shutdown=3)
    )
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    if task.done():
                        task.result()
                        pytest.fail("The API stopped before it could accept requests")
                    await asyncio.sleep(0.02)
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=15
            ) as client:
                yield client
        finally:
            server.should_exit = True
            await task


async def read_progress_event(lines: AsyncIterator[str]) -> AnalysisProgressEvent:
    async for line in lines:
        if line == "event: progress":
            data = await anext(lines)
            assert data.startswith("data: ")
            assert await anext(lines) == ""
            return AnalysisProgressEvent.model_validate_json(data.removeprefix("data: "))
    pytest.fail("The stream closed before the expected event")


async def wait_for_subscribers(redis: Redis, analysis_id: UUID, count: int) -> None:
    async with asyncio.timeout(3):
        while True:
            subscribers = await redis.pubsub_numsub(progress_channel(analysis_id))
            if subscribers[0][1] == count:
                return
            await asyncio.sleep(0.02)


async def test_progress_stream_over_http() -> None:
    database_url = os.environ.get("REPOATLAS_TEST_DATABASE_URL")
    redis_url = os.environ.get("REPOATLAS_TEST_REDIS_URL")
    if not database_url or not redis_url:
        pytest.skip("Set the RepoAtlas test database and Redis URLs to run this integration test")

    settings = Settings(database_url=PostgresDsn(database_url), redis_url=RedisDsn(redis_url))
    engine = create_database_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    identifier = uuid4()
    owner = f"test-{identifier.hex}"
    user = User(id=identifier, github_id=identifier.int >> 65, login=owner)
    repo = Repo(id=uuid4(), owner=owner, name="fixture", url=f"https://github.com/{owner}/fixture")
    active = Analysis(repo_id=repo.id, commit_sha="1" * 40, status="running", stage="scanning")
    failed = Analysis(
        repo_id=repo.id,
        commit_sha="2" * 40,
        status="failed",
        stage="failed",
        error="Fixture fetch failed",
    )
    token = secrets.token_urlsafe(32)
    try:
        async with sessions.begin() as session:
            session.add_all([user, repo])
            await session.flush()
            session.add_all([active, failed])

        async with Redis.from_url(redis_url) as redis, live_client(settings) as client:
            path = f"/api/v1/analyses/{active.id}/events"
            response = await client.get(path)
            assert response.status_code == 401
            await redis.set(session_key(token), str(user.id), ex=60)
            client.cookies.set(SESSION_COOKIE, token)

            missing = await client.get(f"/api/v1/analyses/{uuid4()}/events")
            assert missing.status_code == 404

            async with client.stream("GET", path) as response:
                assert response.status_code == 200
                assert response.headers["content-type"].startswith("text/event-stream")
                assert (await read_progress_event(response.aiter_lines())).stage == "scanning"
                await wait_for_subscribers(redis, active.id, 1)
            await wait_for_subscribers(redis, active.id, 0)

            async with sessions.begin() as session:
                analysis = await session.get_one(Analysis, active.id)
                analysis.stage = "parsing"

            async with client.stream("GET", path) as response:
                lines = response.aiter_lines()
                assert (await read_progress_event(lines)).stage == "parsing"
                async with sessions.begin() as session:
                    analysis = await session.get_one(Analysis, active.id)
                    analysis.stage = "linking"
                await publish_analysis_progress(
                    redis, build_progress_event(active.id, "running", "linking")
                )
                async with asyncio.timeout(3):
                    assert (await read_progress_event(lines)).stage == "linking"

                # Leave Redis quiet to exercise recovery from a missed notification.
                async with sessions.begin() as session:
                    analysis = await session.get_one(Analysis, active.id)
                    analysis.status = analysis.stage = "complete"
                assert (await read_progress_event(lines)).status == "complete"
                assert [line async for line in lines] == []
            await wait_for_subscribers(redis, active.id, 0)

            async with client.stream("GET", f"/api/v1/analyses/{failed.id}/events") as response:
                lines = response.aiter_lines()
                error = await read_progress_event(lines)
                assert (error.status, error.percent, error.message) == (
                    "failed",
                    None,
                    "Fixture fetch failed",
                )
                assert [line async for line in lines] == []
            await wait_for_subscribers(redis, failed.id, 0)
            await redis.delete(session_key(token))
    finally:
        try:
            async with sessions.begin() as session:
                await session.execute(delete(Repo).where(Repo.id == repo.id))
                await session.execute(delete(User).where(User.id == user.id))
        finally:
            await engine.dispose()
