import json
from uuid import uuid4

import jwt
import pytest
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.core.config import Settings
from app.core.logging import redact
from app.database.models import Strategy
from app.database.session import bind_workspace, system_session
from tests.integration.conftest import PROMPT


async def test_registration_creates_a_paper_workspace(world):
    trader = await world.user()
    me = await trader.ok("GET", "/auth/me")
    assert me["role"] == "ADMIN"
    assert trader.account["mode"] == "PAPER"
    assert float(trader.account["cash_balance"]) == 10000


@pytest.mark.parametrize(
    "token", ["", "garbage", jwt.encode({"sub": str(uuid4())}, "x" * 40, algorithm="HS256")]
)
async def test_bad_tokens_are_refused(world, token):
    response = await world.http.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


async def test_every_resource_is_isolated_between_tenants(world):
    owner, stranger = await world.user(), await world.user()
    live = await owner.deploy()
    event = await live.signal("ENTER_LONG", "100")
    position = (await owner.ok("GET", "/positions"))[0]
    order = (await owner.ok("GET", "/orders"))["items"][0]
    conversation = (await owner.ok("GET", "/conversations"))["items"][0]
    strategy, deployment = live.deployment["strategy_id"], live.deployment["id"]
    attempts = [
        ("GET", f"/strategies/{strategy}", None),
        ("PATCH", f"/strategies/{strategy}", {"name": "stolen"}),
        ("GET", f"/strategies/{strategy}/versions", None),
        ("POST", f"/strategies/{strategy}/archive", None),
        ("GET", f"/deployments/{deployment}", None),
        ("POST", f"/deployments/{deployment}/pause", None),
        ("POST", f"/deployments/{deployment}/rotate-token", None),
        ("POST", f"/deployments/{deployment}/test-signal", {"action": "EXIT_LONG", "price": "1"}),
        ("GET", f"/webhook-events/{event['id']}", None),
        ("GET", f"/conversations/{conversation['id']}/messages", None),
        ("POST", f"/positions/{position['id']}/close", {"confirm": True}),
        ("POST", f"/orders/{order['id']}/cancel", None),
        ("GET", f"/risk/settings?account_id={owner.account['id']}", None),
    ]
    for method, path, body in attempts:
        response = await stranger.call(method, path, json=body)
        assert response.status_code == 404, (method, path, response.text)
    for path in ("/strategies", "/orders", "/trades", "/webhook-events"):
        assert (await stranger.ok("GET", path))["total"] == 0
    workspace = (await owner.ok("GET", "/auth/me"))["workspace_id"]
    response = await world.http.get(
        "/api/v1/strategies", headers=stranger.headers | {"X-Workspace-Id": workspace}
    )
    assert response.status_code == 403


async def test_row_level_security_hides_rows_even_from_unfiltered_queries(world):
    owner, stranger = await world.user(), await world.user()
    await owner.generate()
    other = (await stranger.ok("GET", "/auth/me"))["workspace_id"]
    async with world.factory() as session:
        assert (await session.scalars(select(Strategy))).all() == []
        await bind_workspace(session, other)
        assert (await session.scalars(select(Strategy))).all() == []
    async with system_session(world.factory) as session:
        assert len((await session.scalars(select(Strategy))).all()) == 1


async def test_open_questions_must_be_acknowledged(world):
    trader = await world.user()
    conversation = await trader.ok("POST", "/conversations", json={})
    spec = await trader.ok(
        "POST",
        "/ai/extract-specification",
        json={"conversation_id": conversation["id"], "message": "EMA 9 and EMA 21 crossover"},
    )
    body = {"conversation_id": conversation["id"], "specification_message_id": spec["id"]}
    refused = await trader.call("POST", "/ai/generate-pine", json=body)
    assert refused.json()["error"]["code"] == "OPEN_QUESTIONS"
    created = await trader.ok("POST", "/ai/generate-pine", json=body | {"acknowledge_open_questions": True})
    assert created["version"]["pine_script"].startswith("//@version=6")
    assert created["version"]["validation_status"] == "TRADINGVIEW_VERIFICATION_REQUIRED"


async def test_chat_streams_and_is_saved(world):
    trader = await world.user()
    conversation = await trader.ok("POST", "/conversations", json={})
    response = await trader.call(
        "POST", "/ai/chat", json={"conversation_id": conversation["id"], "message": "What is RSI?"}
    )
    assert "event: delta" in response.text and "event: done" in response.text
    messages = (await trader.ok("GET", f"/conversations/{conversation['id']}/messages"))["items"]
    assert [m["role"] for m in messages] == ["USER", "ASSISTANT"]
    assert messages[1]["content"].startswith("[Mock AI]")
    assert await world.scalar("SELECT status FROM ai_generation_requests") == "SUCCEEDED"


