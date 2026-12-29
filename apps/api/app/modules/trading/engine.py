"""Paper execution. The only module that creates fills, positions, trades and ledger entries.

Every public function runs inside the caller's transaction and takes the account row lock before it
reads balances, so concurrent signals for one account are serialized. Nothing here commits.
"""

from dataclasses import dataclass, field
from datetime import datetime, time
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.database.models import (
    EquitySnapshot,
    Fill,
    LedgerEntry,
    Notification,
    Order,
    OrderEvent,
    Position,
    RiskDecisionRecord,
    RiskProfile,
    RiskReservation,
    StrategyDeployment,
    SystemSetting,
    Trade,
    TradingAccount,
    WebhookEvent,
    utcnow,
)
from app.modules.market_data.service import Quote
from app.modules.risk.domain import AccountState, EntryRequest, RiskLimits, evaluate_entry
from app.modules.trading.domain import (
    ZERO,
    Direction,
    FillModel,
    OrderStatus,
    PositionState,
    ensure_order_transition,
    increase_position,
    money,
    protective_levels,
    protective_trigger,
    reduce_position,
    round_quantity,
    size_order,
    supports_short,
)
from app.modules.webhooks.domain import EventStatus, SignalAction

KILL_SWITCH_KEY = "kill_switch"
TOPICS = [
    "accounts",
    "positions",
    "orders",
    "trades",
    "analytics",
    "webhook-events",
    "notifications",
    "strategies",
]


class PriceUnavailable(Exception):
    """An exit needs a fresh price. The outbox retries it instead of dropping the exit."""


@dataclass
class Outcome:
    status: EventStatus
    code: str | None = None
    detail: str | None = None
    order_ids: list[UUID] = field(default_factory=list)


async def lock_account(session: AsyncSession, account_id: UUID) -> TradingAccount:
    query = select(TradingAccount).where(TradingAccount.id == account_id).with_for_update()
    account = (await session.scalars(query.execution_options(populate_existing=True))).one()
    if account.mode != "PAPER":
        raise AppError("MODE_NOT_AVAILABLE", "Only paper accounts can execute orders", 409)
    return account


async def open_position(session: AsyncSession, deployment_id: UUID) -> Position | None:
    query = select(Position).where(Position.deployment_id == deployment_id, Position.status == "OPEN")
    return (await session.scalars(query.execution_options(populate_existing=True))).first()


def fill_model(account: TradingAccount) -> FillModel:
    return FillModel(account.commission_bps, account.spread_bps, account.slippage_bps)


def position_state(position: Position) -> PositionState:
    return PositionState(
        Direction(position.direction), position.quantity, position.entry_price, position.entry_fees
    )


def append_status(event: WebhookEvent, status: EventStatus, note: str | None = None) -> None:
    event.status = status.value
    event.timeline = [*event.timeline, {"status": status.value, "at": utcnow().isoformat(), "note": note}]


def _notify(
    session: AsyncSession, workspace_id: UUID, kind: str, title: str, body: str, severity: str = "INFO"
) -> None:
    session.add(Notification(workspace_id=workspace_id, kind=kind, title=title, body=body, severity=severity))


def _move_order(session: AsyncSession, order: Order, status: OrderStatus, reason: str | None = None) -> None:
    current = OrderStatus(order.status)
    ensure_order_transition(current, status)
    order.status = status.value
    session.add(
        OrderEvent(
            workspace_id=order.workspace_id,
            order_id=order.id,
            from_status=current.value,
            to_status=status.value,
            reason=reason,
        )
    )


def _post(session: AsyncSession, account: TradingAccount, order: Order, kind: str, amount: Decimal) -> None:
    if amount == ZERO:
        return
    account.cash_balance += amount
    session.add(
        LedgerEntry(
            workspace_id=account.workspace_id,
            account_id=account.id,
            order_id=order.id,
            kind=kind,
            amount=amount,
            balance_after=account.cash_balance,
        )
    )


