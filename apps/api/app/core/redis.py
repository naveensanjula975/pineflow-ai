import json
import logging
import time
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)


def create_redis() -> Redis:
    return Redis.from_url(
        get_settings().redis_url, decode_responses=True, socket_timeout=2, socket_connect_timeout=2
    )


async def enforce_rate_limit(redis: Redis, scope: str, identity: str, limit: int, window: int = 60) -> None:
    """Fixed-window limit. Fails open: losing Redis must not stop exits from being accepted."""
    key = f"rate:{scope}:{identity}:{int(time.time()) // window}"
    try:
        async with redis.pipeline(transaction=True) as pipeline:
            pipeline.incr(key)
            pipeline.expire(key, window)
            count, _ = await pipeline.execute()
    except RedisError:
        logger.warning("rate limiter unavailable", extra={"fields": {"scope": scope}})
        return
    if count > limit:
        raise AppError("RATE_LIMITED", "Too many requests. Try again shortly.", 429)


def workspace_channel(workspace_id: UUID | str) -> str:
    return f"workspace:{workspace_id}"


async def publish_changes(redis: Redis, workspace_id: UUID | str, topics: list[str]) -> None:
    """Tell open dashboards which data to refetch. Call only after the transaction has committed."""
    message: dict[str, Any] = {"type": "changed", "topics": topics}
    try:
        await redis.publish(workspace_channel(workspace_id), json.dumps(message))
    except RedisError:
        logger.warning("live update not published")  # The UI also refetches on an interval.
