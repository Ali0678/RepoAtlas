import asyncio
from contextlib import aclosing
from datetime import UTC, datetime
from itertools import batched
from pathlib import Path
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy import delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.limits import ANALYSIS_TIMEOUT_SECONDS
from app.db.models import Analysis, Edge, File, Repo, Symbol
from app.services.analysis_progress import build_progress_event, publish_analysis_progress
from app.services.graph.builder import DependencyGraph, GraphFile, build_dependency_graph
from app.services.graph.project_config import Aliases, ProjectConfig
from app.services.parsing.javascript import parse_javascript
from app.services.parsing.python import parse_python
from app.services.repository_blobs import RepositoryBlobError, read_repository_blobs
from app.services.repository_clone import RepositoryCloneError, clone_repository
from app.services.repository_scan import (
    ProjectFiles,
    RepositoryScanError,
    ScannedFile,
    scan_repository,
)

PARSE_BATCH_FILES = 16
EDGE_BATCH_SIZE = 1_000
PENDING_STAGES = ("queued", "cloning", "scanning", "scanned", "parsing", "parsed", "linking")


class RepositoryIngestionError(Exception):
    pass


async def _lock_pending_analysis(session: AsyncSession, analysis_id: UUID) -> Analysis | None:
    return await session.scalar(
        select(Analysis)
        .where(
            Analysis.id == analysis_id,
            Analysis.status.in_(("queued", "running")),
            Analysis.stage.in_(PENDING_STAGES),
        )
        .with_for_update()
    )


async def fail_ingestion(
    sessions: async_sessionmaker[AsyncSession], redis: Redis, analysis_id: UUID, message: str
) -> None:
    async with sessions.begin() as session:
        analysis = await _lock_pending_analysis(session, analysis_id)
        if analysis is None:
            return
        analysis.status = "failed"
        analysis.stage = "failed"
        analysis.error = message
        analysis.completed_at = datetime.now(UTC)

    await publish_analysis_progress(
        redis, build_progress_event(analysis_id, "failed", "failed", message)
    )


async def _sync_inventory(
    session: AsyncSession, analysis_id: UUID, files: list[ScannedFile]
) -> dict[str, UUID]:
    existing = await session.execute(
        select(File.path, File.id).where(File.analysis_id == analysis_id)
    )
    current_paths = {file.path for file in files}
    stale_ids = [file_id for path, file_id in existing if path not in current_paths]
    if stale_ids:
        await session.execute(delete(File).where(File.id.in_(stale_ids)))
    if not files:
        return {}

    insert_file = postgres_insert(File)
    statement = insert_file.on_conflict_do_update(
        constraint="uq_files_analysis_path",
        set_={
            "language": insert_file.excluded.language,
            "size_bytes": insert_file.excluded.size_bytes,
        },
    ).returning(File.path, File.id)
    result = await session.execute(
        statement,
        [
            {
                "analysis_id": analysis_id,
                "path": file.path,
                "language": file.language,
                "size_bytes": file.size_bytes,
            }
            for file in files
        ],
    )
    return {path: file_id for path, file_id in result}


async def _write_parse_batch(
    session: AsyncSession,
    file_updates: list[dict[str, object]],
    symbols: list[dict[str, object]],
) -> None:
    if file_updates:
        await session.execute(update(File), file_updates)
    if symbols:
        await session.execute(insert(Symbol), symbols)


async def _write_graph(
    session: AsyncSession, analysis_id: UUID, file_ids: dict[str, UUID], graph: DependencyGraph
) -> None:
    if graph.clusters:
        await session.execute(
            update(File),
            [
                {"id": file_ids[path], "cluster": cluster}
                for path, cluster in graph.clusters.items()
            ],
        )
    await session.execute(delete(Edge).where(Edge.analysis_id == analysis_id))
    for edges in batched(graph.edges, EDGE_BATCH_SIZE):
        await session.execute(
            insert(Edge),
            [
                {
                    "analysis_id": analysis_id,
                    "source_file_id": file_ids[edge.source_path],
                    "target_file_id": file_ids[edge.target_path],
                    "weight": edge.weight,
                }
                for edge in edges
            ],
        )


