import asyncio
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, ClassVar, Protocol, TypeVar, cast

import anthropic
from anthropic.types.beta import BetaMessageParam
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.ai import prompts
from app.modules.ai.mock_extractor import extract
from app.modules.ai.pine_renderer import UnsupportedSpecification, render_pine
from app.modules.ai.schemas import PineGeneration, StrategySpecification

logger = logging.getLogger(__name__)
Turn = tuple[str, str]  # (role, text), where role is "user" or "assistant".
ModelT = TypeVar("ModelT", bound=BaseModel)


@dataclass
class Usage:
    """Filled in by the provider; streamed calls only know it once the stream has ended."""

    input_tokens: int = 0
    output_tokens: int = 0
    model: str = field(default="")


class AiProvider(Protocol):
    name: str
    model: str

    def stream_chat(self, turns: list[Turn], usage: Usage) -> AsyncIterator[str]: ...

    async def extract_specification(self, turns: list[Turn], usage: Usage) -> StrategySpecification: ...

    async def generate_pine(self, specification: StrategySpecification, usage: Usage) -> PineGeneration: ...

    async def fix_pine(
        self, specification: StrategySpecification, source: str, errors: str, usage: Usage
    ) -> PineGeneration: ...


class MockProvider:
    """No network and no language model. Every reply says so."""

    name = "mock"
    model = "rule-based-mock"

    async def stream_chat(self, turns: list[Turn], usage: Usage) -> AsyncIterator[str]:
        reply = (
            "[Mock AI] No AI provider is configured, so I can't answer free-form questions. "
            "Describe a strategy with indicators such as EMA, RSI, MACD or Supertrend and I'll build a "
            "specification from fixed rules. Set AI_PROVIDER=anthropic to use Claude."
        )
        for word in reply.split(" "):
            yield word + " "
            await asyncio.sleep(0.01)

    async def extract_specification(self, turns: list[Turn], usage: Usage) -> StrategySpecification:
        text = "\n".join(text for role, text in turns if role == "user")
        try:
            return StrategySpecification.model_validate(extract(text))
        except ValidationError as error:
            raise AppError("SPECIFICATION_INVALID", _first_message(error), 422) from error

    async def generate_pine(self, specification: StrategySpecification, usage: Usage) -> PineGeneration:
        try:
            source = render_pine(specification.model_dump(mode="json"))
        except UnsupportedSpecification as error:
            raise AppError("SPECIFICATION_INCOMPLETE", str(error), 422) from error
        return PineGeneration(
            pine_script=source, change_summary="Generated from the specification by the rule-based mock"
        )

    async def fix_pine(
        self, specification: StrategySpecification, source: str, errors: str, usage: Usage
    ) -> PineGeneration:
        raise AppError("AI_NOT_CONFIGURED", "Repairing compiler errors needs AI_PROVIDER=anthropic", 409)


def _first_message(error: ValidationError) -> str:
    first = error.errors()[0]
    return f"{'.'.join(map(str, first['loc'])) or 'specification'}: {first['msg']}"


def _messages(turns: list[Turn]) -> list[BetaMessageParam]:
    return [cast(BetaMessageParam, {"role": role, "content": text}) for role, text in turns]


