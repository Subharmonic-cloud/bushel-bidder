"""File-based storage - JSON persistence with atomic writes."""

from __future__ import annotations
import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, TypeVar

from .models import (
    Config, Bid, AlertState, MarketConfig, ScrapeStatus,
    config_from_dict, config_to_dict,
    bid_from_dict, bid_to_dict,
    alert_state_from_dict, alert_state_to_dict,
    market_from_dict, market_to_dict,
    scrape_status_from_dict, scrape_status_to_dict,
    d as _d,
)

T = TypeVar("T")

APP_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = APP_DIR / "config.json"
BIDS_FILE = APP_DIR / "bids.json"
STATE_FILE = APP_DIR / "alert_state.json"
ALERTS_LOG = APP_DIR / "alerts.log"
MARKET_CACHE_FILE = APP_DIR / "market_cache.json"
SCRAPE_STATUS_FILE = APP_DIR / "scrape_status.json"


# Default buyer definitions
DEFAULT_BUYERS = (
    {"id": "blue_flint", "name": "Blue Flint (ethanol)", "trucking": "0.10", "source": "manual"},
    {"id": "wilton", "name": "Wilton Elevator", "trucking": "0.05", "source": "manual"},
    {"id": "gevo", "name": "Red Trail Energy / Gevo", "trucking": "0.08", "source": "manual"},
)


def _atomic_write(path: Path, data: str) -> None:
    """Write file atomically using temp file + rename. Falls back to /tmp on Vercel read-only."""
    # On Vercel, /var/task is read-only — use /tmp instead
    write_path = path
    write_dir = path.parent
    if os.environ.get("VERCEL") or not os.access(write_dir, os.W_OK):
        # try /tmp fallback
        try:
            write_dir = Path(tempfile.gettempdir())
            write_path = write_dir / path.name
        except Exception:
            pass
    try:
        write_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        # ultimate fallback to /tmp
        write_dir = Path(tempfile.gettempdir())
        write_path = write_dir / path.name
        write_dir.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            dir=write_dir,
            prefix=f".{path.name}.tmp.",
            delete=False,
            encoding="utf-8",
        ) as tf:
            tf.write(data)
            tmp_path = Path(tf.name)
        try:
            os.replace(tmp_path, write_path)
            if write_path != path:
                try:
                    os.replace(write_path, path)
                except Exception:
                    pass
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
    except Exception:
        raise


def _load_json(path: Path, default_factory: Callable[[], T]) -> T:
    # On Vercel, check /tmp fallback first if original missing
    if not path.exists():
        alt = Path(tempfile.gettempdir()) / path.name
        if alt.exists():
            path = alt
        else:
            return default_factory()
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise RuntimeError(f"{path.name} is corrupted: {e}. Fix or delete and re-run setup.")


def _save_json(path: Path, data: dict) -> None:
    _atomic_write(path, json.dumps(data, indent=2))


# --- Config ---

def load_config() -> Config:
    raw = _load_json(CONFIG_FILE, dict)
    # Ensure buyers exist
    if not raw.get("buyers"):
        raw["buyers"] = DEFAULT_BUYERS
    return config_from_dict(raw)


def save_config(cfg: Config) -> None:
    _save_json(CONFIG_FILE, config_to_dict(cfg))


# --- Bids ---

def load_bids() -> dict[str, Bid]:
    raw = _load_json(BIDS_FILE, dict)
    return {bid_id: bid_from_dict(bid_id, d) for bid_id, d in raw.items()}


def save_bids(bids: dict[str, Bid]) -> None:
    _save_json(BIDS_FILE, {bid_id: bid_to_dict(b) for bid_id, b in bids.items()})


def upsert_bid(bids: dict[str, Bid], buyer_id: str, gross: str | float,
               source: str = "manual") -> Bid:
    """Create or update a bid, returning the new bid."""
    bid = Bid(
        buyer_id=buyer_id,
        gross=_d(gross),
        updated=datetime.now(),
        source=source,
    )
    bids[buyer_id] = bid
    return bid


# --- Alert State ---

def load_alert_state() -> dict[str, AlertState]:
    raw = _load_json(STATE_FILE, dict)
    return {k: alert_state_from_dict(v) for k, v in raw.items()}


def save_alert_state(state: dict[str, AlertState]) -> None:
    _save_json(STATE_FILE, {k: alert_state_to_dict(v) for k, v in state.items()})


# --- Market Cache ---

@dataclass(frozen=True, slots=True)
class MarketCache:
    symbol: str
    price: str  # Decimal as string
    ts: str  # ISO format
    stale: bool = False


def load_market_cache() -> MarketCache | None:
    raw = _load_json(MARKET_CACHE_FILE, lambda: None)
    if raw is None:
        return None
    return MarketCache(
        symbol=raw["symbol"],
        price=raw["price"],
        ts=raw["ts"],
        stale=raw.get("stale", False),
    )


def save_market_cache(cache: MarketCache) -> None:
    _save_json(MARKET_CACHE_FILE, {
        "symbol": cache.symbol,
        "price": cache.price,
        "ts": cache.ts,
        "stale": cache.stale,
    })


# --- Scrape Status ---

def load_scrape_status() -> dict[str, ScrapeStatus]:
    raw = _load_json(SCRAPE_STATUS_FILE, dict)
    return {k: scrape_status_from_dict(k, v) for k, v in raw.items()}


def save_scrape_status(status: dict[str, ScrapeStatus]) -> None:
    _save_json(SCRAPE_STATUS_FILE, {k: scrape_status_to_dict(v) for k, v in status.items()})


# --- Alerts Log ---

def log_alert(message: str, ts: datetime | None = None) -> None:
    ts = ts or datetime.now()
    line = f"[{ts.isoformat(timespec='seconds')}] {message}\n"
    try:
        with ALERTS_LOG.open("a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass  # best effort


# --- Migration helper ---

def migrate_legacy_files() -> None:
    """No-op placeholder for future migrations."""
    pass