async def _create_order(
    session: AsyncSession,
    account: TradingAccount,
    deployment: StrategyDeployment,
    *,
    intent: str,
    direction: Direction,
    quantity: Decimal,
    reference: Decimal,
    event: WebhookEvent | None,
    order_type: str = "MARKET",
    limit_price: Decimal | None = None,
    reason: str | None = None,
) -> Order:
    # Deterministic for a signal, so the unique constraint is a second barrier against double execution.
    suffix = f"{event.id.hex}-{intent.lower()}" if event else uuid4().hex
    order = Order(
        id=uuid4(),
        workspace_id=account.workspace_id,
        account_id=account.id,
        deployment_id=deployment.id,
        webhook_event_id=event.id if event else None,
        client_order_id=f"pf-{suffix}",
        symbol=deployment.symbol,
        side=(direction.entry_side if intent == "ENTRY" else direction.exit_side).value,
        direction=direction.value,
        intent=intent,
        order_type=order_type,
        quantity=quantity,
        filled_quantity=ZERO,
        limit_price=limit_price,
        reference_price=reference,
        status=OrderStatus.CREATED.value,
        reason=reason,
    )
    session.add(order)
    await session.flush()
    return order


def _record_fill(session: AsyncSession, order: Order, price: Decimal, fee: Decimal) -> None:
    """The bundled fill model fills completely; partial fills are supported by the domain and schema."""
    order.filled_quantity, order.average_fill_price = order.quantity, price
    _move_order(session, order, OrderStatus.FILLED)
    session.add(
        Fill(
            workspace_id=order.workspace_id, order_id=order.id, price=price, quantity=order.quantity, fee=fee
        )
    )


async def _account_totals(session: AsyncSession, account: TradingAccount) -> tuple[list[Position], Decimal]:
    await session.flush()
    query = select(Position).where(Position.account_id == account.id, Position.status == "OPEN")
    positions = list(await session.scalars(query))
    unrealized = sum((position_state(p).unrealized(p.mark_price) for p in positions), ZERO)
    return positions, unrealized


async def snapshot_equity(session: AsyncSession, account: TradingAccount) -> None:
    _, unrealized = await _account_totals(session, account)
    equity = account.cash_balance + unrealized
    account.peak_equity = max(account.peak_equity, equity)
    session.add(
        EquitySnapshot(
            workspace_id=account.workspace_id,
            account_id=account.id,
            cash_balance=account.cash_balance,
            unrealized_pnl=unrealized,
            equity=equity,
        )
    )


async def _apply_entry_fill(
    session: AsyncSession,
    account: TradingAccount,
    deployment: StrategyDeployment,
    order: Order,
    price: Decimal,
) -> None:
    fee = fill_model(account).fee(price, order.quantity)
    _record_fill(session, order, price, fee)
    position = await open_position(session, deployment.id)
    direction, now = Direction(order.direction), utcnow()
    state = increase_position(
        position_state(position) if position else None, direction, price, order.quantity, fee
    )
    stop, target = protective_levels(
        direction, state.entry_price, deployment.stop_loss_pct, deployment.take_profit_pct
    )
    if position is None:
        position = Position(
            workspace_id=account.workspace_id,
            account_id=account.id,
            deployment_id=deployment.id,
            symbol=deployment.symbol,
            direction=direction.value,
            additions=0,
            status="OPEN",
        )
        session.add(position)
    else:
        position.additions += 1
    position.quantity, position.entry_price, position.entry_fees = (
        state.quantity,
        state.entry_price,
        state.entry_fees,
    )
    position.stop_loss, position.take_profit = stop, target
    position.mark_price, position.marked_at = order.reference_price, now
    _post(session, account, order, "COMMISSION", -fee)
    await snapshot_equity(session, account)
    _notify(
        session,
        account.workspace_id,
        "ORDER_FILLED",
        f"Simulated {direction.value.lower()} opened on {deployment.symbol}",
        f"{order.quantity.normalize():f} at {price.normalize():f}",
    )


