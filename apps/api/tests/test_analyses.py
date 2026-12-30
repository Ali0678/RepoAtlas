import asyncio
import os
from functools import partial
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from redis.exceptions import ConnectionError
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.v1 import analyses as routes
from app.api.v1.auth import CurrentUser, get_current_user
from app.db.models import Analysis, Repo, User
from app.db.session import create_database_engine
from app.services import github_repos
from app.services.analyses import ActiveAnalysisLimitReached, create_or_get_analysis
from app.services.github_repos import GitHubRepoError, ResolvedRepository
from app.services.rate_limits import SubmissionRateExceeded

ANALYSES_PATH = "/api/v1/analyses"
PUBLIC_URL = "https://github.com/pallets/flask"
API_ORIGIN = "http://localhost:8000"
TRUSTED_ORIGIN = {"Origin": API_ORIGIN}
COMMIT_SHA = "a" * 40


@pytest.mark.parametrize(
    "repo_url",
    [
        "http://github.com/pallets/flask",
        "https://localhost/pallets/flask",
        "https://example.org/pallets/flask",
        "https://github.com/pallets/flask/tree/main",
        "https://github.com/pallets/flask?tab=readme",
    ],
)
async def test_invalid_url_is_rejected_before_github_call(
    monkeypatch: pytest.MonkeyPatch, repo_url: str
) -> None:
    read_response = AsyncMock()
    monkeypatch.setattr(github_repos, "read_response", read_response)

    with pytest.raises(GitHubRepoError) as error:
        await github_repos.resolve_repository(repo_url)

    assert error.value.status_code == 422
    read_response.assert_not_awaited()


async def test_default_branch_resolution_uses_github_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []

    def github(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(
                200,
                json={"full_name": "Pallets/Flask", "private": False, "default_branch": "dev/main"},
            )
        return httpx.Response(200, text=COMMIT_SHA)

    client_factory = partial(httpx.AsyncClient, transport=httpx.MockTransport(github))
    monkeypatch.setattr(httpx, "AsyncClient", client_factory)

    repository = await github_repos.resolve_repository("https://github.com/Pallets/Flask.git/")

    assert repository == ResolvedRepository("pallets", "flask", COMMIT_SHA, "dev/main")
    assert [request.url.host for request in requests] == ["api.github.com", "api.github.com"]
    assert requests[0].url.path == "/repos/pallets/flask"
    assert requests[1].url.raw_path == b"/repos/pallets/flask/commits/heads%2Fdev%2Fmain"
    assert requests[1].headers["Accept"] == "application/vnd.github.sha"


def browser(application: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application),
        base_url=API_ORIGIN,
    )


async def test_submit_requires_origin_and_session(application: FastAPI) -> None:
    async with browser(application) as client:
        denied_origin = await client.post(ANALYSES_PATH, json={"repo_url": PUBLIC_URL})
        signed_out = await client.post(
            ANALYSES_PATH, json={"repo_url": PUBLIC_URL}, headers=TRUSTED_ORIGIN
        )

    assert denied_origin.status_code == 403
    assert signed_out.status_code == 401


@pytest.fixture
def queued_analysis(application: FastAPI, monkeypatch: pytest.MonkeyPatch) -> Analysis:
    user = CurrentUser(id=uuid4(), github_id=1, login="example", avatar_url=None)
    analysis = Analysis(
        id=uuid4(), repo_id=uuid4(), commit_sha=COMMIT_SHA, status="queued", stage="queued"
    )
    application.dependency_overrides[get_current_user] = lambda: user
    application.dependency_overrides[routes.analysis_session] = object
    application.state.redis_client = AsyncMock()
    monkeypatch.setattr(routes, "enforce_submission_rate", AsyncMock())
    monkeypatch.setattr(
        routes,
        "resolve_repository",
        AsyncMock(return_value=ResolvedRepository("pallets", "flask", COMMIT_SHA)),
    )
    monkeypatch.setattr(routes, "create_or_get_analysis", AsyncMock(return_value=analysis))
    monkeypatch.setattr(routes, "get_analysis", AsyncMock(return_value=analysis))
    return analysis


async def test_queue_failure_can_retry_with_same_job_id(
    application: FastAPI, queued_analysis: Analysis
) -> None:
    enqueue = application.state.redis_client.enqueue_job
    enqueue.side_effect = [ConnectionError(), None]
    async with browser(application) as client:
        failed, retried = [
            await client.post(ANALYSES_PATH, json={"repo_url": PUBLIC_URL}, headers=TRUSTED_ORIGIN)
            for _ in range(2)
        ]
        status = await client.get(f"{ANALYSES_PATH}/{queued_analysis.id}")

    assert failed.status_code == 503
    assert retried.status_code == 202
    assert retried.json()["analysis_id"] == str(queued_analysis.id)
    assert status.status_code == 200
    assert status.json() == retried.json()
    job_id = str(queued_analysis.id)
    assert enqueue.await_count == 2
    for call in enqueue.await_args_list:
        assert call.args == ("analyze_repository", job_id)
        assert call.kwargs == {"_job_id": job_id}


