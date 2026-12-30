from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel
from sqlalchemy import Select, select

from app.core.errors import AppError, not_found
from app.core.pagination import Page, PageParams, paginate
from app.database.models import BacktestRun, BacktestTrade, Strategy, StrategyVersion
from app.modules.analytics.domain import max_drawdown, trade_stats
from app.modules.auth.dependencies import SessionDep, Tenant, TenantDep
from app.modules.backtesting.domain import UnsupportedCsv, parse_trades_csv
from app.modules.strategies.service import get_version

router = APIRouter(prefix="/backtests", tags=["Backtesting"])
MAX_BYTES = 5 * 1024 * 1024


class BacktestOut(BaseModel):
    id: UUID
    strategy_id: UUID
    strategy_name: str
    strategy_version_id: UUID
    version_number: int
    filename: str
    currency: str | None
    initial_capital: Decimal
    metrics: dict[str, Any]
    created_at: datetime


class CurvePoint(BaseModel):
    trade_number: int
    exit_time: datetime
    equity: Decimal


class BacktestDetail(BacktestOut):
    equity_curve: list[CurvePoint]


def _query(tenant: Tenant) -> Select[BacktestRun, UUID, str, int]:
    return (
        select(BacktestRun, Strategy.id, Strategy.name, StrategyVersion.version_number)
        .join(StrategyVersion, StrategyVersion.id == BacktestRun.strategy_version_id)
        .join(Strategy, Strategy.id == StrategyVersion.strategy_id)
        .where(BacktestRun.workspace_id == tenant.workspace_id)
    )


def _fields(run: BacktestRun, strategy_id: UUID, name: str, number: int) -> dict[str, Any]:
    return {
        "id": run.id,
        "strategy_id": strategy_id,
        "strategy_name": name,
        "strategy_version_id": run.strategy_version_id,
        "version_number": number,
        "filename": run.filename,
        "currency": run.currency,
        "initial_capital": run.initial_capital,
        "metrics": run.metrics,
        "created_at": run.created_at,
    }


@router.post("/import", status_code=201)
async def import_backtest(
    tenant: TenantDep,
    session: SessionDep,
    file: Annotated[UploadFile, File()],
    strategy_version_id: Annotated[UUID, Form()],
    initial_capital: Annotated[Decimal, Form(gt=0, le=Decimal(1_000_000_000))],
) -> BacktestDetail:
    """Import TradingView's 'List of trades' CSV. Statistics are recomputed from the trades."""
    version = await get_version(session, tenant, strategy_version_id)
    content = await file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise AppError("FILE_TOO_LARGE", "The file is larger than 5 MB", 413)
    try:
        result = parse_trades_csv(content.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise AppError("UNSUPPORTED_CSV", "The file is not UTF-8 text", 422) from None
    except UnsupportedCsv as error:
        raise AppError("UNSUPPORTED_CSV", str(error), 422) from error

    ordered = sorted(result.trades, key=lambda trade: (trade.exit_time, trade.number))
    equity = [initial_capital]
    for trade in ordered:
        equity.append(equity[-1] + trade.net_profit)
    stats = trade_stats(trade.net_profit for trade in ordered)
    metrics = {key: str(value) if isinstance(value, Decimal) else value for key, value in stats.items()}
    # Measured on closed trades, so it can be smaller than TradingView's intrabar figure.
    metrics["max_drawdown_pct"] = str(max_drawdown(equity))
    metrics["net_profit_pct"] = str(stats["net_pnl"] / initial_capital * 100)
    metrics["open_trades_skipped"] = result.open_trades_skipped
    run = BacktestRun(
        id=uuid4(),
        workspace_id=tenant.workspace_id,
        strategy_version_id=version.id,
        filename=(file.filename or "trades.csv")[:200],
        currency=result.currency,
        initial_capital=initial_capital,
        metrics=metrics,
    )
    session.add(run)
    await session.flush()
    session.add_all(
        BacktestTrade(
            workspace_id=tenant.workspace_id,
            backtest_run_id=run.id,
            trade_number=trade.number,
            direction=trade.direction,
            entry_time=trade.entry_time,
            exit_time=trade.exit_time,
            entry_price=trade.entry_price,
            exit_price=trade.exit_price,
            quantity=trade.quantity,
            net_profit=trade.net_profit,
        )
        for trade in ordered
    )
    await session.commit()
    return await read_backtest(run.id, tenant, session)


@router.get("")
async def list_backtests(
    tenant: TenantDep, session: SessionDep, page: PageParams, strategy_id: UUID | None = None
) -> Page[BacktestOut]:
    query = _query(tenant)
    if strategy_id:
        query = query.where(Strategy.id == strategy_id)
    rows, total = await paginate(session, query.order_by(BacktestRun.created_at.desc()), page)
    return Page(items=[BacktestOut(**_fields(*row)) for row in rows], total=total)


@router.get("/{backtest_id}")
async def read_backtest(backtest_id: UUID, tenant: TenantDep, session: SessionDep) -> BacktestDetail:
    row = (await session.execute(_query(tenant).where(BacktestRun.id == backtest_id))).first()
    if row is None:
        raise not_found("Backtest")
    equity, curve = row[0].initial_capital, []
    trades = select(BacktestTrade).where(BacktestTrade.backtest_run_id == backtest_id)
    for trade in await session.scalars(trades.order_by(BacktestTrade.exit_time, BacktestTrade.trade_number)):
        equity += trade.net_profit
        curve.append(CurvePoint(trade_number=trade.trade_number, exit_time=trade.exit_time, equity=equity))
    return BacktestDetail(**_fields(*row), equity_curve=curve)
