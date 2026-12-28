from decimal import Decimal as D
from pathlib import Path

import pytest

from app.modules.analytics.domain import drawdown_series, max_drawdown, trade_stats
from app.modules.backtesting.domain import UnsupportedCsv, parse_trades_csv

EXAMPLES = next(p / "examples" for p in Path(__file__).resolve().parents if (p / "examples").is_dir())
SAMPLE = (EXAMPLES / "backtest-csv" / "list-of-trades.csv").read_text()


def test_imports_the_sample_file():
    result = parse_trades_csv(SAMPLE)
    assert result.currency == "USDT"
    assert [trade.net_profit for trade in result.trades] == [D("48.00"), D("-24.20"), D("17.80")]
    assert result.trades[0].entry_price == D(100)


def test_newer_column_names_and_unicode_minus():
    text = (
        "Trade number,Type,Date and time,Signal,Price USD,Size (qty),Net P&L USD\n"
        "1,Exit short,2026-01-05 14:30,x,\"1,105.00\",10,\u221248.00\n"
        "1,Entry short,2026-01-05 10:15,x,\"1,100.00\",10,\u221248.00\n"
    )
    trade = parse_trades_csv(text).trades[0]
    assert (trade.direction, trade.entry_price, trade.net_profit) == ("SHORT", D(1100), D(-48))


def test_open_trades_are_skipped_and_counted():
    result = parse_trades_csv(SAMPLE + "4,Entry long,2026-01-08 08:30,Long,108.00,10,\n")
    assert len(result.trades) == 3
    assert result.open_trades_skipped == 1


@pytest.mark.parametrize(
    "text",
    [
        "",
        "a,b\n1,2\n",
        SAMPLE.splitlines()[0],
        SAMPLE.replace("Entry long", "Bought", 1),
        SAMPLE.replace("105.00", "abc", 1),
        SAMPLE.replace("2026-01-05 10:15", "05/01/26", 1),
    ],
)
def test_unsupported_files_are_rejected(text):
    with pytest.raises(UnsupportedCsv):
        parse_trades_csv(text)


def test_drawdown():
    assert drawdown_series([D(100), D(120), D(90), D(130)]) == [D(0), D(0), D(25), D(0)]
    assert max_drawdown([]) == D(0)


def test_trade_stats():
    stats = trade_stats([D(30), D(-10), D(0), D(10)])
    assert (stats["win_rate"], stats["profit_factor"], stats["net_pnl"]) == (D(50), D(4), D(30))
    empty = trade_stats([])
    assert empty["win_rate"] is None and empty["profit_factor"] is None
