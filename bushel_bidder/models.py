"""Domain models - pure data structures with type safety."""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
import json


# --- Value types ---

def d(value: str | float | int | Decimal) -> Decimal:
    """Convert to Decimal with 2 decimal places for money."""
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def dpct(value: str | float | int | Decimal) -> Decimal:
    """Convert to Decimal for percentages (1 decimal place)."""
    return Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


# --- Models ---

@dataclass(frozen=True, slots=True)
class Farm:
    """Farm configuration - never leaves the device."""
    name: str = ""
    acres: Decimal = d(0)
    yield_per_acre: Decimal = d(0)
    storage: Decimal = d(0)
    cost: Decimal = d(0)
    freight_per_mile: Decimal = d("2.05")

    @property
    def bushels(self) -> Decimal:
        return (self.acres * self.yield_per_acre).quantize(Decimal("1"), rounding=ROUND_HALF_UP)

    @property
    def breakeven(self) -> Optional[Decimal]:
        if self.bushels > 0:
            return (self.cost / self.bushels).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return None

    def is_complete(self) -> bool:
        return all([self.acres > 0, self.yield_per_acre > 0, self.cost > 0])


class BidSource:
    """Bid provenance constants."""
    MANUAL = "manual"
    SCRAPE = "scrape"


@dataclass(frozen=True, slots=True)
class Buyer:
    """Buyer configuration with bid source and trucking."""
    id: str
    name: str
    trucking: Decimal = d(0)
    source: str = "manual"
    method: str = "manual"  # "manual" or "estimate"
    basis: Decimal = d(0)
    uncert: Optional[Decimal] = None  # per-buyer uncertainty override
    scrape_url: Optional[str] = None      # public cash-bids page (best effort)
    scrape_pattern: Optional[str] = None  # regex for a cash price
    extractor: Optional[str] = None       # site-specific parser, e.g. "harvestone"
    miles: Decimal = d(0)                 # distance to buyer, for freight calc

    @property
    def is_estimate(self) -> bool:
        return self.method == "estimate"


@dataclass(frozen=True, slots=True)
class MarketConfig:
    """Market data configuration (public data only)."""
    source: str = "yahoo"
    futures_symbol: str = "ZC=F"
    scale: Decimal = d("0.01")
    delivery_label: str = "front-month"
    cache_minutes: int = 15
    estimate_uncert: Decimal = d("0.10")


@dataclass(frozen=True, slots=True)
class AlertConfig:
    """Alert configuration."""
    thresholds: tuple[int, ...] = (5, 10, 15)
    method: str = "desktop"  # "desktop", "email", "sms"
    cooldown_hours: int = 24
    email: EmailConfig = field(default_factory=lambda: EmailConfig())
    sms: SMSConfig = field(default_factory=lambda: SMSConfig())


@dataclass(frozen=True, slots=True)
class EmailConfig:
    smtp_host: str = ""
    smtp_port: int = 587
    username: str = ""
    password: str = ""
    from_addr: str = ""
    to_addr: str = ""

    def is_configured(self) -> bool:
        return bool(self.smtp_host and self.to_addr)


@dataclass(frozen=True, slots=True)
class SMSConfig:
    account_sid: str = ""
    auth_token: str = ""
    from_num: str = ""
    to_num: str = ""

    def is_configured(self) -> bool:
        return all([self.account_sid, self.auth_token, self.from_num, self.to_num])


@dataclass(frozen=True, slots=True)
class Config:
    """Full application configuration."""
    farm: Farm = field(default_factory=Farm)
    buyers: tuple[Buyer, ...] = field(default_factory=tuple)
    alerts: AlertConfig = field(default_factory=AlertConfig)
    bids_stale_hours: int = 24
    market: MarketConfig = field(default_factory=MarketConfig)


