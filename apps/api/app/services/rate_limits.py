from hashlib import sha256
from uuid import UUID

from redis.asyncio import Redis

from app.core.limits import (
    ANALYSIS_RATE_WINDOW_SECONDS,
    MAX_ANALYSIS_REQUESTS_PER_IP,
    MAX_ANALYSIS_REQUESTS_PER_USER,
)


class SubmissionRateExceeded(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__("Too many analysis requests. Try again shortly.")
        self.retry_after = retry_after


async def enforce_submission_rate(redis: Redis, user_id: UUID, client_host: str | None) -> None:
    budgets = [(f"repoatlas:analysis-rate:user:{user_id}", MAX_ANALYSIS_REQUESTS_PER_USER)]
    if client_host is not None:
        address_hash = sha256(client_host.encode()).hexdigest()
        budgets.append((f"repoatlas:analysis-rate:ip:{address_hash}", MAX_ANALYSIS_REQUESTS_PER_IP))

    async with redis.pipeline(transaction=True) as pipeline:
        for key, _ in budgets:
            pipeline.incr(key)
            # NX keeps the first request's expiration even when requests keep arriving.
            pipeline.expire(key, ANALYSIS_RATE_WINDOW_SECONDS, nx=True)
            pipeline.ttl(key)
        results = await pipeline.execute()

    retry_after = 0
    for index, (_, limit) in enumerate(budgets):
        attempts, _, remaining = results[index * 3 : index * 3 + 3]
        if attempts > limit:
            retry_after = max(retry_after, remaining, 1)
    if retry_after:
        raise SubmissionRateExceeded(retry_after)
