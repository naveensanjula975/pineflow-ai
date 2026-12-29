import logging
from datetime import timedelta
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from app.core.redis import publish_changes
from app.database.models import (
    Notification,
    Order,
    OutboxEvent,
    Position,
    StrategyDeployment,
    WebhookEvent,
    utcnow,
)
from app.database.session import system_session
from app.modules.market_data.service import QuoteProvider
from app.modules.trading.domain import OrderStatus
from app.modules.trading.engine import (
    TOPICS,
    append_status,
    execute_signal,
    lock_account,
    on_price,
    snapshot_equity,
)
from app.modules.webhooks.domain import EventStatus

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 6
SessionFactory = async_sessionmaker[AsyncSession]


def _next_due():  # type: ignore[no-untyped-def]
    earlier = aliased(OutboxEvent)
    blocked = exists().where(
        earlier.ordering_key == OutboxEvent.ordering_key,
        earlier.status == "PENDING",
        or_(
            earlier.created_at < OutboxEvent.created_at,
            and_(earlier.created_at == OutboxEvent.created_at, earlier.id < OutboxEvent.id),
        ),
    )
    return (
        select(OutboxEvent)
        .where(OutboxEvent.status == "PENDING", OutboxEvent.available_at <= utcnow(), ~blocked)
        .order_by(OutboxEvent.created_at)
        .limit(1)
        .with_for_update(skip_locked=True, of=OutboxEvent)
    )


async def process_next(factory: SessionFactory, quotes: QuoteProvider, redis: Redis) -> bool:
    """Process one due event. The effects and the outbox status commit together, or not at all."""
    async with system_session(factory) as session:
        item = await session.scalar(_next_due())
        if item is None:
            return False
        item_id, workspace_id = item.id, item.workspace_id
        try:
            await _run_signal(session, item.aggregate_id, quotes)
            item.status, item.processed_at = "PROCESSED", utcnow()
            item.attempts += 1
            await session.commit()
        except Exception as error:
            await session.rollback()
            await _record_failure(factory, item_id, error)
    await publish_changes(redis, workspace_id, TOPICS)
    return True


async def _run_signal(session: AsyncSession, event_id: UUID, quotes: QuoteProvider) -> None:
    event = (
        await session.scalars(select(WebhookEvent).where(WebhookEvent.id == event_id).with_for_update())
    ).one()
    if event.status != EventStatus.QUEUED.value:
        return  # Already handled; a redelivered outbox record must have no effect.
    deployment = await session.get_one(StrategyDeployment, event.deployment_id)
    append_status(event, EventStatus.PROCESSING)
    # The network call happens before execute_signal takes the account lock.
    quote = (
        await quotes.get_quote(deployment.symbol) if deployment.simulation_model == "MARKET_PRICE" else None
    )
    outcome = await execute_signal(session, event, deployment, quote)
    append_status(event, outcome.status, outcome.detail)
    event.error_code, event.error_detail, event.completed_at = outcome.code, outcome.detail, utcnow()


async def _record_failure(factory: SessionFactory, item_id: UUID, error: Exception) -> None:
    logger.error("signal processing failed", exc_info=error, extra={"fields": {"outbox_id": str(item_id)}})
    async with system_session(factory) as session:
        item = await session.get_one(OutboxEvent, item_id, with_for_update=True)
        if item.status != "PENDING":
            return
        item.attempts += 1
        item.last_error = type(error).__name__
        if item.attempts < MAX_ATTEMPTS:
            item.available_at = utcnow() + timedelta(seconds=2**item.attempts)
        else:
            item.status = "DEAD"
            event = await session.get_one(WebhookEvent, item.aggregate_id)
            append_status(event, EventStatus.FAILED, "Gave up after repeated failures")
            event.error_code, event.completed_at = "PROCESSING_FAILED", utcnow()
            event.error_detail = "The signal could not be processed. Check open positions."
            session.add(
                Notification(
                    workspace_id=item.workspace_id,
                    kind="WEBHOOK_FAILED",
                    severity="ERROR",
                    title="A signal could not be processed",
                    body=f"{event.action} on {event.symbol} failed after {item.attempts} attempts. Check open positions.",
                )
            )
        await session.commit()


async def drain(factory: SessionFactory, quotes: QuoteProvider, redis: Redis, limit: int = 100) -> int:
    count = 0
    while count < limit and await process_next(factory, quotes, redis):
        count += 1
    return count


async def monitor_market(factory: SessionFactory, quotes: QuoteProvider, redis: Redis) -> int:
    """For market-price deployments: refresh marks, fire stops and targets, fill limit entries."""
    async with system_session(factory) as session:
        has_position = exists().where(
            Position.deployment_id == StrategyDeployment.id, Position.status == "OPEN"
        )
        has_order = exists().where(
            Order.deployment_id == StrategyDeployment.id, Order.status == OrderStatus.OPEN.value
        )
        rows = (
            await session.execute(
                select(StrategyDeployment.id, StrategyDeployment.symbol).where(
                    StrategyDeployment.simulation_model == "MARKET_PRICE", or_(has_position, has_order)
                )
            )
        ).all()
    prices = {symbol: await quotes.get_quote(symbol) for symbol in {symbol for _, symbol in rows}}
    updated = 0
    for deployment_id, symbol in rows:
        quote = prices[symbol]
        if quote is None or not quote.is_fresh(utcnow()):
            continue  # Never act on a missing or stale price.
        async with system_session(factory) as session:
            deployment = await session.get_one(StrategyDeployment, deployment_id)
            account = await lock_account(session, deployment.account_id)
            await session.refresh(deployment)
            filled = await on_price(session, account, deployment, quote.price, protect=True)
            await session.commit()
        await publish_changes(redis, deployment.workspace_id, TOPICS if filled else ["positions", "accounts"])
        updated += 1
    return updated


async def snapshot_accounts(factory: SessionFactory) -> int:
    """Periodic equity points for accounts with open positions, so charts show unrealized moves."""
    async with system_session(factory) as session:
        ids = list(
            await session.scalars(select(Position.account_id).where(Position.status == "OPEN").distinct())
        )
    for account_id in ids:
        async with system_session(factory) as session:
            await snapshot_equity(session, await lock_account(session, account_id))
            await session.commit()
    return len(ids)
