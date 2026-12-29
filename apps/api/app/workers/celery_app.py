"""Celery entry point. PostgreSQL's outbox is the source of truth; Redis only carries wake-ups.

Losing Redis therefore delays signals until the next beat tick after it returns, and loses none.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

import httpx
from celery import Celery
from celery.signals import setup_logging
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.redis import create_redis
from app.database.session import create_engine, create_session_factory
from app.modules.market_data.service import BinanceSpotQuotes
from app.workers import outbox

logger = logging.getLogger(__name__)
settings = get_settings()

celery_app = Celery("pineflow", broker=settings.redis_url)
celery_app.conf.update(
    task_ignore_result=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=120,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"socket_timeout": 2, "socket_connect_timeout": 2},
    timezone="UTC",
    beat_schedule={
        # "expires" stops missed ticks from piling up while a worker is down.
        "drain-outbox": {"task": "pineflow.drain_outbox", "schedule": 3.0, "options": {"expires": 3}},
        "monitor-market": {"task": "pineflow.monitor_market", "schedule": 5.0, "options": {"expires": 5}},
        "snapshot-equity": {
            "task": "pineflow.snapshot_equity",
            "schedule": 300.0,
            "options": {"expires": 60},
        },
    },
)


@setup_logging.connect
def _logging(**_: object) -> None:
    configure_logging(settings.log_level)


Job = Callable[[async_sessionmaker[AsyncSession], BinanceSpotQuotes, Redis], Awaitable[int]]


def _run(job: Job) -> None:
    async def main() -> int:
        engine, redis = create_engine(pooled=False), create_redis()
        try:
            async with httpx.AsyncClient() as client:
                return await job(create_session_factory(engine), BinanceSpotQuotes(redis, client), redis)
        finally:
            await redis.aclose()
            await engine.dispose()

    count = asyncio.run(main())
    if count:
        logger.info(
            "job finished", extra={"fields": {"job": getattr(job, "__name__", "job"), "count": count}}
        )


@celery_app.task(name="pineflow.drain_outbox")
def drain_outbox() -> None:
    _run(outbox.drain)


@celery_app.task(name="pineflow.monitor_market")
def monitor_market() -> None:
    _run(outbox.monitor_market)


@celery_app.task(name="pineflow.snapshot_equity")
def snapshot_equity() -> None:
    async def job(factory: async_sessionmaker[AsyncSession], _: BinanceSpotQuotes, __: Redis) -> int:
        return await outbox.snapshot_accounts(factory)

    _run(job)


def wake_worker() -> None:
    """Best effort. If the broker is down, beat drains the outbox once it is back."""
    try:
        celery_app.send_task("pineflow.drain_outbox", retry=False, expires=10)
    except Exception:
        logger.warning("could not wake the worker; the scheduler will pick the signal up")
