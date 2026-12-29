import asyncio
from datetime import timedelta
from decimal import Decimal as D
from uuid import UUID

import pytest

from app.database.models import OutboxEvent, utcnow
from app.workers import outbox
from app.workers.outbox import drain, monitor_market


async def ledger_matches(trader):
    account = (await trader.ok("GET", "/accounts"))[0]
    total = await trader.world.scalar(
        "SELECT sum(amount) FROM ledger_entries WHERE account_id = :id", id=UUID(account["id"])
    )
    assert D(account["cash_balance"]) == total
    return total


async def test_entry_and_exit_reconcile_with_the_ledger_and_the_dashboard(world):
    trader = await world.user()
    live = await trader.deploy()

    event = await live.signal("ENTER_LONG", "100")
    assert event["status"] == "EXECUTED"
    assert [step["status"] for step in event["timeline"]] == [
        "RECEIVED",
        "VALIDATED",
        "QUEUED",
        "PROCESSING",
        "EXECUTED",
    ]
    position = (await trader.ok("GET", "/positions"))[0]
    # 2 bps spread and 2 bps slippage: 1 bp + 2 bps against the trader.
    assert D(position["entry_price"]) == D("100.03")
    assert D(position["quantity"]) == D("9.997000")
    assert D(position["stop_loss"]) == D("98.0294")

    event = await live.signal("EXIT_LONG", "110", reason="TAKE_PROFIT")
    assert event["status"] == "EXECUTED"
    assert await trader.ok("GET", "/positions") == []
    trade = (await trader.ok("GET", "/trades"))["items"][0]
    assert D(trade["exit_price"]) == D("109.967")
    quantity = D("9.997")
    fees = (D("100.03") + D("109.967")) * quantity / 1000
    net = (D("109.967") - D("100.03")) * quantity - fees
    assert abs(D(trade["net_pnl"]) - net) < D("0.0000001")
    assert trade["exit_reason"] == "TAKE_PROFIT"

    assert await ledger_matches(trader) == D(10000) + D(trade["net_pnl"])
    overview = await trader.ok("GET", "/analytics/overview")
    assert D(overview["realized_pnl"]) == D(trade["net_pnl"])
    assert D(overview["equity"]) == D(10000) + D(trade["net_pnl"])
    assert overview["total_trades"] == 1


async def test_duplicate_alerts_execute_once(world):
    trader = await world.user()
    live = await trader.deploy()
    responses = await asyncio.gather(*(live.post("ENTER_LONG", "100", event_id="same") for _ in range(5)))
    assert sorted(r.json()["status"] for r in responses) == ["DUPLICATE"] * 4 + ["QUEUED"]
    await world.process()
    assert (await live.post("ENTER_LONG", "100", event_id="same")).json()["status"] == "DUPLICATE"
    await world.process()
    assert (await trader.ok("GET", "/orders"))["total"] == 1
    event = (await trader.ok("GET", "/webhook-events"))["items"][0]
    assert event["duplicate_count"] == 5


async def test_concurrent_signals_cannot_exceed_account_limits(world):
    trader = await world.user()
    settings = await trader.ok("GET", f"/risk/settings?account_id={trader.account['id']}")
    body = {k: v for k, v in settings.items() if k not in ("account_id", "updated_at")} | {
        "max_open_positions": 2
    }
    await trader.ok("PUT", f"/risk/settings?account_id={trader.account['id']}", json=body)
    deployments = [await trader.deploy() for _ in range(4)]
    for live in deployments:
        assert (await live.post("ENTER_LONG", "100")).json()["status"] == "QUEUED"
    await asyncio.gather(*(drain(world.factory, world.quotes, world.redis) for _ in range(4)))
    await world.process()
    assert len(await trader.ok("GET", "/positions")) == 2
    rejected = await trader.ok("GET", "/webhook-events?status=REJECTED")
    assert {event["error_code"] for event in rejected["items"]} == {"MAX_OPEN_POSITIONS"}
    await ledger_matches(trader)


async def test_signals_for_one_deployment_run_in_order(world):
    """Two workers must not process an exit before the entry that precedes it."""
    trader = await world.user()
    live = await trader.deploy()
    for action in ("ENTER_LONG", "EXIT_LONG") * 3:
        await live.post(action, "100")
    await asyncio.gather(*(drain(world.factory, world.quotes, world.redis) for _ in range(3)))
    await world.process()
    assert (await trader.ok("GET", "/trades"))["total"] == 3
    assert await trader.ok("GET", "/positions") == []


