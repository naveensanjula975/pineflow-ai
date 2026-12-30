from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.database.models import (
    Order,
    OutboxEvent,
    Position,
    Strategy,
    StrategyDeployment,
    StrategyVersion,
    TradingAccount,
    WebhookEndpoint,
    utcnow,
)
from app.modules.auth.dependencies import SessionDep, Tenant, TenantDep, require_disclosure
from app.modules.market_data.service import is_market_symbol
from app.modules.strategies.service import get_strategy, get_version, refresh_status
from app.modules.trading.domain import quote_currency_matches, supports_short
from app.modules.trading.engine import cancel_order, kill_switch_on, lock_account
from app.modules.webhooks.domain import alert_template, hash_token, new_token, normalize_symbol
from app.modules.workspaces.service import audit

router = APIRouter(prefix="/deployments", tags=["Deployments"])


class DeploymentCreate(BaseModel):
    strategy_version_id: UUID
    account_id: UUID
    mode: Literal["PAPER", "TESTNET", "LIVE"] = "PAPER"
    simulation_model: Literal["SIGNAL_PRICE", "MARKET_PRICE"] = "SIGNAL_PRICE"
    symbol: str | None = Field(default=None, max_length=60)
    confirm: Literal[True]


class DeploymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    strategy_id: UUID
    strategy_version_id: UUID
    account_id: UUID
    mode: str
    status: str
    symbol: str
    simulation_model: str
    order_percent: Decimal
    fixed_quantity: Decimal | None
    stop_loss_pct: Decimal | None
    take_profit_pct: Decimal | None
    last_signal_time: datetime | None
    created_at: datetime


class DeploymentDetail(DeploymentOut):
    strategy_name: str
    version_number: int


class WebhookSetup(BaseModel):
    """The URL contains the secret token and is shown only in this response."""

    webhook_url: str
    alert_message: str


class DeploymentCreated(BaseModel):
    deployment: DeploymentOut
    webhook: WebhookSetup


class Check(BaseModel):
    name: str
    passed: bool
    detail: str


async def _get(session: AsyncSession, tenant: Tenant, deployment_id: UUID) -> StrategyDeployment:
    deployment = await session.scalar(
        select(StrategyDeployment).where(
            StrategyDeployment.id == deployment_id, StrategyDeployment.workspace_id == tenant.workspace_id
        )
    )
    if deployment is None:
        raise not_found("Deployment")
    return deployment


async def _account(session: AsyncSession, tenant: Tenant, account_id: UUID) -> TradingAccount:
    account = await session.scalar(
        select(TradingAccount).where(
            TradingAccount.id == account_id, TradingAccount.workspace_id == tenant.workspace_id
        )
    )
    if account is None:
        raise not_found("Account")
    return account


