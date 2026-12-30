import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Protocol

import httpx
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.database.models import utcnow
from app.modules.trading.domain import base_ticker

logger = logging.getLogger(__name__)
MAX_QUOTE_AGE = timedelta(seconds=15)
CACHE_SECONDS = 3


@dataclass(frozen=True)
class Quote:
    price: Decimal  # Mid price.
    as_of: datetime

    def is_fresh(self, now: datetime) -> bool:
        return now - self.as_of <= MAX_QUOTE_AGE


class QuoteProvider(Protocol):
    def supports(self, symbol: str) -> bool: ...

    async def get_quote(self, symbol: str) -> Quote | None: ...


def is_market_symbol(symbol: str) -> bool:
    """Binance spot only. Perpetuals use another API that is not implemented."""
    return symbol.startswith("BINANCE:") and not symbol.endswith(".P")


class BinanceSpotQuotes:
    """Public best bid/ask, cached in Redis so all strategies on a symbol share one request."""

    BASE_URL = "https://data-api.binance.vision"

    def __init__(self, redis: Redis, client: httpx.AsyncClient) -> None:
        self.redis, self.client = redis, client

    def supports(self, symbol: str) -> bool:
        return is_market_symbol(symbol)

    async def get_quote(self, symbol: str) -> Quote | None:
        """None means no usable price, and callers must then refuse to trade."""
        if not self.supports(symbol):
            return None
        key = f"quote:{symbol}"
        try:
            if cached := await self.redis.get(key):
                data = json.loads(cached)
                return Quote(Decimal(data["price"]), datetime.fromisoformat(data["as_of"]))
        except RedisError:
            logger.warning("quote cache unavailable")
        requested_at = utcnow()  # Conservative: the quote is at least this recent.
        try:
            response = await self.client.get(
                f"{self.BASE_URL}/api/v3/ticker/bookTicker", params={"symbol": base_ticker(symbol)}, timeout=4
            )
            response.raise_for_status()
            data = response.json()
            bid, ask = Decimal(data["bidPrice"]), Decimal(data["askPrice"])
        except (httpx.HTTPError, KeyError, ValueError, InvalidOperation) as error:
            logger.warning(
                "quote request failed", extra={"fields": {"symbol": symbol, "error": type(error).__name__}}
            )
            return None
        if bid <= 0 or ask < bid:
            return None
        quote = Quote((bid + ask) / 2, requested_at)
        try:
            await self.redis.set(
                key,
                json.dumps({"price": str(quote.price), "as_of": quote.as_of.isoformat()}),
                ex=CACHE_SECONDS,
            )
        except RedisError:
            pass
        return quote
