from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, select

from app.core.errors import AppError, not_found
from app.core.pagination import Page, PageParams, paginate
from app.database.models import Conversation, Position, Strategy, StrategyDeployment, StrategyVersion, Trade
from app.modules.auth.dependencies import SessionDep, TenantDep
from app.modules.strategies.service import (
    add_version,
    archive,
    confirm_compiled,
    get_strategy,
    get_version,
    refresh_status,
)

router = APIRouter(prefix="/strategies", tags=["Strategies"])


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    strategy_id: UUID
    parent_version_id: UUID | None
    version_number: int
    specification: dict[str, Any]
    pine_script: str
    code_hash: str
    change_summary: str
    ai_provider: str | None
    ai_model: str | None
    validation_status: str
    validation_report: list[Any]
    user_confirmed_at: datetime | None
    created_at: datetime


class StrategyOut(BaseModel):
    id: UUID
    name: str
    description: str
    status: str
    created_at: datetime
    updated_at: datetime
    latest_version: int | None
    market_type: str | None
    symbol: str | None
    timeframe: str | None
    modes: list[str]
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    trade_count: int
    win_rate: Decimal | None
    # Largest fall in cumulative realized P&L, in account currency.
    max_drawdown: Decimal
    last_signal_time: datetime | None
    sparkline: list[Decimal]


class StrategyCreate(BaseModel):
    """A draft without code. With a conversation, code generated there becomes version 1 of this draft."""

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    conversation_id: UUID | None = None


class StrategyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class VersionCreate(BaseModel):
    parent_version_id: UUID
    # Omit to restore the parent as a new version.
    pine_script: str | None = Field(default=None, min_length=1, max_length=80_000)
    change_summary: str = Field(min_length=1, max_length=2000)


async def _describe(session: SessionDep, strategies: list[Strategy]) -> list[StrategyOut]:
    ids = [strategy.id for strategy in strategies]
    if not ids:
        return []
    latest = {
        version.strategy_id: version
        for version in await session.scalars(
            select(StrategyVersion)
            .where(StrategyVersion.strategy_id.in_(ids))
            .distinct(StrategyVersion.strategy_id)
            .order_by(StrategyVersion.strategy_id, StrategyVersion.version_number.desc())
        )
    }
    deployments: dict[UUID, list[StrategyDeployment]] = {}
    for deployment in await session.scalars(
        select(StrategyDeployment).where(StrategyDeployment.strategy_id.in_(ids))
    ):
        deployments.setdefault(deployment.strategy_id, []).append(deployment)
    pnls: dict[UUID, list[Decimal]] = {}
    for strategy_id, net in await session.execute(
        select(StrategyDeployment.strategy_id, Trade.net_pnl)
        .join(Trade, Trade.deployment_id == StrategyDeployment.id)
        .where(StrategyDeployment.strategy_id.in_(ids))
        .order_by(Trade.closed_at)
    ):
        pnls.setdefault(strategy_id, []).append(net)
    sign = case((Position.direction == "LONG", 1), else_=-1)
    unrealized: dict[UUID, Decimal] = {
        strategy_id: value
        for strategy_id, value in await session.execute(
            select(
                StrategyDeployment.strategy_id,
                func.sum((Position.mark_price - Position.entry_price) * Position.quantity * sign),
            )
            .join(Position, Position.deployment_id == StrategyDeployment.id)
            .where(StrategyDeployment.strategy_id.in_(ids), Position.status == "OPEN")
            .group_by(StrategyDeployment.strategy_id)
        )
    }
    result = []
    for strategy in strategies:
        version, running = latest.get(strategy.id), deployments.get(strategy.id, [])
        spec = version.specification if version else {}
        nets = pnls.get(strategy.id, [])
        curve = [sum(nets[: index + 1], Decimal(0)) for index in range(len(nets))]
        peak = fall = Decimal(0)
        for value in curve:
            peak = max(peak, value)
            fall = max(fall, peak - value)
        signals = [d.last_signal_time for d in running if d.last_signal_time]
        result.append(
            StrategyOut(
                id=strategy.id,
                name=strategy.name,
                description=strategy.description,
                status=strategy.status,
                created_at=strategy.created_at,
                updated_at=strategy.updated_at,
                latest_version=version.version_number if version else None,
                market_type=spec.get("market_type"),
                symbol=(spec.get("symbols") or [None])[0],
                timeframe=spec.get("timeframe"),
                modes=sorted({d.mode for d in running if d.status != "STOPPED"}),
                realized_pnl=curve[-1] if curve else Decimal(0),
                unrealized_pnl=(unrealized.get(strategy.id) or Decimal(0)).quantize(Decimal("0.00000001")),
                trade_count=len(nets),
                win_rate=Decimal(sum(net > 0 for net in nets)) / len(nets) * 100 if nets else None,
                max_drawdown=fall,
                last_signal_time=max(signals, default=None),
                sparkline=curve[-40:],
            )
        )
    return result


@router.get("")
async def list_strategies(
    tenant: TenantDep, session: SessionDep, page: PageParams, include_archived: bool = False
) -> Page[StrategyOut]:
    query = select(Strategy).where(Strategy.workspace_id == tenant.workspace_id)
    if not include_archived:
        query = query.where(Strategy.status != "ARCHIVED")
    rows, total = await paginate(session, query.order_by(Strategy.updated_at.desc()), page)
    return Page(items=await _describe(session, [row[0] for row in rows]), total=total)


