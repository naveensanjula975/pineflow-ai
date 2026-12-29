"""All tables. The matching DDL, RLS policies and triggers are in alembic/versions/0001_initial.sql."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, ClassVar
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

AMOUNT = Numeric(28, 8)
PERCENT = Numeric(12, 4)


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
        list[Any]: JSONB,
        str: Text,
        Decimal: AMOUNT,
    }


class IdMixin:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class TenantMixin(IdMixin):
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)


# ---------- Identity ----------


class User(IdMixin, Base):
    __tablename__ = "users"  # id equals the auth provider's subject.
    email: Mapped[str] = mapped_column(unique=True)
    display_name: Mapped[str]
    timezone: Mapped[str] = mapped_column(default="UTC")
    is_platform_admin: Mapped[bool] = mapped_column(default=False)
    risk_disclosure_accepted_at: Mapped[datetime | None]


class Workspace(IdMixin, Base):
    __tablename__ = "workspaces"
    name: Mapped[str]
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class WorkspaceMember(IdMixin, Base):
    __tablename__ = "workspace_members"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id"),)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(default="MEMBER")  # MEMBER or ADMIN


# ---------- AI ----------


class Conversation(TenantMixin, Base):
    __tablename__ = "conversations"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    strategy_id: Mapped[UUID | None] = mapped_column(ForeignKey("strategies.id"))
    title: Mapped[str]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Message(TenantMixin, Base):
    __tablename__ = "messages"
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id"), index=True)
    role: Mapped[str]  # USER or ASSISTANT
    kind: Mapped[str] = mapped_column(default="TEXT")  # TEXT, SPECIFICATION or CODE
    content: Mapped[str]
    payload: Mapped[dict[str, Any] | None]


class AiGenerationRequest(TenantMixin, Base):
    __tablename__ = "ai_generation_requests"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    conversation_id: Mapped[UUID | None] = mapped_column(ForeignKey("conversations.id"))
    kind: Mapped[str]
    provider: Mapped[str]
    model: Mapped[str]
    status: Mapped[str] = mapped_column(default="RUNNING")  # RUNNING, SUCCEEDED or FAILED
    error: Mapped[str | None]
    completed_at: Mapped[datetime | None]


class AiUsageRecord(TenantMixin, Base):
    __tablename__ = "ai_usage_records"
    request_id: Mapped[UUID] = mapped_column(ForeignKey("ai_generation_requests.id"))
    model: Mapped[str]
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    cost_usd: Mapped[Decimal | None]


# ---------- Strategies ----------


class Strategy(TenantMixin, Base):
    __tablename__ = "strategies"
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    status: Mapped[str] = mapped_column(default="DRAFT")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    archived_at: Mapped[datetime | None]


class StrategyVersion(TenantMixin, Base):
    __tablename__ = "strategy_versions"  # Code and specification are frozen by a trigger.
    __table_args__ = (UniqueConstraint("strategy_id", "version_number"),)
    strategy_id: Mapped[UUID] = mapped_column(ForeignKey("strategies.id"))
    parent_version_id: Mapped[UUID | None] = mapped_column(ForeignKey("strategy_versions.id"))
    version_number: Mapped[int]
    specification: Mapped[dict[str, Any]]
    pine_script: Mapped[str]
    code_hash: Mapped[str]
    change_summary: Mapped[str]
    ai_provider: Mapped[str | None]
    ai_model: Mapped[str | None]
    validation_status: Mapped[str]
    validation_report: Mapped[list[Any]] = mapped_column(default=list)
    user_confirmed_at: Mapped[datetime | None]
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class StrategyDeployment(TenantMixin, Base):
    __tablename__ = "strategy_deployments"
    strategy_id: Mapped[UUID] = mapped_column(ForeignKey("strategies.id"), index=True)
    strategy_version_id: Mapped[UUID] = mapped_column(ForeignKey("strategy_versions.id"))
    account_id: Mapped[UUID] = mapped_column(ForeignKey("trading_accounts.id"), index=True)
    mode: Mapped[str] = mapped_column(default="PAPER")
    status: Mapped[str] = mapped_column(default="ACTIVE")  # ACTIVE, PAUSED or STOPPED
    symbol: Mapped[str]
    simulation_model: Mapped[str]  # SIGNAL_PRICE or MARKET_PRICE
    order_percent: Mapped[Decimal] = mapped_column(PERCENT)
    fixed_quantity: Mapped[Decimal | None]
    stop_loss_pct: Mapped[Decimal | None] = mapped_column(PERCENT)
    take_profit_pct: Mapped[Decimal | None] = mapped_column(PERCENT)
    max_additions: Mapped[int] = mapped_column(default=0)
    last_signal_time: Mapped[datetime | None]
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class BacktestRun(TenantMixin, Base):
    __tablename__ = "backtest_runs"
    strategy_version_id: Mapped[UUID] = mapped_column(ForeignKey("strategy_versions.id"), index=True)
    filename: Mapped[str]
    currency: Mapped[str | None]
    initial_capital: Mapped[Decimal]
    metrics: Mapped[dict[str, Any]]


class BacktestTrade(TenantMixin, Base):
    __tablename__ = "backtest_trades"
    backtest_run_id: Mapped[UUID] = mapped_column(ForeignKey("backtest_runs.id"), index=True)
    trade_number: Mapped[int]
    direction: Mapped[str]
    entry_time: Mapped[datetime] = mapped_column(DateTime(timezone=False))  # Exports have no timezone.
    exit_time: Mapped[datetime] = mapped_column(DateTime(timezone=False))
    entry_price: Mapped[Decimal]
    exit_price: Mapped[Decimal]
    quantity: Mapped[Decimal]
    net_profit: Mapped[Decimal]


# ---------- Accounts and risk ----------


class BrokerConnection(TenantMixin, Base):
    __tablename__ = "broker_connections"  # Reserved for Phase 6; nothing writes to it yet.
    provider: Mapped[str]
    label: Mapped[str]
    environment: Mapped[str]
    encrypted_credentials: Mapped[bytes]
    status: Mapped[str]


class TradingAccount(TenantMixin, Base):
    __tablename__ = "trading_accounts"
    broker_connection_id: Mapped[UUID | None] = mapped_column(ForeignKey("broker_connections.id"))
    name: Mapped[str]
    mode: Mapped[str] = mapped_column(default="PAPER")
    currency: Mapped[str] = mapped_column(default="USDT")
    status: Mapped[str] = mapped_column(default="ACTIVE")
    entries_frozen: Mapped[bool] = mapped_column(default=False)
    initial_balance: Mapped[Decimal]
    cash_balance: Mapped[Decimal]
    peak_equity: Mapped[Decimal]
    commission_bps: Mapped[Decimal] = mapped_column(PERCENT, default=Decimal("10"))
    spread_bps: Mapped[Decimal] = mapped_column(PERCENT, default=Decimal("2"))
    slippage_bps: Mapped[Decimal] = mapped_column(PERCENT, default=Decimal("2"))


class RiskProfile(TenantMixin, Base):
    __tablename__ = "risk_profiles"
    account_id: Mapped[UUID] = mapped_column(ForeignKey("trading_accounts.id"), unique=True)
    max_position_notional: Mapped[Decimal]
    max_risk_per_trade_pct: Mapped[Decimal] = mapped_column(PERCENT)
    max_daily_trades: Mapped[int]
    max_daily_loss: Mapped[Decimal]
    max_total_exposure: Mapped[Decimal]
    max_open_positions: Mapped[int]
    max_symbol_exposure: Mapped[Decimal]
    max_drawdown_pct: Mapped[Decimal] = mapped_column(PERCENT)
    max_signal_age_seconds: Mapped[int]
    allowed_symbols: Mapped[list[Any]] = mapped_column(default=list)
    session_start_utc: Mapped[str | None]
    session_end_utc: Mapped[str | None]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class RiskReservation(TenantMixin, Base):
    __tablename__ = "risk_reservations"
    account_id: Mapped[UUID] = mapped_column(ForeignKey("trading_accounts.id"), index=True)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), unique=True)
    symbol: Mapped[str]
    amount: Mapped[Decimal]
    status: Mapped[str] = mapped_column(default="HELD")  # HELD or RELEASED
    released_at: Mapped[datetime | None]


class RiskDecisionRecord(TenantMixin, Base):
    __tablename__ = "risk_decisions"
    account_id: Mapped[UUID] = mapped_column(ForeignKey("trading_accounts.id"), index=True)
    deployment_id: Mapped[UUID] = mapped_column(ForeignKey("strategy_deployments.id"))
    webhook_event_id: Mapped[UUID | None] = mapped_column(ForeignKey("webhook_events.id"))
    approved: Mapped[bool]
    reason_code: Mapped[str]
    detail: Mapped[str]
    snapshot: Mapped[dict[str, Any]]


# ---------- Signals ----------


class WebhookEndpoint(TenantMixin, Base):
    __tablename__ = "webhook_endpoints"
    deployment_id: Mapped[UUID] = mapped_column(ForeignKey("strategy_deployments.id"), index=True)
    token_hash: Mapped[str] = mapped_column(unique=True)
    revoked_at: Mapped[datetime | None]


class WebhookEvent(TenantMixin, Base):
    __tablename__ = "webhook_events"
    __table_args__ = (
        UniqueConstraint("deployment_id", "event_id"),
        Index("ix_webhook_events_workspace_received", "workspace_id", "created_at"),
    )
    deployment_id: Mapped[UUID] = mapped_column(ForeignKey("strategy_deployments.id"))
    event_id: Mapped[str]
    source: Mapped[str]  # TRADINGVIEW or TEST
    status: Mapped[str]
    action: Mapped[str | None]
    symbol: Mapped[str | None]
    signal_price: Mapped[Decimal | None]
    signal_time: Mapped[datetime | None]
    payload: Mapped[dict[str, Any]]
    timeline: Mapped[list[Any]] = mapped_column(default=list)
    duplicate_count: Mapped[int] = mapped_column(default=0)
    completed_at: Mapped[datetime | None]
    error_code: Mapped[str | None]
    error_detail: Mapped[str | None]


class OutboxEvent(TenantMixin, Base):
    __tablename__ = "outbox_events"
    __table_args__ = (Index("ix_outbox_events_due", "status", "available_at"),)
    topic: Mapped[str]
    aggregate_id: Mapped[UUID]
    # Events that share a key run one at a time, oldest first.
    ordering_key: Mapped[UUID] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(default="PENDING")  # PENDING, PROCESSED or DEAD
    attempts: Mapped[int] = mapped_column(default=0)
    available_at: Mapped[datetime] = mapped_column(default=utcnow)
    processed_at: Mapped[datetime | None]
    last_error: Mapped[str | None]


# ---------- Trading ----------


class Order(TenantMixin, Base):
    __tablename__ = "orders"
    account_id: Mapped[UUID] = mapped_column(ForeignKey("trading_accounts.id"), index=True)
    deployment_id: Mapped[UUID] = mapped_column(ForeignKey("strategy_deployments.id"), index=True)
    webhook_event_id: Mapped[UUID | None] = mapped_column(ForeignKey("webhook_events.id"))
    client_order_id: Mapped[str] = mapped_column(unique=True)
    symbol: Mapped[str]
    side: Mapped[str]
    direction: Mapped[str]
    intent: Mapped[str]  # ENTRY or EXIT
    order_type: Mapped[str]
    quantity: Mapped[Decimal]
    filled_quantity: Mapped[Decimal] = mapped_column(default=Decimal(0))
    limit_price: Mapped[Decimal | None]
    reference_price: Mapped[Decimal]
    average_fill_price: Mapped[Decimal | None]
    status: Mapped[str] = mapped_column(default="CREATED")
    reason: Mapped[str | None]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class OrderEvent(TenantMixin, Base):
    __tablename__ = "order_events"
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    from_status: Mapped[str | None]
    to_status: Mapped[str]
    reason: Mapped[str | None]


class Fill(TenantMixin, Base):
    __tablename__ = "fills"
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), index=True)
    price: Mapped[Decimal]
    quantity: Mapped[Decimal]
    fee: Mapped[Decimal]


class Position(TenantMixin, Base):
    __tablename__ = "positions"
    __table_args__ = (
        Index(
            "uq_positions_one_open_per_deployment",
            "deployment_id",
            unique=True,
            postgresql_where=text("status = 'OPEN'"),
        ),
    )
    account_id: Mapped[UUID] = mapped_column(ForeignKey("trading_accounts.id"), index=True)
    deployment_id: Mapped[UUID] = mapped_column(ForeignKey("strategy_deployments.id"))
    symbol: Mapped[str]
    direction: Mapped[str]
    quantity: Mapped[Decimal]
    entry_price: Mapped[Decimal]
    entry_fees: Mapped[Decimal]
    additions: Mapped[int] = mapped_column(default=0)
    mark_price: Mapped[Decimal]
    marked_at: Mapped[datetime]
    stop_loss: Mapped[Decimal | None]
    take_profit: Mapped[Decimal | None]
    status: Mapped[str] = mapped_column(default="OPEN")  # OPEN or CLOSED
    closed_at: Mapped[datetime | None]


class Trade(TenantMixin, Base):
    __tablename__ = "trades"
    __table_args__ = (Index("ix_trades_workspace_closed", "workspace_id", "closed_at"),)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("trading_accounts.id"), index=True)
    deployment_id: Mapped[UUID] = mapped_column(ForeignKey("strategy_deployments.id"), index=True)
    position_id: Mapped[UUID] = mapped_column(ForeignKey("positions.id"))
    symbol: Mapped[str]
    direction: Mapped[str]
    quantity: Mapped[Decimal]
    entry_price: Mapped[Decimal]
    exit_price: Mapped[Decimal]
    fees: Mapped[Decimal]
    gross_pnl: Mapped[Decimal]
    net_pnl: Mapped[Decimal]
    return_pct: Mapped[Decimal] = mapped_column(PERCENT)
    exit_reason: Mapped[str]
    opened_at: Mapped[datetime]
    closed_at: Mapped[datetime]


class LedgerEntry(TenantMixin, Base):
    __tablename__ = "ledger_entries"
    account_id: Mapped[UUID] = mapped_column(ForeignKey("trading_accounts.id"), index=True)
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"))
    kind: Mapped[str]  # DEPOSIT, COMMISSION or REALIZED_PNL
    amount: Mapped[Decimal]
    balance_after: Mapped[Decimal]


class BalanceSnapshot(TenantMixin, Base):
    __tablename__ = "balance_snapshots"  # Reserved for exchange-reported balances in Phase 6.
    account_id: Mapped[UUID] = mapped_column(ForeignKey("trading_accounts.id"), index=True)
    cash_balance: Mapped[Decimal]


class EquitySnapshot(TenantMixin, Base):
    __tablename__ = "equity_snapshots"
    __table_args__ = (Index("ix_equity_snapshots_account_created", "account_id", "created_at"),)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("trading_accounts.id"))
    cash_balance: Mapped[Decimal]
    unrealized_pnl: Mapped[Decimal]
    equity: Mapped[Decimal]


# ---------- Platform ----------


class Notification(TenantMixin, Base):
    __tablename__ = "notifications"
    kind: Mapped[str]
    severity: Mapped[str] = mapped_column(default="INFO")  # INFO, WARNING or ERROR
    title: Mapped[str]
    body: Mapped[str]
    read_at: Mapped[datetime | None]


class AuditLog(TenantMixin, Base):
    __tablename__ = "audit_logs"
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str]
    target_type: Mapped[str]
    target_id: Mapped[str]
    detail: Mapped[dict[str, Any]] = mapped_column(default=dict)
    correlation_id: Mapped[str | None]


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[dict[str, Any]]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
