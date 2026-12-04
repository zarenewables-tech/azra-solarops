"""Fixed-window rate limiting in Redis (blueprint 22: auth, uploads, public forms).

If Redis is unreachable the limiter fails open and logs a warning, so an outage of the cache
does not lock every user out. Readiness reports Redis as down in that case.
"""

from __future__ import annotations

import logging
import time

from fastapi import HTTPException, status
from redis import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


class RateLimiter:
    def __init__(self, client: Redis) -> None:
        self._client = client

    def hit(self, bucket: str, key: str, limit: int, window_seconds: int) -> None:
        """Count one attempt; raise 429 when the limit for this window is exceeded."""
        window = int(time.time() // window_seconds)
        redis_key = f"rl:{bucket}:{key}:{window}"
        try:
            pipe = self._client.pipeline()
            pipe.incr(redis_key)
            pipe.expire(redis_key, window_seconds)
            count = int(pipe.execute()[0])
        except RedisError as exc:
            logger.warning("rate limiter unavailable (%s); allowing request", type(exc).__name__)
            return
        if count > limit:
            retry_after = window_seconds - int(time.time() % window_seconds)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many attempts. Please wait and try again.",
                headers={"Retry-After": str(max(retry_after, 1))},
            )