@router.post("", status_code=201)
async def create_strategy(body: StrategyCreate, tenant: TenantDep, session: SessionDep) -> StrategyOut:
    conversation = None
    if body.conversation_id:
        conversation = await session.scalar(
            select(Conversation).where(
                Conversation.id == body.conversation_id, Conversation.workspace_id == tenant.workspace_id
            )
        )
        if conversation is None:
            raise not_found("Conversation")
        if conversation.strategy_id:
            raise AppError("ALREADY_SAVED", "This conversation already has a strategy", 409)
    strategy = Strategy(
        id=uuid4(),
        workspace_id=tenant.workspace_id,
        created_by=tenant.user.id,
        name=body.name,
        description=body.description,
        status="DRAFT",
    )
    session.add(strategy)
    await session.flush()
    if conversation:
        conversation.strategy_id, conversation.title = strategy.id, strategy.name
    await session.commit()
    return (await _describe(session, [strategy]))[0]


@router.get("/{strategy_id}")
async def read_strategy(strategy_id: UUID, tenant: TenantDep, session: SessionDep) -> StrategyOut:
    return (await _describe(session, [await get_strategy(session, tenant, strategy_id)]))[0]


@router.patch("/{strategy_id}")
async def update_strategy(
    strategy_id: UUID, body: StrategyUpdate, tenant: TenantDep, session: SessionDep
) -> StrategyOut:
    strategy = await get_strategy(session, tenant, strategy_id)
    if body.name is not None:
        strategy.name = body.name
    if body.description is not None:
        strategy.description = body.description
    await session.commit()
    return (await _describe(session, [strategy]))[0]


@router.post("/{strategy_id}/archive", status_code=204)
async def archive_strategy(strategy_id: UUID, tenant: TenantDep, session: SessionDep) -> Response:
    await archive(session, tenant, await get_strategy(session, tenant, strategy_id, lock=True))
    await session.commit()
    return Response(status_code=204)


@router.post("/{strategy_id}/restore")
async def restore_strategy(strategy_id: UUID, tenant: TenantDep, session: SessionDep) -> StrategyOut:
    strategy = await get_strategy(session, tenant, strategy_id, lock=True)
    if strategy.status != "ARCHIVED":
        raise AppError("NOT_ARCHIVED", "The strategy is not archived", 409)
    strategy.archived_at = None
    await refresh_status(session, strategy)
    await session.commit()
    return (await _describe(session, [strategy]))[0]


@router.post("/{strategy_id}/duplicate", status_code=201)
async def duplicate_strategy(strategy_id: UUID, tenant: TenantDep, session: SessionDep) -> StrategyOut:
    original = await get_strategy(session, tenant, strategy_id)
    version = await session.scalar(
        select(StrategyVersion)
        .where(StrategyVersion.strategy_id == original.id)
        .order_by(StrategyVersion.version_number.desc())
        .limit(1)
    )
    copy = Strategy(
        id=uuid4(),
        workspace_id=tenant.workspace_id,
        created_by=tenant.user.id,
        name=f"{original.name[:113]} (copy)",
        description=original.description,
        status="DRAFT",
    )
    session.add(copy)
    await session.flush()
    if version:
        await add_version(
            session,
            tenant,
            copy,
            specification=version.specification,
            pine_script=version.pine_script,
            change_summary=f"Copied from {original.name}, version {version.version_number}",
            provider=version.ai_provider,
            model=version.ai_model,
        )
    await session.commit()
    return (await _describe(session, [copy]))[0]


@router.get("/{strategy_id}/versions")
async def list_versions(strategy_id: UUID, tenant: TenantDep, session: SessionDep) -> list[VersionOut]:
    strategy = await get_strategy(session, tenant, strategy_id)
    versions = await session.scalars(
        select(StrategyVersion)
        .where(StrategyVersion.strategy_id == strategy.id)
        .order_by(StrategyVersion.version_number.desc())
    )
    return [VersionOut.model_validate(version) for version in versions]


@router.post("/{strategy_id}/versions", status_code=201)
async def create_version(
    strategy_id: UUID, body: VersionCreate, tenant: TenantDep, session: SessionDep
) -> VersionOut:
    """Save edited code, or restore an old version, as a new version."""
    strategy = await get_strategy(session, tenant, strategy_id, lock=True)
    parent = await get_version(session, tenant, body.parent_version_id)
    if parent.strategy_id != strategy.id:
        raise AppError("VERSION_MISMATCH", "That version belongs to another strategy", 409)
    version = await add_version(
        session,
        tenant,
        strategy,
        specification=parent.specification,
        pine_script=body.pine_script or parent.pine_script,
        change_summary=body.change_summary,
        parent_id=parent.id,
    )
    await session.commit()
    return VersionOut.model_validate(version)


@router.post("/{strategy_id}/versions/{version_id}/confirm-compiled")
async def confirm_version(
    strategy_id: UUID, version_id: UUID, tenant: TenantDep, session: SessionDep
) -> VersionOut:
    """The user states that this exact version compiled in TradingView."""
    version = await get_version(session, tenant, version_id)
    if version.strategy_id != strategy_id:
        raise AppError("VERSION_MISMATCH", "That version belongs to another strategy", 409)
    await confirm_compiled(session, tenant, version)
    await session.commit()
    return VersionOut.model_validate(version)
