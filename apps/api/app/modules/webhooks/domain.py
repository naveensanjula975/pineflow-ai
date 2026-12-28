"""TradingView signal contract. Standard library only; no I/O.

Two body shapes are accepted: the nested one TradingView sends (the ``signal`` object comes from the
Pine ``alert_message``) and a flat normalized one. Both become a ``Signal``.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from enum import Enum

SCHEMA_VERSION = 1
MAX_BODY_BYTES = 8 * 1024
# Published by TradingView: support article 43000529348, checked 2026-12-28.
TRADINGVIEW_IPS = frozenset({"52.89.214.238", "34.212.75.30", "54.218.53.128", "52.32.178.7"})
_EVENT_ID = re.compile(r"^[A-Za-z0-9._:\-]{1,120}$")
_SYMBOL = re.compile(r"^[A-Z0-9_]{1,20}:[A-Z0-9._\-]{1,40}$")


class SignalAction(str, Enum):
    ENTER_LONG = "ENTER_LONG"
    ENTER_SHORT = "ENTER_SHORT"
    EXIT_LONG = "EXIT_LONG"
    EXIT_SHORT = "EXIT_SHORT"

    @property
    def is_entry(self) -> bool:
        return self.value.startswith("ENTER")

    @property
    def direction(self) -> str:
        return self.value.split("_")[1]


class EventStatus(str, Enum):
    RECEIVED = "RECEIVED"
    VALIDATED = "VALIDATED"
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    EXECUTED = "EXECUTED"
    DUPLICATE = "DUPLICATE"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"


class SignalError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Signal:
    event_id: str
    strategy_version_id: str
    deployment_id: str
    symbol: str
    action: SignalAction
    order_type: str
    signal_price: Decimal
    signal_time: datetime
    quantity: Decimal | None = None
    limit_price: Decimal | None = None
    reason: str | None = None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    # 256 bits of randomness: a plain hash is enough and gives an indexed lookup.
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_symbol(symbol: str) -> str:
    """Upper-case and drop the ``_DL``/``_DLY`` suffix TradingView adds to delayed exchanges."""
    exchange, separator, ticker = symbol.strip().upper().partition(":")
    if separator:
        exchange = re.sub(r"_(DLY|DL)$", "", exchange)
    return f"{exchange}{separator}{ticker}"


def _decimal(data: dict, name: str, required: bool) -> Decimal | None:
    raw = data.get(name)
    if raw is None or raw == "":
        if required:
            raise SignalError("MISSING_FIELD", f"'{name}' is required")
        return None
    if isinstance(raw, bool) or not isinstance(raw, (str, int, Decimal)):
        raise SignalError("INVALID_FIELD", f"'{name}' must be a decimal string")
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise SignalError("INVALID_FIELD", f"'{name}' is not a number") from None
    if not value.is_finite() or value <= 0 or value >= Decimal("1e15"):
        raise SignalError("INVALID_FIELD", f"'{name}' is out of range")
    return value


def _text(data: dict, name: str) -> str:
    value = data.get(name)
    if value is None or value == "":
        raise SignalError("MISSING_FIELD", f"'{name}' is required")
    if not isinstance(value, str) or len(value) > 200:
        raise SignalError("INVALID_FIELD", f"'{name}' must be a short string")
    return value


def decode_body(body: bytes) -> dict:
    if len(body) > MAX_BODY_BYTES:
        raise SignalError("PAYLOAD_TOO_LARGE", f"Body exceeds {MAX_BODY_BYTES} bytes")
    try:
        data = json.loads(body.decode("utf-8"), parse_float=Decimal)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise SignalError("INVALID_JSON", "Body is not valid JSON") from None
    if not isinstance(data, dict):
        raise SignalError("INVALID_JSON", "Body must be a JSON object")
    return data


def parse_signal(data: dict) -> Signal:
    if data.get("schema_version") != SCHEMA_VERSION or isinstance(data["schema_version"], bool):
        raise SignalError("UNSUPPORTED_SCHEMA", f"'schema_version' must be {SCHEMA_VERSION}")
    nested = data.get("signal")
    if nested is not None:
        if not isinstance(nested, dict):
            raise SignalError("INVALID_FIELD", "'signal' must be an object")
        # Identity fields always come from the alert box, never from script output.
        data = {
            **data,
            "action": nested.get("action"),
            "event_id": nested.get("event_key"),
            "reason": nested.get("reason"),
        }

    event_id = _text(data, "event_id")
    if not _EVENT_ID.match(event_id):
        raise SignalError("INVALID_FIELD", "'event_id' contains unsupported characters")
    symbol = normalize_symbol(_text(data, "symbol"))
    if not _SYMBOL.match(symbol):
        raise SignalError("INVALID_FIELD", "'symbol' must look like EXCHANGE:TICKER")
    try:
        action = SignalAction(_text(data, "action"))
    except ValueError as error:
        if isinstance(error, SignalError):
            raise
        raise SignalError("INVALID_ACTION", "Unknown 'action'") from None
    try:
        signal_time = datetime.fromisoformat(_text(data, "signal_time").replace("Z", "+00:00"))
    except ValueError as error:
        if isinstance(error, SignalError):
            raise
        raise SignalError("INVALID_FIELD", "'signal_time' must be ISO 8601") from None
    if signal_time.tzinfo is None:
        raise SignalError("INVALID_FIELD", "'signal_time' needs a timezone")

    order_type = data.get("order_type", "MARKET")
    if order_type not in ("MARKET", "LIMIT"):
        raise SignalError("UNSUPPORTED_ORDER_TYPE", "'order_type' must be MARKET or LIMIT")
    limit_price = _decimal(data, "limit_price", required=order_type == "LIMIT")
    if order_type == "LIMIT" and not action.is_entry:
        raise SignalError("UNSUPPORTED_ORDER_TYPE", "Exits must be MARKET orders")

    reason = data.get("reason")
    signal_price = _decimal(data, "signal_price", required=True)
    assert signal_price is not None
    return Signal(
        event_id=event_id,
        strategy_version_id=_text(data, "strategy_version_id"),
        deployment_id=_text(data, "deployment_id"),
        symbol=symbol,
        action=action,
        order_type=order_type,
        signal_price=signal_price,
        signal_time=signal_time.astimezone(timezone.utc),
        quantity=_decimal(data, "quantity", required=False),
        limit_price=limit_price,
        reason=reason[:60] if isinstance(reason, str) else None,
    )


def alert_template(deployment_id: str, strategy_version_id: str) -> str:
    """Text for TradingView's alert Message box.

    ``{{strategy.order.alert_message}}`` is left unquoted because the Pine script emits a JSON object.
    """
    return (
        "{\n"
        f'  "schema_version": {SCHEMA_VERSION},\n'
        f'  "deployment_id": "{deployment_id}",\n'
        f'  "strategy_version_id": "{strategy_version_id}",\n'
        '  "symbol": "{{exchange}}:{{ticker}}",\n'
        '  "signal_time": "{{timenow}}",\n'
        '  "signal_price": "{{strategy.order.price}}",\n'
        '  "signal": {{strategy.order.alert_message}}\n'
        "}"
    )
