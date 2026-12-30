import copy
from pathlib import Path

import pytest

from app.modules.ai.mock_extractor import extract
from app.modules.ai.pine_renderer import (
    PARAMETERS,
    UnsupportedSpecification,
    outputs_for,
    pine_timeframe,
    render_pine,
)
from app.modules.ai.pine_validator import mask_literals, passed, validate_pine

EXAMPLE = (
    "Create a momentum strategy using CPR pivots, EMA 9 and EMA 21 crossover, and RSI above 50, "
    "on a 15-minute chart. Stop loss 2%, take profit 5%."
)
EXAMPLES = next(p / "examples" for p in Path(__file__).resolve().parents if (p / "examples").is_dir())
GOLDEN = EXAMPLES / "pine-scripts"


def codes(source):
    return {finding.code for finding in validate_pine(source)}


def test_the_example_prompt_is_understood_and_its_gaps_are_asked_about():
    spec = extract(EXAMPLE)
    assert spec["timeframe"] == "15m"
    assert spec["stop_loss"] == {"type": "PERCENT", "value": "2"}
    assert spec["take_profit"] == {"type": "PERCENT", "value": "5"}
    assert [item["id"] for item in spec["indicators"]] == ["ema9", "ema21", "rsi14", "cpr"]
    descriptions = [c["description"] for c in spec["entry_rules"][0]["conditions"]]
    assert descriptions == ["EMA 9 crosses above EMA 21", "RSI is above 50"]
    questions = " ".join(spec["unresolved_questions"])
    for topic in ("CPR", "long only", "symbol", "position"):
        assert topic in questions


def test_answers_close_the_open_questions():
    answers = " Go long only above CPR on BINANCE:ETHUSDT with 5% of equity."
    spec = extract(EXAMPLE + answers)
    assert spec["unresolved_questions"] == []
    assert spec["symbols"] == ["BINANCE:ETHUSDT"]
    assert spec["position_sizing"]["value"] == "5"


def test_no_entry_rule_is_invented():
    spec = extract("Make me money")
    assert spec["entry_rules"] == []
    with pytest.raises(UnsupportedSpecification):
        render_pine(spec)


def test_both_directions_are_mirrored():
    spec = extract("EMA 9 and EMA 21 crossover with RSI above 60, long and short, BINANCE:BTCUSDT.P 1h")
    short = next(rule for rule in spec["entry_rules"] if rule["direction"] == "SHORT")
    assert [c["operator"] for c in short["conditions"]] == ["CROSSES_BELOW", "LT"]
    assert short["conditions"][1]["right"]["value"] == "40"
    source = render_pine(spec)
    assert "strategy.short" in source
    assert "stopLossPercent" not in source
    assert passed(validate_pine(source))


def test_shorting_a_spot_market_is_questioned():
    spec = extract("EMA 9 and EMA 21 crossover, long and short on BINANCE:BTCUSDT")
    assert spec["direction"] == "LONG"
    assert [rule["direction"] for rule in spec["entry_rules"]] == ["LONG"]
    assert any("cannot be sold short" in question for question in spec["unresolved_questions"])


@pytest.mark.parametrize(
    "prompt",
    [
        EXAMPLE,
        "MACD with VWAP and ADX, long, stop 1.5%, target 3%",
        "Supertrend 4h long and short on BINANCE:BTCUSDT.P",
        "Bollinger bands mean reversion long, SMA 200",
        "20 bar breakout, long, 1D, stop loss 4%",
    ],
)
def test_rendered_scripts_pass_static_checks(prompt):
    source = render_pine(extract(prompt))
    assert source.startswith("//@version=6\n")
    assert [f for f in validate_pine(source) if f.severity == "ERROR"] == []


