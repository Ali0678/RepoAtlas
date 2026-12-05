import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.schemas.analysis import AnalysisProgressEvent
from app.services.analyses import get_analysis

logger = logging.getLogger(__name__)

TERMINAL_STATUSES = frozenset({"complete", "failed"})
PROGRESS_REFRESH_SECONDS = 10.0

STAGE_PROGRESS: dict[str, tuple[int | None, str]] = {
    "queued": (0, "Waiting for a worker."),
    "cloning": (20, "Fetching the pinned commit."),
    "scanning": (40, "Scanning the repository files."),
    "scanned": (50, "Repository files scanned."),
    "parsing": (60, "Reading source files."),
    "parsed": (75, "Source files parsed."),
    "linking": (85, "Building the dependency graph."),
    "complete": (100, "Analysis complete."),
    "failed": (None, "Analysis failed."),
}


def progress_channel(analysis_id: UUID) -> str:
    return f"repoatlas:analysis:{analysis_id}:progress"


def build_progress_event(
    analysis_id: UUID, status: str, stage: str, error: str | None = None
) -> AnalysisProgressEvent:
    percent, message = STAGE_PROGRESS.get(stage, (None, "Processing repository."))
    if status == "failed" and error:
        message = error
    return AnalysisProgressEvent(
        analysis_id=analysis_id,
        status=status,
        stage=stage,
        percent=percent,
        message=message,
    )


async def publish_analysis_progress(redis: Redis, event: AnalysisProgressEvent) -> None:
    try:
        async with asyncio.timeout(1):
            await redis.publish(progress_channel(event.analysis_id), event.model_dump_json())
    except RedisError, TimeoutError:
        logger.warning("Could not publish progress for analysis %s", event.analysis_id)


async def read_analysis_progress(
    sessions: async_sessionmaker[AsyncSession], analysis_id: UUID
) -> AnalysisProgressEvent | None:
    async with sessions() as session:
        analysis = await get_analysis(session, analysis_id)
        if analysis is None:
            return None
        return build_progress_event(analysis_id, analysis.status, analysis.stage, analysis.error)


@asynccontextmanager
async def subscribe_to_progress(redis: Redis, analysis_id: UUID) -> AsyncIterator[PubSub | None]:
    subscription = redis.pubsub()
    async with subscription:
        try:
            async with asyncio.timeout(2):
                await subscription.subscribe(progress_channel(analysis_id))
                confirmation = await subscription.get_message(timeout=None)
                if confirmation is None or confirmation["type"] != "subscribe":
                    raise RedisError("Progress subscription was not confirmed")
        except RedisError, TimeoutError:
            logger.warning("Could not subscribe to progress for analysis %s", analysis_id)
        else:
            yield subscription
            return
    yield None


async def stream_analysis_progress(
    sessions: async_sessionmaker[AsyncSession],
    initial: AnalysisProgressEvent,
    subscription: PubSub | None,
) -> AsyncIterator[AnalysisProgressEvent]:
    if initial.status in TERMINAL_STATUSES:
        yield initial
        return

    analysis_id = initial.analysis_id
    # Refresh after subscribing so a change during setup cannot be missed.
    event = await read_analysis_progress(sessions, analysis_id)
    previous = None
    while event is not None:
        if event != previous:
            yield event
            if event.status in TERMINAL_STATUSES:
                return
            previous = event

        if subscription is None:
            await asyncio.sleep(PROGRESS_REFRESH_SECONDS)
        else:
            try:
                await subscription.get_message(
                    ignore_subscribe_messages=True, timeout=PROGRESS_REFRESH_SECONDS
                )
            except RedisError, TimeoutError:
                logger.warning("Lost progress subscription for analysis %s", analysis_id)
                await subscription.aclose()  # type: ignore[no-untyped-call]
                subscription = None
        event = await read_analysis_progress(sessions, analysis_id)
