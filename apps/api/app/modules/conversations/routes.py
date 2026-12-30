from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.errors import not_found
from app.core.pagination import Page, PageParams, paginate
from app.database.models import Conversation, Message, utcnow
from app.modules.auth.dependencies import SessionDep, Tenant, TenantDep
from app.modules.strategies.service import get_strategy

router = APIRouter(prefix="/conversations", tags=["Conversations"])


class ConversationCreate(BaseModel):
    title: str = Field(default="New strategy", min_length=1, max_length=120)
    strategy_id: UUID | None = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    strategy_id: UUID | None
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    role: str
    kind: str
    content: str
    payload: dict[str, Any] | None
    created_at: datetime


async def _get(session: SessionDep, tenant: Tenant, conversation_id: UUID) -> Conversation:
    conversation = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.workspace_id == tenant.workspace_id
        )
    )
    if conversation is None:
        raise not_found("Conversation")
    return conversation


@router.get("")
async def list_conversations(
    tenant: TenantDep, session: SessionDep, page: PageParams
) -> Page[ConversationOut]:
    query = select(Conversation).where(Conversation.workspace_id == tenant.workspace_id)
    rows, total = await paginate(session, query.order_by(Conversation.updated_at.desc()), page)
    return Page(items=[ConversationOut.model_validate(row[0]) for row in rows], total=total)


@router.post("", status_code=201, response_model=ConversationOut)
async def create_conversation(
    body: ConversationCreate, tenant: TenantDep, session: SessionDep
) -> Conversation:
    if body.strategy_id:
        await get_strategy(session, tenant, body.strategy_id)
    now = utcnow()
    conversation = Conversation(
        id=uuid4(),
        workspace_id=tenant.workspace_id,
        user_id=tenant.user.id,
        title=body.title,
        strategy_id=body.strategy_id,
        created_at=now,
        updated_at=now,
    )
    session.add(conversation)
    await session.commit()
    return conversation


@router.get("/{conversation_id}", response_model=ConversationOut)
async def get_conversation(conversation_id: UUID, tenant: TenantDep, session: SessionDep) -> Conversation:
    return await _get(session, tenant, conversation_id)


@router.get("/{conversation_id}/messages")
async def list_messages(
    conversation_id: UUID, tenant: TenantDep, session: SessionDep, page: PageParams
) -> Page[MessageOut]:
    """The newest page of messages, returned oldest first."""
    conversation = await _get(session, tenant, conversation_id)
    query = select(Message).where(
        Message.conversation_id == conversation.id, Message.workspace_id == tenant.workspace_id
    )
    rows, total = await paginate(session, query.order_by(Message.created_at.desc()), page)
    return Page(items=[MessageOut.model_validate(row[0]) for row in reversed(rows)], total=total)