async def test_versions_are_immutable_and_do_not_change_deployments(world):
    trader = await world.user()
    live = await trader.deploy()
    strategy, first = live.deployment["strategy_id"], live.deployment["strategy_version_id"]
    versions = await trader.ok("GET", f"/strategies/{strategy}/versions")
    second = await trader.ok(
        "POST",
        f"/strategies/{strategy}/versions",
        json={
            "parent_version_id": first,
            "pine_script": versions[0]["pine_script"] + "\n// edited",
            "change_summary": "Edit",
        },
    )
    assert second["version_number"] == 2
    assert (await trader.ok("GET", f"/deployments/{live.deployment['id']}"))["strategy_version_id"] == first
    async with system_session(world.factory) as session:
        with pytest.raises(DBAPIError, match="immutable"):
            await session.execute(text("UPDATE strategy_versions SET pine_script = 'x'"))
    async with system_session(world.factory) as session:
        with pytest.raises(DBAPIError, match="append-only"):
            await session.execute(text("DELETE FROM ledger_entries"))


async def test_code_that_fails_static_checks_cannot_be_deployed(world):
    trader = await world.user()
    version = (await trader.generate())["version"]
    broken = await trader.ok(
        "POST",
        f"/strategies/{version['strategy_id']}/versions",
        json={"parent_version_id": version["id"], "pine_script": "//@version=5", "change_summary": "Broken"},
    )
    assert broken["validation_status"] == "STATIC_CHECK_FAILED"
    body = {"strategy_version_id": broken["id"], "account_id": trader.account["id"], "confirm": True}
    assert (await trader.call("POST", "/deployments", json=body)).json()["error"][
        "code"
    ] == "STATIC_CHECK_FAILED"


async def test_live_and_testnet_deployments_are_refused(world):
    trader = await world.user()
    version = (await trader.generate())["version"]
    for mode in ("LIVE", "TESTNET"):
        body = {
            "strategy_version_id": version["id"],
            "account_id": trader.account["id"],
            "confirm": True,
            "mode": mode,
        }
        assert (await trader.call("POST", "/deployments", json=body)).json()["error"][
            "code"
        ] == "MODE_NOT_AVAILABLE"


async def test_rotating_the_token_revokes_the_old_url(world):
    trader = await world.user()
    live = await trader.deploy()
    replacement = await trader.ok("POST", f"/deployments/{live.deployment['id']}/rotate-token")
    assert (await live.post("ENTER_LONG", "100")).status_code == 404
    live.webhook = replacement
    assert (await live.post("ENTER_LONG", "100")).status_code == 202
    token = replacement["webhook_url"].rsplit("/", 1)[1]
    assert (
        await world.scalar("SELECT count(*) FROM webhook_endpoints WHERE token_hash = :token", token=token)
        == 0
    )


async def test_backtest_import(world):
    trader = await world.user()
    version = (await trader.generate(PROMPT))["version"]
    form = {"strategy_version_id": version["id"], "initial_capital": "10000"}
    good = "Trade #,Type,Date/Time,Signal,Price USDT,Contracts,Profit USDT\n1,Entry long,2026-01-05 10:15,L,100,1,\n1,Exit long,2026-01-05 11:15,L,110,1,10\n"
    result = await trader.ok("POST", "/backtests/import", data=form, files={"file": ("t.csv", good)})
    assert result["metrics"]["total_trades"] == 1
    assert result["equity_curve"][0]["equity"].startswith("10010")
    bad = await trader.call("POST", "/backtests/import", data=form, files={"file": ("t.csv", "a,b\n1,2")})
    assert bad.json()["error"]["code"] == "UNSUPPORTED_CSV"


BASE = {
    "database_url": "x",
    "redis_url": "x",
    "demo_mode": False,
    "enable_live_trading": False,
    "enable_testnet_trading": False,
}
PRODUCTION = BASE | {
    "app_env": "production",
    "supabase_url": "https://x.supabase.co",
    "ai_provider": "anthropic",
    "anthropic_api_key": "k",
    "anthropic_model": "m",
    "webhook_public_base_url": "https://api.example.com",
    "app_url": "https://example.com",
}


def test_safe_production_settings_are_accepted():
    Settings(_env_file=None, **PRODUCTION)


@pytest.mark.parametrize(
    "changes",
    [
        {"enable_live_trading": True},
        {"enable_testnet_trading": True},
        {"demo_mode": True, "demo_jwt_secret": "x" * 40},
        {"ai_provider": "mock"},
        {"webhook_public_base_url": "http://api.example.com"},
        {"supabase_url": ""},
    ],
)
def test_unsafe_production_settings_stop_startup(changes):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **(PRODUCTION | changes))


def test_secrets_are_redacted_from_logs():
    line = json.dumps(
        {
            "path": "/api/v1/webhooks/tradingview/abc123",
            "auth": "Bearer eyJ.a.b",
            "db": "postgresql://u:pw@h/d",
        }
    )
    cleaned = redact(line)
    assert "abc123" not in cleaned and "eyJ" not in cleaned and ":pw@" not in cleaned
