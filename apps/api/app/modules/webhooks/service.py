import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.database.models import OutboxEvent, StrategyDeployment, WebhookEndpoint, WebhookEvent, utcnow
from app.modules.webhooks.domain import (
    EventStatus,
    Signal,
    SignalError,
    decode_body,
    hash_token,
    parse_signal,
)

logger = logging.getLogger(__name__)
SIGNAL_TOPIC = "signal.received"


@dataclass(frozen=True)
class Receipt:
    status: str
    event_id: UUID
    workspace_id: UUID
    queued: bool
    error_code: str | None = None


async def resolve_token(session: AsyncSession, token: str) -> StrategyDeployment:
    deployment = await session.scalar(
        select(StrategyDeployment)
        .join(WebhookEndpoint, WebhookEndpoint.deployment_id == StrategyDeployment.id)
        .where(WebhookEndpoint.token_hash == hash_token(token), WebhookEndpoint.revoked_at.is_(None))
    )
    if deployment is None:
        raise AppError("UNKNOWN_WEBHOOK", "Unknown or revoked webhook", 404)
    return deployment


def _check_target(signal: Signal, deployment: StrategyDeployment) -> None:
    if signal.deployment_id != str(deployment.id):
        raise SignalError("DEPLOYMENT_MISMATCH", "The payload names a different deployment")
    if signal.strategy_version_id != str(deployment.strategy_version_id):
        raise SignalError("STALE_VERSION", "The alert was created for a different strategy version")
    if signal.symbol != deployment.symbol:
        raise SignalError("SYMBOL_MISMATCH", f"Expected {deployment.symbol} but received {signal.symbol}")
    if deployment.status == "STOPPED":
        raise SignalError("DEPLOYMENT_STOPPED", "This deployment has been stopped")
    if deployment.status == "PAUSED" and signal.action.is_entry:
        raise SignalError("DEPLOYMENT_PAUSED", "New entries are paused")


async def ingest(session: AsyncSession, deployment: StrategyDeployment, body: bytes, source: str) -> Receipt:
    """Store the signal and its outbox record in one transaction. Commits.

    Invalid bodies are stored as REJECTED so users can debug their alerts, and are answered with 2xx
    by the route: TradingView retries 5xx responses and resending the same bad body cannot help.
    """
    steps: list[dict[str, Any]] = []

    def step(status: EventStatus, note: str | None = None) -> None:
        steps.append({"status": status.value, "at": utcnow().isoformat(), "note": note})

    step(EventStatus.RECEIVED)
    signal: Signal | None = None
    error: SignalError | None = None
    try:
        signal = parse_signal(decode_body(body))
        _check_target(signal, deployment)
        step(EventStatus.VALIDATED)
        step(EventStatus.QUEUED)
    except SignalError as caught:
        error = caught
        step(EventStatus.REJECTED, caught.message)

    values: dict[str, Any] = {
        "id": uuid4(),
        "workspace_id": deployment.workspace_id,
        "deployment_id": deployment.id,
        # A rejected signal must not claim its event id, or a corrected alert would look like a duplicate.
        "event_id": signal.event_id if signal and not error else f"rejected:{uuid4()}",
        "source": source,
        "status": steps[-1]["status"],
        "action": signal.action.value if signal else None,
        "symbol": signal.symbol if signal else None,
        "signal_price": signal.signal_price if signal else None,
        "signal_time": signal.signal_time if signal else None,
        # Only recognised fields are kept; raw bodies could contain something a user should not have sent.
        "payload": {
            "sender_event_id": signal.event_id,
            "order_type": signal.order_type,
            "quantity": str(signal.quantity) if signal.quantity else None,
            "limit_price": str(signal.limit_price) if signal.limit_price else None,
            "reason": signal.reason,
        }
        if signal
        else {"unparsed_bytes": len(body)},
        "timeline": steps,
        "error_code": error.code if error else None,
        "error_detail": error.message if error else None,
        "completed_at": utcnow() if error else None,
    }
    created = await session.scalar(
        insert(WebhookEvent)
        .values(**values)
        .on_conflict_do_nothing(index_elements=[WebhookEvent.deployment_id, WebhookEvent.event_id])
        .returning(WebhookEvent.id)
    )
    if created is None:
        original = await session.scalar(
            update(WebhookEvent)
            .where(WebhookEvent.deployment_id == deployment.id, WebhookEvent.event_id == values["event_id"])
            .values(duplicate_count=WebhookEvent.duplicate_count + 1)
            .returning(WebhookEvent.id)
        )
        await session.commit()
        assert original is not None
        return Receipt(EventStatus.DUPLICATE.value, original, deployment.workspace_id, queued=False)

    if error is None:
        session.add(
            OutboxEvent(
                workspace_id=deployment.workspace_id,
                topic=SIGNAL_TOPIC,
                aggregate_id=created,
                ordering_key=deployment.id,
            )
        )
    await session.commit()
    return Receipt(
        values["status"], created, deployment.workspace_id, error is None, error.code if error else None
    )
