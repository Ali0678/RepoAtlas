from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.limits import MAX_ACTIVE_ANALYSES_PER_USER
from app.db.models import Analysis, Repo, User
from app.services.github_repos import ResolvedRepository


class ActiveAnalysisLimitReached(Exception):
    pass


class AnalysisSubmitterMissing(Exception):
    pass


async def create_or_get_analysis(
    session: AsyncSession,
    repository: ResolvedRepository,
    user_id: UUID,
) -> Analysis:
    async with session.begin():
        # Serialize admission for one user so concurrent requests cannot both take the last slot.
        locked_user = await session.scalar(
            select(User.id).where(User.id == user_id).with_for_update()
        )
        if locked_user is None:
            raise AnalysisSubmitterMissing

        repo_statement = (
            insert(Repo)
            .values(
                owner=repository.owner,
                name=repository.name,
                url=repository.url,
            )
            .on_conflict_do_update(
                constraint="uq_repos_owner_name",
                set_={"url": repository.url},
            )
            .returning(Repo.id)
        )
        repo_result = await session.execute(repo_statement)
        repo_id = repo_result.scalar_one()

        snapshot_query = select(Analysis).where(
            Analysis.repo_id == repo_id,
            Analysis.commit_sha == repository.commit_sha,
        )
        existing = await session.scalar(snapshot_query)
        if existing is not None:
            return existing

        active = await session.scalars(
            select(Analysis.id)
            .where(Analysis.created_by == user_id, Analysis.status.in_(("queued", "running")))
            .limit(MAX_ACTIVE_ANALYSES_PER_USER)
        )
        if len(active.all()) >= MAX_ACTIVE_ANALYSES_PER_USER:
            raise ActiveAnalysisLimitReached(
                f"You already have {MAX_ACTIVE_ANALYSES_PER_USER} active analyses. "
                "Wait for one to finish before starting another."
            )

        analysis_statement = (
            insert(Analysis)
            .values(
                repo_id=repo_id,
                commit_sha=repository.commit_sha,
                default_branch=repository.default_branch,
                created_by=user_id,
            )
            .on_conflict_do_nothing(constraint="uq_analyses_repo_commit")
        )
        await session.execute(analysis_statement)

        analysis_result = await session.execute(snapshot_query)
        analysis = analysis_result.scalar_one()

    return analysis


async def get_analysis(
    session: AsyncSession,
    analysis_id: UUID,
) -> Analysis | None:
    return await session.get(Analysis, analysis_id)