class AnthropicProvider:
    name = "anthropic"
    # Claude re-runs a request on another model if a safety classifier declines it.
    _FALLBACK: ClassVar[dict[str, Any]] = {
        "betas": ["server-side-fallback-2026-07-01"],
        "fallbacks": "default",
    }

    def __init__(self, settings: Settings) -> None:
        assert settings.anthropic_api_key
        self.model = settings.anthropic_model
        # The SDK retries rate limits, connection errors and 5xx responses with exponential backoff.
        self.client = anthropic.AsyncAnthropic(
            api_key=settings.anthropic_api_key.get_secret_value(),
            timeout=settings.ai_timeout_seconds,
            max_retries=2,
        )

    async def stream_chat(self, turns: list[Turn], usage: Usage) -> AsyncIterator[str]:
        try:
            async with self.client.beta.messages.stream(
                model=self.model,
                max_tokens=16_000,
                system=prompts.CHAT,
                output_config={"effort": "medium"},
                messages=_messages(turns),
                **self._FALLBACK,
            ) as stream:
                async for text in stream.text_stream:
                    yield text
                message = await stream.get_final_message()
        except anthropic.APIError as error:
            raise _translate(error) from error
        _record(usage, message)
        if message.stop_reason == "refusal":
            raise AppError("AI_DECLINED", "The AI declined this request. Try rephrasing it.", 422)

    async def _structured(
        self,
        output: type[ModelT],
        system: str,
        content: list[BetaMessageParam] | str,
        usage: Usage,
        max_tokens: int,
    ) -> ModelT:
        messages: list[BetaMessageParam] = (
            content if isinstance(content, list) else [{"role": "user", "content": content}]
        )
        problem = ""
        for _ in range(2):  # One retry when the output does not satisfy the schema or our own rules.
            try:
                message = await self.client.beta.messages.parse(
                    model=self.model,
                    max_tokens=max_tokens,
                    system=system + (f"\n\nYour previous answer was rejected: {problem}" if problem else ""),
                    output_config={"effort": "medium"},
                    messages=messages,
                    output_format=output,
                    **self._FALLBACK,
                )
            except anthropic.APIError as error:
                raise _translate(error) from error
            except ValidationError as error:
                problem = _first_message(error)
                continue
            _record(usage, message)
            if message.stop_reason == "refusal":
                raise AppError("AI_DECLINED", "The AI declined this request. Try rephrasing it.", 422)
            if message.stop_reason == "end_turn" and message.parsed_output is not None:
                return message.parsed_output
            problem = f"it ended with {message.stop_reason}"
        logger.warning(
            "structured output rejected", extra={"fields": {"output": output.__name__, "problem": problem}}
        )
        raise AppError(
            "AI_INVALID_OUTPUT", "The AI returned an unusable answer. Try again or add detail.", 502
        )

    async def extract_specification(self, turns: list[Turn], usage: Usage) -> StrategySpecification:
        messages = _messages(turns)
        return await self._structured(StrategySpecification, prompts.EXTRACT, messages, usage, 16_000)

    async def generate_pine(self, specification: StrategySpecification, usage: Usage) -> PineGeneration:
        content = f"<specification>\n{specification.model_dump_json(indent=2)}\n</specification>"
        return await self._structured(PineGeneration, prompts.GENERATE, content, usage, 20_000)

    async def fix_pine(
        self, specification: StrategySpecification, source: str, errors: str, usage: Usage
    ) -> PineGeneration:
        content = (
            f"<specification>\n{specification.model_dump_json(indent=2)}\n</specification>\n"
            f"<pine_script>\n{source}\n</pine_script>\n<compiler_errors>\n{errors}\n</compiler_errors>"
        )
        return await self._structured(PineGeneration, prompts.FIX, content, usage, 20_000)


def _record(usage: Usage, message: Any) -> None:
    counts = message.usage
    usage.input_tokens += (
        counts.input_tokens
        + (counts.cache_creation_input_tokens or 0)
        + (counts.cache_read_input_tokens or 0)
    )
    usage.output_tokens += counts.output_tokens
    usage.model = message.model


def _translate(error: anthropic.APIError) -> AppError:
    """Provider messages are logged, not returned: they can describe our account or configuration."""
    logger.error(
        "anthropic request failed",
        extra={"fields": {"error": type(error).__name__, "request_id": getattr(error, "request_id", None)}},
    )
    if isinstance(error, anthropic.RateLimitError):
        return AppError("AI_BUSY", "The AI service is busy. Try again in a minute.", 503)
    if isinstance(error, anthropic.APITimeoutError):
        return AppError("AI_TIMEOUT", "The AI took too long to answer. Try again.", 504)
    if isinstance(
        error, (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError)
    ):
        return AppError("AI_MISCONFIGURED", "The AI service is not configured correctly.", 503)
    return AppError("AI_UNAVAILABLE", "The AI service is unavailable. Try again later.", 503)


def create_provider(settings: Settings) -> AiProvider:
    return AnthropicProvider(settings) if settings.ai_provider == "anthropic" else MockProvider()


def parse_specification(data: dict[str, Any]) -> StrategySpecification:
    try:
        return StrategySpecification.model_validate(data)
    except ValidationError as error:
        raise AppError("SPECIFICATION_INVALID", _first_message(error), 422) from error
