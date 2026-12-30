import asyncio
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from arq.connections import ArqRedis
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1.auth import AUTH_HEADERS, CurrentUser, get_current_user, require_trusted_origin
from app.db.models import Analysis
from app.schemas.analysis import (
    AnalysisProgressEvent,
    AnalysisStatusResponse,
    CreateAnalysisRequest,
)
from app.schemas.graph import FileDetail, RepoGraph
from app.services.analyses import (
    ActiveAnalysisLimitReached,
    AnalysisSubmitterMissing,
    create_or_get_analysis,
    get_analysis,
)
from app.services.analysis_graph import (
    GraphTooLargeError,
    check_analysis_graph_limits,
    read_analysis_graph,
    read_file_detail,
)
from app.services.analysis_progress import (
    TERMINAL_STATUSES,
    read_analysis_progress,
    stream_analysis_progress,
    subscribe_to_progress,
)
from app.services.github_repos import GitHubRepoError, resolve_repository
from app.services.indexing import enqueue_index
from app.services.rate_limits import SubmissionRateExceeded, enforce_submission_rate

router = APIRouter(prefix="/api/v1/analyses", tags=["analyses"])


async def analysis_session(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with session_factory() as session:
        yield session


@router.post(
    "",
    status_code=202,
    responses={
        200: {"model": AnalysisStatusResponse},
        429: {
            "description": "Submission rate or active analysis limit reached",
            "headers": {"Retry-After": {"schema": {"type": "integer"}}},
        },
    },
    dependencies=[Depends(require_trusted_origin)],
)
async def submit_analysis(
    body: CreateAnalysisRequest,
    request: Request,
    response: Response,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(analysis_session)],
) -> AnalysisStatusResponse:
    queue: ArqRedis = request.app.state.redis_client
    client_host = request.client.host if request.client is not None else None
    try:
        async with asyncio.timeout(2):
            await enforce_submission_rate(queue, user.id, client_host)
    except SubmissionRateExceeded as error:
        raise HTTPException(
            status_code=429,
            detail=str(error),
            headers={**AUTH_HEADERS, "Retry-After": str(error.retry_after)},
        ) from error
    except RedisError, TimeoutError:
        raise HTTPException(
            status_code=503,
            detail="Analysis submissions are temporarily unavailable.",
            headers=AUTH_HEADERS,
        ) from None

    try:
        repository = await resolve_repository(body.repo_url)
    except GitHubRepoError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error

    try:
        analysis = await create_or_get_analysis(session, repository, user.id)
    except ActiveAnalysisLimitReached as error:
        raise HTTPException(status_code=429, detail=str(error), headers=AUTH_HEADERS) from error
    except AnalysisSubmitterMissing:
        raise HTTPException(
            status_code=401, detail="Sign in required", headers=AUTH_HEADERS
        ) from None
    resume_job = None
    if analysis.status == "running":
        resume_job = {"scanned": "parse", "parsed": "graph"}.get(analysis.stage)
    if analysis.status == "queued" or resume_job is not None:
        analysis_id = str(analysis.id)
        # Older jobs may still have cached ARQ results under their original IDs.
        job_id = f"{analysis_id}:{resume_job}" if resume_job is not None else analysis_id
        try:
            async with asyncio.timeout(5):
                await queue.enqueue_job("analyze_repository", analysis_id, _job_id=job_id)
        except (RedisError, TimeoutError) as error:
            raise HTTPException(
                status_code=503, detail="Analysis queue is unavailable. Try again."
            ) from error
    elif analysis.status in {"complete", "failed"}:
        response.status_code = 200
        if analysis.status == "complete" and "total_chunks" not in analysis.stats:
            await enqueue_index(queue, analysis.id)

    return AnalysisStatusResponse.model_validate(analysis)


@router.get("/{analysis_id}", dependencies=[Depends(get_current_user)])
async def get_analysis_status(
    analysis_id: UUID,
    session: Annotated[AsyncSession, Depends(analysis_session)],
) -> AnalysisStatusResponse:
    analysis = await get_analysis(session, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return AnalysisStatusResponse.model_validate(analysis)


async def analysis_progress_feed(
    request: Request, analysis_id: UUID
) -> AsyncIterator[AsyncIterator[AnalysisProgressEvent]]:
    sessions: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    initial = await read_analysis_progress(sessions, analysis_id)
    if initial is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    if initial.status in TERMINAL_STATUSES:
        yield stream_analysis_progress(sessions, initial, None)
        return

    redis: ArqRedis = request.app.state.redis_client
    async with subscribe_to_progress(redis, analysis_id) as subscription:
        yield stream_analysis_progress(sessions, initial, subscription)


@router.get(
    "/{analysis_id}/events",
    response_class=EventSourceResponse,
    dependencies=[Depends(get_current_user)],
)
async def get_analysis_events(
    events: Annotated[AsyncIterator[AnalysisProgressEvent], Depends(analysis_progress_feed)],
) -> AsyncIterator[ServerSentEvent]:
    async for event in events:
        yield ServerSentEvent(event="progress", data=event)


async def completed_analysis(
    analysis_id: UUID,
    session: Annotated[AsyncSession, Depends(analysis_session)],
) -> Analysis:
    analysis = await get_analysis(session, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    if analysis.status != "complete":
        raise HTTPException(status_code=409, detail=f"Analysis is {analysis.status}.")
    return analysis


@router.get(
    "/{analysis_id}/graph",
    response_model=RepoGraph,
    responses={304: {"description": "Graph unchanged"}},
    dependencies=[Depends(get_current_user)],
)
async def get_analysis_graph(
    request: Request,
    response: Response,
    analysis: Annotated[Analysis, Depends(completed_analysis)],
    session: Annotated[AsyncSession, Depends(analysis_session)],
) -> RepoGraph | Response:
    # Bump the version when a change affects the serialized graph representation.
    tag = f'"graph-v1-{analysis.id}-{analysis.commit_sha}"'
    headers = {**AUTH_HEADERS, "Cache-Control": "private, no-cache", "ETag": f"W/{tag}"}
    requested_tags = {
        candidate.strip().removeprefix("W/")
        for value in request.headers.getlist("if-none-match")
        for candidate in value.split(",")
    }
    try:
        if tag in requested_tags or "*" in requested_tags:
            await check_analysis_graph_limits(session, analysis.id)
            return Response(status_code=304, headers=headers)
        graph = await read_analysis_graph(session, analysis)
    except GraphTooLargeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    response.headers.update(headers)
    return graph


@router.get("/{analysis_id}/files/{file_id}", dependencies=[Depends(get_current_user)])
async def get_analysis_file(
    file_id: UUID,
    analysis: Annotated[Analysis, Depends(completed_analysis)],
    session: Annotated[AsyncSession, Depends(analysis_session)],
) -> FileDetail:
    try:
        file = await read_file_detail(session, analysis.id, file_id)
    except GraphTooLargeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if file is None:
        raise HTTPException(status_code=404, detail="File not found in this analysis")
    return file
