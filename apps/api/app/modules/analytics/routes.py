"""Read-only statistics computed from trades and equity snapshots.

One currency per response: amounts in different currencies are never added together.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select

from app.core.errors import AppError
from app.database.models import (
    EquitySnapshot,
    Position,
    Strategy,
    StrategyDeployment,
    Trade,
    TradingAccount,
    utcnow,
)
from app.modules.analytics.domain import drawdown_series, max_drawdown, trade_stats
from app.modules.auth.dependencies import SessionDep, Tenant, TenantDep
from app.modules.trading.engine import position_state

router = APIRouter(prefix="/analytics", tags=["Analytics"])
ZERO = Decimal(0)


class Filters:
    def __init__(
        self,
        mode: Literal["PAPER", "TESTNET", "LIVE"] = "PAPER",
        account_id: UUID | None = None,
        strategy_id: UUID | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> None:
        self.mode, self.account_id, self.strategy_id, self.since, self.until = (
            mode,
            account_id,
            strategy_id,
            since,
            until,
        )


FilterDep = Annotated[Filters, Depends()]


class Overview(BaseModel):
    currency: str
    # Account-level figures are null when a single strategy is selected.
    equity: Decimal | None
    available: Decimal | None
    total_return_pct: Decimal | None
    max_drawdown_pct: Decimal | None
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    win_rate: Decimal | None
    profit_factor: Decimal | None
    average_trade: Decimal | None
    total_trades: int
    winning_trades: int
    losing_trades: int
    active_strategies: int
    open_positions: int


class EquityPoint(BaseModel):
    time: datetime
    equity: Decimal


class DrawdownPoint(BaseModel):
    time: datetime
    drawdown_pct: Decimal


class DailyPnl(BaseModel):
    day: date
    net_pnl: Decimal
    cumulative: Decimal


class StrategyPerformance(BaseModel):
    strategy_id: UUID
    name: str
    net_pnl: Decimal
    total_trades: int
    win_rate: Decimal | None
    profit_factor: Decimal | None


class Exposure(BaseModel):
    symbol: str
    notional: Decimal


async def _accounts(session: SessionDep, tenant: Tenant, filters: Filters) -> list[TradingAccount]:
    query = select(TradingAccount).where(
        TradingAccount.workspace_id == tenant.workspace_id, TradingAccount.mode == filters.mode
    )
    if filters.account_id:
        query = query.where(TradingAccount.id == filters.account_id)
    accounts = list(await session.scalars(query))
    if len({account.currency for account in accounts}) > 1:
        raise AppError("MIXED_CURRENCIES", "Choose one account: these accounts use different currencies", 409)
    return accounts


async def _trades(
    session: SessionDep, tenant: Tenant, filters: Filters, accounts: list[TradingAccount]
) -> list[Trade]:
    query = select(Trade).where(
        Trade.workspace_id == tenant.workspace_id, Trade.account_id.in_([a.id for a in accounts])
    )
    if filters.strategy_id:
        query = query.join(StrategyDeployment, StrategyDeployment.id == Trade.deployment_id).where(
            StrategyDeployment.strategy_id == filters.strategy_id
        )
    if filters.since:
        query = query.where(Trade.closed_at >= filters.since)
    if filters.until:
        query = query.where(Trade.closed_at < filters.until)
    return list(await session.scalars(query.order_by(Trade.closed_at)))


async def _equity_curve(
    session: SessionDep, filters: Filters, accounts: list[TradingAccount]
) -> list[EquityPoint]:
    """Sum the latest known equity of every account at each snapshot time."""
    ids = [account.id for account in accounts]
    query = select(EquitySnapshot).where(EquitySnapshot.account_id.in_(ids))
    if filters.until:
        query = query.where(EquitySnapshot.created_at < filters.until)
    latest: dict[UUID, Decimal] = {}
    points: list[EquityPoint] = []
    opening: Decimal | None = None
    for snapshot in await session.scalars(query.order_by(EquitySnapshot.created_at)):
        if snapshot.account_id not in latest and points:
            # A later account adds capital, not profit: lift the earlier points so the curve has no jump.
            for point in points:
                point.equity += snapshot.equity
            if opening is not None:
                opening += snapshot.equity
        latest[snapshot.account_id] = snapshot.equity
        total = sum(latest.values(), ZERO)
        if filters.since and snapshot.created_at < filters.since:
            opening = total
        else:
            points.append(EquityPoint(time=snapshot.created_at, equity=total))
    if filters.since and opening is not None:
        points.insert(0, EquityPoint(time=filters.since, equity=opening))
    return points


@router.get("/overview")
async def overview(filters: FilterDep, tenant: TenantDep, session: SessionDep) -> Overview:
    accounts = await _accounts(session, tenant, filters)
    ids = [account.id for account in accounts]
    query = select(Position).where(
        Position.workspace_id == tenant.workspace_id, Position.account_id.in_(ids), Position.status == "OPEN"
    )
    active = select(func.count(func.distinct(StrategyDeployment.strategy_id))).where(
        StrategyDeployment.workspace_id == tenant.workspace_id,
        StrategyDeployment.status == "ACTIVE",
        StrategyDeployment.account_id.in_(ids),
    )
    if filters.strategy_id:
        query = query.join(StrategyDeployment, StrategyDeployment.id == Position.deployment_id).where(
            StrategyDeployment.strategy_id == filters.strategy_id
        )
        active = active.where(StrategyDeployment.strategy_id == filters.strategy_id)
    states = [(position_state(p), p.mark_price) for p in await session.scalars(query)]
    unrealized = sum((state.unrealized(mark) for state, mark in states), ZERO)
    stats = trade_stats(trade.net_pnl for trade in await _trades(session, tenant, filters, accounts))

    equity = available = total_return = drawdown = None
    if accounts and not filters.strategy_id:
        cash = sum((account.cash_balance for account in accounts), ZERO)
        initial = sum((account.initial_balance for account in accounts), ZERO)
        equity = cash + unrealized
        available = cash + min(unrealized, ZERO) - sum((state.margin for state, _ in states), ZERO)
        curve = [point.equity for point in await _equity_curve(session, filters, accounts)]
        base = curve[0] if filters.since and curve else initial
        end = curve[-1] if filters.until and curve else equity
        total_return = (end - base) / base * 100
        drawdown = max_drawdown(curve if filters.until else [*curve, equity])
    return Overview(
        currency=accounts[0].currency if accounts else "USDT",
        equity=equity,
        available=available,
        total_return_pct=total_return,
        max_drawdown_pct=drawdown,
        realized_pnl=stats["net_pnl"],
        unrealized_pnl=unrealized,
        win_rate=stats["win_rate"],
        profit_factor=stats["profit_factor"],
        average_trade=stats["average_trade"],
        total_trades=stats["total_trades"],
        winning_trades=stats["winning_trades"],
        losing_trades=stats["losing_trades"],
        active_strategies=await session.scalar(active) or 0,
        open_positions=len(states),
    )


@router.get("/equity")
async def equity(filters: FilterDep, tenant: TenantDep, session: SessionDep) -> list[EquityPoint]:
    return await _equity_curve(session, filters, await _accounts(session, tenant, filters))


@router.get("/drawdown")
async def drawdown(filters: FilterDep, tenant: TenantDep, session: SessionDep) -> list[DrawdownPoint]:
    points = await _equity_curve(session, filters, await _accounts(session, tenant, filters))
    falls = drawdown_series([point.equity for point in points])
    return [
        DrawdownPoint(time=point.time, drawdown_pct=fall) for point, fall in zip(points, falls, strict=True)
    ]


@router.get("/pnl")
async def pnl(filters: FilterDep, tenant: TenantDep, session: SessionDep) -> list[DailyPnl]:
    """Net realized P&L per day in the user's timezone. Days without trades are included as zero."""
    zone = ZoneInfo(tenant.user.timezone)
    days: dict[date, Decimal] = defaultdict(lambda: ZERO)
    for trade in await _trades(session, tenant, filters, await _accounts(session, tenant, filters)):
        days[trade.closed_at.astimezone(zone).date()] += trade.net_pnl
    if not days:
        return []
    result, cumulative, day = [], ZERO, min(days)
    last = max(
        max(days), min((filters.until or utcnow()).astimezone(zone).date(), utcnow().astimezone(zone).date())
    )
    while day <= last:
        value = days.get(day, ZERO)
        cumulative += value
        result.append(DailyPnl(day=day, net_pnl=value, cumulative=cumulative))
        day += timedelta(days=1)
    return result


