from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from alembic import command
from app.core.config import get_settings
from app.core.redis import create_redis
from app.database.models import Base, utcnow
from app.database.session import create_engine, create_session_factory, system_session
from app.main import app
from app.modules.ai.providers import MockProvider
from app.modules.market_data.service import Quote, is_market_symbol
from app.workers.outbox import drain

PROMPT = "EMA 9 and EMA 21 crossover, long only, BINANCE:BTCUSDT, 15m chart, 10% of equity, stop loss 2%, take profit 5%"


class FakeQuotes:
    """Controllable prices. No test ever contacts an exchange."""

    def __init__(self) -> None:
        self.price: Decimal | None = Decimal(100)
        self.age = timedelta(0)

    def supports(self, symbol: str) -> bool:
        return is_market_symbol(symbol)

    async def get_quote(self, symbol: str) -> Quote | None:
        return Quote(self.price, utcnow() - self.age) if self.price else None


@pytest.fixture(scope="session")
def migrated() -> None:
    assert get_settings().database_url.endswith("_test"), "Refusing to run against a non-test database"
    command.upgrade(Config("alembic.ini"), "head")


@dataclass
class World:
    http: AsyncClient
    factory: Any
    redis: Any
    quotes: FakeQuotes

    async def process(self) -> int:
        return await drain(self.factory, self.quotes, self.redis)

    async def scalar(self, sql: str, **params: Any) -> Any:
        async with system_session(self.factory) as session:
            return await session.scalar(text(sql), params)

    async def user(self) -> "Trader":
        email = f"{uuid4().hex}@example.com"
        token = (await self.http.post("/api/v1/auth/demo-login", json={"email": email})).json()[
            "access_token"
        ]
        trader = Trader(self, {"Authorization": f"Bearer {token}"})
        await trader.ok("PATCH", "/users/profile", json={"accept_risk_disclosure": True})
        trader.account = (await trader.ok("GET", "/accounts"))[0]
        return trader


@dataclass
class Trader:
    world: World
    headers: dict[str, str]
    account: dict[str, Any] = field(default_factory=dict)

    async def call(self, method: str, path: str, **options: Any) -> Any:
        return await self.world.http.request(method, f"/api/v1{path}", headers=self.headers, **options)

    async def ok(self, method: str, path: str, **options: Any) -> Any:
        response = await self.call(method, path, **options)
        assert response.is_success, response.text
        return response.json() if response.content else None

    async def generate(self, prompt: str = PROMPT) -> dict[str, Any]:
        conversation = await self.ok("POST", "/conversations", json={})
        spec = await self.ok(
            "POST",
            "/ai/extract-specification",
            json={"conversation_id": conversation["id"], "message": prompt},
        )
        return await self.ok(
            "POST",
            "/ai/generate-pine",
            json={
                "conversation_id": conversation["id"],
                "specification_message_id": spec["id"],
                "acknowledge_open_questions": True,
            },
        )

    async def deploy(self, prompt: str = PROMPT, **options: Any) -> "Deployed":
        version = (await self.generate(prompt))["version"]
        body = {
            "strategy_version_id": version["id"],
            "account_id": self.account["id"],
            "confirm": True,
            **options,
        }
        created = await self.ok("POST", "/deployments", json=body)
        return Deployed(self, created["deployment"], created["webhook"])


@dataclass
class Deployed:
    trader: Trader
    deployment: dict[str, Any]
    webhook: dict[str, str]

    @property
    def path(self) -> str:
        return "/api/v1" + self.webhook["webhook_url"].split("/api/v1")[1]

    def body(
        self,
        action: str,
        price: str,
        *,
        event_id: str | None = None,
        at: datetime | None = None,
        **extra: Any,
    ) -> dict:
        return {
            "schema_version": 1,
            "deployment_id": self.deployment["id"],
            "strategy_version_id": self.deployment["strategy_version_id"],
            "event_id": event_id or uuid4().hex,
            "symbol": self.deployment["symbol"],
            "action": action,
            "signal_price": price,
            "signal_time": (at or utcnow()).isoformat(),
            **extra,
        }

    async def post(self, *args: Any, **kwargs: Any) -> Any:
        return await self.trader.world.http.post(self.path, json=self.body(*args, **kwargs))

    async def signal(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Send, process, and return the resulting event."""
        response = await self.post(*args, **kwargs)
        assert response.status_code == 202, response.text
        await self.trader.world.process()
        return await self.trader.ok("GET", f"/webhook-events/{response.json()['event_id']}")


@pytest.fixture
async def world(migrated: None, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[World]:
    engine = create_engine(pooled=False)
    factory, redis, quotes = create_session_factory(engine), create_redis(), FakeQuotes()
    async with engine.begin() as connection:
        tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
        await connection.execute(text(f"TRUNCATE {tables} CASCADE"))
    await redis.flushdb()
    app.state.session_factory, app.state.redis, app.state.quotes = factory, redis, quotes
    app.state.ai_provider = MockProvider()
    monkeypatch.setattr("app.modules.webhooks.routes.wake_worker", lambda: None)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield World(http, factory, redis, quotes)
    await redis.aclose()
    await engine.dispose()