async def _issue_webhook(session: AsyncSession, deployment: StrategyDeployment) -> WebhookSetup:
    """Create a token and revoke any earlier one. Only its hash is stored."""
    await session.execute(
        update(WebhookEndpoint)
        .where(WebhookEndpoint.deployment_id == deployment.id, WebhookEndpoint.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    token = new_token()
    session.add(
        WebhookEndpoint(
            workspace_id=deployment.workspace_id, deployment_id=deployment.id, token_hash=hash_token(token)
        )
    )
    base = get_settings().webhook_public_base_url.rstrip("/")
    return WebhookSetup(
        webhook_url=f"{base}/api/v1/webhooks/tradingview/{token}",
        alert_message=alert_template(str(deployment.id), str(deployment.strategy_version_id)),
    )


def _percent(rule: dict[str, Any]) -> Decimal | None:
    return Decimal(rule["value"]) if rule["type"] == "PERCENT" else None


@router.get("")
async def list_deployments(
    tenant: TenantDep, session: SessionDep, strategy_id: UUID | None = None
) -> list[DeploymentDetail]:
    query = (
        select(StrategyDeployment, Strategy.name, StrategyVersion.version_number)
        .join(Strategy, Strategy.id == StrategyDeployment.strategy_id)
        .join(StrategyVersion, StrategyVersion.id == StrategyDeployment.strategy_version_id)
        .where(StrategyDeployment.workspace_id == tenant.workspace_id)
        .order_by(StrategyDeployment.created_at.desc())
    )
    if strategy_id:
        query = query.where(StrategyDeployment.strategy_id == strategy_id)
    return [
        DeploymentDetail(
            **DeploymentOut.model_validate(deployment).model_dump(), strategy_name=name, version_number=number
        )
        for deployment, name, number in await session.execute(query)
    ]


@router.post("", status_code=201)
async def create_deployment(
    body: DeploymentCreate, tenant: TenantDep, session: SessionDep
) -> DeploymentCreated:
    require_disclosure(tenant)
    if body.mode != "PAPER":
        raise AppError("MODE_NOT_AVAILABLE", "Only paper trading is available in this release", 409)
    if not get_settings().enable_paper_trading:
        raise AppError("PAPER_TRADING_DISABLED", "Paper trading is switched off", 409)
    version = await get_version(session, tenant, body.strategy_version_id)
    account = await _account(session, tenant, body.account_id)
    if version.validation_status == "STATIC_CHECK_FAILED":
        raise AppError(
            "STATIC_CHECK_FAILED", "This version failed its static checks and cannot be deployed", 409
        )
    strategy = await get_strategy(session, tenant, version.strategy_id, lock=True)
    if strategy.status == "ARCHIVED":
        raise AppError("STRATEGY_ARCHIVED", "Restore the strategy before deploying it", 409)

    spec = version.specification
    symbol = normalize_symbol(body.symbol or spec["symbols"][0])
    if ":" not in symbol:
        raise AppError("INVALID_SYMBOL", "Use the form EXCHANGE:TICKER", 422)
    if not quote_currency_matches(symbol, account.currency):
        raise AppError(
            "CURRENCY_MISMATCH", f"{symbol} is not quoted in {account.currency}, the account currency", 422
        )
    if spec["direction"] != "LONG" and not supports_short(symbol):
        raise AppError("SHORT_NOT_SUPPORTED", f"{symbol} is a spot market and cannot be sold short", 422)
    if body.simulation_model == "MARKET_PRICE" and not is_market_symbol(symbol):
        raise AppError(
            "MARKET_DATA_UNSUPPORTED", "Market-price simulation supports Binance spot symbols only", 422
        )

    sizing = spec["position_sizing"]
    fixed = sizing["type"] == "FIXED_QUANTITY"
    deployment = StrategyDeployment(
        id=uuid4(),
        workspace_id=tenant.workspace_id,
        strategy_id=strategy.id,
        strategy_version_id=version.id,
        account_id=account.id,
        mode="PAPER",
        status="ACTIVE",
        symbol=symbol,
        simulation_model=body.simulation_model,
        order_percent=Decimal(100) if fixed else Decimal(sizing["value"]),
        fixed_quantity=Decimal(sizing["value"]) if fixed else None,
        stop_loss_pct=_percent(spec["stop_loss"]),
        take_profit_pct=_percent(spec["take_profit"]),
        max_additions=spec["pyramiding"],
        created_by=tenant.user.id,
    )
    session.add(deployment)
    await session.flush()
    webhook = await _issue_webhook(session, deployment)
    await refresh_status(session, strategy)
    audit(
        session,
        tenant.workspace_id,
        tenant.user.id,
        "DEPLOYMENT_CREATED",
        "deployment",
        deployment.id,
        mode="PAPER",
        symbol=symbol,
    )
    await session.commit()
    return DeploymentCreated(deployment=DeploymentOut.model_validate(deployment), webhook=webhook)


@router.get("/{deployment_id}", response_model=DeploymentOut)
async def read_deployment(deployment_id: UUID, tenant: TenantDep, session: SessionDep) -> StrategyDeployment:
    return await _get(session, tenant, deployment_id)


async def _set_status(
    session: AsyncSession, tenant: Tenant, deployment: StrategyDeployment, status: str
) -> None:
    deployment.status = status
    await refresh_status(session, await get_strategy(session, tenant, deployment.strategy_id, lock=True))
    audit(session, tenant.workspace_id, tenant.user.id, f"DEPLOYMENT_{status}", "deployment", deployment.id)


@router.post("/{deployment_id}/pause", response_model=DeploymentOut)
async def pause(deployment_id: UUID, tenant: TenantDep, session: SessionDep) -> StrategyDeployment:
    """Block new entries. Exit signals and protective stops keep working."""
    deployment = await _get(session, tenant, deployment_id)
    await lock_account(session, deployment.account_id)
    await session.refresh(deployment)
    if deployment.status != "ACTIVE":
        raise AppError("NOT_ACTIVE", "Only an active deployment can be paused", 409)
    await _set_status(session, tenant, deployment, "PAUSED")
    await session.commit()
    return deployment


@router.post("/{deployment_id}/resume", response_model=DeploymentOut)
async def resume(deployment_id: UUID, tenant: TenantDep, session: SessionDep) -> StrategyDeployment:
    deployment = await _get(session, tenant, deployment_id)
    await lock_account(session, deployment.account_id)
    await session.refresh(deployment)
    if deployment.status != "PAUSED":
        raise AppError("NOT_PAUSED", "Only a paused deployment can be resumed", 409)
    await _set_status(session, tenant, deployment, "ACTIVE")
    await session.commit()
    return deployment


@router.post("/{deployment_id}/stop", response_model=DeploymentOut)
async def stop(deployment_id: UUID, tenant: TenantDep, session: SessionDep) -> StrategyDeployment:
    """End a deployment for good and revoke its webhook. Refused while a position is open."""
    deployment = await _get(session, tenant, deployment_id)
    await lock_account(session, deployment.account_id)
    await session.refresh(deployment)
    if deployment.status == "STOPPED":
        raise AppError("ALREADY_STOPPED", "The deployment is already stopped", 409)
    if await session.scalar(
        select(func.count())
        .select_from(Position)
        .where(Position.deployment_id == deployment.id, Position.status == "OPEN")
    ):
        raise AppError("POSITION_OPEN", "Close the open position before stopping", 409)
    if await session.scalar(
        select(func.count())
        .select_from(OutboxEvent)
        .where(OutboxEvent.ordering_key == deployment.id, OutboxEvent.status == "PENDING")
    ):
        raise AppError("SIGNALS_PENDING", "A signal is still being processed. Try again in a moment.", 409)
    for order in list(
        await session.scalars(
            select(Order).where(Order.deployment_id == deployment.id, Order.status == "OPEN")
        )
    ):
        await cancel_order(session, order, "Deployment stopped")
    await session.execute(
        update(WebhookEndpoint)
        .where(WebhookEndpoint.deployment_id == deployment.id, WebhookEndpoint.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    await _set_status(session, tenant, deployment, "STOPPED")
    await session.commit()
    return deployment


@router.post("/{deployment_id}/rotate-token")
async def rotate_token(deployment_id: UUID, tenant: TenantDep, session: SessionDep) -> WebhookSetup:
    """Replace the webhook URL. The previous URL stops working immediately."""
    deployment = await _get(session, tenant, deployment_id)
    if deployment.status == "STOPPED":
        raise AppError("DEPLOYMENT_STOPPED", "This deployment has been stopped", 409)
    webhook = await _issue_webhook(session, deployment)
    audit(session, tenant.workspace_id, tenant.user.id, "WEBHOOK_TOKEN_ROTATED", "deployment", deployment.id)
    await session.commit()
    return webhook


@router.post("/{deployment_id}/preflight")
async def preflight(deployment_id: UUID, tenant: TenantDep, session: SessionDep) -> list[Check]:
    deployment = await _get(session, tenant, deployment_id)
    account = await _account(session, tenant, deployment.account_id)
    version = await get_version(session, tenant, deployment.strategy_version_id)
    active_webhook = await session.scalar(
        select(func.count())
        .select_from(WebhookEndpoint)
        .where(WebhookEndpoint.deployment_id == deployment.id, WebhookEndpoint.revoked_at.is_(None))
    )
    public = get_settings().webhook_public_base_url.startswith("https://")
    compiled = version.validation_status == "USER_CONFIRMED_COMPILED"
    halted = account.entries_frozen or await kill_switch_on(session)
    return [
        Check(
            name="Deployment active",
            passed=deployment.status == "ACTIVE",
            detail=f"Status is {deployment.status.lower()}",
        ),
        Check(
            name="Webhook issued",
            passed=bool(active_webhook),
            detail="A webhook URL is active" if active_webhook else "Rotate the token to get a URL",
        ),
        Check(
            name="Public HTTPS address",
            passed=public,
            detail="TradingView can reach this server"
            if public
            else "TradingView cannot reach this address. Use a tunnel or deploy the API.",
        ),
        Check(
            name="Compiled in TradingView",
            passed=compiled,
            detail="You confirmed this version compiles"
            if compiled
            else "Compile the script in TradingView, then confirm it here",
        ),
        Check(
            name="Entries allowed",
            passed=not halted,
            detail="A kill switch is on" if halted else "No kill switch is on",
        ),
    ]
