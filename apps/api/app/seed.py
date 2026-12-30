"""Create a labelled demo user by running real signals through the engine: python -m app.seed

Trades come from the same code path as webhooks. Prices are invented, and every name says "Demo".
"""

import asyncio
import json
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.redis import create_redis
from app.database.models import Strategy, StrategyDeployment, TradingAccount, utcnow
from app.database.session import bind_workspace, create_engine, create_session_factory
from app.modules.ai.mock_extractor import extract
from app.modules.ai.pine_renderer import render_pine
from app.modules.ai.providers import parse_specification
from app.modules.auth.dependencies import authenticate
from app.modules.auth.tokens import issue_demo_token
from app.modules.market_data.service import BinanceSpotQuotes
from app.modules.strategies.service import add_version, refresh_status
from app.modules.webhooks.service import ingest
from app.workers.outbox import drain

EMAIL = "demo@example.com"
PROMPT = (
    "EMA 9 and EMA 21 crossover with RSI above 50, long only above CPR, BINANCE:BTCUSDT, 15 minute chart, "
    "10% of equity, stop loss 2%, take profit 5%"
)
PRICES = [
    ("ENTER_LONG", "90000"),
    ("EXIT_LONG", "92500"),
    ("ENTER_LONG", "92000"),
    ("EXIT_LONG", "91000"),
    ("ENTER_LONG", "91500"),
]


async def main() -> None:
    if not get_settings().demo_mode:
        raise SystemExit("Seeding needs DEMO_MODE=true")
    engine, redis = create_engine(pooled=False), create_redis()
    factory = create_session_factory(engine)
    async with factory() as session:
        tenant = await authenticate(session, issue_demo_token(EMAIL), None)
        if await session.scalar(
            select(Strategy.id).where(Strategy.workspace_id == tenant.workspace_id).limit(1)
        ):
            print(f"Already seeded. Sign in as {EMAIL}")
            return
        tenant.user.risk_disclosure_accepted_at = utcnow()
        spec = parse_specification(extract(PROMPT)).model_dump(mode="json")
        strategy = Strategy(
            id=uuid4(),
            workspace_id=tenant.workspace_id,
            created_by=tenant.user.id,
            name="Demo: EMA + RSI + CPR",
            description="Seeded demo data with invented prices.",
            status="GENERATED",
        )
        session.add(strategy)
        await session.flush()
        version = await add_version(
            session,
            tenant,
            strategy,
            specification=spec,
            pine_script=render_pine(spec),
            change_summary="Demo version",
            provider="mock",
            model="seed",
        )
        account = (
            await session.scalars(
                select(TradingAccount).where(TradingAccount.workspace_id == tenant.workspace_id)
            )
        ).one()
        deployment = StrategyDeployment(
            id=uuid4(),
            workspace_id=tenant.workspace_id,
            strategy_id=strategy.id,
            strategy_version_id=version.id,
            account_id=account.id,
            symbol="BINANCE:BTCUSDT",
            simulation_model="SIGNAL_PRICE",
            order_percent=Decimal(10),
            stop_loss_pct=Decimal(2),
            take_profit_pct=Decimal(5),
            created_by=tenant.user.id,
        )
        session.add(deployment)
        await refresh_status(session, strategy)
        await session.commit()
        await bind_workspace(session, tenant.workspace_id)
        start = utcnow() - timedelta(seconds=len(PRICES))
        for index, (action, price) in enumerate(PRICES):
            body = {
                "schema_version": 1,
                "deployment_id": str(deployment.id),
                "strategy_version_id": str(version.id),
                "event_id": f"demo-{index}",
                "symbol": deployment.symbol,
                "action": action,
                "signal_price": price,
                "signal_time": (start + timedelta(seconds=index)).isoformat(),
                "reason": "DEMO",
            }
            await ingest(session, deployment, json.dumps(body).encode(), "TEST")
    async with httpx.AsyncClient() as client:
        count = await drain(factory, BinanceSpotQuotes(redis, client), redis)
    await redis.aclose()
    await engine.dispose()
    print(f"Seeded {count} simulated signals. Sign in as {EMAIL}")


if __name__ == "__main__":
    asyncio.run(main())
