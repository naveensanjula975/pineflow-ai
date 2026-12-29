"""Static checks for generated Pine Script. Standard library only.

Passing these checks does NOT mean the script compiles. Only TradingView can establish that, which is
why a clean result still leaves the version in TRADINGVIEW_VERIFICATION_REQUIRED.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

MAX_SCRIPT_CHARS = 80_000


@dataclass(frozen=True)
class Finding:
    severity: str  # ERROR blocks the version; WARNING is shown to the user.
    code: str
    message: str
    line: int | None = None

    def as_dict(self) -> dict:
        return asdict(self)


# Names removed or renamed before v6, with the replacement to suggest.
_REMOVED = {
    r"(?<![\w.])study\s*\(": "indicator() or strategy()",
    r"(?<![\w.])security\s*\(": "request.security()",
    r"(?<![\w.])(?:sma|ema|rsi|atr|macd|crossover|crossunder|highest|lowest|stoch|vwma|rma)\s*\(": "the ta. namespace",
    r"(?<![\w.])tostring\s*\(": "str.tostring()",
    r"(?<![\w.])iff\s*\(": "the ?: operator",
    r"\btransp\s*=": "color.new()",
    r"\bwhen\s*=": "an if block",
}
_NAMESPACED = re.compile(r"(?<![\w.])(ta|strategy|request|input)\.([a-z_]+(?:\.[a-z_]+)*)\s*\(")
_KNOWN = {
    "ta": set(
        "alma atr barssince bb bbw cci change cmo cog correlation cross crossover crossunder cum dev dmi "
        "ema falling highest highestbars hma kc kcw linreg lowest lowestbars macd max median mfi min mode "
        "mom percentile_linear_interpolation percentile_nearest_rank percentrank pivot_point_levels "
        "pivothigh pivotlow range rising rma roc rsi sar sma stdev stoch supertrend swma tr tsi valuewhen "
        "variance vwap vwma wma wpr".split()
    ),
    "strategy": set(
        "entry exit close close_all order cancel cancel_all default_entry_qty convert_to_account "
        "convert_to_symbol".split()
    ),
    "request": set(
        "security security_lower_tf currency_rate dividends earnings economic financial quandl seed splits footprint".split()
    ),
    "input": set(
        "int float bool string color time session source symbol timeframe price text_area enum".split()
    ),
}


def mask_literals(source: str) -> str:
    """Blank out comments and string contents, keeping every offset and line number."""
    result: list[str] = []
    quote: str | None = None
    index = 0
    while index < len(source):
        char = source[index]
        if quote:
            if char == "\\" and index + 1 < len(source):
                result.append("  ")
                index += 2
                continue
            if char == quote or char == "\n":
                quote = None
                result.append(char)
            else:
                result.append(" ")
        elif char in "\"'":
            quote = char
            result.append(char)
        elif source.startswith("//", index):
            end = source.find("\n", index)
            end = len(source) if end == -1 else end
            result.append(" " * (end - index))
            index = end
            continue
        else:
            result.append(char)
        index += 1
    return "".join(result)


def _call_arguments(masked: str, open_index: int) -> str:
    depth = 0
    for index in range(open_index, len(masked)):
        if masked[index] in "([":
            depth += 1
        elif masked[index] in ")]":
            depth -= 1
            if depth == 0:
                return masked[open_index + 1 : index]
    return masked[open_index + 1 :]


def _split_arguments(arguments: str) -> list[str]:
    parts, depth, start = [], 0, 0
    for index, char in enumerate(arguments):
        depth += (char in "([") - (char in ")]")
        if char == "," and depth == 0:
            parts.append(arguments[start:index].strip())
            start = index + 1
    return [*parts, arguments[start:].strip()]


def _unbalanced(masked: str) -> int | None:
    stack: list[tuple[str, int]] = []
    pairs = {")": "(", "]": "["}
    for index, char in enumerate(masked):
        if char in "([":
            stack.append((char, index))
        elif char in ")]":
            if not stack or stack.pop()[0] != pairs[char]:
                return index
    return stack[-1][1] if stack else None


def validate_pine(source: str) -> list[Finding]:
    findings: list[Finding] = []
    masked = mask_literals(source)

    def line_of(index: int) -> int:
        return source.count("\n", 0, index) + 1

    def add(severity: str, code: str, message: str, index: int | None = None) -> None:
        findings.append(Finding(severity, code, message, None if index is None else line_of(index)))

    if len(source) > MAX_SCRIPT_CHARS:
        add("ERROR", "SCRIPT_TOO_LONG", f"Script exceeds {MAX_SCRIPT_CHARS} characters")
        return findings
    first = next((line.strip() for line in source.splitlines() if line.strip()), "")
    if first.replace(" ", "") != "//@version=6":
        add("ERROR", "VERSION_HEADER", "The first line must be //@version=6", 0)

    declarations = list(re.finditer(r"(?<![\w.])strategy\s*\(", masked))
    if len(declarations) != 1:
        add(
            "ERROR", "STRATEGY_DECLARATION", f"Expected one strategy() declaration, found {len(declarations)}"
        )
    unbalanced = _unbalanced(masked)
    if unbalanced is not None:
        add("ERROR", "UNBALANCED_BRACKETS", "Brackets are not balanced", unbalanced)

    for pattern, replacement in _REMOVED.items():
        for match in re.finditer(pattern, masked):
            add(
                "ERROR",
                "REMOVED_SYNTAX",
                f"'{match.group().strip()}' is not valid in v6; use {replacement}",
                match.start(),
            )
    for match in _NAMESPACED.finditer(masked):
        namespace, name = match.groups()
        if name.split(".")[0] in {"risk", "closedtrades", "opentrades"} and namespace == "strategy":
            continue
        if name not in _KNOWN[namespace]:
            add(
                "ERROR",
                "UNKNOWN_FUNCTION",
                f"{namespace}.{name}() is not a known Pine v6 function",
                match.start(),
            )

    entries = list(re.finditer(r"(?<![\w.])strategy\.(entry|order)\s*\(", masked))
    if not entries:
        add("ERROR", "NO_ENTRY", "The strategy never places an entry order")
    if not re.search(r"(?<![\w.])strategy\.(exit|close|close_all)\s*\(", masked):
        add("WARNING", "NO_EXIT", "No exit order found; positions close only on reversal")

    seen: dict[str, int] = {}
    for match in entries:
        # Read the id from the original text: string contents are blank in the masked copy.
        literal = re.match(r"\s*(?:id\s*=\s*)?([\"'])(.*?)\1", source[match.end() :])
        if literal:
            if literal[2] in seen:
                add(
                    "WARNING",
                    "DUPLICATE_ENTRY_ID",
                    f"Entry id '{literal[2]}' is also used on line {seen[literal[2]]}",
                    match.start(),
                )
            seen.setdefault(literal[2], line_of(match.start()))

    for match in re.finditer(r"(?<![\w.])strategy\.(entry|order|exit|close|close_all)\s*\(", masked):
        arguments = _call_arguments(masked, match.end() - 1)
        has_message = re.search(r"\balert_message\s*=", arguments) or (
            re.search(r"\balert_profit\s*=", arguments) and re.search(r"\balert_loss\s*=", arguments)
        )
        if not has_message:
            add(
                "ERROR",
                "MISSING_ALERT_MESSAGE",
                f"strategy.{match[1]}() has no alert_message, so its webhook would be unreadable",
                match.start(),
            )
    if re.search(r"(?<![\w.])alert\s*\(", masked):
        add(
            "ERROR",
            "TWO_ALERT_MECHANISMS",
            "alert() alongside order-fill alerts would send duplicate signals",
        )

    for match in re.finditer(r"(?<![\w.])request\.security\s*\(", masked):
        arguments = _split_arguments(_call_arguments(masked, match.end() - 1))
        lookahead = any("lookahead_on" in argument for argument in arguments)
        expression = next(
            (a.split("=", 1)[1] for a in arguments if re.match(r"expression\s*=", a)),
            arguments[2] if len(arguments) > 2 else "",
        ).strip()
        if expression.startswith("["):
            offset = all(
                re.search(r"\[\s*[1-9]\d*\s*\]$", part) for part in _split_arguments(expression[1:-1])
            )
        else:
            offset = bool(re.search(r"\[\s*[1-9]\d*\s*\]$", expression))
        if lookahead and not offset:
            add(
                "ERROR",
                "LOOKAHEAD_BIAS",
                "lookahead_on without a [1] offset reads future data",
                match.start(),
            )
        elif not lookahead:
            add(
                "WARNING",
                "POSSIBLE_REPAINT",
                "Higher-timeframe values may repaint; use expression[1] with lookahead_on",
                match.start(),
            )
    for match in re.finditer(r"\[\s*-\s*\d+\s*\]", masked):
        add("ERROR", "NEGATIVE_OFFSET", "Negative history offsets read future bars", match.start())
    if re.search(r"calc_on_every_tick\s*=\s*true", masked):
        add(
            "WARNING",
            "INTRABAR_CALCULATION",
            "calc_on_every_tick behaves differently live than on historical bars",
        )
    if re.search(r"process_orders_on_close\s*=\s*true", masked):
        add(
            "WARNING",
            "CLOSE_FILLS",
            "Filling at the signal bar's close is optimistic compared with live trading",
        )
    if re.search(r"(?i)https?://|api[_-]?key|secret|password", source):
        add("ERROR", "POSSIBLE_SECRET", "The script contains a URL or a credential-like word")
    return findings


def passed(findings: list[Finding]) -> bool:
    return not any(finding.severity == "ERROR" for finding in findings)