async def test_strategies_on_one_symbol_are_independent(world):
    trader = await world.user()
    first, second = await trader.deploy(), await trader.deploy()
    await first.signal("ENTER_LONG", "100")
    await second.signal("ENTER_LONG", "100")
    await first.signal("EXIT_LONG", "101")
    remaining = await trader.ok("GET", "/positions")
    assert [p["deployment_id"] for p in remaining] == [second.deployment["id"]]


async def test_pausing_blocks_entries_but_not_exits(world):
    trader = await world.user()
    live = await trader.deploy()
    await live.signal("ENTER_LONG", "100")
    await trader.ok("POST", f"/deployments/{live.deployment['id']}/pause")
    assert (await live.signal("ENTER_LONG", "100"))["error_code"] == "DEPLOYMENT_PAUSED"
    assert (await live.signal("EXIT_LONG", "101"))["status"] == "EXECUTED"


async def test_a_pause_applies_to_signals_already_queued(world):
    trader = await world.user()
    live = await trader.deploy()
    receipt = (await live.post("ENTER_LONG", "100")).json()
    await trader.ok("POST", f"/deployments/{live.deployment['id']}/pause")
    await world.process()
    event = await trader.ok("GET", f"/webhook-events/{receipt['event_id']}")
    assert event["error_code"] == "DEPLOYMENT_NOT_ACTIVE"


async def test_the_kill_switch_blocks_entries_but_not_exits(world):
    trader = await world.user()
    live = await trader.deploy()
    await live.signal("ENTER_LONG", "100")
    switch = {"scope": "ACCOUNT", "account_id": trader.account["id"], "enabled": True, "confirm": True}
    await trader.ok("POST", "/risk/kill-switch", json=switch)
    other = await trader.deploy()
    assert (await other.signal("ENTER_LONG", "100"))["error_code"] == "ENTRIES_FROZEN"
    assert (await live.signal("EXIT_LONG", "99"))["status"] == "EXECUTED"
    refused = await trader.call(
        "POST", "/risk/kill-switch", json={"scope": "GLOBAL", "enabled": True, "confirm": True}
    )
    assert refused.status_code == 403


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"strategy_version_id": "00000000-0000-0000-0000-000000000000"}, "STALE_VERSION"),
        ({"deployment_id": "00000000-0000-0000-0000-000000000000"}, "DEPLOYMENT_MISMATCH"),
        ({"symbol": "BINANCE:ETHUSDT"}, "SYMBOL_MISMATCH"),
        ({"action": "BUY"}, "INVALID_ACTION"),
    ],
)
async def test_bad_signals_are_logged_and_not_executed(world, changes, code):
    trader = await world.user()
    live = await trader.deploy()
    response = await world.http.post(
        live.path, json=live.body("ENTER_LONG", "100", event_id="fixable") | changes
    )
    assert response.status_code == 202
    assert response.json()["error_code"] == code
    assert await world.process() == 0
    # A corrected alert with the same id must still be accepted.
    assert (await live.post("ENTER_LONG", "100", event_id="fixable")).json()["status"] == "QUEUED"


async def test_malformed_json_is_logged(world):
    trader = await world.user()
    live = await trader.deploy()
    response = await world.http.post(live.path, content=b"{oops")
    assert response.json()["error_code"] == "INVALID_JSON"


async def test_expired_and_out_of_order_signals_are_rejected(world):
    trader = await world.user()
    live = await trader.deploy()
    old = await live.signal("ENTER_LONG", "100", at=utcnow() - timedelta(minutes=10))
    assert old["error_code"] == "SIGNAL_EXPIRED"
    await live.signal("ENTER_LONG", "100")
    late = await live.signal("EXIT_LONG", "100", at=utcnow() - timedelta(minutes=5))
    assert late["error_code"] == "OUT_OF_ORDER"
    assert len(await trader.ok("GET", "/positions")) == 1


async def test_reversal_closes_then_opens(world):
    trader = await world.user()
    live = await trader.deploy(
        "EMA 9 and EMA 21 crossover, long and short, BINANCE:BTCUSDT.P, 1h, 10% of equity, stop loss 2%, take profit 5%"
    )
    await live.signal("ENTER_LONG", "100")
    assert (await live.signal("ENTER_SHORT", "105"))["status"] == "EXECUTED"
    position = (await trader.ok("GET", "/positions"))[0]
    assert position["direction"] == "SHORT"
    assert (await trader.ok("GET", "/trades"))["items"][0]["exit_reason"] == "REVERSAL"
    await live.signal("EXIT_SHORT", "100")
    assert all(D(t["net_pnl"]) > 0 for t in (await trader.ok("GET", "/trades"))["items"])
    await ledger_matches(trader)