@pytest.mark.parametrize("kind", sorted(PARAMETERS))
def test_every_indicator_output_renders(kind):
    spec = extract("EMA 9 and EMA 21 crossover long")
    for output in outputs_for(kind):
        candidate = copy.deepcopy(spec)
        candidate["indicators"] = [{"id": "x", "type": kind, "timeframe": None, "parameters": []}]
        candidate["entry_rules"][0]["conditions"] = [
            {
                "left": {"kind": "INDICATOR", "indicator_id": "x", "output": output},
                "operator": "GT",
                "right": {"kind": "CONSTANT", "value": "1"},
                "description": "",
            }
        ]
        assert passed(validate_pine(render_pine(candidate)))


def test_other_timeframes_use_the_non_repainting_form():
    spec = extract("EMA 9 and EMA 21 crossover long")
    spec["indicators"][1]["timeframe"] = "4h"
    source = render_pine(spec)
    assert '"240", ta.ema(close, ind_ema21_length)[1], lookahead = barmerge.lookahead_on' in source
    assert codes(source) == {"NO_EXIT"}  # The prompt sets no stop, target or exit rule.


def test_atr_stops_are_frozen_at_entry():
    spec = extract("EMA 9 and EMA 21 crossover long")
    spec["stop_loss"] = {"type": "ATR", "value": "2"}
    source = render_pine(spec)
    assert "entryAtr * stopLossMultiple" in source
    assert passed(validate_pine(source))


def test_text_cannot_inject_code():
    spec = extract("EMA 9 and EMA 21 crossover long")
    spec["name"] = 'x", overlay = false)\nstrategy.close_all('
    spec["description"] = "line one\nstrategy.close_all()"
    source = render_pine(spec)
    assert "close_all" not in mask_literals(source)
    assert passed(validate_pine(source))


def test_unknown_references_are_refused():
    spec = extract("EMA 9 and EMA 21 crossover long")
    spec["entry_rules"][0]["conditions"][0]["left"]["indicator_id"] = "missing"
    with pytest.raises(UnsupportedSpecification):
        render_pine(spec)


def test_timeframes():
    assert [pine_timeframe(t) for t in ("15m", "4h", "1D", "1W")] == ["15", "240", "1D", "1W"]


VALID = """//@version=6
strategy("T")
if ta.crossover(close, ta.sma(close, 5))
    strategy.entry("L", strategy.long, alert_message = "x")
if close < open
    strategy.close("L", alert_message = "x")
"""


def test_a_minimal_script_is_clean():
    assert codes(VALID) == set()


@pytest.mark.parametrize(
    ("before", "after", "code"),
    [
        ("//@version=6", "//@version=5", "VERSION_HEADER"),
        ("ta.crossover", "crossover", "REMOVED_SYNTAX"),
        ("ta.sma", "ta.smoothed", "UNKNOWN_FUNCTION"),
        ("ta.sma(close, 5))", "ta.sma(close, 5)", "UNBALANCED_BRACKETS"),
        (
            "close < open",
            'close < request.security("X", "D", close, lookahead = barmerge.lookahead_on)',
            "LOOKAHEAD_BIAS",
        ),
        ("close < open", 'close < request.security("X", "D", close)', "POSSIBLE_REPAINT"),
        ("close < open", "close[-1] < open", "NEGATIVE_OFFSET"),
        ('strategy.long, alert_message = "x"', "strategy.long", "MISSING_ALERT_MESSAGE"),
        ("strategy.entry(", "strategy.cancel(", "NO_ENTRY"),
        ('strategy("T")', 'strategy("T")\nalert("x")', "TWO_ALERT_MECHANISMS"),
        ('strategy("T")', 'strategy("T") // api_key', "POSSIBLE_SECRET"),
    ],
)
def test_each_problem_is_reported(before, after, code):
    assert before in VALID
    assert code in codes(VALID.replace(before, after, 1))


def test_comments_and_strings_are_not_treated_as_code():
    assert codes(VALID + '// study( and sma(\nx = "security( [-1]"\n') == set()


def test_regression_library_stays_clean():
    scripts = sorted(GOLDEN.glob("*.pine"))
    assert len(scripts) >= 3
    for script in scripts:
        assert codes(script.read_text()) == set(), script.name
