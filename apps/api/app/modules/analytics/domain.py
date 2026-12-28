"""Performance statistics. Standard library only."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from decimal import Decimal

ZERO = Decimal("0")
HUNDRED = Decimal("100")


def drawdown_series(equity: Sequence[Decimal]) -> list[Decimal]:
    """Percent below the running peak at each point, as zero or a positive number."""
    peak = ZERO
    result = []
    for value in equity:
        peak = max(peak, value)
        result.append((peak - value) / peak * HUNDRED if peak > ZERO else ZERO)
    return result


def max_drawdown(equity: Sequence[Decimal]) -> Decimal:
    return max(drawdown_series(equity), default=ZERO)


def trade_stats(net_pnls: Iterable[Decimal]) -> dict:
    """Break-even trades count toward the total but are neither wins nor losses."""
    values = list(net_pnls)
    wins = [value for value in values if value > ZERO]
    losses = [value for value in values if value < ZERO]
    gross_loss = -sum(losses, ZERO)
    return {
        "total_trades": len(values),
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "win_rate": Decimal(len(wins)) / len(values) * HUNDRED if values else None,
        "profit_factor": sum(wins, ZERO) / gross_loss if gross_loss else None,
        "average_trade": sum(values, ZERO) / len(values) if values else None,
        "net_pnl": sum(values, ZERO),
    }