async def close_position(
    session: AsyncSession,
    account: TradingAccount,
    deployment: StrategyDeployment,
    position: Position,
    reference: Decimal,
    reason: str,
    event: WebhookEvent | None = None,
) -> Order:
    direction = Direction(position.direction)
    order = await _create_order(
        session,
        account,
        deployment,
        intent="EXIT",
        direction=direction,
        quantity=position.quantity,
        reference=reference,
        event=event,
        reason=reason,
    )
    model = fill_model(account)
    price = model.market_price(direction.exit_side, reference)
    fee = model.fee(price, order.quantity)
    _record_fill(session, order, price, fee)
    _, closed = reduce_position(position_state(position), price, order.quantity, fee)
    now = utcnow()
    session.add(
        Trade(
            workspace_id=account.workspace_id,
            account_id=account.id,
            deployment_id=deployment.id,
            position_id=position.id,
            symbol=position.symbol,
            direction=position.direction,
            quantity=closed.quantity,
            entry_price=position.entry_price,
            exit_price=price,
            fees=closed.entry_fee + closed.exit_fee,
            gross_pnl=closed.gross_pnl,
            net_pnl=closed.net_pnl,
            return_pct=closed.return_pct,
            exit_reason=reason,
            opened_at=position.created_at,
            closed_at=now,
        )
    )
    position.quantity = position.entry_fees = ZERO
    position.mark_price, position.marked_at = reference, now
    position.status, position.closed_at = "CLOSED", now
    _post(session, account, order, "REALIZED_PNL", closed.gross_pnl)
    _post(session, account, order, "COMMISSION", -fee)
    await snapshot_equity(session, account)
    word = "profit" if closed.net_pnl > 0 else "loss" if closed.net_pnl < 0 else "break-even"
    _notify(
        session,
        account.workspace_id,
        "POSITION_CLOSED",
        f"Simulated position closed on {position.symbol}",
        f"Net {word} {closed.net_pnl.normalize():f} {account.currency} ({reason})",
    )
    return order


async def _pending_entries(session: AsyncSession, deployment_id: UUID) -> list[Order]:
    query = select(Order).where(Order.deployment_id == deployment_id, Order.status == OrderStatus.OPEN.value)
    return list(await session.scalars(query.order_by(Order.created_at)))


async def _release_reservation(session: AsyncSession, order: Order) -> None:
    reservation = await session.scalar(select(RiskReservation).where(RiskReservation.order_id == order.id))
    if reservation and reservation.status == "HELD":
        reservation.status, reservation.released_at = "RELEASED", utcnow()


async def cancel_order(session: AsyncSession, order: Order, reason: str) -> None:
    """The caller must hold the account lock."""
    if OrderStatus(order.status) not in (OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED):
        raise AppError("ORDER_NOT_CANCELLABLE", f"The order is already {order.status.lower()}", 409)
    _move_order(session, order, OrderStatus.CANCELLED, reason)
    await _release_reservation(session, order)


async def kill_switch_on(session: AsyncSession) -> bool:
    setting = await session.get(SystemSetting, KILL_SWITCH_KEY, populate_existing=True)
    return bool(setting and setting.value.get("enabled"))


async def _entry_state(
    session: AsyncSession,
    account: TradingAccount,
    deployment: StrategyDeployment,
    position: Position | None,
    now: datetime,
) -> AccountState:
    positions, unrealized = await _account_totals(session, account)
    held = list(
        await session.scalars(
            select(RiskReservation).where(
                RiskReservation.account_id == account.id, RiskReservation.status == "HELD"
            )
        )
    )
    reserved = sum((r.amount for r in held), ZERO)
    margin = sum((position_state(p).margin for p in positions), ZERO)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    entries_today = await session.scalar(
        select(func.count())
        .select_from(Order)
        .where(
            Order.account_id == account.id,
            Order.intent == "ENTRY",
            Order.created_at >= midnight,
            Order.status.not_in([OrderStatus.REJECTED.value, OrderStatus.CANCELLED.value]),
        )
    )
    realized_today = await session.scalar(
        select(func.coalesce(func.sum(Trade.net_pnl), 0)).where(
            Trade.account_id == account.id, Trade.closed_at >= midnight
        )
    )
    return AccountState(
        now=now,
        equity=account.cash_balance + unrealized,
        peak_equity=account.peak_equity,
        # Unrealized losses reduce buying power; unrealized gains do not add to it.
        available=account.cash_balance + min(unrealized, ZERO) - margin - reserved,
        total_exposure=margin + reserved,
        symbol_exposure=sum(
            (position_state(p).margin for p in positions if p.symbol == deployment.symbol), ZERO
        )
        + sum((r.amount for r in held if r.symbol == deployment.symbol), ZERO),
        open_positions=len(positions) + len(held),
        opens_new_position=position is None,
        entries_today=entries_today or 0,
        realized_pnl_today=Decimal(realized_today or 0),
        account_active=account.status == "ACTIVE",
        entries_frozen=account.entries_frozen,
        global_kill_switch=await kill_switch_on(session),
        deployment_active=deployment.status == "ACTIVE",
    )


