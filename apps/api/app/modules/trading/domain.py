"""Paper-trading arithmetic. Standard library only; no I/O.

Accounting model: ``cash`` moves only on fees and realized P&L. Opening a position reserves its entry
notional as margin (1x, no leverage), so ``available = cash - margin - reservations`` for both
directions and ``cash`` always equals the sum of the ledger.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, Decimal
from enum import Enum

ZERO = Decimal("0")
BPS = Decimal("10000")
HUNDRED = Decimal("100")
MONEY_STEP = Decimal("0.00000001")
QUANTITY_STEP = Decimal("0.000001")


class Direction(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"

    @property
    def sign(self) -> int:
        return 1 if self is Direction.LONG else -1

    @property
    def entry_side(self) -> Side:
        return Side.BUY if self is Direction.LONG else Side.SELL

    @property
    def exit_side(self) -> Side:
        return Side.SELL if self is Direction.LONG else Side.BUY

    @property
    def opposite(self) -> Direction:
        return Direction.SHORT if self is Direction.LONG else Direction.LONG


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderStatus(str, Enum):
    CREATED = "CREATED"
    OPEN = "OPEN"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


_ORDER_TRANSITIONS = {
    OrderStatus.CREATED: {
        OrderStatus.OPEN,
        OrderStatus.PARTIALLY_FILLED,
        OrderStatus.FILLED,
        OrderStatus.REJECTED,
    },
    OrderStatus.OPEN: {OrderStatus.PARTIALLY_FILLED, OrderStatus.FILLED, OrderStatus.CANCELLED},
    OrderStatus.PARTIALLY_FILLED: {
        OrderStatus.PARTIALLY_FILLED,
        OrderStatus.FILLED,
        OrderStatus.CANCELLED,
    },
    OrderStatus.FILLED: set(),
    OrderStatus.CANCELLED: set(),
    OrderStatus.REJECTED: set(),
}


class InvalidTransition(ValueError):
    pass


def ensure_order_transition(current: OrderStatus, target: OrderStatus) -> None:
    if target not in _ORDER_TRANSITIONS[current]:
        raise InvalidTransition(f"Order cannot move from {current.value} to {target.value}")


def money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_STEP, rounding=ROUND_HALF_EVEN)


def round_quantity(value: Decimal) -> Decimal:
    """Round down so sizing can never exceed the intended notional."""
    return value.quantize(QUANTITY_STEP, rounding=ROUND_DOWN)


@dataclass(frozen=True)
class FillModel:
    """Half the spread plus slippage always moves the price against the trader."""

    commission_bps: Decimal
    spread_bps: Decimal
    slippage_bps: Decimal

    def market_price(self, side: Side, reference: Decimal) -> Decimal:
        if reference <= ZERO:
            raise ValueError("Reference price must be positive")
        cost = (self.spread_bps / 2 + self.slippage_bps) / BPS
        factor = 1 + cost if side is Side.BUY else 1 - cost
        return money(reference * factor)

    def limit_price(self, side: Side, limit: Decimal, reference: Decimal) -> Decimal | None:
        """Return the fill price, or None while the limit is not reached.

        The reference is treated as a mid price: a buy needs the ask (mid plus half the spread) at or
        below the limit. Slippage does not apply because a limit bounds the price.
        """
        half_spread = self.spread_bps / 2 / BPS
        if side is Side.BUY:
            ask = money(reference * (1 + half_spread))
            return ask if ask <= limit else None
        bid = money(reference * (1 - half_spread))
        return bid if bid >= limit else None

    def fee(self, price: Decimal, quantity: Decimal) -> Decimal:
        return money(price * quantity * self.commission_bps / BPS)


@dataclass(frozen=True)
class PositionState:
    direction: Direction
    quantity: Decimal
    entry_price: Decimal
    entry_fees: Decimal = ZERO  # Entry fees not yet attributed to a closed trade.

    @property
    def margin(self) -> Decimal:
        return money(self.quantity * self.entry_price)

    def unrealized(self, mark: Decimal) -> Decimal:
        return money((mark - self.entry_price) * self.quantity * self.direction.sign)


@dataclass(frozen=True)
class ClosedPortion:
    quantity: Decimal
    gross_pnl: Decimal
    entry_fee: Decimal
    exit_fee: Decimal
    net_pnl: Decimal
    return_pct: Decimal


def increase_position(
    position: PositionState | None,
    direction: Direction,
    price: Decimal,
    quantity: Decimal,
    fee: Decimal,
) -> PositionState:
    if quantity <= ZERO:
        raise ValueError("Fill quantity must be positive")
    if position is None:
        return PositionState(direction, quantity, price, fee)
    if position.direction is not direction:
        raise ValueError("Close the opposite position before increasing")
    total = position.quantity + quantity
    average = (position.entry_price * position.quantity + price * quantity) / total
    return PositionState(direction, total, money(average), position.entry_fees + fee)


def reduce_position(
    position: PositionState, price: Decimal, quantity: Decimal, exit_fee: Decimal
) -> tuple[PositionState | None, ClosedPortion]:
    """Close all or part of a position. Entry fees are attributed pro rata to the closed part."""
    if quantity <= ZERO or quantity > position.quantity:
        raise ValueError("Exit quantity must be positive and no larger than the position")
    full_close = quantity == position.quantity
    gross = money((price - position.entry_price) * quantity * position.direction.sign)
    entry_fee = (
        position.entry_fees
        if full_close
        else money(position.entry_fees * quantity / position.quantity)
    )
    net = gross - entry_fee - exit_fee
    cost = position.entry_price * quantity
    closed = ClosedPortion(
        quantity=quantity,
        gross_pnl=gross,
        entry_fee=entry_fee,
        exit_fee=exit_fee,
        net_pnl=net,
        return_pct=(net / cost * HUNDRED).quantize(Decimal("0.0001")),
    )
    if full_close:
        return None, closed
    return (
        replace(
            position,
            quantity=position.quantity - quantity,
            entry_fees=position.entry_fees - entry_fee,
        ),
        closed,
    )


def size_order(equity: Decimal, percent: Decimal, price: Decimal) -> Decimal:
    if price <= ZERO or equity <= ZERO:
        return ZERO
    return round_quantity(equity * percent / HUNDRED / price)


def protective_levels(
    direction: Direction, entry: Decimal, stop_pct: Decimal | None, target_pct: Decimal | None
) -> tuple[Decimal | None, Decimal | None]:
    sign = direction.sign
    stop = money(entry * (1 - sign * stop_pct / HUNDRED)) if stop_pct else None
    target = money(entry * (1 + sign * target_pct / HUNDRED)) if target_pct else None
    return stop, target


def protective_trigger(
    direction: Direction, mark: Decimal, stop: Decimal | None, target: Decimal | None
) -> str | None:
    """The stop is checked first: when both could apply, assume the worse outcome."""
    if stop is not None and (mark - stop) * direction.sign <= ZERO:
        return "STOP_LOSS"
    if target is not None and (mark - target) * direction.sign >= ZERO:
        return "TAKE_PROFIT"
    return None


def quote_currency_matches(symbol: str, currency: str) -> bool:
    return base_ticker(symbol).endswith(currency.upper())


def base_ticker(symbol: str) -> str:
    ticker = symbol.upper().split(":")[-1]
    return ticker[:-2] if ticker.endswith(".P") else ticker


def supports_short(symbol: str) -> bool:
    """Only perpetual contracts (TradingView's ``.P`` suffix) may be shorted; spot may not."""
    return symbol.upper().endswith(".P")
