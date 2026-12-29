"""Rule-based stand-in for AI extraction, used when no AI key is configured.

It recognises common phrasings only and asks about everything else. Output is always labelled as mock
in the API and UI. Standard library only.
"""

from __future__ import annotations

import re

_TIMEFRAME = re.compile(r"\b(\d+)\s*-?\s*(m|min|mins|minute|minutes|h|hr|hour|hours|d|day|w|week)\b", re.I)
_PERCENT = r"(\d+(?:\.\d+)?)\s*(?:%|percent)"
_NUMBER = r"(\d+(?:\.\d+)?)"


def _indicator(kind: str, identifier: str, **parameters: str) -> dict:
    return {
        "id": identifier,
        "type": kind,
        "timeframe": None,
        "parameters": [{"name": name, "value": value} for name, value in parameters.items()],
    }


def _ref(identifier: str, output: str = "value") -> dict:
    return {"kind": "INDICATOR", "indicator_id": identifier, "output": output, "price": None, "value": None}


def _price(name: str = "close") -> dict:
    return {"kind": "PRICE", "indicator_id": None, "output": None, "price": name, "value": None}


def _constant(value: str) -> dict:
    return {"kind": "CONSTANT", "indicator_id": None, "output": None, "price": None, "value": value}


def _condition(left: dict, operator: str, right: dict, text: str) -> dict:
    return {"left": left, "operator": operator, "right": right, "description": text}


_MIRROR = {
    "CROSSES_ABOVE": "CROSSES_BELOW",
    "CROSSES_BELOW": "CROSSES_ABOVE",
    "GT": "LT",
    "LT": "GT",
    "GTE": "LTE",
    "LTE": "GTE",
}