async def load_limits(session: AsyncSession, account_id: UUID) -> RiskLimits:
    profile = (await session.scalars(select(RiskProfile).where(RiskProfile.account_id == account_id))).one()
    return RiskLimits(
        max_position_notional=profile.max_position_notional,
        max_risk_per_trade_pct=profile.max_risk_per_trade_pct,
        max_daily_trades=profile.max_daily_trades,
        max_daily_loss=profile.max_daily_loss,
        max_total_exposure=profile.max_total_exposure,
        max_open_positions=profile.max_open_positions,
        max_symbol_exposure=profile.max_symbol_exposure,
        max_drawdown_pct=profile.max_drawdown_pct,
        max_signal_age_seconds=profile.max_signal_age_seconds,
        allowed_symbols=tuple(profile.allowed_symbols),
        session_start_utc=time.fromisoformat(profile.session_start_utc)
        if profile.session_start_utc
        else None,
        session_end_utc=time.fromisoformat(profile.session_end_utc) if profile.session_end_utc else None,
    )


async def _enter(
    session: AsyncSession,
    account: TradingAccount,
    deployment: StrategyDeployment,
    event: WebhookEvent,
    direction: Direction,
    reference: Decimal,
    price_is_fresh: bool,
) -> Outcome:
    position = await open_position(session, deployment.id)
    if position and position.additions >= deployment.max_additions:
        return Outcome(
            EventStatus.REJECTED, "ALREADY_IN_POSITION", "This deployment already holds the position"
        )
    if await _pending_entries(session, deployment.id):
        return Outcome(EventStatus.REJECTED, "ENTRY_PENDING", "An earlier limit entry is still open")

    now, model = utcnow(), fill_model(account)
    state = await _entry_state(session, account, deployment, position, now)
    is_limit = event.payload["order_type"] == "LIMIT"
    limit_price = Decimal(event.payload["limit_price"]) if is_limit else None
    price = limit_price if limit_price is not None else model.market_price(direction.entry_side, reference)
    # Order of precedence: quantity in the signal, fixed size on the deployment, percent of equity.
    if event.payload.get("quantity"):
        quantity = round_quantity(Decimal(event.payload["quantity"]))
    elif deployment.fixed_quantity:
        quantity = round_quantity(deployment.fixed_quantity)
    else:
        quantity = size_order(state.equity, deployment.order_percent, price)
    notional, fee = money(price * quantity), model.fee(price, quantity)

    decision = evaluate_entry(
        EntryRequest(
            symbol=deployment.symbol,
            notional=notional,
            fee=fee,
            stop_loss_pct=deployment.stop_loss_pct,
            signal_time=event.signal_time or event.created_at,
            is_short=direction is Direction.SHORT,
            short_supported=supports_short(deployment.symbol),
            price_is_fresh=price_is_fresh,
        ),
        state,
        await load_limits(session, account.id),
    )
    session.add(
        RiskDecisionRecord(
            workspace_id=account.workspace_id,
            account_id=account.id,
            deployment_id=deployment.id,
            webhook_event_id=event.id,
            approved=decision.approved,
            reason_code=decision.reason_code,
            detail=decision.detail,
            snapshot=decision.snapshot,
        )
    )
    if not decision.approved:
        _notify(
            session,
            account.workspace_id,
            "ORDER_REJECTED",
            f"Entry rejected on {deployment.symbol}",
            decision.detail,
            "WARNING",
        )
        return Outcome(EventStatus.REJECTED, decision.reason_code, decision.detail)

    order = await _create_order(
        session,
        account,
        deployment,
        intent="ENTRY",
        direction=direction,
        quantity=quantity,
        reference=reference,
        event=event,
        order_type="LIMIT" if is_limit else "MARKET",
        limit_price=limit_price,
    )
    if limit_price is not None:
        fill_price = model.limit_price(direction.entry_side, limit_price, reference)
        if fill_price is None:
            _move_order(session, order, OrderStatus.OPEN, "Waiting for the limit price")
            session.add(
                RiskReservation(
                    workspace_id=account.workspace_id,
                    account_id=account.id,
                    order_id=order.id,
                    symbol=deployment.symbol,
                    amount=notional + fee,
                )
            )
            return Outcome(
                EventStatus.EXECUTED, "LIMIT_ORDER_OPEN", "Limit order is waiting for its price", [order.id]
            )
        price = fill_price
    await _apply_entry_fill(session, account, deployment, order, price)
    return Outcome(EventStatus.EXECUTED, order_ids=[order.id])


