"""Market data service - fetches public delayed futures (no farm data sent)."""

from __future__ import annotations
import json
import urllib.request
from datetime import datetime, timedelta
from decimal import Decimal

from .models import MarketConfig
from .storage import MarketCache, load_market_cache, save_market_cache


class MarketError(RuntimeError):
    """Market data fetch error."""
    pass


def _fetch_yahoo_futures(symbol: str) -> Decimal:
    """Fetch delayed futures from Yahoo Finance."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
        raw_price = data["chart"]["result"][0]["meta"]["regularMarketPrice"]
        return Decimal(str(raw_price))
    except Exception as e:
        raise MarketError(f"Failed to fetch from Yahoo: {e}")


def fetch_futures_price(cfg: MarketConfig) -> Decimal:
    """Fetch the current futures price in $/bu."""
    if cfg.source != "yahoo":
        raise MarketError(f"Unknown market source: {cfg.source}")

    raw_price = _fetch_yahoo_futures(cfg.futures_symbol)
    # Yahoo quotes corn in cents; scale converts to $/bu
    return (raw_price * cfg.scale).quantize(Decimal("0.01"))


def get_futures_price(cfg: MarketConfig) -> tuple[Decimal, bool, str | None]:
    """
    Get futures price with caching.
    Returns: (price, is_stale, error_message_or_none)
    """
    cache_minutes = cfg.cache_minutes
    cache = load_market_cache()
    now = datetime.now()

    if cache and cache.symbol == cfg.futures_symbol:
        cached_ts = datetime.fromisoformat(cache.ts)
        age = (now - cached_ts).total_seconds()
        if age < cache_minutes * 60:
            return Decimal(cache.price), cache.stale, None
        # Cache expired - try to fetch fresh
    else:
        # No cache - fetch fresh
        pass

    try:
        price = fetch_futures_price(cfg)
        save_market_cache(MarketCache(
            symbol=cfg.futures_symbol,
            price=str(price),
            ts=now.isoformat(timespec="seconds"),
            stale=False,
        ))
        return price, False, None
    except MarketError as e:
        if cache:
            # Serve stale cached value
            return Decimal(cache.price), True, str(e)
        raise