"""Core computation engine - pure functions, no I/O."""

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from .models import (
    Config, Bid, Farm, Buyer, ComputedRow, ComputeResult,
    MarketConfig, AlertConfig,
)


def d(value: str | float | int | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def dpct(value: str | float | int | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def compute_breakeven(farm: Farm) -> Optional[Decimal]:
    """Compute breakeven price per bushel."""
    bushels = farm.acres * farm.yield_per_acre
    if bushels > 0:
        return (farm.cost / bushels).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return None


def compute_rows(
    config: Config,
    bids: dict[str, Bid],
    futures_price: Optional[Decimal],
    futures_stale: bool,
) -> tuple[ComputedRow, ...]:
    """Compute per-buyer rows."""
    farm = config.farm
    breakeven = farm.breakeven
    buyers = config.buyers
    uncert_default = config.market.estimate_uncert
    thresholds = config.alerts.thresholds

    rows = []
    for buyer in buyers:
        bid = bids.get(buyer.id)
        manual_bid = bid is not None and bid.gross is not None
        gross = bid.gross if manual_bid else None
        estimated = False
        updated = bid.updated.isoformat(timespec="seconds") if bid else None

        # If no manual bid and buyer is in estimate mode, use futures + basis
        if gross is None and buyer.is_estimate and futures_price is not None:
            gross = (futures_price + buyer.basis).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            estimated = True

        # Determine uncertainty
        if estimated:
            uncert = buyer.uncert if buyer.uncert is not None else uncert_default
        else:
            uncert = Decimal("0")

        row = ComputedRow(
            buyer=buyer,
            gross=gross,
            updated=updated,
            has_bid=gross is not None,
            estimated=estimated,
            uncert=uncert,
        )

        # Fuel freight: $/mile × miles ÷ 1000 bu/load → $/bu, fallback to trucking
        eff_trucking = buyer.trucking
        if buyer.miles > 0:
            eff_trucking = (buyer.miles * farm.freight_per_mile / Decimal("1000")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        # Compute margins if we have a bid and breakeven
        if gross is not None and breakeven is not None:
            net = (gross - eff_trucking).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            margin = (net - breakeven).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            margin_pct = dpct((margin / breakeven) * 100) if breakeven > 0 else Decimal("0")

            # Uncertainty bounds
            net_low = (net - uncert).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            net_high = (net + uncert).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            pct_low = dpct(((net_low - breakeven) / breakeven) * 100) if breakeven > 0 else Decimal("0")
            pct_high = dpct(((net_high - breakeven) / breakeven) * 100) if breakeven > 0 else Decimal("0")

            # Which tiers are cleared by the midpoint
            cleared = tuple(t for t in thresholds if margin_pct >= t)

            # Conservative: tiers cleared even at the low end of the uncertainty band
            confirmed_tiers = tuple(t for t in thresholds if pct_low >= t)
            confirmed = len(confirmed_tiers) > 0
            best_tier = max(cleared) if cleared else 0

            row = ComputedRow(
                buyer=buyer,
                gross=gross,
                updated=updated,
                has_bid=True,
                estimated=estimated,
                uncert=uncert,
                net=net,
                margin=margin,
                margin_pct=margin_pct,
                net_low=net_low,
                net_high=net_high,
                pct_low=pct_low,
                pct_high=pct_high,
                cleared=cleared,
                confirmed=confirmed,
                best_tier=best_tier,
            )

        rows.append(row)

    return tuple(rows)


def compute(config: Config, bids: dict[str, Bid], futures_price: Optional[Decimal] = None) -> ComputeResult:
    """Full computation pipeline."""
    farm = config.farm
    market_cfg = config.market

    # Determine if we need futures
    need_futures = any(
        b.method == "estimate" and bids.get(b.id) is None
        for b in config.buyers
    )

    futures_stale = False
    futures_err: Optional[str] = None

    if need_futures and futures_price is None:
        try:
            from .market import get_futures_price
            futures_price, futures_stale, futures_err = get_futures_price(market_cfg)
        except Exception as e:
            futures_err = str(e)

    rows = compute_rows(config, bids, futures_price, futures_stale)

    return ComputeResult(
        farm=farm,
        rows=rows,
        futures_price=futures_price,
        futures_stale=futures_stale,
        futures_error=futures_err,
        futures_symbol=market_cfg.futures_symbol,
    )