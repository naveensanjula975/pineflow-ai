"""Typed strategy specification, shared by both AI providers and used as the structured-output schema.

Numbers are decimal strings, and indicator parameters are a list rather than a mapping, because the
Anthropic SDK sends open-ended dictionaries as objects without keys and they come back empty.
"""

from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.modules.ai.pine_renderer import PARAMETERS, outputs_for
from app.modules.trading.domain import supports_short


def _decimal_string(value: str) -> str:
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ValueError("must be a decimal number") from None
    if not number.is_finite() or abs(number) >= Decimal("1e12"):
        raise ValueError("is out of range")
    return value


DecimalString = Annotated[str, AfterValidator(_decimal_string)]
IndicatorType = Literal[
    "EMA",
    "SMA",
    "RSI",
    "ATR",
    "MACD",
    "BOLLINGER",
    "VWAP",
    "SUPERTREND",
    "CPR",
    "ADX",
    "STOCHASTIC",
    "HIGHEST",
    "LOWEST",
    "FIBONACCI",
]
Side = Literal["LONG", "SHORT"]
TIMEFRAME = r"^\d{1,3}[mhDWM]$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Parameter(Strict):
    name: str
    value: DecimalString


class Indicator(Strict):
    id: str = Field(
        pattern=r"^[a-z][a-z0-9_]{0,30}$", description="Short unique identifier, for example ema9"
    )
    type: IndicatorType
    timeframe: str | None = Field(
        pattern=TIMEFRAME, description="Only when it differs from the chart timeframe"
    )
    parameters: list[Parameter]


class Operand(Strict):
    kind: Literal["INDICATOR", "PRICE", "CONSTANT"]
    indicator_id: str | None
    output: str | None = Field(description="Indicator output name; 'value' for single-output indicators")
    price: Literal["open", "high", "low", "close"] | None
    value: DecimalString | None


class Condition(Strict):
    left: Operand
    operator: Literal["CROSSES_ABOVE", "CROSSES_BELOW", "GT", "LT", "GTE", "LTE"]
    right: Operand
    description: str


class Rule(Strict):
    """All conditions must hold. Several rules for one direction are alternatives."""

    direction: Side
    conditions: list[Condition]


class ProtectiveRule(Strict):
    type: Literal["NONE", "PERCENT", "ATR"]
    value: DecimalString | None

    @model_validator(mode="after")
    def value_matches_type(self) -> Self:
        if self.type != "NONE" and (self.value is None or Decimal(self.value) <= 0):
            raise ValueError("a positive value is required")
        if self.type == "PERCENT" and Decimal(self.value or 0) >= 100:
            raise ValueError("a percentage must be below 100")
        return self


class PositionSizing(Strict):
    type: Literal["PERCENT_EQUITY", "FIXED_QUANTITY"]
    value: DecimalString

    @model_validator(mode="after")
    def value_in_range(self) -> Self:
        amount = Decimal(self.value)
        if amount <= 0 or (self.type == "PERCENT_EQUITY" and amount > 100):
            raise ValueError("position size must be positive and at most 100% of equity")
        return self


class StrategySpecification(Strict):
    name: str
    description: str
    market_type: Literal["SPOT", "PERPETUAL", "STOCK", "FOREX", "FUTURES", "INDEX"]
    symbols: list[str]
    exchange: str
    timeframe: str = Field(pattern=TIMEFRAME)
    direction: Literal["LONG", "SHORT", "BOTH"]
    indicators: list[Indicator]
    entry_rules: list[Rule]
    exit_rules: list[Rule]
    stop_loss: ProtectiveRule
    take_profit: ProtectiveRule
    position_sizing: PositionSizing
    max_positions: Literal[1]
    pyramiding: int
    session: str | None = Field(pattern=r"^\d{4}-\d{4}$", description="HHMM-HHMM in the strategy timezone")
    timezone: str
    commission_percent: DecimalString
    slippage_ticks: int
    execution_assumptions: list[str]
    unresolved_questions: list[str]

    @model_validator(mode="after")
    def check_references(self) -> Self:
        if not 1 <= len(self.name) <= 120:
            raise ValueError("name must have 1 to 120 characters")
        if not self.symbols or any(":" not in symbol for symbol in self.symbols):
            raise ValueError("symbols must look like EXCHANGE:TICKER")
        if not 0 <= self.pyramiding <= 10 or not 0 <= self.slippage_ticks <= 1000:
            raise ValueError("pyramiding or slippage is out of range")
        if not 0 <= Decimal(self.commission_percent) <= 10:
            raise ValueError("commission is out of range")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            raise ValueError("timezone is unknown") from None
        kinds = {indicator.id: indicator.type for indicator in self.indicators}
        if len(kinds) != len(self.indicators):
            raise ValueError("indicator ids must be unique")
        for indicator in self.indicators:
            known = {name for name, _, _ in PARAMETERS[indicator.type]}
            if unknown := {p.name for p in indicator.parameters} - known:
                raise ValueError(f"{indicator.type} has no parameter {sorted(unknown)[0]}")
        for rule in [*self.entry_rules, *self.exit_rules]:
            if not rule.conditions:
                raise ValueError("a rule needs at least one condition")
            for operand in (o for c in rule.conditions for o in (c.left, c.right)):
                if operand.kind == "INDICATOR":
                    kind = kinds.get(operand.indicator_id or "")
                    if kind is None or (operand.output or "value") not in outputs_for(kind):
                        raise ValueError(f"unknown indicator output {operand.indicator_id}.{operand.output}")
                elif operand.kind == "PRICE" and operand.price is None:
                    raise ValueError("a price operand needs a price")
                elif operand.kind == "CONSTANT" and operand.value is None:
                    raise ValueError("a constant operand needs a value")
        sides = {rule.direction for rule in self.entry_rules}
        if (self.direction != "BOTH" and sides - {self.direction}) or (
            self.market_type == "SPOT" and "SHORT" in sides and not supports_short(self.symbols[0])
        ):
            raise ValueError(
                "entry rules conflict with the direction or with a spot market, which cannot be shorted"
            )
        return self


class PineGeneration(Strict):
    pine_script: str
    change_summary: str
