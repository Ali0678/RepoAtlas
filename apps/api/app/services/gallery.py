"""Curated, pinned snapshots that can be explored without authentication."""

from dataclasses import dataclass
from uuid import UUID

from arq.connections import ArqRedis
from sqlalchemy import select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import Analysis, Repo


@dataclass(frozen=True)
class GalleryRepository:
    owner: str
    name: str
    sha: str
    branch: str
    language: str
    description: str

    @property
    def key(self) -> tuple[str, str, str]:
        return self.owner, self.name, self.sha


GALLERY = (
    GalleryRepository(
        "pallets",
        "flask",
        "49943b5a94413a530761350f04e896f76e8d620e",
        "main",
        "Python",
        "Explore routing, contexts, and the internals of a lightweight web framework.",
    ),
    GalleryRepository(
        "expressjs",
        "express",
        "2b40687138943154feb41dbf378b3c795db54c72",
        "master",
        "JavaScript",
        "Follow requests through a minimal Node.js web framework.",
    ),
    GalleryRepository(
        "fastapi",
        "fastapi",
        "f36b866a78e6593d2d29ea61cf679a543ea81cb7",
        "master",
        "Python",
        "Trace endpoints, validation, and dependency injection.",
    ),
    GalleryRepository(
        "encode",
        "httpx",
        "e347fb5e93b91f7cf63a575f595f33db8d90fe20",
        "master",
        "Python",
        "Explore the structure of a synchronous and asynchronous HTTP client.",
    ),
    GalleryRepository(
        "axios",
        "axios",
        "e9c14fc86c19d0ae803f6b4f0cb318e6c94b1787",
        "v1.x",
        "JavaScript",
        "Find the relationships between HTTP adapters, configuration, and requests.",
    ),
    GalleryRepository(
        "fastapi",
        "full-stack-fastapi-template",
        "7578e890e346fad139e34ce8900fd6b72ef7ccb1",
        "master",
        "Python / TypeScript",
        "Explore a full-stack project with separate applications.",
    ),
)


async def gallery_analyses(
    session: AsyncSession, analysis_id: UUID | None = None
) -> dict[tuple[str, str, str], Analysis]:
    statement = (
        select(Repo.owner, Repo.name, Analysis)
        .join(Analysis, Analysis.repo_id == Repo.id)
        .where(
            Analysis.status == "complete",
            tuple_(Repo.owner, Repo.name, Analysis.commit_sha).in_([repo.key for repo in GALLERY]),
        )
    )
    if analysis_id is not None:
        statement = statement.where(Analysis.id == analysis_id)
    rows = await session.execute(statement)
    return {(owner, name, analysis.commit_sha): analysis for owner, name, analysis in rows}


async def seed_gallery(sessions: async_sessionmaker[AsyncSession], queue: ArqRedis) -> None:
    """Schedule missing curated snapshots using the ordinary analysis queue."""
    for repo in GALLERY:
        async with sessions.begin() as session:
            await session.execute(
                insert(Repo)
                .values(
                    owner=repo.owner,
                    name=repo.name,
                    url=f"https://github.com/{repo.owner}/{repo.name}",
                )
                .on_conflict_do_nothing(constraint="uq_repos_owner_name")
            )
            repo_id = await session.scalar(
                select(Repo.id).where(Repo.owner == repo.owner, Repo.name == repo.name)
            )
            await session.execute(
                insert(Analysis)
                .values(repo_id=repo_id, commit_sha=repo.sha, default_branch=repo.branch)
                .on_conflict_do_nothing(constraint="uq_analyses_repo_commit")
            )
            analysis = await session.scalar(
                select(Analysis).where(Analysis.repo_id == repo_id, Analysis.commit_sha == repo.sha)
            )
            assert analysis is not None
            identifier = str(analysis.id)
            pending = analysis.status in {"queued", "running"}
        if pending:
            await queue.enqueue_job("analyze_repository", identifier, _job_id=identifier)
