import json
from datetime import datetime, timezone
from decimal import Decimal as D

import pytest

from app.modules.webhooks.domain import (
    SignalAction,
    SignalError,
    alert_template,
    decode_body,
    hash_token,
    new_token,
    normalize_symbol,
    parse_signal,
)

FLAT = {
    "schema_version": 1,
    "strategy_version_id": "version",
    "deployment_id": "deployment",
    "event_id": "ENTER_LONG-1767608100000",
    "symbol": "BINANCE:BTCUSDT",
    "action": "ENTER_LONG",
    "order_type": "MARKET",
    "quantity": "0.001",
    "signal_price": "95000.00",
    "signal_time": "2026-01-05T10:15:00Z",
}


def test_parses_the_normalized_shape():
    signal = parse_signal(FLAT)
    assert signal.action is SignalAction.ENTER_LONG
    assert signal.quantity == D("0.001")
    assert signal.signal_time == datetime(2026, 1, 5, 10, 15, tzinfo=timezone.utc)


def test_a_filled_alert_template_round_trips():
    """Fill the placeholders the way TradingView does and parse the result."""
    body = alert_template("deployment", "version")
    for placeholder, value in {
        "{{exchange}}": "BINANCE",
        "{{ticker}}": "BTCUSDT",
        "{{timenow}}": "2026-01-05T10:15:01Z",
        "{{strategy.order.price}}": "95000.1",
        "{{strategy.order.alert_message}}": json.dumps(
            {"action": "EXIT_LONG", "event_key": "EXIT_LONG-1767608100000", "reason": "STOP_LOSS"}
        ),
    }.items():
        body = body.replace(placeholder, value)
    signal = parse_signal(decode_body(body.encode()))
    assert signal.action is SignalAction.EXIT_LONG
    assert signal.event_id == "EXIT_LONG-1767608100000"
    assert signal.reason == "STOP_LOSS"
    assert signal.signal_price == D("95000.1")


def test_script_output_cannot_override_the_deployment():
    nested = {**FLAT, "signal": {"action": "ENTER_LONG", "event_key": "k", "deployment_id": "other"}}
    assert parse_signal(nested).deployment_id == "deployment"


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"schema_version": 2}, "UNSUPPORTED_SCHEMA"),
        ({"schema_version": True}, "UNSUPPORTED_SCHEMA"),
        ({"event_id": None}, "MISSING_FIELD"),
        ({"event_id": "bad id\n"}, "INVALID_FIELD"),
        ({"symbol": "BTCUSDT"}, "INVALID_FIELD"),
        ({"action": "BUY"}, "INVALID_ACTION"),
        ({"signal_price": "0"}, "INVALID_FIELD"),
        ({"signal_price": "NaN"}, "INVALID_FIELD"),
        ({"signal_price": "{{strategy.order.price}}"}, "INVALID_FIELD"),
        ({"quantity": "-1"}, "INVALID_FIELD"),
        ({"signal_time": "2026-01-05T10:15:00"}, "INVALID_FIELD"),
        ({"signal_time": "yesterday"}, "INVALID_FIELD"),
        ({"order_type": "STOP"}, "UNSUPPORTED_ORDER_TYPE"),
        ({"order_type": "LIMIT"}, "MISSING_FIELD"),
        ({"order_type": "LIMIT", "limit_price": "1", "action": "EXIT_LONG"}, "UNSUPPORTED_ORDER_TYPE"),
    ],
)
def test_invalid_signals(changes, code):
    with pytest.raises(SignalError) as error:
        parse_signal({**FLAT, **changes})
    assert error.value.code == code


@pytest.mark.parametrize("body", [b"", b"not json", b"[1]", b"\xff", b"[" * 5000])
def test_invalid_bodies(body):
    with pytest.raises(SignalError) as error:
        decode_body(body)
    assert error.value.code == "INVALID_JSON"


def test_oversized_body():
    with pytest.raises(SignalError) as error:
        decode_body(b"x" * 9000)
    assert error.value.code == "PAYLOAD_TOO_LARGE"


def test_tokens_are_unique_and_only_the_hash_is_comparable():
    first, second = new_token(), new_token()
    assert first != second
    assert len(first) >= 43
    assert hash_token(first) == hash_token(first)
    assert first not in hash_token(first)


def test_delayed_exchange_suffix_is_removed():
    assert normalize_symbol("nasdaq_dly:aapl") == "NASDAQ:AAPL"
