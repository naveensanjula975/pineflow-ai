"""Deterministic pre-trade checks. Standard library only; no I/O and no AI."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from decimal import Decimal

ZERO = Decimal("0")
HUNDRED = Decimal("100")
CLOCK_SKEW = timedelta(seconds=30)


@dataclass(frozen=True)
class RiskLimits:
    max_position_notional: Decimal
    max_risk_per_trade_pct: Decimal
    max_daily_trades: int
    max_daily_loss: Decimal
    max_total_exposure: Decimal
    max_open_positions: int
    max_symbol_exposure: Decimal
    max_drawdown_pct: Decimal
    max_signal_age_seconds: int
    allowed_symbols: tuple[str, ...] = ()
    session_start_utc: time | None = None
    session_end_utc: time | None = None


@dataclass(frozen=True)
class EntryRequest:
    symbol: str
    notional: Decimal
    fee: Decimal
    stop_loss_pct: Decimal | None
    signal_time: datetime
    is_short: bool
    short_supported: bool
    price_is_fresh: bool = True


@dataclass(frozen=True)
class AccountState:
    now: datetime
    equity: Decimal
    peak_equity: Decimal
    available: Decimal
    total_exposure: Decimal  # Open margin plus reservations held by pending orders.
    symbol_exposure: Decimal
    open_positions: int
    opens_new_position: bool
    entries_today: int
    realized_pnl_today: Decimal
    account_active: bool = True
    entries_frozen: bool = False
    global_kill_switch: bool = False
    deployment_active: bool = True


@dataclass(frozen=True)
class RiskDecision:
    approved: bool
    reason_code: str
    detail: str
    snapshot: dict = field(default_factory=dict)


def in_session(now: time, start: time | None, end: time | None) -> bool:
    if start is None or end is None:
        return True
    if start <= end:
        return start <= now < end
    return now >= start or now < end  # The session crosses midnight.


def evaluate_entry(request: EntryRequest, state: AccountState, limits: RiskLimits) -> RiskDecision:
    """Return the first failed check. Callers must hold the account lock.

    Exits never come through here: a limit that blocks new risk must not trap an open position.
    """
    age = state.now - request.signal_time
    drawdown = (
        (state.peak_equity - state.equity) / state.peak_equity * HUNDRED if state.peak_equity > ZERO else ZERO
    )
    # Without a stop the whole notional is at risk.
    stop_pct = request.stop_loss_pct if request.stop_loss_pct else HUNDRED
    no_stop_note = (
        "" if request.stop_loss_pct else ". Without a percentage stop the full order value counts as risk"
    )
    trade_risk = request.notional * stop_pct / HUNDRED + request.fee
    risk_pct = trade_risk / state.equity * HUNDRED if state.equity > ZERO else HUNDRED
    allowed = {symbol.upper() for symbol in limits.allowed_symbols}

    checks = [
        (state.global_kill_switch, "GLOBAL_KILL_SWITCH", "Trading is halted platform-wide"),
        (not state.account_active, "ACCOUNT_INACTIVE", "The trading account is not active"),
        (state.entries_frozen, "ENTRIES_FROZEN", "New entries are frozen on this account"),
        (not state.deployment_active, "DEPLOYMENT_NOT_ACTIVE", "The deployment is not accepting entries"),
        (
            age > timedelta(seconds=limits.max_signal_age_seconds),
            "SIGNAL_EXPIRED",
            f"Signal is {int(age.total_seconds())}s old; the limit is {limits.max_signal_age_seconds}s",
        ),
        (age < -CLOCK_SKEW, "SIGNAL_FROM_FUTURE", "Signal time is ahead of the server clock"),
        (not request.price_is_fresh, "STALE_MARKET_DATA", "No fresh market price is available"),
        (
            bool(allowed) and request.symbol.upper() not in allowed,
            "SYMBOL_NOT_ALLOWED",
            f"{request.symbol} is not on the allowed list",
        ),
        (
            not in_session(state.now.time(), limits.session_start_utc, limits.session_end_utc),
            "OUTSIDE_SESSION",
            "Outside the allowed trading session",
        ),
        (
            request.is_short and not request.short_supported,
            "SHORT_NOT_SUPPORTED",
            f"{request.symbol} cannot be sold short",
        ),
        (request.notional <= ZERO, "ORDER_TOO_SMALL", "The order rounds to zero"),
        (
            state.entries_today >= limits.max_daily_trades,
            "MAX_DAILY_TRADES",
            f"Daily entry limit of {limits.max_daily_trades} reached",
        ),
        (
            -state.realized_pnl_today >= limits.max_daily_loss,
            "MAX_DAILY_LOSS",
            f"Daily loss limit of {limits.max_daily_loss} reached",
        ),
        (
            drawdown >= limits.max_drawdown_pct,
            "MAX_DRAWDOWN",
            f"Drawdown is {drawdown:.2f}%; the limit is {limits.max_drawdown_pct}%",
        ),
        (
            state.opens_new_position and state.open_positions >= limits.max_open_positions,
            "MAX_OPEN_POSITIONS",
            f"Open position limit of {limits.max_open_positions} reached",
        ),
        (
            request.notional > limits.max_position_notional,
            "MAX_POSITION_SIZE",
            f"Order value {request.notional} exceeds {limits.max_position_notional}",
        ),
        (
            risk_pct > limits.max_risk_per_trade_pct,
            "MAX_RISK_PER_TRADE",
            f"Trade risks {risk_pct:.2f}% of equity; the limit is {limits.max_risk_per_trade_pct}%"
            + no_stop_note,
        ),
        (
            state.symbol_exposure + request.notional > limits.max_symbol_exposure,
            "MAX_SYMBOL_EXPOSURE",
            "Symbol exposure limit exceeded",
        ),
        (
            state.total_exposure + request.notional > limits.max_total_exposure,
            "MAX_TOTAL_EXPOSURE",
            "Total exposure limit exceeded",
        ),
        (
            request.notional + request.fee > state.available,
            "INSUFFICIENT_BALANCE",
            f"Needs {request.notional + request.fee}; {state.available} is available",
        ),
    ]
    snapshot = {
        "equity": str(state.equity),
        "available": str(state.available),
        "notional": str(request.notional),
        "risk_pct": f"{risk_pct:.4f}",
        "drawdown_pct": f"{drawdown:.4f}",
        "entries_today": state.entries_today,
        "open_positions": state.open_positions,
    }
    for failed, code, detail in checks:
        if failed:
            return RiskDecision(False, code, detail, snapshot)
    return RiskDecision(True, "APPROVED", "All risk checks passed", snapshot)
