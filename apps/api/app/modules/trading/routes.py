from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, not_found
from app.core.pagination import Page, PageParams, paginate
from app.core.redis import publish_changes
from app.database.models import Order, Position, Strategy, StrategyDeployment, Trade, TradingAccount, utcnow
from app.modules.auth.dependencies import RedisDep, SessionDep, Tenant, TenantDep
from app.modules.market_data.service import QuoteProvider
from app.modules.trading.domain import Direction, PositionState
from app.modules.trading.engine import TOPICS, cancel_order, close_position, lock_account
from app.modules.workspaces.service import audit, create_paper_account

router = APIRouter(tags=["Trading"])


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AccountOut(Out):
    id: UUID
    name: str
    mode: str
    currency: str
    status: str
    entries_frozen: bool
    initial_balance: Decimal
    cash_balance: Decimal
    commission_bps: Decimal
    spread_bps: Decimal
    slippage_bps: Decimal
    created_at: datetime


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    initial_balance: Decimal = Field(gt=0, le=Decimal(10_000_000), decimal_places=2)


class AccountCosts(BaseModel):
    commission_bps: Decimal = Field(ge=0, le=500)
    spread_bps: Decimal = Field(ge=0, le=500)
    slippage_bps: Decimal = Field(ge=0, le=500)


class PositionOut(BaseModel):
    id: UUID
    strategy_id: UUID
    strategy_name: str
    deployment_id: UUID
    mode: str
    symbol: str
    direction: str
    quantity: Decimal
    entry_price: Decimal
    mark_price: Decimal
    marked_at: datetime
    # Where mark_price came from: the last alert or live market data.
    mark_source: str
    stop_loss: Decimal | None
    take_profit: Decimal | None
    unrealized_pnl: Decimal
    opened_at: datetime


class OrderOut(BaseModel):
    id: UUID
    strategy_name: str
    mode: str
    symbol: str
    side: str
    intent: str
    order_type: str
    quantity: Decimal
    filled_quantity: Decimal
    limit_price: Decimal | None
    average_fill_price: Decimal | None
    status: str
    reason: str | None
    created_at: datetime


class TradeOut(BaseModel):
    id: UUID
    strategy_name: str
    mode: str
    symbol: str
    direction: str
    quantity: Decimal
    entry_price: Decimal
    exit_price: Decimal
    fees: Decimal
    net_pnl: Decimal
    return_pct: Decimal
    exit_reason: str
    opened_at: datetime
    closed_at: datetime


class CloseRequest(BaseModel):
    confirm: Literal[True]


Mode = Literal["PAPER", "TESTNET", "LIVE"]


def _joined(
    model: type[Order] | type[Trade], tenant: Tenant, strategy_id: UUID | None, mode: Mode | None
) -> Select:
    query = (
        select(model, Strategy.name, StrategyDeployment.mode)
        .join(StrategyDeployment, StrategyDeployment.id == model.deployment_id)
        .join(Strategy, Strategy.id == StrategyDeployment.strategy_id)
        .where(model.workspace_id == tenant.workspace_id)
    )
    if strategy_id:
        query = query.where(Strategy.id == strategy_id)
    return query.where(StrategyDeployment.mode == mode) if mode else query


def _fields(schema: type[BaseModel], row: object, **extra: object) -> dict[str, object]:
    return {**{name: getattr(row, name) for name in schema.model_fields if name not in extra}, **extra}


@router.get("/accounts", response_model=list[AccountOut])
async def list_accounts(tenant: TenantDep, session: SessionDep) -> list[TradingAccount]:
    query = select(TradingAccount).where(TradingAccount.workspace_id == tenant.workspace_id)
    return list(await session.scalars(query.order_by(TradingAccount.created_at)))


@router.post("/accounts", status_code=201, response_model=AccountOut)
async def create_account(body: AccountCreate, tenant: TenantDep, session: SessionDep) -> TradingAccount:
    """Create a virtual paper account. No real funds are involved."""
    account = await create_paper_account(session, tenant.workspace_id, body.name, body.initial_balance)
    audit(session, tenant.workspace_id, tenant.user.id, "PAPER_ACCOUNT_CREATED", "account", account.id)
    await session.commit()
    return account


async def _own_account(session: AsyncSession, tenant: Tenant, account_id: UUID) -> TradingAccount:
    exists = await session.scalar(
        select(TradingAccount.id).where(
            TradingAccount.id == account_id, TradingAccount.workspace_id == tenant.workspace_id
        )
    )
    if exists is None:
        raise not_found("Account")
    return await lock_account(session, account_id)


@router.put("/accounts/{account_id}/costs", response_model=AccountOut)
async def update_costs(
    account_id: UUID, body: AccountCosts, tenant: TenantDep, session: SessionDep
) -> TradingAccount:
    account = await _own_account(session, tenant, account_id)
    account.commission_bps, account.spread_bps, account.slippage_bps = (
        body.commission_bps,
        body.spread_bps,
        body.slippage_bps,
    )
    audit(
        session,
        tenant.workspace_id,
        tenant.user.id,
        "ACCOUNT_COSTS_CHANGED",
        "account",
        account.id,
        **body.model_dump(mode="json"),
    )
    await session.commit()
    return account


