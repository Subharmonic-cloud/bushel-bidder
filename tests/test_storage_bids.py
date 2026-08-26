"""Tests for bid storage: source stamping, legacy compat, web form logic."""

import json
from datetime import datetime

from bushel_bidder import storage
from bushel_bidder.models import Bid, BidSource, d
from bushel_bidder.storage import upsert_bid, load_bids, save_bids


# --- upsert source stamping ---

def test_upsert_default_manual():
    bids = {}
    bid = upsert_bid(bids, "gevo", "4.75")
    assert bid.source == BidSource.MANUAL


def test_upsert_scrape_source():
    bids = {}
    bid = upsert_bid(bids, "gevo", "4.55", source=BidSource.SCRAPE)
    assert bid.source == BidSource.SCRAPE


def test_round_trip_preserves_source(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "BIDS_FILE", tmp_path / "bids.json")
    bids = {
        "gevo": upsert_bid({}, "gevo", "4.75", source=BidSource.MANUAL),
        "wilton": upsert_bid({}, "wilton", "4.55", source=BidSource.SCRAPE),
    }
    save_bids(bids)
    loaded = load_bids()
    assert loaded["gevo"].source == "manual"
    assert loaded["wilton"].source == "scrape"
    assert loaded["gevo"].gross == d("4.75")


def test_legacy_bids_without_source_load_as_manual(tmp_path, monkeypatch):
    path = tmp_path / "bids.json"
    path.write_text(json.dumps({
        "gevo": {"bid": "4.60", "updated": "2025-10-01T12:00:00"}
    }))
    monkeypatch.setattr(storage, "BIDS_FILE", path)
    loaded = load_bids()
    assert loaded["gevo"].source == BidSource.MANUAL
