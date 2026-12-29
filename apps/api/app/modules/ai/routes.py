import json
import logging
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.errors import AppError, not_found
from app.core.redis import enforce_rate_limit
from app.database.models import Message, Strategy
from app.modules.ai.providers import AiProvider, parse_specification
from app.modules.ai.service import add_message, get_conversation, load_turns, tracked_request
from app.modules.auth.dependencies import RedisDep, SessionDep, TenantDep
from app.modules.conversations.routes import MessageOut
from app.modules.strategies.routes import VersionOut
from app.modules.strategies.service import add_version, get_strategy, get_version

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ai", tags=["AI"])


class ChatRequest(BaseModel):
    conversation_id: UUID
    message: str = Field(min_length=1, max_length=8000)


class ExtractRequest(BaseModel):
    conversation_id: UUID
    # Omit to regenerate from the existing messages.
    message: str | None = Field(default=None, min_length=1, max_length=8000)


class GenerateRequest(BaseModel):
    conversation_id: UUID
    specification_message_id: UUID
    acknowledge_open_questions: bool = False


class FixRequest(BaseModel):
    conversation_id: UUID
    version_id: UUID
    compiler_errors: str = Field(min_length=1, max_length=8000)


class GenerationResponse(BaseModel):
    strategy_id: UUID
    version: VersionOut
    message: MessageOut


def _provider(request: Request) -> AiProvider:
    provider: AiProvider = request.app.state.ai_provider
    return provider


@router.get("/provider")
async def provider_info(request: Request, _: TenantDep) -> dict[str, Any]:
    provider = _provider(request)
    return {"name": provider.name, "model": provider.model, "is_mock": provider.name == "mock"}


@router.post("/chat")
async def chat(
    body: ChatRequest, request: Request, tenant: TenantDep, session: SessionDep, redis: RedisDep
) -> StreamingResponse:
    """Server-sent events: ``delta`` with text, then ``done`` with the saved message or ``error``."""
    await enforce_rate_limit(redis, "ai", str(tenant.user.id), limit=10)
    provider = _provider(request)
    conversation = await get_conversation(session, tenant, body.conversation_id)
    add_message(session, conversation, "USER", body.message)
    await session.commit()

    def sse(event: str, data: Any) -> str:
        return f"event: {event}\ndata: {json.dumps(data)}\n\n"

    async def stream() -> AsyncIterator[str]:
        try:
            turns = await load_turns(session, conversation)
            parts: list[str] = []
            async with tracked_request(session, tenant, provider, "CHAT", conversation.id) as usage:
                async for text in provider.stream_chat(turns, usage):
                    parts.append(text)
                    yield sse("delta", {"text": text})
            saved = add_message(session, conversation, "ASSISTANT", "".join(parts).strip() or "(No answer)")
            await session.commit()
            yield sse("done", MessageOut.model_validate(saved).model_dump(mode="json"))
        except AppError as error:
            yield sse("error", {"code": error.code, "message": error.message})
        except Exception:
            logger.exception("chat stream failed")
            yield sse("error", {"code": "INTERNAL_ERROR", "message": "The reply was interrupted. Try again."})

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


@router.post("/extract-specification")
async def extract_specification(
    body: ExtractRequest, request: Request, tenant: TenantDep, session: SessionDep, redis: RedisDep
) -> MessageOut:
    await enforce_rate_limit(redis, "ai", str(tenant.user.id), limit=10)
    provider = _provider(request)
    conversation = await get_conversation(session, tenant, body.conversation_id)
    if body.message:
        add_message(session, conversation, "USER", body.message)
        await session.commit()
    turns = await load_turns(session, conversation)
    if not turns:
        raise AppError("EMPTY_CONVERSATION", "Describe a strategy first", 422)
    if turns[-1][0] == "assistant":  # Regenerating: Claude requires the last turn to come from the user.
        turns.append(("user", "Produce the specification again from everything above."))
    async with tracked_request(session, tenant, provider, "EXTRACT", conversation.id) as usage:
        specification = await provider.extract_specification(turns, usage)
    questions = specification.unresolved_questions
    prefix = "[Mock AI] " if provider.name == "mock" else ""
    summary = f"{prefix}Here is my reading of your strategy." + (
        " Before it is ready I need answers to:\n" + "\n".join(f"- {question}" for question in questions)
        if questions
        else ""
    )
    saved = add_message(
        session, conversation, "ASSISTANT", summary, "SPECIFICATION", specification.model_dump(mode="json")
    )
    await session.commit()
    return MessageOut.model_validate(saved)


