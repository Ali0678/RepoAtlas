import asyncio
import json
import os
import subprocess
from contextlib import aclosing
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

import httpx
import pytest
from arq.connections import ArqRedis
from arq.worker import Worker
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings
from app.core.limits import MAX_SOURCE_FILE_BYTES
from app.db.models import Analysis, Chunk, Edge, File, Repo, Symbol
from app.db.session import create_database_engine
from app.schemas.analysis import AnalysisProgressEvent
from app.services import indexing, repository_clone
from app.services.analysis_progress import progress_channel
from app.services.repository_blobs import RepositoryBlobError, read_repository_blobs
from app.services.repository_clone import RepositoryCloneError, clone_repository
from app.services.repository_scan import RepositoryScanError, scan_repository
from app.workers.main import analyze_repository, index_repository

SOURCE_FILES = {
    "src/main.py": ("python", b"from helper import VALUE\nimport sys\n\ndef load(): ...\n"),
    "src/helper.py": ("python", b"VALUE = 1\n"),
    "src/base.ts": ("typescript", b"export const BASE = 1;\n"),
    "src/view\tλ\n.TSX": (
        "typescript",
        b'const broken = ;\nimport "./base";\nconst View = () => <main />;\n'
        b'export { BASE } from "./base";\n',
    ),
    "script.mjs": ("javascript", b""),
}


@dataclass(frozen=True)
class LocalSnapshot:
    owner: str
    url: str
    pinned_sha: str
    latest_sha: str
    work_directory: Path


def git(directory: Path, *arguments: str) -> str:
    return subprocess.check_output(
        ["git", "-c", f"core.hooksPath={os.devnull}", *arguments],
        cwd=directory,
        env=repository_clone.GIT_ENVIRONMENT,
        text=True,
        timeout=10,
    ).strip()


@pytest.fixture
def snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> LocalSnapshot:
    source = tmp_path / "source"
    source.mkdir()
    git(source, "init", "--quiet", "--template=", "--object-format=sha1")
    git(source, "config", "user.name", "RepoAtlas test")
    git(source, "config", "user.email", "test@example.com")
    git(source, "commit", "--allow-empty", "--quiet", "-m", "Base fixture")
    root_sha = git(source, "rev-parse", "HEAD")

    (source / "src").mkdir()
    for path, (_, content) in SOURCE_FILES.items():
        (source / path).write_bytes(content)
    (source / "script.mjs").chmod(0o755)
    (source / "README.md").write_text("Ignored extension")
    (source / "oversized.py").write_bytes(b"x" * (MAX_SOURCE_FILE_BYTES + 1))
    (source / "link.py").symlink_to("src/main.py")
    git(source, "add", ".")
    git(source, "update-index", "--add", "--cacheinfo", f"160000,{root_sha},module.ts")
    git(source, "commit", "--quiet", "-m", "Pinned fixture")
    pinned_sha = git(source, "rev-parse", "HEAD")

    (source / "later.py").write_bytes(Random(0).randbytes(128_000))
    git(source, "add", "later.py")
    git(source, "commit", "--quiet", "-m", "Move branch tip")
    latest_sha = git(source, "rev-parse", "HEAD")

    owner = f"test-{uuid4().hex}"
    url = f"https://github.com/{owner}/fixture"
    work_directory = tmp_path / "clones"
    work_directory.mkdir()
    monkeypatch.setattr(
        repository_clone, "TemporaryDirectory", partial(TemporaryDirectory, dir=work_directory)
    )
    # Route this one repository to a local Git transport for repeatable offline tests.
    for key, value in {
        "GIT_ALLOW_PROTOCOL": "file",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"url.{source.as_uri()}.insteadOf",
        "GIT_CONFIG_VALUE_0": f"{url}.git",
    }.items():
        monkeypatch.setitem(repository_clone.GIT_ENVIRONMENT, key, value)
    return LocalSnapshot(owner, url, pinned_sha, latest_sha, work_directory)


async def test_fetch_and_scan_pinned_snapshot(snapshot: LocalSnapshot) -> None:
    async with clone_repository(snapshot.url, snapshot.pinned_sha) as directory:
        assert git(directory, "rev-parse", "FETCH_HEAD") == snapshot.pinned_sha
        assert git(directory, "rev-parse", "--is-shallow-repository") == "true"
        assert git(directory, "rev-parse", "--is-bare-repository") == "true"
        files = await scan_repository(directory, max_files=len(SOURCE_FILES))
        async with aclosing(read_repository_blobs(directory, files)) as blobs:
            actual = {file.path: (file.language, content) async for file, content in blobs}
        assert actual == SOURCE_FILES

        limit = len(SOURCE_FILES) - 1
        with pytest.raises(RepositoryScanError, match=f"more than {limit} source files"):
            await scan_repository(directory, max_files=limit)

    assert not list(snapshot.work_directory.iterdir())


