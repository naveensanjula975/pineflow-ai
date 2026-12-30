import asyncio
import json
import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from redis.exceptions import RedisError
from sqlalchemy import func, select, text

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.redis import workspace_channel
from app.database.models import OutboxEvent
from app.database.session import mark_system
from app.modules.auth.dependencies import RedisDep, SessionDep, TenantDep, authenticate

logger = logging.getLogger(__name__)
router = APIRouter()


class BrokerOut(BaseModel):
    provider: str
    environment: str
    available: bool
    note: str


@router.get("/brokers", tags=["Brokers"])
async def list_brokers(_: TenantDep) -> list[BrokerOut]:
    """Only the internal simulator can execute orders. Planned adapters are listed as unavailable."""
    planned = "Planned. No adapter has been written, so it cannot be connected."
    return [
        BrokerOut(
            provider="PineFlow paper simulator",
            environment="PAPER",
            available=True,
            note="Built in. No credentials needed.",
        ),
        BrokerOut(provider="Binance Spot Testnet", environment="TESTNET", available=False, note=planned),
        BrokerOut(provider="Binance Spot", environment="LIVE", available=False, note=planned),
    ]


@router.get("/health/live", tags=["System"])
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready", tags=["System"])
async def ready(session: SessionDep, redis: RedisDep) -> JSONResponse:
    checks: dict[str, Any] = {}
    try:
        mark_system(session)
        await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
        checks["signals_waiting"] = await session.scalar(
            select(func.count()).select_from(OutboxEvent).where(OutboxEvent.status == "PENDING")
        )
        oldest = await session.scalar(
            select(func.extract("epoch", func.now() - func.min(OutboxEvent.created_at))).where(
                OutboxEvent.status == "PENDING"
            )
        )
        checks["oldest_signal_seconds"] = round(float(oldest), 1) if oldest is not None else 0
    except Exception:
        logger.exception("database not ready")
        checks["database"] = "unavailable"
    try:
        await redis.ping()
        checks["redis"] = "ok"
    except RedisError:
        checks["redis"] = "unavailable"  # Degraded, not down: signals are still stored.
    healthy = checks["database"] == "ok"
    return JSONResponse(
        {"status": "ok" if healthy else "unavailable", "checks": checks}, 200 if healthy else 503
    )


@router.websocket("/ws/dashboard")
async def dashboard_updates(socket: WebSocket) -> None:
    """Sends which data changed; clients refetch it over HTTP.

    The first client message must be {"token": ..., "workspace_id": ...}. Tokens never go in the URL,
    where they would reach logs.
    """
    if socket.headers.get("origin") != get_settings().app_url:
        await socket.close(1008)
        return
    await socket.accept()
    try:
        hello = json.loads(await asyncio.wait_for(socket.receive_text(), timeout=10))
        workspace = UUID(hello["workspace_id"]) if hello.get("workspace_id") else None
        async with socket.app.state.session_factory() as session:
            tenant = await authenticate(session, str(hello["token"]), workspace)
    except (AppError, TimeoutError, ValueError, KeyError, TypeError, AttributeError):
        await socket.close(1008)
        return
    except WebSocketDisconnect:
        return

    async def forward() -> None:
        async with socket.app.state.redis.pubsub() as channel:
            await channel.subscribe(workspace_channel(tenant.workspace_id))
            await socket.send_text('{"type":"ready"}')
            while True:
                message = await channel.get_message(ignore_subscribe_messages=True, timeout=1)
                if message:
                    await socket.send_text(message["data"])

    async def until_closed() -> None:
        while True:
            await socket.receive_text()

    tasks = [asyncio.create_task(forward()), asyncio.create_task(until_closed())]
    # Reconnect hourly so an expired or revoked session cannot keep listening.
    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED, timeout=3600)
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    try:
        await socket.close()
    except (RuntimeError, WebSocketDisconnect):
        pass  # The client had already gone.
