import asyncio
import json
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from redis.asyncio import Redis
from sqlalchemy import Select, or_, select

from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.core.pagination import Page, PageParams, paginate
from app.core.redis import enforce_rate_limit, publish_changes
from app.database.models import Order, Strategy, StrategyDeployment, StrategyVersion, WebhookEvent, utcnow
from app.database.session import mark_system
from app.modules.auth.dependencies import RedisDep, SessionDep, Tenant, TenantDep
from app.modules.webhooks.domain import MAX_BODY_BYTES, TRADINGVIEW_IPS, EventStatus, SignalAction
from app.modules.webhooks.service import ingest, resolve_token
from app.workers.celery_app import wake_worker

router = APIRouter(tags=["Webhooks"])


class ReceiptResponse(BaseModel):
    status: str
    event_id: UUID
    error_code: str | None = None


class EventSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    event_id: str
    deployment_id: UUID
    strategy_name: str
    version_number: int
    source: str
    status: str
    action: str | None
    symbol: str | None
    signal_price: Decimal | None
    signal_time: datetime | None
    created_at: datetime
    completed_at: datetime | None
    duplicate_count: int
    error_code: str | None
    error_detail: str | None


class EventDetail(EventSummary):
    payload: dict[str, Any]
    timeline: list[Any]
    order_ids: list[UUID]


class TestSignal(BaseModel):
    action: SignalAction
    price: Decimal = Field(gt=0, lt=Decimal("1e15"))
    # Reuse an id to check that duplicates are ignored.
    event_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._:\-]{1,120}$")


async def _read_limited(request: Request) -> bytes:
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise AppError("PAYLOAD_TOO_LARGE", "The payload is too large", 413)
    return body


@router.post("/webhooks/tradingview/{deployment_token}", status_code=202)
async def receive_signal(
    deployment_token: str, request: Request, session: SessionDep, redis: RedisDep, background: BackgroundTasks
) -> ReceiptResponse:
    client = request.client.host if request.client else "-"
    if get_settings().webhook_ip_allowlist_enabled and client not in TRADINGVIEW_IPS:
        raise AppError("SOURCE_NOT_ALLOWED", "This source is not allowed", 403)
    await enforce_rate_limit(redis, "webhook-ip", client, limit=600)
    body = await _read_limited(request)
    mark_system(session)
    deployment = await resolve_token(session, deployment_token)
    # TradingView stops an alert after 15 triggers in 3 minutes, so 60 a minute is generous.
    await enforce_rate_limit(redis, "webhook", str(deployment.id), limit=60)
    receipt = await ingest(session, deployment, body, "TRADINGVIEW")
    background.add_task(_after_ingest, redis, receipt.workspace_id, receipt.queued)
    return ReceiptResponse(status=receipt.status, event_id=receipt.event_id, error_code=receipt.error_code)


async def _after_ingest(redis: Redis, workspace_id: UUID, queued: bool) -> None:
    if queued:
        await asyncio.to_thread(wake_worker)
    await publish_changes(redis, workspace_id, ["webhook-events"])


@router.post("/deployments/{deployment_id}/test-signal", status_code=202)
async def send_test_signal(
    deployment_id: UUID,
    body: TestSignal,
    tenant: TenantDep,
    session: SessionDep,
    redis: RedisDep,
    background: BackgroundTasks,
) -> ReceiptResponse:
    """Send a signal through the same intake path as TradingView, marked as TEST."""
    deployment = await session.scalar(
        select(StrategyDeployment).where(
            StrategyDeployment.id == deployment_id, StrategyDeployment.workspace_id == tenant.workspace_id
        )
    )
    if deployment is None:
        raise not_found("Deployment")
    if deployment.mode != "PAPER":
        raise AppError("SIMULATION_ONLY", "Test signals work only with paper deployments", 409)
    payload = {
        "schema_version": 1,
        "deployment_id": str(deployment.id),
        "strategy_version_id": str(deployment.strategy_version_id),
        "event_id": body.event_id or f"test-{uuid4()}",
        "symbol": deployment.symbol,
        "action": body.action.value,
        "signal_price": str(body.price),
        "signal_time": utcnow().isoformat(),
        "reason": "TEST_SIGNAL",
    }
    receipt = await ingest(session, deployment, json.dumps(payload).encode(), "TEST")
    background.add_task(_after_ingest, redis, receipt.workspace_id, receipt.queued)
    return ReceiptResponse(status=receipt.status, event_id=receipt.event_id, error_code=receipt.error_code)


def _events_query(tenant: Tenant) -> Select[WebhookEvent, str, int]:
    return (
        select(WebhookEvent, Strategy.name, StrategyVersion.version_number)
        .join(StrategyDeployment, StrategyDeployment.id == WebhookEvent.deployment_id)
        .join(Strategy, Strategy.id == StrategyDeployment.strategy_id)
        .join(StrategyVersion, StrategyVersion.id == StrategyDeployment.strategy_version_id)
        .where(WebhookEvent.workspace_id == tenant.workspace_id)
    )


def _summary(event: WebhookEvent, name: str, number: int) -> dict[str, Any]:
    fields = {key: getattr(event, key) for key in EventSummary.model_fields if hasattr(event, key)}
    return {**fields, "strategy_name": name, "version_number": number}


@router.get("/webhook-events")
async def list_events(
    tenant: TenantDep,
    session: SessionDep,
    page: PageParams,
    status: EventStatus | None = None,
    deployment_id: UUID | None = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> Page[EventSummary]:
    query = _events_query(tenant)
    if status is EventStatus.DUPLICATE:  # Duplicates are counted on the event they repeat.
        query = query.where(WebhookEvent.duplicate_count > 0)
    elif status:
        query = query.where(WebhookEvent.status == status.value)
    if deployment_id:
        query = query.where(WebhookEvent.deployment_id == deployment_id)
    if search:
        query = query.where(
            or_(
                WebhookEvent.event_id.icontains(search, autoescape=True),
                WebhookEvent.symbol.icontains(search, autoescape=True),
                Strategy.name.icontains(search, autoescape=True),
            )
        )
    if since:
        query = query.where(WebhookEvent.created_at >= since)
    if until:
        query = query.where(WebhookEvent.created_at < until)
    rows, total = await paginate(session, query.order_by(WebhookEvent.created_at.desc()), page)
    return Page(items=[EventSummary(**_summary(*row)) for row in rows], total=total)


@router.get("/webhook-events/{event_id}")
async def get_event(event_id: UUID, tenant: TenantDep, session: SessionDep) -> EventDetail:
    row = (await session.execute(_events_query(tenant).where(WebhookEvent.id == event_id))).first()
    if row is None:
        raise not_found("Event")
    orders = await session.scalars(
        select(Order.id).where(Order.webhook_event_id == event_id, Order.workspace_id == tenant.workspace_id)
    )
    event = row[0]
    return EventDetail(
        **_summary(*row), payload=event.payload, timeline=event.timeline, order_ids=list(orders)
    )