@router.get("/strategies")
async def strategies(filters: FilterDep, tenant: TenantDep, session: SessionDep) -> list[StrategyPerformance]:
    trades = await _trades(session, tenant, filters, await _accounts(session, tenant, filters))
    names: dict[UUID, tuple[UUID, str]] = {
        deployment_id: (strategy_id, name)
        for deployment_id, strategy_id, name in await session.execute(
            select(StrategyDeployment.id, Strategy.id, Strategy.name)
            .join(Strategy, Strategy.id == StrategyDeployment.strategy_id)
            .where(StrategyDeployment.workspace_id == tenant.workspace_id)
        )
    }
    grouped: dict[tuple[UUID, str], list[Decimal]] = defaultdict(list)
    for trade in trades:
        grouped[names[trade.deployment_id]].append(trade.net_pnl)
    result = []
    for (strategy_id, name), values in grouped.items():
        stats = trade_stats(values)
        result.append(
            StrategyPerformance(
                strategy_id=strategy_id,
                name=name,
                net_pnl=stats["net_pnl"],
                total_trades=stats["total_trades"],
                win_rate=stats["win_rate"],
                profit_factor=stats["profit_factor"],
            )
        )
    return sorted(result, key=lambda item: item.net_pnl, reverse=True)


@router.get("/exposure")
async def exposure(filters: FilterDep, tenant: TenantDep, session: SessionDep) -> list[Exposure]:
    accounts = await _accounts(session, tenant, filters)
    totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for position in await session.scalars(
        select(Position).where(
            Position.workspace_id == tenant.workspace_id,
            Position.status == "OPEN",
            Position.account_id.in_([account.id for account in accounts]),
        )
    ):
        totals[position.symbol] += position_state(position).margin
    return [
        Exposure(symbol=symbol, notional=value)
        for symbol, value in sorted(totals.items(), key=lambda i: -i[1])
    ]
