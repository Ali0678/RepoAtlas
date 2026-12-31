import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.v1 import analyses as routes
from app.api.v1.auth import CurrentUser, get_current_user
from app.db.models import Analysis, Edge, File, Repo, Symbol
from app.db.session import create_database_engine
from app.services import analysis_graph


@dataclass(frozen=True)
class GraphFixture:
    complete: UUID
    pending: UUID
    failed: UUID
    legacy: UUID
    main: UUID
    helper: UUID
    foreign: UUID


@pytest.fixture
async def saved_graph(application: FastAPI) -> AsyncIterator[GraphFixture]:
    database_url = os.environ.get("REPOATLAS_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set REPOATLAS_TEST_DATABASE_URL to a migrated test database")

    engine = create_database_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    application.state.session_factory = sessions
    owner = f"test-{uuid4().hex}"
    repo = Repo(id=uuid4(), owner=owner, name="fixture", url=f"https://github.com/{owner}/fixture")
    try:
        async with sessions.begin() as session:
            session.add(repo)
            await session.flush()
            complete = Analysis(
                repo_id=repo.id,
                commit_sha="a" * 40,
                default_branch="trunk",
                status="complete",
                stage="complete",
            )
            pending = Analysis(
                repo_id=repo.id, commit_sha="b" * 40, status="running", stage="linking"
            )
            failed = Analysis(repo_id=repo.id, commit_sha="c" * 40, status="failed", stage="failed")
            legacy = Analysis(
                repo_id=repo.id, commit_sha="d" * 40, status="complete", stage="complete"
            )
            session.add_all([complete, pending, failed, legacy])
            await session.flush()
            main = File(
                analysis_id=complete.id,
                path="src/main.py",
                cluster="src",
                language="python",
                loc=4,
                complexity=2,
                size_bytes=100,
                imports=[{"module": "helper", "kind": "import", "line": 1, "names": []}],
            )
            helper = File(
                analysis_id=complete.id,
                path="helper.py",
                cluster="/",
                language="python",
                loc=2,
                complexity=1,
                size_bytes=40,
            )
            foreign = File(analysis_id=legacy.id, path="other.py", language="python", size_bytes=5)
            session.add_all([main, helper, foreign])
            await session.flush()
            session.add_all(
                [
                    Edge(
                        analysis_id=complete.id,
                        source_file_id=main.id,
                        target_file_id=helper.id,
                        weight=2,
                    ),
                    Symbol(
                        file_id=main.id,
                        name="load",
                        kind="function",
                        start_line=2,
                        end_line=4,
                        signature="def load():",
                    ),
                ]
            )
        yield GraphFixture(
            complete.id, pending.id, failed.id, legacy.id, main.id, helper.id, foreign.id
        )
    finally:
        try:
            async with sessions.begin() as session:
                await session.execute(delete(Repo).where(Repo.id == repo.id))
        finally:
            await engine.dispose()


def client_for(application: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="http://test")


@pytest.fixture
def signed_in(application: FastAPI) -> None:
    user = CurrentUser(id=uuid4(), github_id=1, login="fixture", avatar_url=None)

    async def current_user() -> CurrentUser:
        return user

    application.dependency_overrides[get_current_user] = current_user


@pytest.mark.usefixtures("signed_in")
async def test_saved_graph_and_file_detail_match_the_frontend(
    application: FastAPI, saved_graph: GraphFixture
) -> None:
    base = f"/api/v1/analyses/{saved_graph.complete}"
    async with client_for(application) as client:
        graph_response = await client.get(f"{base}/graph")
        file_response = await client.get(f"{base}/files/{saved_graph.main}")
        legacy = await client.get(f"/api/v1/analyses/{saved_graph.legacy}/graph")

    graph = graph_response.raise_for_status().json()
    assert set(graph) == {"repo", "nodes", "edges", "clusters", "stats"}
    assert graph["repo"]["defaultBranch"] == "trunk" and graph["repo"]["commitSha"] == "a" * 40
    assert [node["path"] for node in graph["nodes"]] == ["helper.py", "src/main.py"]
    assert graph["stats"] == {
        "totalFiles": 2,
        "totalLoc": 6,
        "totalSymbols": 1,
        "languages": {"python": 2},
    }
    assert [(cluster["id"], cluster["nodeCount"]) for cluster in graph["clusters"]] == [
        ("/", 1),
        ("src", 1),
    ]
    [edge] = graph["edges"]
    assert (edge["source"], edge["target"], edge["weight"], edge["kind"]) == (
        str(saved_graph.main),
        str(saved_graph.helper),
        2,
        "import",
    )
    [symbol] = graph["nodes"][1]["symbols"]
    assert (symbol["name"], symbol["startLine"], symbol["endLine"]) == ("load", 2, 4)
    assert "signature" not in symbol
    detail = file_response.raise_for_status().json()
    assert detail["id"] == str(saved_graph.main) and detail["sizeBytes"] == 100
    assert detail["imports"][0]["module"] == "helper"
    assert detail["symbols"] == [{**symbol, "signature": "def load():"}]
    assert legacy.raise_for_status().json()["repo"]["defaultBranch"] == ""


