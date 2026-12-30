from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, SessionTransaction
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

_SCOPE_SQL = text(
    "SELECT set_config('app.workspace_id', :workspace_id, true), set_config('app.system', :system, true)"
)


def create_engine(*, pooled: bool = True) -> AsyncEngine:
    """Workers pass pooled=False because each task runs in its own event loop."""
    options: dict[str, Any] = {"pool_pre_ping": True, "pool_size": 10} if pooled else {"poolclass": NullPool}
    return create_async_engine(get_settings().database_url, **options)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def _scope(info: dict[Any, Any]) -> dict[str, str]:
    return {
        "workspace_id": str(info.get("workspace_id", "")),
        "system": "on" if info.get("system") else "off",
    }


@event.listens_for(Session, "after_begin")
def _apply_row_level_scope(session: Session, _: SessionTransaction, connection: Connection) -> None:
    """set_config(..., true) lasts one transaction, so it is reapplied whenever a new one begins."""
    connection.execute(_SCOPE_SQL, _scope(session.info))


async def bind_workspace(session: AsyncSession, workspace_id: UUID) -> None:
    session.info["workspace_id"] = workspace_id
    await session.execute(_SCOPE_SQL, _scope(session.info))


def mark_system(session: AsyncSession) -> None:
    """For webhook ingestion and workers, which act across tenants. Call before the first query."""
    session.info["system"] = True


@asynccontextmanager
async def system_session(factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    async with factory() as session:
        mark_system(session)
        yield session