@router.post("/generate-pine", status_code=201)
async def generate_pine(
    body: GenerateRequest, request: Request, tenant: TenantDep, session: SessionDep, redis: RedisDep
) -> GenerationResponse:
    """The user's explicit confirmation of a specification. Creates a strategy, or its next version."""
    await enforce_rate_limit(redis, "ai", str(tenant.user.id), limit=10)
    provider = _provider(request)
    conversation = await get_conversation(session, tenant, body.conversation_id)
    source = await session.scalar(
        select(Message).where(
            Message.id == body.specification_message_id,
            Message.conversation_id == conversation.id,
            Message.workspace_id == tenant.workspace_id,
            Message.kind == "SPECIFICATION",
        )
    )
    if source is None or source.payload is None:
        raise not_found("Specification")
    specification = parse_specification(source.payload)
    if not specification.entry_rules:
        raise AppError("SPECIFICATION_INCOMPLETE", "Add at least one entry rule first", 422)
    if specification.unresolved_questions and not body.acknowledge_open_questions:
        raise AppError(
            "OPEN_QUESTIONS",
            "Answer the open questions, or accept the stated assumptions",
            409,
            specification.unresolved_questions,
        )
    async with tracked_request(session, tenant, provider, "GENERATE", conversation.id) as usage:
        result = await provider.generate_pine(specification, usage)

    if conversation.strategy_id is None:
        strategy = Strategy(
            id=uuid4(),
            workspace_id=tenant.workspace_id,
            created_by=tenant.user.id,
            name=specification.name,
            description=specification.description,
            status="GENERATED",
        )
        session.add(strategy)
        await session.flush()
        conversation.strategy_id, conversation.title = strategy.id, specification.name
    else:
        strategy = await get_strategy(session, tenant, conversation.strategy_id, lock=True)
    version = await add_version(
        session,
        tenant,
        strategy,
        specification=source.payload,
        pine_script=result.pine_script,
        change_summary=result.change_summary,
        provider=provider.name,
        model=usage.model,
    )
    message = add_message(
        session,
        conversation,
        "ASSISTANT",
        f"Saved as version {version.version_number}. {result.change_summary}",
        "CODE",
        {"version_id": str(version.id), "version_number": version.version_number},
    )
    await session.commit()
    return GenerationResponse(
        strategy_id=strategy.id,
        version=VersionOut.model_validate(version),
        message=MessageOut.model_validate(message),
    )


@router.post("/fix-pine", status_code=201)
async def fix_pine(
    body: FixRequest, request: Request, tenant: TenantDep, session: SessionDep, redis: RedisDep
) -> GenerationResponse:
    await enforce_rate_limit(redis, "ai", str(tenant.user.id), limit=10)
    provider = _provider(request)
    conversation = await get_conversation(session, tenant, body.conversation_id)
    parent = await get_version(session, tenant, body.version_id)
    if conversation.strategy_id != parent.strategy_id:
        raise AppError("VERSION_MISMATCH", "That version belongs to another conversation", 409)
    specification = parse_specification(parent.specification)
    add_message(session, conversation, "USER", f"TradingView reported:\n{body.compiler_errors}")
    await session.commit()
    async with tracked_request(session, tenant, provider, "FIX", conversation.id) as usage:
        result = await provider.fix_pine(specification, parent.pine_script, body.compiler_errors, usage)
    strategy = await get_strategy(session, tenant, parent.strategy_id, lock=True)
    version = await add_version(
        session,
        tenant,
        strategy,
        specification=parent.specification,
        pine_script=result.pine_script,
        change_summary=result.change_summary,
        parent_id=parent.id,
        provider=provider.name,
        model=usage.model,
    )
    message = add_message(
        session,
        conversation,
        "ASSISTANT",
        f"Saved the fix as version {version.version_number}. {result.change_summary}",
        "CODE",
        {"version_id": str(version.id), "version_number": version.version_number},
    )
    await session.commit()
    return GenerationResponse(
        strategy_id=strategy.id,
        version=VersionOut.model_validate(version),
        message=MessageOut.model_validate(message),
    )
