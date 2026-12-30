import asyncio
import logging
from collections import defaultdict
from contextlib import aclosing
from typing import cast
from uuid import UUID

import httpx
from arq.connections import ArqRedis
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.models import Analysis, Chunk, File, Repo, Symbol
from app.services.chunking import SourceChunk, chunk_source
from app.services.embeddings import BATCH_SIZE, embed_chunks
from app.services.parsing.types import ParsedSymbol, SymbolKind
from app.services.repository_blobs import read_repository_blobs
from app.services.repository_clone import clone_repository
from app.services.repository_scan import scan_repository

logger = logging.getLogger(__name__)
type Pending = tuple[UUID, int, SourceChunk]


async def enqueue_index(queue: ArqRedis, analysis_id: UUID) -> None:
    try:
        async with asyncio.timeout(5):
            await queue.enqueue_job(
                "index_repository", str(analysis_id), _job_id=f"{analysis_id}:index"
            )
    except RedisError, TimeoutError:
        # A later submission can repair a missed enqueue without losing the graph.
        logger.warning("Index queue unavailable for analysis %s", analysis_id)


async def _save_batch(
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
    settings: Settings,
    analysis_id: UUID,
    batch: list[Pending],
) -> None:
    chunks = (chunk for _, _, chunk in batch)
    pairs = [pair async for pair in embed_chunks(client, settings, chunks)]
    rows = [
        dict(
            analysis_id=analysis_id,
            file_id=file_id,
            ordinal=ordinal,
            start_line=chunk.start_line,
            end_line=chunk.end_line,
            content=chunk.content,
            embedding=vector,
        )
        for (file_id, ordinal, _), (chunk, vector) in zip(batch, pairs, strict=True)
    ]
    # Release database connections between batches while waiting for inference.
    async with sessions.begin() as session:
        await session.execute(
            insert(Chunk).on_conflict_do_nothing(constraint="uq_chunks_position"), rows
        )


async def build_index(
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
    settings: Settings,
    analysis_id: UUID,
) -> None:
    async with sessions() as session:
        analysis = await session.get(Analysis, analysis_id)
        if not analysis or analysis.status != "complete" or "total_chunks" in analysis.stats:
            return
        repo = await session.get_one(Repo, analysis.repo_id)
        files = await session.scalars(select(File).where(File.analysis_id == analysis_id))
        ids = {file.path: file.id for file in files}
        symbols: dict[UUID, list[ParsedSymbol]] = defaultdict(list)
        query = select(Symbol).join(File).where(File.analysis_id == analysis_id)
        for symbol in await session.scalars(query):
            symbols[symbol.file_id].append(
                ParsedSymbol(
                    symbol.name, cast(SymbolKind, symbol.kind), symbol.start_line, symbol.end_line
                )
            )
        # Batches commit in file order, so saved ordinals form a contiguous prefix.
        saved = await session.execute(
            select(Chunk.file_id, func.count())
            .where(Chunk.analysis_id == analysis_id)
            .group_by(Chunk.file_id)
        )
        counts = {file_id: count for file_id, count in saved}

    batch: list[Pending] = []
    total = 0
    async with clone_repository(repo.url, analysis.commit_sha) as directory:
        inventory = await scan_repository(directory)
        if {file.path for file in inventory} != ids.keys():
            raise ValueError("Snapshot inventory mismatch")
        async with aclosing(read_repository_blobs(directory, inventory)) as blobs:
            async for file, source in blobs:
                file_id = ids[file.path]
                chunks = chunk_source(source, file.language, symbols[file_id])
                for ordinal, chunk in enumerate(chunks):
                    total += 1
                    if ordinal < counts.get(file_id, 0):
                        continue
                    batch.append((file_id, ordinal, chunk))
                    if len(batch) == BATCH_SIZE:
                        await _save_batch(sessions, client, settings, analysis_id, batch)
                        batch.clear()
    if batch:
        await _save_batch(sessions, client, settings, analysis_id, batch)

    async with sessions.begin() as session:
        current = await session.get_one(Analysis, analysis_id, with_for_update=True)
        stored = await session.scalar(
            select(func.count()).select_from(Chunk).where(Chunk.analysis_id == analysis_id)
        )
        if stored != total:
            raise ValueError("Incomplete chunk index")
        current.stats = {**current.stats, "total_chunks": total}
