from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import correlation_id
from app.database.models import (
    AuditLog,
    EquitySnapshot,
    LedgerEntry,
    RiskProfile,
    TradingAccount,
    User,
    Workspace,
    WorkspaceMember,
)
from app.database.session import bind_workspace
from app.modules.auth.tokens import Identity

DEMO_BALANCE = Decimal(10_000)


async def get_or_create_user(session: AsyncSession, identity: Identity) -> User:
    user = await session.get(User, identity.user_id)
    if user:
        return user
    created = await session.scalar(
        insert(User)
        .values(id=identity.user_id, email=identity.email, display_name=identity.name)
        .on_conflict_do_nothing(index_elements=[User.id])
        .returning(User.id)
    )
    if created:  # Only the request that won the race provisions the workspace.
        await create_workspace(session, identity.user_id, f"{identity.name}'s workspace")
    await session.commit()
    return (await session.scalars(select(User).where(User.id == identity.user_id))).one()


async def create_workspace(session: AsyncSession, user_id: UUID, name: str) -> Workspace:
    workspace = Workspace(id=uuid4(), name=name, created_by=user_id)
    session.add(workspace)
    await session.flush()
    session.add(WorkspaceMember(workspace_id=workspace.id, user_id=user_id, role="ADMIN"))
    await bind_workspace(session, workspace.id)
    await create_paper_account(session, workspace.id, "Demo paper account", DEMO_BALANCE)
    return workspace


async def create_paper_account(
    session: AsyncSession, workspace_id: UUID, name: str, balance: Decimal
) -> TradingAccount:
    account = TradingAccount(
        id=uuid4(),
        workspace_id=workspace_id,
        name=name,
        initial_balance=balance,
        cash_balance=balance,
        peak_equity=balance,
    )
    session.add(account)
    await session.flush()
    session.add_all(
        [
            LedgerEntry(
                workspace_id=workspace_id,
                account_id=account.id,
                kind="DEPOSIT",
                amount=balance,
                balance_after=balance,
            ),
            EquitySnapshot(
                workspace_id=workspace_id,
                account_id=account.id,
                cash_balance=balance,
                unrealized_pnl=Decimal(0),
                equity=balance,
            ),
            RiskProfile(
                workspace_id=workspace_id,
                account_id=account.id,
                max_position_notional=balance * Decimal("0.25"),
                max_risk_per_trade_pct=Decimal(2),
                max_daily_trades=20,
                max_daily_loss=balance * Decimal("0.05"),
                max_total_exposure=balance,
                max_open_positions=5,
                max_symbol_exposure=balance * Decimal("0.5"),
                max_drawdown_pct=Decimal(20),
                max_signal_age_seconds=120,
            ),
        ]
    )
    await session.flush()
    return account


def audit(
    session: AsyncSession,
    workspace_id: UUID,
    actor: UUID | None,
    action: str,
    target_type: str,
    target_id: object,
    **detail: object,
) -> None:
    session.add(
        AuditLog(
            workspace_id=workspace_id,
            actor_user_id=actor,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            detail=detail,
            correlation_id=correlation_id.get(),
        )
    )