@dataclass(frozen=True, slots=True)
class ScrapeStatus:
    """Last scrape attempt outcome for one buyer."""
    buyer_id: str
    last_attempt: datetime  # ISO timestamp of last attempt
    ok: bool
    error: Optional[str] = None


@dataclass(frozen=True, slots=True)
class Bid:
    """A single bid entry."""
    buyer_id: str
    gross: Decimal
    updated: datetime
    source: str = BidSource.MANUAL  # "manual" | "scrape"

    @property
    def iso_updated(self) -> str:
        return self.updated.isoformat(timespec="seconds")


@dataclass(frozen=True, slots=True)
class ComputedRow:
    """Per-buyer computed result."""
    buyer: Buyer
    gross: Optional[Decimal]
    updated: Optional[str]
    has_bid: bool
    estimated: bool
    uncert: Decimal
    net: Optional[Decimal] = None
    margin: Optional[Decimal] = None
    margin_pct: Optional[Decimal] = None
    net_low: Optional[Decimal] = None
    net_high: Optional[Decimal] = None
    pct_low: Optional[Decimal] = None
    pct_high: Optional[Decimal] = None
    cleared: tuple[int, ...] = ()
    confirmed: bool = False
    best_tier: int = 0


@dataclass(frozen=True, slots=True)
class ComputeResult:
    """Full computation result."""
    farm: Farm
    rows: tuple[ComputedRow, ...]
    futures_price: Optional[Decimal]
    futures_stale: bool
    futures_error: Optional[str]
    futures_symbol: str

    @property
    def breakeven(self) -> Optional[Decimal]:
        return self.farm.breakeven

    @property
    def bushels(self) -> Decimal:
        return self.farm.bushels


@dataclass(slots=True)
class AlertState:
    """Persisted alert state for deduping."""
    last_tier: int = 0
    last_alerted: Optional[str] = None


# --- Serialization helpers ---

def farm_to_dict(f: Farm) -> dict:
    return {
        "name": f.name,
        "acres": str(f.acres),
        "yield": str(f.yield_per_acre),
        "storage": str(f.storage),
        "cost": str(f.cost),
        "freight_per_mile": str(f.freight_per_mile),
    }


def farm_from_dict(data: dict) -> Farm:
    return Farm(
        name=data.get("name", ""),
        acres=d(data.get("acres", 0)),
        yield_per_acre=d(data.get("yield", 0)),
        storage=d(data.get("storage", 0)),
        cost=d(data.get("cost", 0)),
        freight_per_mile=d(data.get("freight_per_mile", "2.05")),
    )


def buyer_to_dict(b: Buyer) -> dict:
    return {
        "id": b.id,
        "name": b.name,
        "trucking": str(b.trucking),
        "source": b.source,
        "method": b.method,
        "basis": str(b.basis),
        "uncert": str(b.uncert) if b.uncert is not None else None,
        "scrape_url": b.scrape_url,
        "scrape_pattern": b.scrape_pattern,
        "extractor": b.extractor,
        "miles": str(b.miles),
    }


def buyer_from_dict(data: dict) -> Buyer:
    return Buyer(
        id=data["id"],
        name=data["name"],
        trucking=d(data.get("trucking", 0)),
        source=data.get("source", "manual"),
        method=data.get("method", "manual"),
        basis=d(data.get("basis", 0)),
        uncert=d(data["uncert"]) if data.get("uncert") else None,
        scrape_url=data.get("scrape_url") or None,
        scrape_pattern=data.get("scrape_pattern") or None,
        extractor=data.get("extractor") or None,
        miles=d(data.get("miles", 0)),
    )


def market_to_dict(m: MarketConfig) -> dict:
    return {
        "source": m.source,
        "futures_symbol": m.futures_symbol,
        "scale": str(m.scale),
        "delivery_label": m.delivery_label,
        "cache_minutes": m.cache_minutes,
        "estimate_uncert": str(m.estimate_uncert),
    }


