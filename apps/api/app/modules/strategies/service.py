import hashlib
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, not_found
from app.database.models import Notification, Strategy, StrategyDeployment, StrategyVersion, utcnow
from app.modules.ai.pine_validator import passed, validate_pine
from app.modules.auth.dependencies import Tenant
from app.modules.workspaces.service import audit


async def get_strategy(
    session: AsyncSession, tenant: Tenant, strategy_id: UUID, *, lock: bool = False
) -> Strategy:
    query = select(Strategy).where(Strategy.id == strategy_id, Strategy.workspace_id == tenant.workspace_id)
    strategy = await session.scalar(query.with_for_update() if lock else query)
    if strategy is None:
        raise not_found("Strategy")
    return strategy


async def get_version(session: AsyncSession, tenant: Tenant, version_id: UUID) -> StrategyVersion:
    version = await session.scalar(
        select(StrategyVersion).where(
            StrategyVersion.id == version_id, StrategyVersion.workspace_id == tenant.workspace_id
        )
    )
    if version is None:
        raise not_found("Strategy version")
    return version


async def add_version(
    session: AsyncSession,
    tenant: Tenant,
    strategy: Strategy,
    *,
    specification: dict[str, Any],
    pine_script: str,
    change_summary: str,
    parent_id: UUID | None = None,
    provider: str | None = None,
    model: str | None = None,
) -> StrategyVersion:
    """Create the next immutable version. Active deployments keep the version they were created with.

    The caller must have loaded ``strategy`` with ``lock=True`` so version numbers cannot collide.
    """
    if strategy.status == "ARCHIVED":
        raise AppError("STRATEGY_ARCHIVED", "Restore the strategy before changing it", 409)
    latest = await session.scalar(
        select(func.max(StrategyVersion.version_number)).where(StrategyVersion.strategy_id == strategy.id)
    )
    findings = validate_pine(pine_script)
    valid = passed(findings)
    version = StrategyVersion(
        id=uuid4(),
        workspace_id=tenant.workspace_id,
        strategy_id=strategy.id,
        parent_version_id=parent_id,
        version_number=(latest or 0) + 1,
        specification=specification,
        pine_script=pine_script,
        code_hash=hashlib.sha256(pine_script.encode()).hexdigest(),
        change_summary=change_summary[:2000],
        ai_provider=provider,
        ai_model=model,
        # Passing static checks is recorded in the report; only TradingView can confirm compilation.
        validation_status="TRADINGVIEW_VERIFICATION_REQUIRED" if valid else "STATIC_CHECK_FAILED",
        validation_report=[finding.as_dict() for finding in findings],
        created_by=tenant.user.id,
    )
    session.add(version)
    if strategy.status in ("DRAFT", "GENERATED", "VALIDATION_REQUIRED", "READY", "ERROR"):
        strategy.status = "VALIDATION_REQUIRED" if valid else "ERROR"
    strategy.updated_at = utcnow()
    session.add(
        Notification(
            workspace_id=tenant.workspace_id,
            kind="STRATEGY_GENERATED" if valid else "VALIDATION_FAILED",
            severity="INFO" if valid else "WARNING",
            title=f"{strategy.name}: version {version.version_number} "
            + ("saved" if valid else "failed static checks"),
            body="Compile it in TradingView to confirm it works."
            if valid
            else "Open the version to see what failed.",
        )
    )
    await session.flush()
    return version


async def confirm_compiled(session: AsyncSession, tenant: Tenant, version: StrategyVersion) -> None:
    if version.validation_status == "STATIC_CHECK_FAILED":
        raise AppError("STATIC_CHECK_FAILED", "Fix the static check errors before confirming", 409)
    if version.user_confirmed_at is None:
        version.validation_status, version.user_confirmed_at = "USER_CONFIRMED_COMPILED", utcnow()
        strategy = await get_strategy(session, tenant, version.strategy_id, lock=True)
        if strategy.status in ("GENERATED", "VALIDATION_REQUIRED", "ERROR"):
            strategy.status = "READY"
        audit(
            session,
            tenant.workspace_id,
            tenant.user.id,
            "VERSION_CONFIRMED_COMPILED",
            "strategy_version",
            version.id,
        )


async def refresh_status(session: AsyncSession, strategy: Strategy) -> None:
    """Derive ACTIVE, PAUSED or READY from the strategy's deployments."""
    await session.flush()
    statuses = set(
        await session.scalars(
            select(StrategyDeployment.status).where(StrategyDeployment.strategy_id == strategy.id)
        )
    )
    strategy.status = "ACTIVE" if "ACTIVE" in statuses else "PAUSED" if "PAUSED" in statuses else "READY"


async def archive(session: AsyncSession, tenant: Tenant, strategy: Strategy) -> None:
    running = await session.scalar(
        select(func.count())
        .select_from(StrategyDeployment)
        .where(StrategyDeployment.strategy_id == strategy.id, StrategyDeployment.status != "STOPPED")
    )
    if running:
        raise AppError("DEPLOYMENT_RUNNING", "Stop this strategy's deployments before archiving it", 409)
    strategy.status, strategy.archived_at = "ARCHIVED", utcnow()
    audit(session, tenant.workspace_id, tenant.user.id, "STRATEGY_ARCHIVED", "strategy", strategy.id)