async def test_blob_reader_rejects_a_size_mismatch(snapshot: LocalSnapshot) -> None:
    async with clone_repository(snapshot.url, snapshot.pinned_sha) as directory:
        file = (await scan_repository(directory))[0]
        wrong_size = replace(file, size_bytes=file.size_bytes + 1)
        async with aclosing(read_repository_blobs(directory, [wrong_size])) as blobs:
            with pytest.raises(RepositoryBlobError, match="unexpected source blob metadata"):
                await anext(blobs)


async def test_cleanup_after_scan_failure(snapshot: LocalSnapshot) -> None:
    limit = len(SOURCE_FILES) - 1
    with pytest.raises(RepositoryScanError, match=f"more than {limit} source files"):
        async with clone_repository(snapshot.url, snapshot.pinned_sha) as directory:
            await scan_repository(directory, max_files=limit)
    assert not list(snapshot.work_directory.iterdir())


async def test_cleanup_after_clone_size_limit(snapshot: LocalSnapshot) -> None:
    with pytest.raises(RepositoryCloneError, match="exceeds the clone size limit"):
        async with clone_repository(snapshot.url, snapshot.latest_sha, max_clone_bytes=8_192):
            pytest.fail("The repository exceeded the clone size limit")
    assert not list(snapshot.work_directory.iterdir())


