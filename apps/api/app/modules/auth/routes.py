from datetime import datetime
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select

from app.core.redis import enforce_rate_limit
from app.database.models import User, Workspace, WorkspaceMember, utcnow
from app.modules.auth.dependencies import RedisDep, SessionDep, TenantDep
from app.modules.auth.tokens import issue_demo_token
from app.modules.workspaces.service import audit, create_workspace

router = APIRouter(tags=["Authentication"])


def _known_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ValueError("Unknown timezone") from None
    return value


class DemoLogin(BaseModel):
    email: EmailStr


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105


class WorkspaceSummary(BaseModel):
    id: UUID
    name: str
    role: str


class Profile(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str
    display_name: str
    timezone: str
    is_platform_admin: bool
    risk_disclosure_accepted_at: datetime | None


class Me(BaseModel):
    user: Profile
    workspace_id: UUID
    role: str
    workspaces: list[WorkspaceSummary]


class ProfileUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    timezone: Annotated[str, AfterValidator(_known_timezone)] | None = None
    accept_risk_disclosure: bool = False


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@router.post("/auth/demo-login")
async def demo_login(body: DemoLogin, request: Request, redis: RedisDep) -> TokenResponse:
    """Development only. Returns 404 unless DEMO_MODE is on, which production refuses."""
    await enforce_rate_limit(redis, "demo-login", request.client.host if request.client else "-", limit=20)
    return TokenResponse(access_token=issue_demo_token(str(body.email).lower()))


@router.get("/auth/me")
async def me(tenant: TenantDep, session: SessionDep) -> Me:
    rows = await session.execute(
        select(Workspace.id, Workspace.name, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == tenant.user.id)
        .order_by(WorkspaceMember.created_at)
    )
    return Me(
        user=Profile.model_validate(tenant.user),
        workspace_id=tenant.workspace_id,
        role=tenant.role,
        workspaces=[WorkspaceSummary(id=i, name=n, role=r) for i, n, r in rows],
    )


@router.get("/users/profile", response_model=Profile)
async def get_profile(tenant: TenantDep) -> User:
    return tenant.user


@router.patch("/users/profile", response_model=Profile)
async def update_profile(body: ProfileUpdate, tenant: TenantDep, session: SessionDep) -> User:
    user = tenant.user
    if body.display_name:
        user.display_name = body.display_name
    if body.timezone:
        user.timezone = body.timezone
    if body.accept_risk_disclosure and user.risk_disclosure_accepted_at is None:
        user.risk_disclosure_accepted_at = utcnow()
        audit(session, tenant.workspace_id, user.id, "RISK_DISCLOSURE_ACCEPTED", "user", user.id)
    await session.commit()
    return user


@router.post("/workspaces", status_code=201)
async def add_workspace(body: WorkspaceCreate, tenant: TenantDep, session: SessionDep) -> WorkspaceSummary:
    workspace = await create_workspace(session, tenant.user.id, body.name)
    await session.commit()
    return WorkspaceSummary(id=workspace.id, name=workspace.name, role="ADMIN")