@pytest.mark.parametrize(
    ("failure", "status", "retry_after"),
    [(SubmissionRateExceeded(25), 429, "25"), (ConnectionError(), 503, None)],
)
async def test_rate_check_precedes_github_and_queueing(
    application: FastAPI,
    queued_analysis: Analysis,
    failure: Exception,
    status: int,
    retry_after: str | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    check = AsyncMock(side_effect=failure)
    resolve = AsyncMock()
    monkeypatch.setattr(routes, "enforce_submission_rate", check)
    monkeypatch.setattr(routes, "resolve_repository", resolve)
    async with browser(application) as client:
        response = await client.post(
            ANALYSES_PATH,
            json={"repo_url": PUBLIC_URL},
            headers={**TRUSTED_ORIGIN, "X-Forwarded-For": "192.0.2.1"},
        )

    assert response.status_code == status
    assert response.headers.get("Retry-After") == retry_after
    check.assert_awaited_once()
    assert check.await_args is not None and check.await_args.args[2] == "127.0.0.1"
    resolve.assert_not_awaited()
    application.state.redis_client.enqueue_job.assert_not_awaited()


async def test_active_limit_returns_conflict_with_admission(
    application: FastAPI, queued_analysis: Analysis, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        routes,
        "create_or_get_analysis",
        AsyncMock(side_effect=ActiveAnalysisLimitReached("Wait for an active analysis.")),
    )
    async with browser(application) as client:
        response = await client.post(
            ANALYSES_PATH, json={"repo_url": PUBLIC_URL}, headers=TRUSTED_ORIGIN
        )

    assert response.status_code == 429
    assert response.json()["detail"] == "Wait for an active analysis."
    application.state.redis_client.enqueue_job.assert_not_awaited()


@pytest.mark.parametrize(("stage", "suffix"), [("scanned", "parse"), ("parsed", "graph")])
async def test_legacy_analysis_enqueues_with_a_new_job_id(
    application: FastAPI, queued_analysis: Analysis, stage: str, suffix: str
) -> None:
    queued_analysis.status = "running"
    queued_analysis.stage = stage
    async with browser(application) as client:
        result = await client.post(
            ANALYSES_PATH, json={"repo_url": PUBLIC_URL}, headers=TRUSTED_ORIGIN
        )

    assert result.status_code == 202
    assert result.json()["analysis_id"] == str(queued_analysis.id)
    application.state.redis_client.enqueue_job.assert_awaited_once_with(
        "analyze_repository", str(queued_analysis.id), _job_id=f"{queued_analysis.id}:{suffix}"
    )


@pytest.mark.parametrize(
    ("status", "stage", "response_code"),
    [
        ("complete", "complete", 200),
        ("running", "parsing", 202),
    ],
)
async def test_existing_analysis_is_reused_without_enqueueing(
    application: FastAPI, queued_analysis: Analysis, status: str, stage: str, response_code: int
) -> None:
    queued_analysis.status = status
    queued_analysis.stage = stage
    queued_analysis.stats = {"total_chunks": 0}
    async with browser(application) as client:
        result = await client.post(
            ANALYSES_PATH, json={"repo_url": PUBLIC_URL}, headers=TRUSTED_ORIGIN
        )

    assert result.status_code == response_code
    assert result.json()["status"] == status
    application.state.redis_client.enqueue_job.assert_not_awaited()


async def test_postgres_reuses_concurrent_submissions() -> None:
    database_url = os.environ.get("REPOATLAS_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set REPOATLAS_TEST_DATABASE_URL to a migrated test database")

    engine = create_database_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    identifier = uuid4()
    owner = f"test-{identifier.hex}"
    user = User(id=identifier, github_id=identifier.int >> 65, login=owner)
    try:
        async with sessions.begin() as session:
            session.add(user)
        repository = ResolvedRepository(owner, "demo", COMMIT_SHA, "main")
        async with (
            sessions() as first_session,
            sessions() as second_session,
            asyncio.TaskGroup() as tasks,
        ):
            first_task = tasks.create_task(
                create_or_get_analysis(first_session, repository, user.id)
            )
            second_task = tasks.create_task(
                create_or_get_analysis(second_session, repository, user.id)
            )
        first, second = first_task.result(), second_task.result()
        assert first.id == second.id
        assert first.status == second.status == "queued"
        assert first.default_branch == second.default_branch == "main"
        async with sessions() as session:
            same_commit = await create_or_get_analysis(
                session, ResolvedRepository(owner, "demo", COMMIT_SHA, "trunk"), user.id
            )
            newer = await create_or_get_analysis(
                session, ResolvedRepository(owner, "demo", "b" * 40, "trunk"), user.id
            )
        assert same_commit.id == first.id and same_commit.default_branch == "main"
        assert newer.id != first.id
        assert newer.default_branch == "trunk"
        assert newer.repo_id == first.repo_id
    finally:
        try:
            async with sessions.begin() as session:
                await session.execute(delete(Repo).where(Repo.owner == owner, Repo.name == "demo"))
                await session.execute(delete(User).where(User.id == user.id))
        finally:
            await engine.dispose()


async def test_unindexed_graph_survives_queue_failure(
    application: FastAPI, queued_analysis: Analysis
) -> None:
    queued_analysis.status = queued_analysis.stage = "complete"
    queued_analysis.stats = {}
    enqueue = application.state.redis_client.enqueue_job
    enqueue.side_effect = ConnectionError()
    async with browser(application) as client:
        result = await client.post(
            ANALYSES_PATH, json={"repo_url": PUBLIC_URL}, headers=TRUSTED_ORIGIN
        )
    assert result.status_code == 200
    enqueue.assert_awaited_once_with(
        "index_repository", str(queued_analysis.id), _job_id=f"{queued_analysis.id}:index"
    )
