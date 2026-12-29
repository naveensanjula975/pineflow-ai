from datetime import datetime
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, update

from app.core.pagination import Page, PageParams, paginate
from app.database.models import Notification, utcnow
from app.modules.auth.dependencies import SessionDep, TenantDep

router = APIRouter(prefix="/notifications", tags=["Notifications"])


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    kind: str
    severity: str
    title: str
    body: str
    read_at: datetime | None
    created_at: datetime


class NotificationPage(Page[NotificationOut]):
    unread: int


@router.get("")
async def list_notifications(
    tenant: TenantDep, session: SessionDep, page: PageParams, unread_only: bool = False
) -> NotificationPage:
    query = select(Notification).where(Notification.workspace_id == tenant.workspace_id)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    rows, total = await paginate(session, query.order_by(Notification.created_at.desc()), page)
    unread = await session.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.workspace_id == tenant.workspace_id, Notification.read_at.is_(None))
    )
    return NotificationPage(
        items=[NotificationOut.model_validate(row[0]) for row in rows], total=total, unread=unread or 0
    )


@router.post("/read-all", status_code=204)
async def mark_all_read(tenant: TenantDep, session: SessionDep) -> None:
    await session.execute(
        update(Notification)
        .where(Notification.workspace_id == tenant.workspace_id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    await session.commit()
