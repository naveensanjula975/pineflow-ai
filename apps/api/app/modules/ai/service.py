from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.database.models import AiGenerationRequest, AiUsageRecord, Conversation, Message, utcnow
from app.modules.ai.providers import AiProvider, Turn, Usage
from app.modules.auth.dependencies import Tenant

MAX_CONTEXT_CHARS = 60_000


async def get_conversation(session: AsyncSession, tenant: Tenant, conversation_id: UUID) -> Conversation:
    conversation = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.workspace_id == tenant.workspace_id
        )
    )
    if conversation is None:
        raise not_found("Conversation")
    return conversation


async def load_turns(session: AsyncSession, conversation: Conversation) -> list[Turn]:
    """Recent text messages, oldest first, starting with a user turn and with same-role turns merged."""
    query = (
        select(Message)
        .where(Message.conversation_id == conversation.id, Message.workspace_id == conversation.workspace_id)
        .order_by(Message.created_at.desc())
        .limit(100)
    )
    selected: list[Turn] = []
    size = 0
    for message in await session.scalars(query):
        size += len(message.content)
        if size > MAX_CONTEXT_CHARS:
            break
        selected.append(("user" if message.role == "USER" else "assistant", message.content))
    turns: list[Turn] = []
    for role, content in reversed(selected):
        if turns and turns[-1][0] == role:
            turns[-1] = (role, f"{turns[-1][1]}\n\n{content}")
        elif turns or role == "user":
            turns.append((role, content))
    return turns


def add_message(
    session: AsyncSession,
    conversation: Conversation,
    role: str,
    content: str,
    kind: str = "TEXT",
    payload: dict | None = None,
) -> Message:
    message = Message(
        id=uuid4(),
        workspace_id=conversation.workspace_id,
        conversation_id=conversation.id,
        role=role,
        kind=kind,
        content=content,
        payload=payload,
        created_at=utcnow(),
    )
    session.add(message)
    conversation.updated_at = utcnow()
    return message


def _cost(usage: Usage) -> Decimal | None:
    settings = get_settings()
    if settings.ai_input_cost_per_mtok is None or settings.ai_output_cost_per_mtok is None:
        return None
    total = usage.input_tokens * Decimal(str(settings.ai_input_cost_per_mtok))
    total += usage.output_tokens * Decimal(str(settings.ai_output_cost_per_mtok))
    return total / 1_000_000


@asynccontextmanager
async def tracked_request(
    session: AsyncSession, tenant: Tenant, provider: AiProvider, kind: str, conversation_id: UUID | None
) -> AsyncIterator[Usage]:
    """Enforce the daily limit and record the call, including its token use when it fails.

    Commits before the provider call so no transaction stays open while waiting for it.
    """
    midnight = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    used = await session.scalar(
        select(func.count())
        .select_from(AiGenerationRequest)
        .where(
            AiGenerationRequest.workspace_id == tenant.workspace_id,
            AiGenerationRequest.created_at >= midnight,
        )
    )
    if (used or 0) >= get_settings().ai_daily_request_limit:
        raise AppError("AI_DAILY_LIMIT", "This workspace has reached today's AI request limit", 429)
    request = AiGenerationRequest(
        id=uuid4(),
        workspace_id=tenant.workspace_id,
        user_id=tenant.user.id,
        conversation_id=conversation_id,
        kind=kind,
        provider=provider.name,
        model=provider.model,
        status="RUNNING",
    )
    session.add(request)
    await session.commit()
    request_id = request.id

    usage = Usage(model=provider.model)
    try:
        yield usage
        request.status = "SUCCEEDED"
    except BaseException as error:  # Includes cancellation, for example when the browser disconnects.
        await session.rollback()
        await session.refresh(request)  # Rollback expires it, and async sessions cannot reload lazily.
        request.status = "FAILED"
        request.error = error.code if isinstance(error, AppError) else type(error).__name__
        raise
    finally:
        request.completed_at = utcnow()
        session.add(
            AiUsageRecord(
                workspace_id=tenant.workspace_id,
                request_id=request_id,
                model=usage.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cost_usd=_cost(usage),
            )
        )
        await session.commit()
