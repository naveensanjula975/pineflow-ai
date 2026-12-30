"""Deterministic specification -> Pine Script v6. Standard library only.

Input is ``StrategySpecification.model_dump(mode="json")``. This backs the mock AI provider and gives
the regression library a reproducible source. Anything it cannot express raises
``UnsupportedSpecification`` instead of being dropped silently.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from decimal import Decimal

ALERT_HELPER = """// Builds the JSON that PineFlow AI reads through {{strategy.order.alert_message}}.
signalMessage(string action, string reason) =>
    '{"action":"' + action + '","event_key":"' + action + '-' + str.tostring(time) + '","reason":"' + reason + '"}'"""


class UnsupportedSpecification(ValueError):
    pass


# type -> ordered (parameter, default, is_integer)
PARAMETERS: dict[str, list[tuple[str, str, bool]]] = {
    "EMA": [("length", "21", True)],
    "SMA": [("length", "50", True)],
    "RSI": [("length", "14", True)],
    "ATR": [("length", "14", True)],
    "MACD": [("fast", "12", True), ("slow", "26", True), ("signal", "9", True)],
    "BOLLINGER": [("length", "20", True), ("multiplier", "2", False)],
    "VWAP": [],
    "SUPERTREND": [("factor", "3", False), ("atr_length", "10", True)],
    "CPR": [],
    "ADX": [("length", "14", True), ("smoothing", "14", True)],
    "STOCHASTIC": [("length", "14", True), ("smooth_k", "3", True), ("smooth_d", "3", True)],
    "HIGHEST": [("length", "20", True)],
    "LOWEST": [("length", "20", True)],
    "FIBONACCI": [("lookback", "100", True), ("ratio", "0.618", False)],
}
OUTPUTS: dict[str, list[str]] = {
    "MACD": ["line", "signal", "histogram"],
    "BOLLINGER": ["middle", "upper", "lower"],
    "SUPERTREND": ["line", "direction"],
    "CPR": ["pivot", "bottom", "top"],
    "ADX": ["adx", "plus_di", "minus_di"],
    "STOCHASTIC": ["k", "d"],
}
_OVERLAY = {"EMA", "SMA", "BOLLINGER", "VWAP", "CPR", "HIGHEST", "LOWEST", "FIBONACCI"}
_OPERATORS = {"GT": ">", "LT": "<", "GTE": ">=", "LTE": "<="}
_PRICES = {"open", "high", "low", "close"}
_COLORS = ["color.blue", "color.orange", "color.teal", "color.purple", "color.gray"]
_IDENTIFIER = re.compile(r"^[a-z][a-z0-9_]{0,30}$")


def outputs_for(kind: str) -> list[str]:
    return OUTPUTS.get(kind, ["value"])


def _number(value: object) -> str:
    number = Decimal(str(value))
    if not number.is_finite():
        raise UnsupportedSpecification("Numbers must be finite")
    text = format(number, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _string(value: str) -> str:
    """Pine string literal. Control characters are dropped so text cannot break out of the literal."""
    clean = "".join(ch for ch in value if ch.isprintable())
    return '"' + clean.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _comment(value: str) -> str:
    return " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())


def pine_timeframe(value: str) -> str:
    match = re.fullmatch(r"(\d+)([mhDWM])", value)
    if not match:
        raise UnsupportedSpecification(f"Unknown timeframe {value!r}")
    amount, unit = int(match[1]), match[2]
    if unit == "m":
        return str(amount)
    if unit == "h":
        return str(amount * 60)
    return f"{amount}{unit}"


class _Renderer:
    def __init__(self, spec: dict) -> None:
        self.spec = spec
        self.inputs: list[str] = []
        self.calculations: list[str] = []
        self.plots: list[str] = []
        self.references: dict[tuple[str, str], str] = {}

    def render(self) -> str:
        spec = self.spec
        for index, indicator in enumerate(spec["indicators"]):
            self._indicator(indicator, _COLORS[index % len(_COLORS)])
        entries = {side: self._rules(spec["entry_rules"], side, "Entry") for side in ("LONG", "SHORT")}
        exits = {side: self._rules(spec["exit_rules"], side, "Exit") for side in ("LONG", "SHORT")}
        if not any(entries.values()):
            raise UnsupportedSpecification("At least one entry rule is required")
        if spec["direction"] == "LONG" and entries["SHORT"]:
            raise UnsupportedSpecification("Short entry rules conflict with a long-only strategy")
        if spec["direction"] == "SHORT" and entries["LONG"]:
            raise UnsupportedSpecification("Long entry rules conflict with a short-only strategy")

        orders: list[str] = []
        for side in ("LONG", "SHORT"):
            if entries[side]:
                orders += self._orders(side, entries[side], exits[side])

        sections = [
            self._header(),
            "// ---------- Inputs ----------\n" + "\n".join(self._common_inputs() + self.inputs),
            "// ---------- Indicators ----------\n" + "\n".join(self.calculations or ["// None"]),
            "// ---------- Filters ----------\n" + "\n".join(self._filters()),
            ALERT_HELPER,
            "// ---------- Rules and orders ----------\n" + "\n".join(orders),
            "// ---------- Plots ----------\n"
            + "\n".join(self.plots or ['plot(close, "Close", display = display.none)']),
        ]
        return "\n\n".join(sections) + "\n"

    def _header(self) -> str:
        spec = self.spec
        sizing = spec["position_sizing"]
        quantity_type = {
            "PERCENT_EQUITY": "strategy.percent_of_equity",
            "FIXED_QUANTITY": "strategy.fixed",
        }[sizing["type"]]
        return f"""//@version=6
