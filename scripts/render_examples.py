"""Regenerate examples/pine-scripts from the deterministic renderer. Needs no packages."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.modules.ai.mock_extractor import extract  # noqa: E402
from app.modules.ai.pine_renderer import render_pine  # noqa: E402

EXAMPLES = {
    "ema-rsi-cpr-momentum": "EMA 9 and EMA 21 crossover with RSI above 50, long only above CPR, "
    "BINANCE:BTCUSDT, 15 minute chart, 10% of equity, stop loss 2%, take profit 5%",
    "supertrend-long-short": "Supertrend with ADX, long and short, BINANCE:BTCUSDT.P, 1h, 10% of equity, stop loss 3%, take profit 6%",
    "range-breakout": "20 bar breakout, long, BINANCE:ETHUSDT, 4h, 10% of equity, stop loss 4%, take profit 8%",
    "bollinger-mean-reversion": "Bollinger bands mean reversion with SMA 200, long, BINANCE:BTCUSDT, 1h, 5% of equity, stop loss 2%, take profit 3%",
}

for name, prompt in EXAMPLES.items():
    target = ROOT / "examples" / "pine-scripts" / f"{name}.pine"
    target.write_text(render_pine(extract(prompt)))
    print(target.relative_to(ROOT))