async def test_limit_order_reserves_balance_until_it_fills(world):
    trader = await world.user()
    live = await trader.deploy(simulation_model="MARKET_PRICE")
    await live.signal("ENTER_LONG", "100", order_type="LIMIT", limit_price="95")
    assert (await trader.ok("GET", "/orders"))["items"][0]["status"] == "OPEN"
    assert await world.scalar("SELECT count(*) FROM risk_reservations WHERE status = 'HELD'") == 1
    await monitor_market(world.factory, world.quotes, world.redis)
    assert await trader.ok("GET", "/positions") == []
    world.quotes.price = D("94.9")
    await monitor_market(world.factory, world.quotes, world.redis)
    assert D((await trader.ok("GET", "/positions"))[0]["entry_price"]) <= D(95)
    assert await world.scalar("SELECT count(*) FROM risk_reservations WHERE status = 'HELD'") == 0


async def test_cancelling_a_limit_order_releases_its_reservation(world):
    trader = await world.user()
    live = await trader.deploy(simulation_model="MARKET_PRICE")
    await live.signal("ENTER_LONG", "100", order_type="LIMIT", limit_price="95")
    order = (await trader.ok("GET", "/orders"))["items"][0]
    await trader.ok("POST", f"/orders/{order['id']}/cancel")
    assert await world.scalar("SELECT status FROM risk_reservations") == "RELEASED"
    assert (await trader.call("POST", f"/orders/{order['id']}/cancel")).status_code == 409


async def test_market_mode_ignores_the_alert_price_and_fires_stops(world):
    trader = await world.user()
    live = await trader.deploy(simulation_model="MARKET_PRICE")
    await live.signal("ENTER_LONG", "50")
    assert D((await trader.ok("GET", "/positions"))[0]["entry_price"]) == D("100.03")
    world.quotes.price = D(97)
    await monitor_market(world.factory, world.quotes, world.redis)
    assert (await trader.ok("GET", "/trades"))["items"][0]["exit_reason"] == "STOP_LOSS"


async def test_stale_prices_reject_entries_and_delay_exits(world):
    trader = await world.user()
    live = await trader.deploy(simulation_model="MARKET_PRICE")
    world.quotes.age = timedelta(minutes=1)
    assert (await live.signal("ENTER_LONG", "100"))["error_code"] == "STALE_MARKET_DATA"
    world.quotes.age = timedelta(0)
    await live.signal("ENTER_LONG", "100")
    world.quotes.price = None
    assert (await live.signal("EXIT_LONG", "100"))["status"] == "QUEUED"
    assert await world.scalar("SELECT attempts FROM outbox_events WHERE status = 'PENDING'") == 1
    world.quotes.price = D(101)
    async with outbox.system_session(world.factory) as session:
        await session.execute(OutboxEvent.__table__.update().values(available_at=utcnow()))
        await session.commit()
    await world.process()
    assert (await trader.ok("GET", "/trades"))["total"] == 1


async def test_a_crash_leaves_no_partial_state_and_ends_in_the_dead_letter(world, monkeypatch):
    trader = await world.user()
    live = await trader.deploy()
    real = outbox.execute_signal

    async def crash_after_execution(*args):
        await real(*args)
        raise RuntimeError("worker died")

    monkeypatch.setattr(outbox, "execute_signal", crash_after_execution)
    monkeypatch.setattr(outbox, "timedelta", lambda **_: timedelta(0))
    receipt = (await live.post("ENTER_LONG", "100")).json()
    assert await world.process() == outbox.MAX_ATTEMPTS
    assert await trader.ok("GET", "/positions") == []
    assert (await trader.ok("GET", "/orders"))["total"] == 0
    assert await ledger_matches(trader) == D(10000)
    assert (await trader.ok("GET", f"/webhook-events/{receipt['event_id']}"))["status"] == "FAILED"
    assert await world.scalar("SELECT status FROM outbox_events") == "DEAD"


async def test_a_redelivered_outbox_record_has_no_effect(world):
    trader = await world.user()
    live = await trader.deploy()
    await live.signal("ENTER_LONG", "100")
    async with outbox.system_session(world.factory) as session:
        await session.execute(OutboxEvent.__table__.update().values(status="PENDING"))
        await session.commit()
    assert await world.process() == 1
    assert (await trader.ok("GET", "/orders"))["total"] == 1


async def test_manual_close_needs_confirmation(world):
    trader = await world.user()
    live = await trader.deploy()
    await live.signal("ENTER_LONG", "100")
    position = (await trader.ok("GET", "/positions"))[0]
    assert (
        await trader.call("POST", f"/positions/{position['id']}/close", json={"confirm": False})
    ).status_code == 422
    await trader.ok("POST", f"/positions/{position['id']}/close", json={"confirm": True})
    assert (
        await trader.call("POST", f"/positions/{position['id']}/close", json={"confirm": True})
    ).status_code == 409
