import asyncio
import os
from hashlib import sha256
from ipaddress import IPv6Address
from uuid import uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.limits import ANALYSIS_RATE_WINDOW_SECONDS
from app.db.models import Analysis, Repo, User
from app.db.session import create_database_engine
from app.services import rate_limits
from app.services.analyses import ActiveAnalysisLimitReached, create_or_get_analysis
from app.services.github_repos import ResolvedRepository
from app.services.rate_limits import SubmissionRateExceeded, enforce_submission_rate


async def test_redis_enforces_both_submission_budgets(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.environ.get("REPOATLAS_TEST_REDIS_URL")
    if not url:
        pytest.skip("Set REPOATLAS_TEST_REDIS_URL to run Redis integration checks")

    monkeypatch.setattr(rate_limits, "MAX_ANALYSIS_REQUESTS_PER_USER", 2)
    monkeypatch.setattr(rate_limits, "MAX_ANALYSIS_REQUESTS_PER_IP", 4)
    users = [uuid4() for _ in range(3)]
    host, other_host = [str(IPv6Address(uuid4().int)) for _ in range(2)]
    keys = [f"repoatlas:analysis-rate:user:{user}" for user in users]
    keys.extend(
        f"repoatlas:analysis-rate:ip:{sha256(ip.encode()).hexdigest()}" for ip in (host, other_host)
    )

    async with Redis.from_url(url) as redis:
        try:
            attempts = await asyncio.gather(
                *(enforce_submission_rate(redis, users[0], host) for _ in range(3)),
                return_exceptions=True,
            )
            assert attempts.count(None) == 2
            [blocked] = [
                result for result in attempts if isinstance(result, SubmissionRateExceeded)
            ]
            assert 1 <= blocked.retry_after <= ANALYSIS_RATE_WINDOW_SECONDS

            await enforce_submission_rate(redis, users[1], host)
            with pytest.raises(SubmissionRateExceeded):
                await enforce_submission_rate(redis, users[2], host)
            await enforce_submission_rate(redis, users[2], other_host)

            # Shorten the user's TTL and prove another attempt does not extend it.
            assert await redis.expire(keys[0], 1)
            with pytest.raises(SubmissionRateExceeded):
                await enforce_submission_rate(redis, users[0], other_host)
            assert 0 < await redis.pttl(keys[0]) <= 1_000
            async with asyncio.timeout(3):
                while await redis.exists(keys[0]):
                    await asyncio.sleep(0.02)
            await enforce_submission_rate(redis, users[0], other_host)
        finally:
            await redis.delete(*keys)


async def test_parallel_submissions_cannot_exceed_the_active_limit() -> None:
    url = os.environ.get("REPOATLAS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set REPOATLAS_TEST_DATABASE_URL to a migrated test database")

    engine = create_database_engine(url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    owner = f"test-{uuid4().hex}"
    first, second = [
        User(id=identifier, github_id=identifier.int >> 65, login=f"test-{identifier.hex}")
        for identifier in (uuid4(), uuid4())
    ]
    initial = ResolvedRepository(owner, "initial", "a" * 40)
    contenders = [ResolvedRepository(owner, name, "b" * 40) for name in ("one", "two")]

    async def submit(repo: ResolvedRepository, user: User) -> Analysis:
        async with sessions() as session:
            return await create_or_get_analysis(session, repo, user.id)

    try:
        async with sessions.begin() as session:
            session.add_all([first, second])
        running = await submit(initial, first)
        async with sessions.begin() as session:
            await session.execute(
                update(Analysis)
                .where(Analysis.id == running.id)
                .values(status="running", stage="parsing")
            )

        results = await asyncio.gather(
            *(submit(repo, first) for repo in contenders), return_exceptions=True
        )
        [accepted] = [result for result in results if isinstance(result, Analysis)]
        assert sum(isinstance(result, ActiveAnalysisLimitReached) for result in results) == 1
        assert (await submit(initial, first)).id == running.id

        rejected = contenders[1] if isinstance(results[0], Analysis) else contenders[0]
        separate = ResolvedRepository(owner, "separate-user", "c" * 40)
        assert (await submit(separate, second)).created_by == second.id
        async with sessions.begin() as session:
            await session.execute(
                update(Analysis)
                .where(Analysis.id == running.id)
                .values(status="complete", stage="complete")
            )
        replacement = await submit(rejected, first)
        assert replacement.id != accepted.id and replacement.status == "queued"
    finally:
        try:
            async with sessions.begin() as session:
                await session.execute(delete(Repo).where(Repo.owner == owner))
                await session.execute(delete(User).where(User.id.in_([first.id, second.id])))
        finally:
            await engine.dispose()