def extract(text: str) -> dict:
    """Read the whole conversation as one text; the last mention of a setting wins."""
    lower = text.lower()
    questions: list[str] = []
    indicators: list[dict] = []
    long_conditions: list[dict] = []
    short_conditions: list[dict] = []

    def both(
        left: dict,
        operator: str,
        right: dict,
        long_text: str,
        short_text: str,
        short_right: dict | None = None,
    ) -> None:
        long_conditions.append(_condition(left, operator, right, long_text))
        short_conditions.append(_condition(left, _MIRROR[operator], short_right or right, short_text))

    for kind in ("ema", "sma"):
        pattern = rf"\b{kind}\s*\(?(\d{{1,3}})\b|\b(\d{{1,3}})\s*-?\s*(?:period\s+)?{kind}\b"
        lengths = sorted({int(a or b) for a, b in re.findall(pattern, lower)})
        for length in lengths:
            indicators.append(_indicator(kind.upper(), f"{kind}{length}", length=str(length)))
        if len(lengths) >= 2 and "cross" in lower:
            fast, slow = lengths[0], lengths[1]
            both(
                _ref(f"{kind}{fast}"),
                "CROSSES_ABOVE",
                _ref(f"{kind}{slow}"),
                f"{kind.upper()} {fast} crosses above {kind.upper()} {slow}",
                f"{kind.upper()} {fast} crosses below {kind.upper()} {slow}",
            )
        elif len(lengths) == 1:
            both(
                _price(),
                "GT",
                _ref(f"{kind}{lengths[0]}"),
                f"Close is above {kind.upper()} {lengths[0]}",
                f"Close is below {kind.upper()} {lengths[0]}",
            )

    if re.search(r"\brsi\b", lower):
        indicators.append(_indicator("RSI", "rsi14", length="14"))
        match = re.search(rf"\brsi\b[^.\n]{{0,20}}?\b(above|over|below|under|>|<)\s*{_NUMBER}", lower)
        if match:
            above = match[1] in ("above", "over", ">")
            level = match[2]
            mirrored = f"{100 - float(level):g}"
            both(
                _ref("rsi14"),
                "GT" if above else "LT",
                _constant(level),
                f"RSI is {'above' if above else 'below'} {level}",
                f"RSI is {'below' if above else 'above'} {mirrored}",
                _constant(mirrored),
            )
        else:
            questions.append("What RSI level should confirm an entry?")

    if "macd" in lower:
        indicators.append(_indicator("MACD", "macd", fast="12", slow="26", signal="9"))
        both(
            _ref("macd", "line"),
            "CROSSES_ABOVE",
            _ref("macd", "signal"),
            "MACD line crosses above its signal line",
            "MACD line crosses below its signal line",
        )
    if "supertrend" in lower:
        indicators.append(_indicator("SUPERTREND", "supertrend", factor="3", atr_length="10"))
        both(
            _ref("supertrend", "direction"),
            "LT",
            _constant("0"),
            "Supertrend shows an uptrend",
            "Supertrend shows a downtrend",
        )
    if "vwap" in lower:
        indicators.append(_indicator("VWAP", "vwap"))
        both(_price(), "GT", _ref("vwap"), "Close is above VWAP", "Close is below VWAP")
    if re.search(r"\badx\b", lower):
        indicators.append(_indicator("ADX", "adx", length="14", smoothing="14"))
        for target in (long_conditions, short_conditions):
            target.append(_condition(_ref("adx", "adx"), "GT", _constant("20"), "ADX is above 20"))
    if "bollinger" in lower:
        indicators.append(_indicator("BOLLINGER", "bands", length="20", multiplier="2"))
        both(
            _price(),
            "CROSSES_ABOVE",
            _ref("bands", "lower"),
            "Close crosses back above the lower band",
            "Close crosses back below the upper band",
            _ref("bands", "upper"),
        )
        questions.append(
            "Bollinger Bands: I assumed a mean-reversion entry. Should it be a breakout instead?"
        )
    if "breakout" in lower and "bollinger" not in lower:
        indicators += [
            _indicator("HIGHEST", "range_high", length="20"),
            _indicator("LOWEST", "range_low", length="20"),
        ]
        both(
            _price(),
            "CROSSES_ABOVE",
            _ref("range_high"),
            "Close breaks above the 20-bar high",
            "Close breaks below the 20-bar low",
            _ref("range_low"),
        )
    if re.search(r"\bcpr\b|central pivot", lower):
        indicators.append(_indicator("CPR", "cpr"))
        if re.search(r"(above|over)\s+(?:the\s+)?(?:daily\s+)?(cpr|pivot|central)", lower):
            both(
                _price(),
                "GT",
                _ref("cpr", "top"),
                "Close is above the central pivot range",
                "Close is below the central pivot range",
                _ref("cpr", "bottom"),
            )
        else:
            questions.append(
                "How should CPR filter entries? For example: 'only go long above CPR'. It is plotted but not used in a rule yet."
            )

    direction = "LONG"
    if re.search(r"long\s*(and|&|/|or)\s*short|both directions", lower):
        direction = "BOTH"
    elif re.search(r"\bshort[- ]only\b|only short", lower):
        direction = "SHORT"
    elif not re.search(r"\blong\b", lower):
        questions.append("Should this trade long only, short only, or both? I assumed long only.")

    def percent(label: str) -> dict:
        matches = re.findall(rf"(?:{label})[^.%\n]{{0,15}}?{_PERCENT}|{_PERCENT}\s*(?:{label})", lower)
        if matches:
            return {"type": "PERCENT", "value": matches[-1][0] or matches[-1][1]}
        return {"type": "NONE", "value": None}

    stop_loss = percent(r"stop[- ]?loss|\bstop\b|\bsl\b")
    take_profit = percent(r"take[- ]?profit|\btarget\b|\btp\b")
    if stop_loss["type"] == "NONE":
        questions.append("Where should the stop loss go? None is set.")
    if take_profit["type"] == "NONE":
        questions.append("Where should profit be taken? None is set.")

    timeframes = _TIMEFRAME.findall(lower)
    if timeframes:
        amount, unit = timeframes[-1]
        timeframe = amount + {"m": "m", "h": "h", "d": "D", "w": "W"}[unit[0]]
    else:
        timeframe = "15m"
        questions.append("Which chart timeframe? I assumed 15 minutes.")

    symbols = re.findall(r"\b(?:([A-Z]{3,10}):)?([A-Z0-9]{2,10}(?:USDT|USDC|USD)(?:\.P)?)\b", text)
    if symbols:
        exchange, ticker = symbols[-1]
        symbol = f"{exchange or 'BINANCE'}:{ticker}"
        if not exchange:
            questions.append(f"Is {symbol} the right exchange and symbol?")
    else:
        symbol = "BINANCE:BTCUSDT"
        questions.append("Which symbol should this trade? I assumed BINANCE:BTCUSDT.")

    if direction != "LONG" and not symbol.endswith(".P"):
        questions.append(
            f"{symbol} is a spot market and cannot be sold short. Use a perpetual such as {symbol}.P, or trade long only?"
        )
        short_conditions = []
        if direction == "BOTH":
            direction = "LONG"

    entry_rules = []
    if long_conditions and direction in ("LONG", "BOTH"):
        entry_rules.append({"direction": "LONG", "conditions": long_conditions})
    if short_conditions and direction in ("SHORT", "BOTH"):
        entry_rules.append({"direction": "SHORT", "conditions": short_conditions})
    if not entry_rules:
        questions.append("What exact condition should open a trade? I could not identify an entry rule.")

    size = re.findall(rf"{_PERCENT}\s*(?:of\s+)?(?:my\s+|the\s+)?(?:equity|capital|account|balance)", lower)
    if not size:
        questions.append("How large should each position be? I assumed 10% of equity.")

    names = [
        indicator["type"].title() if len(indicator["type"]) > 4 else indicator["type"]
        for indicator in indicators
    ]
    title = " + ".join(dict.fromkeys(names)) or "Untitled"
    return {
        "name": f"{title} strategy"[:80],
        "description": " ".join(text.split())[:400],
        "market_type": "PERPETUAL" if symbol.endswith(".P") else "SPOT",
        "symbols": [symbol],
        "exchange": symbol.split(":")[0],
        "timeframe": timeframe,
        "direction": direction,
        "indicators": indicators,
        "entry_rules": entry_rules,
        "exit_rules": [],
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "position_sizing": {"type": "PERCENT_EQUITY", "value": size[-1] if size else "10"},
        "max_positions": 1,
        "pyramiding": 0,
        "session": None,
        "timezone": "UTC",
        "commission_percent": "0.1",
        "slippage_ticks": 2,
        "execution_assumptions": [
            "Signals are evaluated on bar close and orders fill at the next bar's open.",
            "Commission of 0.1% and 2 ticks of slippage are assumed unless you change them.",
        ],
        "unresolved_questions": questions,
    }
