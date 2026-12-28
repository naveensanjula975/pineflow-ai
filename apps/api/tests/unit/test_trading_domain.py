from decimal import Decimal as D

import pytest

from app.modules.trading.domain import (
    Direction,
    FillModel,
    InvalidTransition,
    OrderStatus,
    Side,
    ensure_order_transition,
    increase_position,
    protective_levels,
    protective_trigger,
    quote_currency_matches,
    reduce_position,
    size_order,
    supports_short,
)

MODEL = FillModel(commission_bps=D(10), spread_bps=D(4), slippage_bps=D(3))


def test_market_fills_always_cost_the_trader():
    assert MODEL.market_price(Side.BUY, D(100)) == D("100.05")
    assert MODEL.market_price(Side.SELL, D(100)) == D("99.95")


def test_commission_is_charged_on_notional():
    assert MODEL.fee(D("100.05"), D(2)) == D("0.2001")


def test_limit_buy_waits_for_the_ask():
    assert MODEL.limit_price(Side.BUY, D(100), D(100)) is None  # Ask is 100.02.
    assert MODEL.limit_price(Side.BUY, D(100), D("99.9")) == D("99.91998")


def test_limit_sell_waits_for_the_bid():
    assert MODEL.limit_price(Side.SELL, D(100), D(100)) is None
    assert MODEL.limit_price(Side.SELL, D(100), D("100.1")) == D("100.07998")


@pytest.mark.parametrize(
    ("direction", "exit_price", "gross"),
    [
        (Direction.LONG, D(110), D(20)),
        (Direction.LONG, D(95), D(-10)),
        (Direction.SHORT, D(90), D(20)),
        (Direction.SHORT, D(105), D(-10)),
    ],
)
def test_profit_and_loss_by_direction(direction, exit_price, gross):
    position = increase_position(None, direction, D(100), D(2), D("0.2"))
    remaining, closed = reduce_position(position, exit_price, D(2), D("0.3"))
    assert remaining is None
    assert closed.gross_pnl == gross
    assert closed.net_pnl == gross - D("0.5")


def test_average_entry_price_after_adding():
    position = increase_position(None, Direction.LONG, D(100), D(1), D("0.1"))
    position = increase_position(position, Direction.LONG, D(110), D(3), D("0.33"))
    assert position.entry_price == D("107.5")
    assert position.quantity == D(4)
    assert position.entry_fees == D("0.43")


def test_partial_exits_attribute_every_entry_fee_exactly_once():
    position = increase_position(None, Direction.LONG, D(100), D(3), D("0.1"))
    fees = D(0)
    for _ in range(3):
        position, closed = reduce_position(position, D(101), D(1), D(0))
        fees += closed.entry_fee
    assert position is None
    assert fees == D("0.1")


def test_cannot_close_more_than_is_open():
    position = increase_position(None, Direction.LONG, D(100), D(1), D(0))
    with pytest.raises(ValueError):
        reduce_position(position, D(100), D(2), D(0))


def test_cannot_add_in_the_opposite_direction():
    position = increase_position(None, Direction.LONG, D(100), D(1), D(0))
    with pytest.raises(ValueError):
        increase_position(position, Direction.SHORT, D(100), D(1), D(0))


def test_sizing_rounds_down():
    assert size_order(D(10000), D(10), D("95000")) == D("0.010526")
    assert size_order(D(0), D(10), D(100)) == D(0)


def test_protective_levels_and_triggers():
    assert protective_levels(Direction.LONG, D(100), D(2), D(5)) == (D(98), D(105))
    assert protective_levels(Direction.SHORT, D(100), D(2), D(5)) == (D(102), D(95))
    assert protective_levels(Direction.LONG, D(100), None, None) == (None, None)
    assert protective_trigger(Direction.LONG, D(98), D(98), D(105)) == "STOP_LOSS"
    assert protective_trigger(Direction.LONG, D(106), D(98), D(105)) == "TAKE_PROFIT"
    assert protective_trigger(Direction.SHORT, D(103), D(102), D(95)) == "STOP_LOSS"
    assert protective_trigger(Direction.SHORT, D(100), D(102), D(95)) is None


def test_order_transitions():
    ensure_order_transition(OrderStatus.CREATED, OrderStatus.FILLED)
    ensure_order_transition(OrderStatus.OPEN, OrderStatus.CANCELLED)
    for finished in (OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED):
        with pytest.raises(InvalidTransition):
            ensure_order_transition(finished, OrderStatus.OPEN)


def test_symbol_rules():
    assert quote_currency_matches("BINANCE:BTCUSDT", "USDT")
    assert quote_currency_matches("BINANCE:BTCUSDT.P", "USDT")
    assert not quote_currency_matches("COINBASE:BTCUSD", "USDT")
    assert supports_short("BINANCE:BTCUSDT.P")
    assert not supports_short("BINANCE:BTCUSDT")
