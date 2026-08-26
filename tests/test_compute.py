"""Unit tests for Bushel Bidder core logic."""

import pytest
from decimal import Decimal
from datetime import datetime

from bushel_bidder.models import (
    Farm, Buyer, MarketConfig, AlertConfig, Config,
    Bid, ComputedRow, ComputeResult,
    d, dpct,
)
from bushel_bidder.compute import compute_breakeven, compute_rows, compute


# --- Helpers ---

def make_farm(acres=1000, yield_=180, cost=810000, storage=0, name="Test Farm"):
    return Farm(
        name=name,
        acres=d(acres),
        yield_per_acre=d(yield_),
        storage=d(storage),
        cost=d(cost),
    )


def make_buyer(id="test", name="Test Buyer", trucking=0.10, method="manual", basis=0):
    return Buyer(
        id=id,
        name=name,
        trucking=d(trucking),
        source="manual",
        method=method,
        basis=d(basis),
    )


def make_config(farm=None, buyers=None, thresholds=(5, 10, 15)):
    return Config(
        farm=farm or make_farm(),
        buyers=buyers or (make_buyer(),),
        alerts=AlertConfig(thresholds=thresholds),
        bids_stale_hours=24,
        market=MarketConfig(estimate_uncert=d("0.10")),
    )


def make_bid(buyer_id, gross, updated=None):
    return Bid(
        buyer_id=buyer_id,
        gross=d(gross),
        updated=updated or datetime.now(),
    )


# --- Model Tests ---

class TestFarm:
    def test_bushels_calculation(self):
        farm = make_farm(acres=1000, yield_=180)
        assert farm.bushels == d(180000)

    def test_breakeven_calculation(self):
        farm = make_farm(acres=1000, yield_=180, cost=810000)
        # 810000 / 180000 = 4.50
        assert farm.breakeven == d("4.50")

    def test_breakeven_none_when_zero_bushels(self):
        farm = make_farm(acres=0, yield_=180, cost=810000)
        assert farm.breakeven is None

    def test_is_complete(self):
        farm = make_farm()
        assert farm.is_complete() is True

        farm = make_farm(acres=0)
        assert farm.is_complete() is False


class TestDecimalHelpers:
    def test_d_quantizes_to_cents(self):
        assert d("4.567") == d("4.57")
        assert d("4.564") == d("4.56")
        assert d(4.5) == d("4.50")

    def test_dpct_quantizes_to_tenths(self):
        assert dpct("12.34") == dpct("12.3")
        assert dpct("12.35") == dpct("12.4")
        assert dpct(10) == dpct("10.0")


class TestBuyer:
    def test_is_estimate_property(self):
        b = make_buyer(method="estimate")
        assert b.is_estimate is True
        b = make_buyer(method="manual")
        assert b.is_estimate is False


# --- Computation Tests ---

class TestComputeBreakeven:
    def test_basic_breakeven(self):
        farm = make_farm(acres=1200, yield_=165, cost=950000)
        # 1200 * 165 = 198000 bu
        # 950000 / 198000 = 4.7979... -> 4.80
        be = compute_breakeven(farm)
        assert be == d("4.80")

    def test_breakeven_with_storage(self):
        farm = make_farm(acres=1000, yield_=200, cost=800000, storage=50000)
        be = compute_breakeven(farm)
        assert be == d("4.00")  # storage doesn't affect breakeven


