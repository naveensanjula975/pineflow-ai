import os

# Set before any app import, because settings are read at import time. These always win over .env.
os.environ.update(
    APP_ENV="test",
    DATABASE_URL=os.environ.get(
        "TEST_DATABASE_URL", "postgresql+asyncpg://pineflow_app:pineflow_dev@localhost:5432/pineflow_test"
    ),
    REDIS_URL=os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15"),
    AI_PROVIDER="mock",
    AI_DAILY_REQUEST_LIMIT="1000",
    ENABLE_LIVE_TRADING="false",
    ENABLE_TESTNET_TRADING="false",
    ENABLE_PAPER_TRADING="true",
    DEMO_MODE="true",
    DEMO_JWT_SECRET="test-only-secret-test-only-secret-1234",
    WEBHOOK_IP_ALLOWLIST_ENABLED="false",
)