@router.get("/positions")
async def list_positions(
    tenant: TenantDep, session: SessionDep, strategy_id: UUID | None = None, mode: Mode | None = None
) -> list[PositionOut]:
    query = (
        select(Position, Strategy, StrategyDeployment)
        .join(StrategyDeployment, StrategyDeployment.id == Position.deployment_id)
        .join(Strategy, Strategy.id == StrategyDeployment.strategy_id)
        .where(Position.workspace_id == tenant.workspace_id, Position.status == "OPEN")
        .order_by(Position.created_at.desc())
    )
    if strategy_id:
        query = query.where(Strategy.id == strategy_id)
    if mode:
        query = query.where(StrategyDeployment.mode == mode)
    result = []
    for position, strategy, deployment in await session.execute(query):
        state = PositionState(Direction(position.direction), position.quantity, position.entry_price)
        result.append(
            PositionOut(
                **_fields(  # type: ignore[arg-type]
                    PositionOut,
                    position,
                    strategy_id=strategy.id,
                    strategy_name=strategy.name,
                    mode=deployment.mode,
                    mark_source="MARKET" if deployment.simulation_model == "MARKET_PRICE" else "LAST_SIGNAL",
                    unrealized_pnl=state.unrealized(position.mark_price),
                    opened_at=position.created_at,
                )
            )
        )
    return result


@router.post("/positions/{position_id}/close", status_code=204)
async def close(
    position_id: UUID,
    confirmation: CloseRequest,
    request: Request,
    tenant: TenantDep,
    session: SessionDep,
    redis: RedisDep,
) -> None:
    row = (
        await session.execute(
            select(Position, StrategyDeployment)
            .join(StrategyDeployment, StrategyDeployment.id == Position.deployment_id)
            .where(Position.id == position_id, Position.workspace_id == tenant.workspace_id)
        )
    ).first()
    if row is None:
        raise not_found("Position")
    position, deployment = row
    quote = None
    if deployment.simulation_model == "MARKET_PRICE":
        quotes: QuoteProvider = request.app.state.quotes
        quote = await quotes.get_quote(position.symbol)
        if quote is None or not quote.is_fresh(utcnow()):
            raise AppError("STALE_MARKET_DATA", "No fresh market price is available. Try again shortly.", 503)
    account = await lock_account(session, position.account_id)
    await session.refresh(position)  # A signal may have closed it while we waited for the lock.
    if position.status != "OPEN":
        raise AppError("POSITION_CLOSED", "The position is already closed", 409)
    reference = quote.price if quote else position.mark_price
    await close_position(session, account, deployment, position, reference, "MANUAL")
    audit(session, tenant.workspace_id, tenant.user.id, "POSITION_CLOSED_MANUALLY", "position", position.id)
    await session.commit()
    await publish_changes(redis, tenant.workspace_id, TOPICS)


@router.get("/orders")
async def list_orders(
    tenant: TenantDep,
    session: SessionDep,
    page: PageParams,
    strategy_id: UUID | None = None,
    mode: Mode | None = None,
    status: str | None = None,
) -> Page[OrderOut]:
    query = _joined(Order, tenant, strategy_id, mode)
    if status:
        query = query.where(Order.status == status)
    rows, total = await paginate(session, query.order_by(Order.created_at.desc()), page)
    return Page(
        items=[OrderOut(**_fields(OrderOut, o, strategy_name=n, mode=m)) for o, n, m in rows], total=total
    )  # type: ignore[arg-type]


@router.post("/orders/{order_id}/cancel", status_code=204)
async def cancel(order_id: UUID, tenant: TenantDep, session: SessionDep, redis: RedisDep) -> None:
    order = await session.scalar(
        select(Order).where(Order.id == order_id, Order.workspace_id == tenant.workspace_id)
    )
    if order is None:
        raise not_found("Order")
    await lock_account(session, order.account_id)
    await session.refresh(order)
    await cancel_order(session, order, "Cancelled by user")
    audit(session, tenant.workspace_id, tenant.user.id, "ORDER_CANCELLED", "order", order.id)
    await session.commit()
    await publish_changes(redis, tenant.workspace_id, TOPICS)


@router.get("/trades")
async def list_trades(
    tenant: TenantDep,
    session: SessionDep,
    page: PageParams,
    strategy_id: UUID | None = None,
    mode: Mode | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> Page[TradeOut]:
    query = _joined(Trade, tenant, strategy_id, mode)
    if since:
        query = query.where(Trade.closed_at >= since)
    if until:
        query = query.where(Trade.closed_at < until)
    rows, total = await paginate(session, query.order_by(Trade.closed_at.desc()), page)
    return Page(
        items=[TradeOut(**_fields(TradeOut, t, strategy_name=n, mode=m)) for t, n, m in rows], total=total
    )  # type: ignore[arg-type]