class TestComputeRows:
    def test_manual_bid_above_breakeven(self):
        config = make_config(
            farm=make_farm(acres=1000, yield_=200, cost=800000),  # BE = 4.00
            buyers=(make_buyer(trucking=0.10),),
        )
        bids = {"test": make_bid("test", "4.50")}
        futures = d("4.20")

        rows = compute_rows(config, bids, futures, False)
        row = rows[0]

        assert row.has_bid is True
        assert row.estimated is False
        assert row.gross == d("4.50")
        assert row.net == d("4.40")  # 4.50 - 0.10
        assert row.margin == d("0.40")  # 4.40 - 4.00
        assert row.margin_pct == dpct("10.0")  # 0.40 / 4.00 * 100
        assert row.cleared == (5, 10)
        assert row.best_tier == 10
        assert row.confirmed is True
        assert row.uncert == d("0")  # manual bids have no uncertainty

    def test_manual_bid_below_breakeven(self):
        config = make_config(
            farm=make_farm(acres=1000, yield_=200, cost=800000),  # BE = 4.00
            buyers=(make_buyer(trucking=0.10),),
        )
        bids = {"test": make_bid("test", "3.90")}
        futures = d("4.20")

        rows = compute_rows(config, bids, futures, False)
        row = rows[0]

        assert row.net == d("3.80")
        assert row.margin == d("-0.20")
        assert row.margin_pct == dpct("-5.0")
        assert row.cleared == ()
        assert row.best_tier == 0

    def test_estimate_mode_uses_futures_plus_basis(self):
        config = make_config(
            farm=make_farm(acres=1000, yield_=200, cost=800000),  # BE = 4.00
            buyers=(make_buyer(method="estimate", basis=0.15, trucking=0.10),),
        )
        bids = {}  # no manual bid
        futures = d("4.20")

        rows = compute_rows(config, bids, futures, False)
        row = rows[0]

        assert row.has_bid is True
        assert row.estimated is True
        # gross = futures + basis = 4.20 + 0.15 = 4.35
        assert row.gross == d("4.35")
        # net = gross - trucking = 4.35 - 0.10 = 4.25
        assert row.net == d("4.25")
        assert row.margin == d("0.25")
        # 0.25 / 4.00 * 100 = 6.25 -> rounds to 6.3 (banker's rounding)
        assert row.margin_pct == dpct("6.3")
        assert row.uncert == d("0.10")  # default estimate_uncert

    def test_manual_bid_overrides_estimate(self):
        config = make_config(
            farm=make_farm(acres=1000, yield_=200, cost=800000),
            buyers=(make_buyer(method="estimate", basis=0.15, trucking=0.10),),
        )
        bids = {"test": make_bid("test", "5.00")}  # manual bid
        futures = d("4.20")

        rows = compute_rows(config, bids, futures, False)
        row = rows[0]

        assert row.estimated is False
        assert row.gross == d("5.00")  # uses manual bid
        assert row.uncert == d("0")  # manual bid has no uncertainty

    def test_uncertainty_bounds(self):
        config = make_config(
            farm=make_farm(acres=1000, yield_=200, cost=800000),  # BE = 4.00
            buyers=(make_buyer(method="estimate", basis=0.15, trucking=0.10),),
        )
        bids = {}
        futures = d("4.20")

        rows = compute_rows(config, bids, futures, False)
        row = rows[0]

        # net = 4.25, uncert = 0.10
        assert row.net_low == d("4.15")
        assert row.net_high == d("4.35")
        # pct_low = (4.15 - 4.00) / 4.00 * 100 = 3.75 -> 3.8
        assert row.pct_low == dpct("3.8")
        # pct_high = (4.35 - 4.00) / 4.00 * 100 = 8.75 -> 8.8
        assert row.pct_high == dpct("8.8")

    def test_confirmed_flag(self):
        # margin_pct = 10%, uncert band goes down to 3.8%
        # thresholds = 5, 10, 15
        # confirmed if pct_low >= threshold
        # pct_low = 3.8, so no tiers confirmed
        config = make_config(
            farm=make_farm(acres=1000, yield_=200, cost=800000),
            buyers=(make_buyer(method="estimate", basis=0.15, trucking=0.10),),
        )
        bids = {}
        futures = d("4.20")

        rows = compute_rows(config, bids, futures, False)
        row = rows[0]
        assert row.confirmed is False  # pct_low (3.8) < 5

        # Now with wider margin
        config2 = make_config(
            farm=make_farm(acres=1000, yield_=200, cost=700000),  # BE = 3.50
            buyers=(make_buyer(method="estimate", basis=0.15, trucking=0.10),),
        )
        rows2 = compute_rows(config2, bids, futures, False)
        row2 = rows2[0]
        # net = 4.25, be = 3.50, margin = 0.75, pct = 21.4%
        # pct_low = (4.15 - 3.50) / 3.50 * 100 = 18.6%
        # tiers 5, 10, 15 all confirmed
        assert row2.confirmed is True


class TestComputeFull:
    def test_full_compute_with_multiple_buyers(self):
        farm = make_farm(acres=1200, yield_=165, cost=950000)  # BE = 4.80
        buyers = (
            make_buyer("blue_flint", "Blue Flint", trucking=0.10),
            make_buyer("wilton", "Wilton", trucking=0.05),
            make_buyer("gevo", "Gevo", trucking=0.08),
        )
        config = make_config(farm=farm, buyers=buyers)
        
        bids = {
            "blue_flint": make_bid("blue_flint", "4.95"),
            "wilton": make_bid("wilton", "4.90"),
            "gevo": make_bid("gevo", "5.05"),
        }
        futures = d("4.70")

        result = compute(config, bids, futures)

        assert result.farm.breakeven == d("4.80")
        assert result.futures_price == d("4.70")
        assert len(result.rows) == 3

        # Blue Flint: 4.95 - 0.10 = 4.85, margin = 0.05, pct = 1.0%
        bf = next(r for r in result.rows if r.buyer.id == "blue_flint")
        assert bf.net == d("4.85")
        assert bf.margin_pct == dpct("1.0")

        # Wilton: 4.90 - 0.05 = 4.85, margin = 0.05, pct = 1.0%
        wt = next(r for r in result.rows if r.buyer.id == "wilton")
        assert wt.net == d("4.85")

        # Gevo: 5.05 - 0.08 = 4.97, margin = 0.17, pct = 3.5%
        gv = next(r for r in result.rows if r.buyer.id == "gevo")
        assert gv.net == d("4.97")
        assert gv.margin_pct == dpct("3.5")


# --- Serialization Tests ---

class TestSerialization:
    def test_config_roundtrip(self):
        config = make_config()
        from bushel_bidder.models import config_to_dict, config_from_dict
        
        data = config_to_dict(config)
        restored = config_from_dict(data)
        
        assert restored.farm.acres == config.farm.acres
        assert restored.farm.yield_per_acre == config.farm.yield_per_acre
        assert len(restored.buyers) == len(config.buyers)
        assert restored.alerts.thresholds == config.alerts.thresholds

    def test_bid_roundtrip(self):
        bid = make_bid("test", "4.50")
        from bushel_bidder.models import bid_to_dict, bid_from_dict
        
        data = bid_to_dict(bid)
        restored = bid_from_dict("test", data)
        
        assert restored.buyer_id == "test"
        assert restored.gross == d("4.50")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])