async def on_price(
    session: AsyncSession,
    account: TradingAccount,
    deployment: StrategyDeployment,
    price: Decimal,
    *,
    protect: bool,
) -> bool:
    """Mark the position, fire protective exits and fill reachable limit entries. Returns True on a fill."""
    changed = False
    position = await open_position(session, deployment.id)
    if position:
        position.mark_price, position.marked_at = price, utcnow()
        trigger = protective_trigger(
            Direction(position.direction), price, position.stop_loss, position.take_profit
        )
        if protect and trigger:
            await close_position(session, account, deployment, position, price, trigger)
            changed = True
    # Paused or frozen: leave limit entries waiting rather than opening new risk.
    if deployment.status == "ACTIVE" and not account.entries_frozen and not await kill_switch_on(session):
        for order in await _pending_entries(session, deployment.id):
            assert order.limit_price is not None
            direction = Direction(order.direction)
            fill_price = fill_model(account).limit_price(direction.entry_side, order.limit_price, price)
            if fill_price is not None:
                await _release_reservation(session, order)
                order.reference_price = price
                await _apply_entry_fill(session, account, deployment, order, fill_price)
                changed = True
    return changed


async def execute_signal(
    session: AsyncSession, event: WebhookEvent, deployment: StrategyDeployment, quote: Quote | None
) -> Outcome:
    """Run one validated signal. ``quote`` is fetched by the caller, before the account lock is taken."""
    account = await lock_account(session, deployment.account_id)
    await session.refresh(deployment)  # It may have been paused while the event was queued.
    assert event.action and event.signal_price and event.signal_time
    action = SignalAction(event.action)
    direction = Direction(action.direction)

    if deployment.status == "STOPPED":
        return Outcome(EventStatus.REJECTED, "DEPLOYMENT_STOPPED", "This deployment has been stopped")
    if deployment.last_signal_time and event.signal_time < deployment.last_signal_time:
        return Outcome(EventStatus.REJECTED, "OUT_OF_ORDER", "A newer signal was already processed")

    if deployment.simulation_model == "MARKET_PRICE":
        fresh = quote is not None and quote.is_fresh(utcnow())
        held = await open_position(session, deployment.id)
        closes_position = held is not None and (held.direction == direction.value) != action.is_entry
        if closes_position and not fresh:
            raise PriceUnavailable("No fresh market price for an exit")
        reference = quote.price if quote and fresh else event.signal_price
    else:
        fresh, reference = True, event.signal_price
        if action.is_entry:  # An exit cancels waiting limit entries instead of filling them.
            await on_price(session, account, deployment, reference, protect=False)
    deployment.last_signal_time = event.signal_time

    position = await open_position(session, deployment.id)
    if not action.is_entry:
        for order in await _pending_entries(session, deployment.id):
            await cancel_order(session, order, "Exit signal received")
        if position is None or position.direction != direction.value:
            return Outcome(
                EventStatus.REJECTED,
                "NO_OPEN_POSITION",
                f"No open {direction.value.lower()} position to close",
            )
        order = await close_position(
            session,
            account,
            deployment,
            position,
            reference,
            event.payload.get("reason") or "SIGNAL_EXIT",
            event,
        )
        return Outcome(EventStatus.EXECUTED, order_ids=[order.id])

    if position and position.direction != direction.value:
        # strategy.entry() in the other direction reverses, and TradingView reports that as one order.
        if event.payload["order_type"] == "LIMIT":
            return Outcome(
                EventStatus.REJECTED,
                "OPPOSITE_POSITION_OPEN",
                "Close the position before a limit entry the other way",
            )
        closing = await close_position(session, account, deployment, position, reference, "REVERSAL", event)
        entry = await _enter(session, account, deployment, event, direction, reference, fresh)
        if entry.status is EventStatus.REJECTED:
            return Outcome(
                EventStatus.EXECUTED,
                entry.code,
                f"Position closed; new entry rejected: {entry.detail}",
                [closing.id],
            )
        return Outcome(EventStatus.EXECUTED, order_ids=[closing.id, *entry.order_ids])
    return await _enter(session, account, deployment, event, direction, reference, fresh)