async def test_cleanup_after_clone_timeout(
    snapshot: LocalSnapshot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = tmp_path / "git"
    executable.write_text("#!/bin/sh\nexec /bin/sleep 60\n")
    executable.chmod(0o700)
    monkeypatch.setitem(repository_clone.GIT_ENVIRONMENT, "PATH", str(tmp_path))

    async with asyncio.timeout(5):
        with pytest.raises(RepositoryCloneError, match="Repository fetch timed out"):
            async with clone_repository(snapshot.url, snapshot.pinned_sha, timeout_seconds=0.1):
                pytest.fail("The repository fetch exceeded its timeout")
    assert not list(snapshot.work_directory.iterdir())


@pytest.mark.parametrize("stage", ["queued", "scanned", "parsed", "linking"])
async def test_arq_saves_completed_dependency_graph(
    snapshot: LocalSnapshot, stage: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_url = os.environ.get("REPOATLAS_TEST_DATABASE_URL")
    redis_url = os.environ.get("REPOATLAS_TEST_REDIS_URL")
    if not database_url or not redis_url:
        pytest.skip("Set the RepoAtlas test database and Redis URLs to run this integration test")

    engine = create_database_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    queue = ArqRedis.from_url(redis_url, socket_connect_timeout=5, socket_timeout=5)
    queue_name = f"repoatlas:test:{uuid4().hex}"
    repo = Repo(id=uuid4(), owner=snapshot.owner, name="fixture", url=snapshot.url)
    try:
        async with sessions.begin() as session:
            session.add(repo)
            await session.flush()
            resumed = Analysis(
                repo_id=repo.id,
                commit_sha=snapshot.pinned_sha,
                status="queued" if stage == "queued" else "running",
                stage=stage,
            )
            missing = Analysis(repo_id=repo.id, commit_sha="0" * 40)
            session.add_all([resumed, missing])
            await session.flush()
            existing_id = None
            if stage != "queued":
                existing_id = uuid4()
                session.add_all(
                    [
                        File(
                            analysis_id=resumed.id, path="stale.py", language="python", size_bytes=1
                        ),
                        File(
                            id=existing_id,
                            analysis_id=resumed.id,
                            path="src/main.py",
                            language="python",
                            size_bytes=len(SOURCE_FILES["src/main.py"][1]),
                        ),
                    ]
                )

        queue.default_queue_name = queue_name
        settings = Settings(_env_file=None)
        requests: list[str] = []
        live = stage == "queued" and os.getenv("RUN_OLLAMA_TEST") == "1"

        failed_once = False

        async def embed(
            transport: httpx.AsyncHTTPTransport, request: httpx.Request
        ) -> httpx.Response:
            nonlocal failed_once
            texts = json.loads(request.content)["input"]
            if stage == "parsed" and len(requests) == 4 and not failed_once:
                failed_once = True
                async with sessions() as check:
                    graph = await check.get_one(Analysis, resumed.id)
                    assert graph.status == "complete" and "total_chunks" not in graph.stats
                return httpx.Response(503)
            requests.extend(texts)
            return httpx.Response(
                200,
                json={
                    "model": settings.embedding_model,
                    "embeddings": [[1.0] + [0.0] * 1023 for _ in texts],
                },
            )

        monkeypatch.setattr(indexing, "BATCH_SIZE", 4)
        if not live:
            monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", embed)
        consumer = Worker(
            functions=[analyze_repository, index_repository],
            redis_pool=queue,
            queue_name=queue_name,
            burst=True,
            handle_signals=False,
            keep_result=0,
            ctx={"session_factory": sessions, "settings": settings},
        )
        try:
            async with queue.pubsub() as progress:
                await progress.subscribe(progress_channel(resumed.id), progress_channel(missing.id))
                async with asyncio.timeout(5):
                    for _ in range(2):
                        confirmation = await progress.get_message(timeout=None)
                        assert confirmation["type"] == "subscribe"

                for analysis in (resumed, missing):
                    job_id = str(analysis.id)
                    job = await queue.enqueue_job(
                        "analyze_repository", job_id, _queue_name=queue_name, _job_id=job_id
                    )
                    assert job is not None
                async with asyncio.timeout(90 if live else 15):
                    await consumer.async_run()

                stages: dict[UUID, list[str]] = {resumed.id: [], missing.id: []}
                async with asyncio.timeout(5):
                    for _ in range(7):
                        notification = await progress.get_message(timeout=None)
                        event = AnalysisProgressEvent.model_validate_json(notification["data"])
                        stages[event.analysis_id].append(event.stage)
                assert stages[resumed.id] == [
                    "cloning",
                    "scanning",
                    "parsing",
                    "linking",
                    "complete",
                ]
                assert stages[missing.id] == ["cloning", "failed"]
        finally:
            await consumer.close()

        assert failed_once == (stage == "parsed")
        assert (consumer.jobs_complete, consumer.jobs_failed) == (2, 1)
        query = select(Chunk).where(Chunk.analysis_id == resumed.id)
        async with sessions() as session:
            complete = await session.get(Analysis, resumed.id)
            failed = await session.get(Analysis, missing.id)
            assert complete is not None
            assert complete.completed_at is not None
            assert (complete.status, complete.stage, complete.stats) == (
                "complete",
                "complete",
                {
                    "total_chunks": 7,
                    "total_files": len(SOURCE_FILES),
                    "total_symbols": 2,
                    "files_with_syntax_errors": 1,
                    "total_loc": 9,
                    "total_edges": 2,
                    "unresolved_imports": 1,
                },
            )
            assert failed is not None
            assert failed.status == failed.stage == "failed"
            assert failed.error == "Could not fetch the requested GitHub commit"
            assert failed.completed_at is not None
            files = list(await session.scalars(select(File).where(File.analysis_id == resumed.id)))
            assert {file.path: (file.language, file.size_bytes) for file in files} == {
                path: (language, len(content)) for path, (language, content) in SOURCE_FILES.items()
            }
            by_path = {file.path: file for file in files}
            if existing_id is not None:
                assert by_path["src/main.py"].id == existing_id
            assert by_path["src/main.py"].imports == [
                {"module": "helper", "kind": "from", "line": 1, "names": ["VALUE"]},
                {"module": "sys", "kind": "import", "line": 2, "names": []},
            ]
            assert by_path["src/view\tλ\n.TSX"].imports == [
                {"module": "./base", "kind": "import", "line": 2, "names": []},
                {"module": "./base", "kind": "reexport", "line": 4, "names": ["BASE"]},
            ]
            assert by_path["script.mjs"].imports == []
            assert {file.path: (file.loc, file.complexity, file.cluster) for file in files} == {
                "script.mjs": (0, 0, "/"),
                "src/base.ts": (1, 1, "src"),
                "src/helper.py": (1, 1, "src"),
                "src/main.py": (3, 1, "src"),
                "src/view\tλ\n.TSX": (4, 1, "src"),
            }
            paths = {file.id: file.path for file in files}
            edge_query = select(Edge).where(Edge.analysis_id == resumed.id)
            edges = list(await session.scalars(edge_query))
            assert {
                (paths[edge.source_file_id], paths[edge.target_file_id], edge.kind, edge.weight)
                for edge in edges
            } == {
                ("src/main.py", "src/helper.py", "import", 1),
                ("src/view\tλ\n.TSX", "src/base.ts", "import", 2),
            }
            symbol_query = select(Symbol).where(Symbol.file_id.in_([file.id for file in files]))
            symbols = list(await session.scalars(symbol_query))
            assert {(symbol.name, symbol.kind, symbol.start_line) for symbol in symbols} == {
                ("load", "function", 4),
                ("View", "function", 3),
            }

            chunks = list(await session.scalars(query))
            assert len(chunks) == 7
            assert all(len(c.embedding) == 1024 and c.search_vector for c in chunks)
            assert any(c.content.startswith("def load") and c.start_line == 4 for c in chunks)
            if not live:
                assert sorted(requests) == sorted(c.content for c in chunks)

        await index_repository(
            {"session_factory": sessions, "settings": settings, "job_try": 1}, str(resumed.id)
        )
        await analyze_repository(
            {"session_factory": sessions, "redis": queue, "job_try": 2}, str(resumed.id)
        )
        async with sessions() as session:
            assert {c.id for c in await session.scalars(query)} == {c.id for c in chunks}
            ids = await session.scalars(select(File.id).where(File.analysis_id == resumed.id))
            assert set(ids) == {file.id for file in files}
            repeated = await session.scalars(symbol_query)
            assert {symbol.id for symbol in repeated} == {symbol.id for symbol in symbols}
            assert {edge.id for edge in await session.scalars(edge_query)} == {
                edge.id for edge in edges
            }
        assert not list(snapshot.work_directory.iterdir())
    finally:
        try:
            async with sessions.begin() as session:
                await session.execute(delete(Repo).where(Repo.id == repo.id))
        finally:
            try:
                await queue.aclose()
            finally:
                await engine.dispose()