// {_comment(spec["name"])}
// {_comment(spec["description"])}
// Generated by PineFlow AI. Historical bars do not record the order of prices inside a bar, so a
// backtest cannot know whether a stop or a target was hit first when one bar touches both.
strategy(
     title = {_string(spec["name"])},
     overlay = true,
     initial_capital = 10000,
     default_qty_type = {quantity_type},
     default_qty_value = {_number(sizing["value"])},
     commission_type = strategy.commission.percent,
     commission_value = {_number(spec["commission_percent"])},
     slippage = {int(spec["slippage_ticks"])},
     pyramiding = {int(spec["pyramiding"])},
     calc_on_every_tick = false,
     process_orders_on_close = false)"""

    def _common_inputs(self) -> list[str]:
        spec = self.spec
        lines = [
            'startDate = input.time(timestamp("2020-01-01T00:00:00+00:00"), "Start date", group = "Date range")',
            'endDate = input.time(timestamp("2099-12-31T00:00:00+00:00"), "End date", group = "Date range")',
        ]
        if spec.get("session"):
            lines.append(
                f'tradingSession = input.session({_string(spec["session"])}, "Trading session", group = "Session")'
            )
        for key, name, title in (
            ("stop_loss", "stopLoss", "Stop loss"),
            ("take_profit", "takeProfit", "Take profit"),
        ):
            rule = spec[key]
            if rule["type"] == "PERCENT":
                lines.append(
                    f'{name}Percent = input.float({_number(rule["value"])}, "{title} %", minval = 0.01, step = 0.1, group = "Risk")'
                )
            elif rule["type"] == "ATR":
                lines.append(
                    f'{name}Multiple = input.float({_number(rule["value"])}, "{title} ATR multiple", minval = 0.1, step = 0.1, group = "Risk")'
                )
        if "ATR" in (spec["stop_loss"]["type"], spec["take_profit"]["type"]):
            lines.append('riskAtrLength = input.int(14, "Risk ATR length", minval = 1, group = "Risk")')
        return lines

    def _filters(self) -> list[str]:
        spec = self.spec
        lines = ["inDateRange = time >= startDate and time <= endDate"]
        if spec.get("session"):
            lines.append(
                f"inSession = not na(time(timeframe.period, tradingSession, {_string(spec['timezone'])}))"
            )
        else:
            lines.append("inSession = true")
        lines.append("canEnter = inDateRange and inSession and barstate.isconfirmed")
        if "ATR" in (spec["stop_loss"]["type"], spec["take_profit"]["type"]):
            lines += [
                "riskAtr = ta.atr(riskAtrLength)",
                "// Freeze ATR when the position opens or flips so the stop does not drift.",
                "positionChanged = ta.change(math.sign(strategy.position_size)) != 0",
                "var float entryAtr = na",
                "if positionChanged",
                "    entryAtr := riskAtr[1]",
            ]
        return lines

    def _indicator(self, indicator: dict, color: str) -> None:
        kind, name = indicator["type"], indicator["id"]
        if kind not in PARAMETERS:
            raise UnsupportedSpecification(f"Indicator {kind} is not supported")
        if not _IDENTIFIER.match(name):
            raise UnsupportedSpecification(f"Invalid indicator id {name!r}")
        variable = "ind_" + name
        if (name, outputs_for(kind)[0]) in self.references:
            raise UnsupportedSpecification(f"Duplicate indicator id {name!r}")
        given = {item["name"]: item["value"] for item in indicator["parameters"]}
        unknown = set(given) - {parameter for parameter, _, _ in PARAMETERS[kind]}
        if unknown:
            raise UnsupportedSpecification(f"{kind} has no parameter {sorted(unknown)[0]!r}")
        p: dict[str, str] = {}
        for parameter, default, is_integer in PARAMETERS[kind]:
            value = _number(given.get(parameter, default))
            if is_integer and ("." in value or int(value) < 1):
                raise UnsupportedSpecification(f"{kind} {parameter} must be a whole number of at least 1")
            p[parameter] = f"{variable}_{parameter}"
            function = "input.int" if is_integer else "input.float"
            minimum = ", minval = 1" if is_integer else ", step = 0.1"
            title = f"{kind} {parameter.replace('_', ' ')}"
            self.inputs.append(
                f'{p[parameter]} = {function}({value}, "{title}"{minimum}, group = "{kind} ({name})")'
            )

        names = [variable] if kind not in OUTPUTS else [f"{variable}_{output}" for output in OUTPUTS[kind]]
        for output, reference in zip(outputs_for(kind), names, strict=True):
            self.references[(name, output)] = reference

        single: dict[str, Callable[[], str]] = {
            "EMA": lambda: f"ta.ema(close, {p['length']})",
            "SMA": lambda: f"ta.sma(close, {p['length']})",
            "RSI": lambda: f"ta.rsi(close, {p['length']})",
            "ATR": lambda: f"ta.atr({p['length']})",
            "VWAP": lambda: "ta.vwap(hlc3)",
            # [1] excludes the current bar, otherwise a breakout could never trigger.
            "HIGHEST": lambda: f"ta.highest(high, {p['length']})[1]",
            "LOWEST": lambda: f"ta.lowest(low, {p['length']})[1]",
        }
        timeframe = indicator.get("timeframe")
        if timeframe and kind not in {"EMA", "SMA", "RSI", "ATR"}:
            raise UnsupportedSpecification(f"{kind} on another timeframe is not supported")

        if kind in single:
            expression = single[kind]()
            if timeframe:
                # [1] with lookahead_on is TradingView's documented non-repainting form. Neither half
                # may be removed: without [1] this would leak future data.
                expression = (
                    f'request.security(syminfo.tickerid, "{pine_timeframe(timeframe)}", '
                    f"{expression}[1], lookahead = barmerge.lookahead_on)"
                )
            self.calculations.append(f"{variable} = {expression}")
        elif kind == "MACD":
            self.calculations.append(
                f"[{', '.join(names)}] = ta.macd(close, {p['fast']}, {p['slow']}, {p['signal']})"
            )
        elif kind == "BOLLINGER":
            self.calculations.append(f"[{', '.join(names)}] = ta.bb(close, {p['length']}, {p['multiplier']})")
        elif kind == "SUPERTREND":
            self.calculations.append("// Supertrend direction is -1 in an uptrend and 1 in a downtrend.")
            self.calculations.append(
                f"[{', '.join(names)}] = ta.supertrend({p['factor']}, {p['atr_length']})"
            )
        elif kind == "ADX":
            adx, plus, minus = names
            self.calculations.append(f"[{plus}, {minus}, {adx}] = ta.dmi({p['length']}, {p['smoothing']})")
        elif kind == "STOCHASTIC":
            k, d = names
            self.calculations.append(
                f"{k} = ta.sma(ta.stoch(close, high, low, {p['length']}), {p['smooth_k']})"
            )
            self.calculations.append(f"{d} = ta.sma({k}, {p['smooth_d']})")
        elif kind == "FIBONACCI":
            self.calculations += [
                f"{variable}_high = ta.highest(high, {p['lookback']})[1]",
                f"{variable}_low = ta.lowest(low, {p['lookback']})[1]",
                f"{variable} = {variable}_high - ({variable}_high - {variable}_low) * {p['ratio']}",
            ]
        elif kind == "CPR":
            pivot, bottom, top = names
            self.calculations += [
                "// Previous day's completed values: [1] with lookahead_on does not repaint.",
                f'[{variable}_h, {variable}_l, {variable}_c] = request.security(syminfo.tickerid, "D", [high[1], low[1], close[1]], lookahead = barmerge.lookahead_on)',
                f"{pivot} = ({variable}_h + {variable}_l + {variable}_c) / 3",
                f"{variable}_a = ({variable}_h + {variable}_l) / 2",
                f"{variable}_b = 2 * {pivot} - {variable}_a",
                f"{bottom} = math.min({variable}_a, {variable}_b)",
                f"{top} = math.max({variable}_a, {variable}_b)",
            ]
        if kind in _OVERLAY:
            for output, reference in zip(outputs_for(kind), names, strict=True):
                label = f"{kind} {name}" + ("" if output == "value" else f" {output}")
                self.plots.append(f'plot({reference}, "{label}", color = {color})')
        elif kind == "SUPERTREND":
            self.plots.append(
                f'plot({names[0]}, "Supertrend {name}", color = {names[1]} < 0 ? color.green : color.red)'
            )

    def _operand(self, operand: dict) -> str:
        kind = operand["kind"]
        if kind == "CONSTANT":
            return _number(operand["value"])
        if kind == "PRICE":
            if operand.get("price") not in _PRICES:
                raise UnsupportedSpecification("Price operands must be open, high, low or close")
            return str(operand["price"])
        key = (operand.get("indicator_id"), operand.get("output") or "value")
        if key not in self.references:
            raise UnsupportedSpecification(f"Rule refers to unknown indicator output {key[0]}.{key[1]}")
        return self.references[key]

    def _rules(self, rules: list[dict], side: str, purpose: str) -> str:
        """Conditions inside a rule are ANDed; separate rules for one side are ORed."""
        groups = []
        for number, rule in enumerate((r for r in rules if r["direction"] == side), start=1):
            names = []
            for position, condition in enumerate(rule["conditions"], start=1):
                left, right = self._operand(condition["left"]), self._operand(condition["right"])
                operator = condition["operator"]
                if operator in _OPERATORS:
                    expression = f"{left} {_OPERATORS[operator]} {right}"
                elif operator in ("CROSSES_ABOVE", "CROSSES_BELOW"):
                    function = "ta.crossover" if operator == "CROSSES_ABOVE" else "ta.crossunder"
                    expression = f"{function}({left}, {right})"
                else:
                    raise UnsupportedSpecification(f"Unknown operator {operator}")
                # Named globals run on every bar, which ta.crossover needs for a correct history.
                name = f"{side.lower()}{purpose}{number}_{position}"
                self.calculations.append(f"{name} = {expression}")
                names.append(name)
            if not names:
                raise UnsupportedSpecification("A rule needs at least one condition")
            groups.append("(" + " and ".join(names) + ")")
        return " or ".join(groups)

    def _orders(self, side: str, entry: str, exit_rule: str) -> list[str]:
        long = side == "LONG"
        label = "Long" if long else "Short"
        condition = f"{side.lower()}Condition"
        lines = [
            f"{condition} = {entry}",
            f"if canEnter and {condition}",
            f'    strategy.entry("{label}", strategy.{side.lower()}, alert_message = signalMessage("ENTER_{side}", "ENTRY"))',
        ]
        in_position = "strategy.position_size > 0" if long else "strategy.position_size < 0"
        levels = []
        for key, name, sign in (
            ("take_profit", "limit", 1 if long else -1),
            ("stop_loss", "stop", -1 if long else 1),
        ):
            rule = self.spec[key]
            prefix = "takeProfit" if key == "take_profit" else "stopLoss"
            operator = "+" if sign > 0 else "-"
            if rule["type"] == "PERCENT":
                levels.append(f"{name} = strategy.position_avg_price * (1 {operator} {prefix}Percent / 100)")
            elif rule["type"] == "ATR":
                levels.append(f"{name} = strategy.position_avg_price {operator} entryAtr * {prefix}Multiple")
        if levels:
            lines += [
                "// Runs on bar close, so the bar on which the entry fills has no stop or target yet.",
                f"if {in_position}",
                f'    strategy.exit("{label} exit", from_entry = "{label}", {", ".join(levels)}, '
                f'alert_profit = signalMessage("EXIT_{side}", "TAKE_PROFIT"), alert_loss = signalMessage("EXIT_{side}", "STOP_LOSS"))',
            ]
        if exit_rule:
            lines += [
                f"{side.lower()}ExitCondition = {exit_rule}",
                f"if {in_position} and {side.lower()}ExitCondition and barstate.isconfirmed",
                f'    strategy.close("{label}", comment = "Rule exit", alert_message = signalMessage("EXIT_{side}", "RULE_EXIT"))',
            ]
        return lines


def render_pine(spec: dict) -> str:
    return _Renderer(spec).render()
