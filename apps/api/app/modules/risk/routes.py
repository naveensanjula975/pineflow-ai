from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, not_found
from app.core.pagination import Page, PageParams, paginate
from app.core.redis import publish_changes
from app.database.models import RiskDecisionRecord, RiskProfile, SystemSetting, TradingAccount, utcnow
from app.modules.auth.dependencies import RedisDep, SessionDep, Tenant, TenantDep
from app.modules.trading.engine import KILL_SWITCH_KEY, kill_switch_on, lock_account
from app.modules.webhooks.domain import normalize_symbol
from app.modules.workspaces.service import audit

router = APIRouter(prefix="/risk", tags=["Risk"])

Money = Annotated[Decimal, Field(gt=0, le=Decimal(1_000_000_000))]
Clock = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class RiskSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    max_position_notional: Money
    max_risk_per_trade_pct: Decimal = Field(gt=0, le=100)
    max_daily_trades: int = Field(ge=1, le=1000)
    max_daily_loss: Money
    max_total_exposure: Money
    max_open_positions: int = Field(ge=1, le=100)
    max_symbol_exposure: Money
    max_drawdown_pct: Decimal = Field(gt=0, le=100)
    max_signal_age_seconds: int = Field(ge=5, le=3600)
    allowed_symbols: list[Annotated[str, AfterValidator(normalize_symbol)]] = Field(max_length=100)
    session_start_utc: Clock | None
    session_end_utc: Clock | None

    @model_validator(mode="after")
    def session_is_complete(self) -> "RiskSettings":
        if (self.session_start_utc is None) != (self.session_end_utc is None):
            raise ValueError("Set both session times or neither")
        return self


class RiskSettingsOut(RiskSettings):
    account_id: UUID
    updated_at: datetime


class KillSwitch(BaseModel):
    scope: Literal["ACCOUNT", "GLOBAL"]
    account_id: UUID | None = None
    enabled: bool
    confirm: Literal[True]


class KillSwitchState(BaseModel):
    global_enabled: bool
    frozen_account_ids: list[UUID]


class DecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    account_id: UUID
    deployment_id: UUID
    approved: bool
    reason_code: str
    detail: str
    snapshot: dict[str, Any]
    created_at: datetime


async def _profile(session: AsyncSession, tenant: Tenant, account_id: UUID) -> RiskProfile:
    profile = await session.scalar(
        select(RiskProfile).where(
            RiskProfile.account_id == account_id, RiskProfile.workspace_id == tenant.workspace_id
        )
    )
    if profile is None:
        raise not_found("Account")
    return profile


@router.get("/settings", response_model=RiskSettingsOut)
async def read_settings(account_id: UUID, tenant: TenantDep, session: SessionDep) -> RiskProfile:
    return await _profile(session, tenant, account_id)


@router.put("/settings", response_model=RiskSettingsOut)
async def update_settings(
    account_id: UUID, body: RiskSettings, tenant: TenantDep, session: SessionDep
) -> RiskProfile:
    tenant.require_admin()
    profile = await _profile(session, tenant, account_id)
    await lock_account(session, account_id)
    for name, value in body.model_dump().items():
        setattr(profile, name, value)
    audit(
        session,
        tenant.workspace_id,
        tenant.user.id,
        "RISK_SETTINGS_CHANGED",
        "account",
        account_id,
        **body.model_dump(mode="json"),
    )
    await session.commit()
    return profile


@router.get("/kill-switch")
async def read_kill_switch(tenant: TenantDep, session: SessionDep) -> KillSwitchState:
    frozen = await session.scalars(
        select(TradingAccount.id).where(
            TradingAccount.workspace_id == tenant.workspace_id, TradingAccount.entries_frozen.is_(True)
        )
    )
    return KillSwitchState(global_enabled=await kill_switch_on(session), frozen_account_ids=list(frozen))


@router.post("/kill-switch")
async def set_kill_switch(
    body: KillSwitch, tenant: TenantDep, session: SessionDep, redis: RedisDep
) -> KillSwitchState:
    """Freeze or allow new entries. Exits and protective stops always keep working."""
    if body.scope == "GLOBAL":
        if not tenant.user.is_platform_admin:
            raise AppError(
                "FORBIDDEN", "Only a platform administrator can change the global kill switch", 403
            )
        value = {"enabled": body.enabled, "by": str(tenant.user.id)}
        await session.execute(
            insert(SystemSetting)
            .values(key=KILL_SWITCH_KEY, value=value)
            .on_conflict_do_update(
                index_elements=[SystemSetting.key], set_={"value": value, "updated_at": utcnow()}
            )
        )
    else:
        if body.account_id is None:
            raise AppError("ACCOUNT_REQUIRED", "Choose an account", 422)
        await _profile(session, tenant, body.account_id)
        account = await lock_account(session, body.account_id)
        account.entries_frozen = body.enabled
    audit(
        session,
        tenant.workspace_id,
        tenant.user.id,
        "KILL_SWITCH_ON" if body.enabled else "KILL_SWITCH_OFF",
        body.scope.lower(),
        body.account_id or "global",
    )
    await session.commit()
    await publish_changes(redis, tenant.workspace_id, ["accounts", "risk"])
    return await read_kill_switch(tenant, session)


@router.get("/decisions")
async def list_decisions(
    tenant: TenantDep, session: SessionDep, page: PageParams, approved: bool | None = None
) -> Page[DecisionOut]:
    query = select(RiskDecisionRecord).where(RiskDecisionRecord.workspace_id == tenant.workspace_id)
    if approved is not None:
        query = query.where(RiskDecisionRecord.approved.is_(approved))
    rows, total = await paginate(session, query.order_by(RiskDecisionRecord.created_at.desc()), page)
    return Page(items=[DecisionOut.model_validate(row[0]) for row in rows], total=total)