async def _parse_snapshot(
    sessions: async_sessionmaker[AsyncSession],
    analysis_id: UUID,
    directory: Path,
    files: list[ScannedFile],
) -> tuple[dict[str, UUID], list[GraphFile]] | None:
    async with sessions.begin() as session:
        analysis = await _lock_pending_analysis(session, analysis_id)
        if analysis is None:
            return None
        file_ids = await _sync_inventory(session, analysis_id, files)
        await session.execute(
            delete(Symbol).where(
                Symbol.file_id.in_(select(File.id).where(File.analysis_id == analysis_id))
            )
        )

        file_updates: list[dict[str, object]] = []
        symbols: list[dict[str, object]] = []
        graph_files: list[GraphFile] = []
        symbol_count = syntax_error_count = total_loc = 0
        async with aclosing(read_repository_blobs(directory, files)) as blobs:
            async for file, source in blobs:
                if file.language == "python":
                    result = await asyncio.to_thread(parse_python, file.path, source)
                else:
                    result = await asyncio.to_thread(
                        parse_javascript, file.path, file.language, source
                    )
                file_id = file_ids[file.path]
                file_updates.append(
                    {
                        "id": file_id,
                        "imports": result.imports,
                        "loc": result.metrics.loc,
                        "complexity": result.metrics.complexity,
                    }
                )
                graph_files.append(GraphFile(file.path, file.language, result.imports))
                symbols.extend(
                    {
                        "file_id": file_id,
                        "name": symbol.name,
                        "kind": symbol.kind,
                        "start_line": symbol.start_line,
                        "end_line": symbol.end_line,
                        "signature": symbol.signature,
                    }
                    for symbol in result.symbols
                )
                symbol_count += len(result.symbols)
                syntax_error_count += int(result.has_syntax_errors)
                total_loc += result.metrics.loc
                if len(file_updates) == PARSE_BATCH_FILES:
                    await _write_parse_batch(session, file_updates, symbols)
                    file_updates.clear()
                    symbols.clear()
        await _write_parse_batch(session, file_updates, symbols)
        analysis.stats = {
            **analysis.stats,
            "total_files": len(files),
            "total_symbols": symbol_count,
            "files_with_syntax_errors": syntax_error_count,
            "total_loc": total_loc,
        }
        analysis.stage = "linking"

    return file_ids, graph_files


async def _complete_analysis(
    sessions: async_sessionmaker[AsyncSession],
    analysis_id: UUID,
    file_ids: dict[str, UUID],
    graph: DependencyGraph,
) -> bool:
    # Commit the graph and the completed status together.
    async with sessions.begin() as session:
        analysis = await _lock_pending_analysis(session, analysis_id)
        if analysis is None:
            return False
        await _write_graph(session, analysis_id, file_ids, graph)
        analysis.stats = {
            **analysis.stats,
            "total_edges": len(graph.edges),
            "unresolved_imports": graph.unresolved_imports,
        }
        analysis.status = "complete"
        analysis.stage = "complete"
        analysis.completed_at = datetime.now(UTC)
    return True


async def _set_running_stage(
    sessions: async_sessionmaker[AsyncSession], redis: Redis, analysis_id: UUID, stage: str
) -> bool:
    async with sessions.begin() as session:
        analysis = await _lock_pending_analysis(session, analysis_id)
        if analysis is None:
            return False
        analysis.stage = stage

    await publish_analysis_progress(redis, build_progress_event(analysis_id, "running", stage))
    return True


async def _read_config(directory: Path, projects: ProjectFiles) -> ProjectConfig:
    config = ProjectConfig(python_roots=projects.python_roots)
    if projects.configs:
        async with aclosing(read_repository_blobs(directory, projects.configs)) as blobs:
            async for file, source in blobs:
                folder, _, name = file.path.rpartition("/")
                if name == "tsconfig.json" or folder not in config.aliases:
                    config.aliases[folder] = await asyncio.to_thread(
                        Aliases.parse, file.path, source
                    )
    return config


async def _analyze_snapshot(
    sessions: async_sessionmaker[AsyncSession], redis: Redis, analysis_id: UUID
) -> bool:
    async with sessions.begin() as session:
        analysis = await _lock_pending_analysis(session, analysis_id)
        if analysis is None:
            return False
        repo = await session.get(Repo, analysis.repo_id)
        if repo is None:
            raise RepositoryIngestionError("Analysis repository was not found")
        repo_url, commit_sha = repo.url, analysis.commit_sha
        analysis.status = "running"
        analysis.stage = "cloning"
        analysis.error = None

    await publish_analysis_progress(redis, build_progress_event(analysis_id, "running", "cloning"))
    async with clone_repository(repo_url, commit_sha) as directory:
        if not await _set_running_stage(sessions, redis, analysis_id, "scanning"):
            return False
        projects = ProjectFiles()
        files = await scan_repository(directory, projects=projects)
        config = await _read_config(directory, projects)
        if not await _set_running_stage(sessions, redis, analysis_id, "parsing"):
            return False
        parsed = await _parse_snapshot(sessions, analysis_id, directory, files)
    if parsed is None:
        return False

    file_ids, graph_files = parsed
    await publish_analysis_progress(redis, build_progress_event(analysis_id, "running", "linking"))
    graph = await asyncio.to_thread(build_dependency_graph, graph_files, config)
    return await _complete_analysis(sessions, analysis_id, file_ids, graph)


async def ingest_repository(
    sessions: async_sessionmaker[AsyncSession], redis: Redis, analysis_id: UUID
) -> None:
    try:
        async with asyncio.timeout(ANALYSIS_TIMEOUT_SECONDS):
            completed = await _analyze_snapshot(sessions, redis, analysis_id)
    except (
        RepositoryCloneError,
        RepositoryScanError,
        RepositoryBlobError,
        RepositoryIngestionError,
    ) as error:
        message = str(error)
    except TimeoutError:
        message = "Repository analysis timed out"
    except OSError:
        message = "Could not access temporary repository storage"
    else:
        if completed:
            await publish_analysis_progress(
                redis, build_progress_event(analysis_id, "complete", "complete")
            )
        return

    await fail_ingestion(sessions, redis, analysis_id, message)
    raise RepositoryIngestionError(message)
