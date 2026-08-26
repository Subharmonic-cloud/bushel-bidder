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

# --- Buyer-page scraping (best effort, stdlib only) ---

import re
import socket
import urllib.error
from dataclasses import dataclass

from .models import Bid, Buyer, Config, BidSource, ScrapeStatus
from .storage import load_bids, save_bids, load_scrape_status, save_scrape_status, upsert_bid

DEFAULT_SCRAPE_PATTERN = r"\$\s?([0-9]{1,2}\.[0-9]{2})"
CONTEXT_KEYWORDS = ("corn", "cash", "bu", "bushel", "bid")
CONTEXT_WINDOW = 200  # chars of surrounding text considered "nearby"
PRICE_MIN = Decimal("2.00")
PRICE_MAX = Decimal("12.00")

BLOCKED_MARKERS = ("login", "sign in", "sign-in", "captcha",
                   "attention required", "access denied", "just a moment")


@dataclass(frozen=True)
class ScrapeOutcome:
    """Result of one buyer-page scrape attempt."""
    buyer_id: str
    gross: Decimal | None   # None = failed
    error: str | None       # human-readable reason on failure
    blocked: bool           # True when site blocked us or hides bids behind login


def _looks_blocked(text: str) -> bool:
    title_match = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    title = (title_match.group(1) if title_match else text[:500]).lower()
    return any(m in title for m in BLOCKED_MARKERS)


def _extract_price(html: str, pattern: str) -> Decimal | None:
    """Find first plausible cash-corn price near corn-context keywords."""
    regex = re.compile(pattern)
    text = re.sub(r"<[^>]+>", " ", html)          # strip tags for context windows
    low = text.lower()
    for kw in CONTEXT_KEYWORDS:
        start = 0
        while True:
            idx = low.find(kw, start)
            if idx == -1:
                break
            window = low[max(0, idx - CONTEXT_WINDOW): idx + CONTEXT_WINDOW]
            for m in regex.finditer(window):
                try:
                    price = Decimal(m.group(1))
                except Exception:
                    continue
                if PRICE_MIN <= price <= PRICE_MAX:
                    return price.quantize(Decimal("0.01"))
            # also match raw html window (tags may sit between $ and digits)
            raw_window = html[max(0, idx - CONTEXT_WINDOW): idx + CONTEXT_WINDOW]
            for m in regex.finditer(raw_window):
                try:
                    price = Decimal(m.group(1))
                except Exception:
                    continue
                if PRICE_MIN <= price <= PRICE_MAX:
                    return price.quantize(Decimal("0.01"))
            start = idx + len(kw)
    return None


def _fetch_url(url: str, timeout: int) -> str:
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def scrape_buyer(buyer: Buyer, timeout: int = 15) -> ScrapeOutcome:
    """Scrape one buyer's public cash-bids page. Never raises."""
    if not buyer.scrape_url:
        return ScrapeOutcome(buyer.id, None, "no scrape URL configured", False)
    pattern = buyer.scrape_pattern or DEFAULT_SCRAPE_PATTERN
    try:
        html = _fetch_url(buyer.scrape_url, timeout)
    except urllib.error.HTTPError as e:
        return ScrapeOutcome(buyer.id, None, f"HTTP {e.code} from {buyer.scrape_url}", True)
    except (urllib.error.URLError, socket.timeout, OSError, ValueError) as e:
        reason = e.reason if isinstance(e, urllib.error.URLError) else e
        return ScrapeOutcome(buyer.id, None, f"fetch failed: {reason}", True)
    if _looks_blocked(html):
        return ScrapeOutcome(buyer.id, None,
                             "page blocked or requires login", True)
    price = _extract_price(html, pattern)
    if price is None:
        return ScrapeOutcome(buyer.id, None,
                             "no cash-corn bid found on page (may be JS-rendered)", False)
    return ScrapeOutcome(buyer.id, price, None, False)


def refresh_all_bids(config: Config) -> list[ScrapeOutcome]:
    """Attempt scraping every buyer; persist results + status. Never raises per-buyer."""
    bids = load_bids()
    statuses = load_scrape_status()
    now = datetime.now()
    outcomes: list[ScrapeOutcome] = []
    for buyer in config.buyers:
        outcome = scrape_buyer(buyer)
        outcomes.append(outcome)
        if outcome.gross is not None:
            bids[buyer.id] = upsert_bid(bids, buyer.id, outcome.gross, source=BidSource.SCRAPE)
        statuses[buyer.id] = ScrapeStatus(
            buyer_id=buyer.id,
            last_attempt=now,
            ok=outcome.gross is not None,
            error=outcome.error,
        )
    save_bids(bids)
    save_scrape_status(statuses)
    return outcomes


def bid_status(bid: Bid | None, status: ScrapeStatus | None,
               stale_hours: int, now: datetime | None = None) -> str:
    """Derive display status: fresh | stale | manual-fallback | none."""
    now = now or datetime.now()
    if bid is None:
        return "none"
    if bid.source == BidSource.SCRAPE and status is not None and not status.ok:
        return "stale"
    if bid.source == BidSource.SCRAPE:
        age_h = (now - bid.updated).total_seconds() / 3600
        return "stale" if age_h > stale_hours else "fresh"
    # manual bid: manual-fallback when the last scrape attempt failed
    if status is not None and not status.ok:
        return "manual-fallback"
    return "manual-fallback"