@pytest.mark.usefixtures("signed_in")
async def test_graph_uses_private_conditional_caching(
    application: FastAPI, saved_graph: GraphFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = f"/api/v1/analyses/{saved_graph.complete}/graph"
    async with client_for(application) as client:
        old_tag = f'W/"graph-v1-{saved_graph.complete}-{"a" * 40}"'
        response = await client.get(path, headers={"If-None-Match": old_tag})
        assert response.status_code == 200
        tag = response.headers["etag"]
        async with application.state.session_factory.begin() as session:
            analysis = await session.get_one(Analysis, saved_graph.complete)
            analysis.stats = {"total_edges": 1}
        refreshed = await client.get(path, headers={"If-None-Match": tag})
        assert refreshed.status_code == 200 and refreshed.headers["etag"] != tag
        tag = refreshed.headers["etag"]
        assert "a" * 40 in tag and response.headers["cache-control"] == "private, no-cache"
        read_graph = AsyncMock(side_effect=AssertionError("Do not build a cached graph"))
        monkeypatch.setattr(routes, "read_analysis_graph", read_graph)
        for value in (tag, f'"stale", {tag.removeprefix("W/")}', "*"):
            cached = await client.get(path, headers={"If-None-Match": value})
            assert cached.status_code == 304 and cached.content == b""
            assert cached.headers["etag"] == tag
        read_graph.assert_not_awaited()
        del application.dependency_overrides[get_current_user]
        signed_out = await client.get(path, headers={"If-None-Match": tag})
        assert signed_out.status_code == 401


@pytest.mark.usefixtures("signed_in")
async def test_graph_and_file_errors(application: FastAPI, saved_graph: GraphFixture) -> None:
    async with client_for(application) as client:
        for identifier in (saved_graph.pending, saved_graph.failed):
            base = f"/api/v1/analyses/{identifier}"
            assert (
                await client.get(f"{base}/graph", headers={"If-None-Match": "*"})
            ).status_code == 409
            assert (await client.get(f"{base}/files/{saved_graph.main}")).status_code == 409
        assert (await client.get(f"/api/v1/analyses/{uuid4()}/graph")).status_code == 404
        base = f"/api/v1/analyses/{saved_graph.complete}"
        assert (await client.get(f"{base}/files/{saved_graph.foreign}")).status_code == 404
        del application.dependency_overrides[get_current_user]
        assert (await client.get(f"{base}/files/{saved_graph.main}")).status_code == 401


@pytest.mark.usefixtures("signed_in")
@pytest.mark.parametrize(
    ("limit", "maximum", "message"),
    [
        ("MAX_SOURCE_FILES", 1, "files"),
        ("MAX_GRAPH_EDGES", 0, "edges"),
        ("MAX_GRAPH_SYMBOLS", 0, "symbols"),
        ("MAX_GRAPH_TEXT_BYTES", 1, "text limit"),
    ],
)
async def test_oversized_graph_returns_a_clear_error(
    application: FastAPI,
    saved_graph: GraphFixture,
    monkeypatch: pytest.MonkeyPatch,
    limit: str,
    maximum: int,
    message: str,
) -> None:
    monkeypatch.setattr(analysis_graph, limit, maximum)
    path = f"/api/v1/analyses/{saved_graph.complete}"
    async with client_for(application) as client:
        for headers in ({}, {"If-None-Match": "*"}):
            graph = await client.get(f"{path}/graph", headers=headers)
            assert graph.status_code == 409 and message in graph.json()["detail"]
        if limit in {"MAX_GRAPH_SYMBOLS", "MAX_GRAPH_TEXT_BYTES"}:
            detail = await client.get(f"{path}/files/{saved_graph.main}")
            assert detail.status_code == 409 and message in detail.json()["detail"]


async def test_public_gallery_only_exposes_completed_curated_snapshots(
    application: FastAPI, saved_graph: GraphFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import gallery

    async with application.state.session_factory() as session:
        analysis = await session.get_one(Analysis, saved_graph.complete)
        repo = await session.get_one(Repo, analysis.repo_id)
    entry = gallery.GalleryRepository(
        repo.owner, repo.name, analysis.commit_sha, "main", "Python", "Fixture"
    )
    pending = gallery.GalleryRepository(
        repo.owner, repo.name, "b" * 40, "main", "Python", "Pending fixture"
    )
    monkeypatch.setattr(gallery, "GALLERY", (entry, pending))

    base = f"/api/v1/gallery/{saved_graph.complete}"
    async with client_for(application) as client:
        collection = (await client.get("/api/v1/gallery")).raise_for_status().json()
        assert [item["analysisId"] for item in collection] == [str(saved_graph.complete)]
        graph = (await client.get(f"{base}/graph")).raise_for_status().json()
        assert len(graph["edges"]) == 1
        detail = await client.get(f"{base}/files/{saved_graph.main}")
        assert detail.raise_for_status().json()["symbols"][0]["signature"] == "def load():"
        assert (await client.get(f"{base}/files/{saved_graph.foreign}")).status_code == 404
        for analysis_id in (saved_graph.pending, saved_graph.failed, saved_graph.legacy):
            assert (await client.get(f"/api/v1/gallery/{analysis_id}/graph")).status_code == 404
            assert (
                await client.get(f"/api/v1/gallery/{analysis_id}/files/{saved_graph.main}")
            ).status_code == 404
        assert (
            await client.get(f"/api/v1/analyses/{saved_graph.complete}/graph")
        ).status_code == 401