def market_from_dict(data: dict) -> MarketConfig:
    return MarketConfig(
        source=data.get("source", "yahoo"),
        futures_symbol=data.get("futures_symbol", "ZC=F"),
        scale=d(data.get("scale", "0.01")),
        delivery_label=data.get("delivery_label", "front-month"),
        cache_minutes=data.get("cache_minutes", 15),
        estimate_uncert=d(data.get("estimate_uncert", "0.10")),
    )


def alert_to_dict(a: AlertConfig) -> dict:
    return {
        "thresholds": list(a.thresholds),
        "method": a.method,
        "cooldown_hours": a.cooldown_hours,
        "email": {
            "smtp_host": a.email.smtp_host,
            "smtp_port": a.email.smtp_port,
            "username": a.email.username,
            "password": a.email.password,
            "from": a.email.from_addr,
            "to": a.email.to_addr,
        },
        "sms": {
            "account_sid": a.sms.account_sid,
            "auth_token": a.sms.auth_token,
            "from": a.sms.from_num,
            "to": a.sms.to_num,
        },
    }


def alert_from_dict(d: dict) -> AlertConfig:
    email = d.get("email", {})
    sms = d.get("sms", {})
    return AlertConfig(
        thresholds=tuple(sorted(set(int(t) for t in d.get("thresholds", [5, 10, 15])))),
        method=d.get("method", "desktop"),
        cooldown_hours=d.get("cooldown_hours", 24),
        email=EmailConfig(
            smtp_host=email.get("smtp_host", ""),
            smtp_port=email.get("smtp_port", 587),
            username=email.get("username", ""),
            password=email.get("password", ""),
            from_addr=email.get("from", ""),
            to_addr=email.get("to", ""),
        ),
        sms=SMSConfig(
            account_sid=sms.get("account_sid", ""),
            auth_token=sms.get("auth_token", ""),
            from_num=sms.get("from", ""),
            to_num=sms.get("to", ""),
        ),
    )


def config_to_dict(c: Config) -> dict:
    return {
        "farm": farm_to_dict(c.farm),
        "buyers": [buyer_to_dict(b) for b in c.buyers],
        "alerts": alert_to_dict(c.alerts),
        "bids_stale_hours": c.bids_stale_hours,
        "market": market_to_dict(c.market),
    }


def config_from_dict(d: dict) -> Config:
    return Config(
        farm=farm_from_dict(d.get("farm", {})),
        buyers=tuple(buyer_from_dict(b) for b in d.get("buyers", [])),
        alerts=alert_from_dict(d.get("alerts", {})),
        bids_stale_hours=d.get("bids_stale_hours", 24),
        market=market_from_dict(d.get("market", {})),
    )


def bid_to_dict(b: Bid) -> dict:
    return {"bid": str(b.gross), "updated": b.iso_updated, "source": b.source}


def bid_from_dict(buyer_id: str, data: dict) -> Bid:
    return Bid(
        buyer_id=buyer_id,
        gross=d(data["bid"]),
        updated=datetime.fromisoformat(data["updated"]),
        source=data.get("source", BidSource.MANUAL),
    )


def scrape_status_to_dict(s: ScrapeStatus) -> dict:
    return {
        "last_attempt": s.last_attempt.isoformat(timespec="seconds"),
        "ok": s.ok,
        "error": s.error,
    }


def scrape_status_from_dict(buyer_id: str, data: dict) -> ScrapeStatus:
    return ScrapeStatus(
        buyer_id=buyer_id,
        last_attempt=datetime.fromisoformat(data["last_attempt"]),
        ok=bool(data.get("ok", False)),
        error=data.get("error"),
    )


def alert_state_to_dict(s: AlertState) -> dict:
    return {"last_tier": s.last_tier, "last_alerted": s.last_alerted}


def alert_state_from_dict(d: dict) -> AlertState:
    return AlertState(
        last_tier=d.get("last_tier", 0),
        last_alerted=d.get("last_alerted"),
    )