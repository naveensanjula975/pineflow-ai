from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header
from fastapi.requests import HTTPConnection
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.redis import enforce_rate_limit
from app.database.models import User, WorkspaceMember
from app.database.session import bind_workspace
from app.modules.auth.tokens import verify_token
from app.modules.workspaces.service import get_or_create_user


async def get_session(connection: HTTPConnection) -> AsyncIterator[AsyncSession]:
    async with connection.app.state.session_factory() as session:
        yield session


def get_redis(connection: HTTPConnection) -> Redis:
    redis: Redis = connection.app.state.redis
    return redis


SessionDep = Annotated[AsyncSession, Depends(get_session)]
RedisDep = Annotated[Redis, Depends(get_redis)]


@dataclass(frozen=True)
class Tenant:
    user: User
    workspace_id: UUID
    role: str

    def require_admin(self) -> None:
        if self.role != "ADMIN":
            raise AppError("FORBIDDEN", "Only a workspace administrator can do this", 403)


async def authenticate(session: AsyncSession, token: str, workspace_id: UUID | None) -> Tenant:
    """Resolve the user and workspace, then scope the database session to that workspace."""
    user = await get_or_create_user(session, await verify_token(token))
    query = (
        select(WorkspaceMember).where(WorkspaceMember.user_id == user.id).order_by(WorkspaceMember.created_at)
    )
    if workspace_id:
        query = query.where(WorkspaceMember.workspace_id == workspace_id)
    member = (await session.scalars(query.limit(1))).first()
    if member is None:
        raise AppError("FORBIDDEN", "You are not a member of this workspace", 403)
    await bind_workspace(session, member.workspace_id)
    return Tenant(user, member.workspace_id, member.role)


async def get_tenant(
    session: SessionDep,
    redis: RedisDep,
    authorization: Annotated[str | None, Header()] = None,
    x_workspace_id: Annotated[UUID | None, Header()] = None,
) -> Tenant:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AppError("UNAUTHENTICATED", "Sign in to continue", 401)
    tenant = await authenticate(session, token, x_workspace_id)
    await enforce_rate_limit(redis, "api", str(tenant.user.id), limit=300)
    return tenant


TenantDep = Annotated[Tenant, Depends(get_tenant)]


def require_disclosure(tenant: Tenant) -> None:
    if tenant.user.risk_disclosure_accepted_at is None:
        raise AppError("DISCLOSURE_REQUIRED", "Accept the trading risk disclosure first", 403)
