from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.logging import RequestContextMiddleware, configure_logging
from app.core.redis import create_redis
from app.database.session import create_engine, create_session_factory
from app.modules.ai.providers import create_provider
from app.modules.ai.routes import router as ai
from app.modules.analytics.routes import router as analytics
from app.modules.auth.routes import router as auth
from app.modules.backtesting.routes import router as backtesting
from app.modules.conversations.routes import router as conversations
from app.modules.deployments.routes import router as deployments
from app.modules.market_data.service import BinanceSpotQuotes
from app.modules.notifications.routes import router as notifications
from app.modules.risk.routes import router as risk
from app.modules.strategies.routes import router as strategies
from app.modules.system.routes import router as system
from app.modules.trading.routes import router as trading
from app.modules.webhooks.routes import router as webhooks


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = create_engine()
    app.state.session_factory = create_session_factory(engine)
    app.state.redis = create_redis()
    app.state.ai_provider = create_provider(get_settings())
    async with httpx.AsyncClient() as client:
        app.state.quotes = BinanceSpotQuotes(app.state.redis, client)
        yield
    await app.state.redis.aclose()
    await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    public_docs = settings.app_env != "production"
    app = FastAPI(
        title=f"{settings.app_name} API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if public_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if public_docs else None,
    )
    install_error_handlers(app)
    # Tokens travel in the Authorization header, not in cookies, so CSRF does not apply and
    # credentials stay off.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.app_url],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Workspace-Id", "X-Request-Id"],
        expose_headers=["X-Request-Id"],
    )
    app.add_middleware(RequestContextMiddleware)
    api = APIRouter(prefix="/api/v1")
    for router in (
        auth,
        conversations,
        ai,
        strategies,
        deployments,
        webhooks,
        backtesting,
        trading,
        risk,
        analytics,
        notifications,
        system,
    ):
        api.include_router(router)
    app.include_router(api)
    return app


app = create_app()
