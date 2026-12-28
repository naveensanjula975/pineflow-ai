from dataclasses import replace
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal as D

import pytest

from app.modules.risk.domain import AccountState, EntryRequest, RiskLimits, evaluate_entry, in_session

NOW = datetime(2026, 1, 5, 12, 0, tzinfo=timezone.utc)
LIMITS = RiskLimits(
    max_position_notional=D(2000),
    max_risk_per_trade_pct=D(2),
    max_daily_trades=5,
    max_daily_loss=D(300),
    max_total_exposure=D(5000),
    max_open_positions=3,
    max_symbol_exposure=D(3000),
    max_drawdown_pct=D(20),
    max_signal_age_seconds=60,
)
REQUEST = EntryRequest(
    symbol="BINANCE:BTCUSDT",
    notional=D(1000),
    fee=D(1),
    stop_loss_pct=D(2),
    signal_time=NOW - timedelta(seconds=2),
    is_short=False,
    short_supported=False,
)
STATE = AccountState(
    now=NOW,
    equity=D(10000),
    peak_equity=D(10000),
    available=D(10000),
    total_exposure=D(0),
    symbol_exposure=D(0),
    open_positions=0,
    opens_new_position=True,
    entries_today=0,
    realized_pnl_today=D(0),
)


def test_a_normal_entry_is_approved():
    decision = evaluate_entry(REQUEST, STATE, LIMITS)
    assert decision.approved
    assert decision.snapshot["risk_pct"] == "0.2100"


@pytest.mark.parametrize(
    ("request_changes", "state_changes", "limit_changes", "code"),
    [
        ({}, {"global_kill_switch": True}, {}, "GLOBAL_KILL_SWITCH"),
        ({}, {"account_active": False}, {}, "ACCOUNT_INACTIVE"),
        ({}, {"entries_frozen": True}, {}, "ENTRIES_FROZEN"),
        ({}, {"deployment_active": False}, {}, "DEPLOYMENT_NOT_ACTIVE"),
        ({"signal_time": NOW - timedelta(seconds=61)}, {}, {}, "SIGNAL_EXPIRED"),
        ({"signal_time": NOW + timedelta(seconds=31)}, {}, {}, "SIGNAL_FROM_FUTURE"),
        ({"price_is_fresh": False}, {}, {}, "STALE_MARKET_DATA"),
        ({}, {}, {"allowed_symbols": ("BINANCE:ETHUSDT",)}, "SYMBOL_NOT_ALLOWED"),
        ({}, {}, {"session_start_utc": time(13), "session_end_utc": time(20)}, "OUTSIDE_SESSION"),
        ({"is_short": True}, {}, {}, "SHORT_NOT_SUPPORTED"),
        ({"notional": D(0)}, {}, {}, "ORDER_TOO_SMALL"),
        ({}, {"entries_today": 5}, {}, "MAX_DAILY_TRADES"),
        ({}, {"realized_pnl_today": D(-300)}, {}, "MAX_DAILY_LOSS"),
        ({}, {"equity": D(8000)}, {}, "MAX_DRAWDOWN"),
        ({}, {"open_positions": 3}, {}, "MAX_OPEN_POSITIONS"),
        ({"notional": D(2001)}, {}, {}, "MAX_POSITION_SIZE"),
        ({"stop_loss_pct": None}, {}, {}, "MAX_RISK_PER_TRADE"),
        ({}, {"symbol_exposure": D(2001)}, {}, "MAX_SYMBOL_EXPOSURE"),
        ({}, {"total_exposure": D(4001)}, {}, "MAX_TOTAL_EXPOSURE"),
        ({}, {"available": D(1000)}, {}, "INSUFFICIENT_BALANCE"),
    ],
)
def test_each_limit_rejects(request_changes, state_changes, limit_changes, code):
    decision = evaluate_entry(
        replace(REQUEST, **request_changes), replace(STATE, **state_changes), replace(LIMITS, **limit_changes)
    )
    assert not decision.approved
    assert decision.reason_code == code


def test_values_exactly_at_a_limit_are_allowed():
    state = replace(STATE, available=D(2001), total_exposure=D(3000), symbol_exposure=D(1000))
    assert evaluate_entry(replace(REQUEST, notional=D(2000)), state, LIMITS).approved


def test_adding_to_a_position_ignores_the_position_count():
    state = replace(STATE, open_positions=3, opens_new_position=False)
    assert evaluate_entry(REQUEST, state, LIMITS).approved


def test_session_may_cross_midnight():
    assert in_session(time(23), time(22), time(2))
    assert in_session(time(1), time(22), time(2))
    assert not in_session(time(12), time(22), time(2))
