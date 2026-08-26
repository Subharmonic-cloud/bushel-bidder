"""Tests for web dashboard logic: form handling, render, manual/scrape parity."""

from datetime import datetime
from decimal import Decimal

from bushel_bidder.compute import compute
from bushel_bidder.models import Bid, BidSource, Buyer, Farm, d
from bushel_bidder.web import apply_bid_form, render_dashboard

import sys
sys.path.insert(0, "tests")
from test_compute import make_farm, make_buyer, make_config  # noqa: E402


# --- apply_bid_form ---

def test_apply_saves_manual_bid():
    config = make_config(buyers=[make_buyer(id="gevo", name="Gevo")])
    out = apply_bid_form(config, {}, {"gevo": ["4.75"]})
    assert "gevo" in out
    assert out["gevo"].gross == d("4.75")
    assert out["gevo"].source == BidSource.MANUAL


def test_apply_ignores_blank_and_invalid():
    config = make_config(buyers=[make_buyer(id="gevo", name="Gevo")])
    out = apply_bid_form(config, {}, {"gevo": [""], "wilton": ["abc"]})
    assert out == {}


def test_apply_clear_removes_bid():
    config = make_config(buyers=[make_buyer(id="gevo", name="Gevo")])
    bids = {"gevo": Bid("gevo", d("4.50"), datetime.now(), source=BidSource.SCRAPE)}
    out = apply_bid_form(config, bids, {"gevo": ["4.90"], "gevo_clear": ["1"]})
    assert "gevo" not in out


def test_apply_overwrites_scrape_with_manual():
    config = make_config(buyers=[make_buyer(id="gevo", name="Gevo")])
    bids = {"gevo": Bid("gevo", d("4.55"), datetime.now(), source=BidSource.SCRAPE)}
    out = apply_bid_form(config, bids, {"gevo": ["4.75"]})
    assert out["gevo"].source == BidSource.MANUAL
    assert out["gevo"].gross == d("4.75")


# --- render_dashboard ---

def _dash(config, bids, statuses=None):
    return render_dashboard(config, bids, statuses)


def test_render_contains_pills_and_refresh_form():
    config = make_config(buyers=[make_buyer(id="gevo", name="Gevo")])
    html = _dash(config, {})
    assert 'action="/scrape"' in html
    assert 'class="pill none"' in html


def test_render_prefills_values_and_manual_pill():
    config = make_config(buyers=[make_buyer(id="gevo", name="Gevo")])
    bids = {"gevo": Bid("gevo", d("4.75"), datetime.now(), source=BidSource.MANUAL)}
    html = _dash(config, bids)
    assert 'value="4.75"' in html
    assert "manual-fallback" in html or "manual" in html


def test_render_flash_banner():
    config = make_config(buyers=[make_buyer(id="gevo", name="Gevo")])
    html = render_dashboard(config, {}, flash="2 of 3 buyers refreshed")
    assert "2 of 3 buyers refreshed" in html


def test_manual_and_scraped_bids_compute_identically():
    """A manual bid and an identical scraped bid must produce the same net/margin."""
    buyer = make_buyer(id="gevo", name="Gevo", trucking=0.08)
    config = make_config(buyers=[buyer], )
    now = datetime.now()
    manual = {"gevo": Bid("gevo", d("4.75"), now, source=BidSource.MANUAL)}
    scraped = {"gevo": Bid("gevo", d("4.75"), now, source=BidSource.SCRAPE)}

    r1 = compute(config, manual)
    r2 = compute(config, scraped)
    row1, row2 = r1.rows[0], r2.rows[0]
    # disable estimate fallback influence: both rows have explicit bids
    assert row1.net == row2.net == d("4.67")
    assert row1.margin_pct == row2.margin_pct
    assert not row1.estimated and not row2.estimated


# --- status derivation regression (raw ScrapeStatus objects must not leak) ---

def test_render_derives_pills_from_scrape_status_objects():
    from bushel_bidder.models import ScrapeStatus
    buyer = make_buyer(id="gevo", name="Gevo")
    config = make_config(buyers=[buyer])
    now = datetime.now()
    bids = {"gevo": Bid("gevo", d("4.55"), now, source=BidSource.SCRAPE)}
    statuses = {"gevo": ScrapeStatus("gevo", now, ok=True)}
    html = _dash(config, bids, statuses)
    assert "ScrapeStatus(" not in html
    assert 'pill fresh' in html


def test_render_manual_fallback_from_failed_status():
    from bushel_bidder.models import ScrapeStatus
    buyer = make_buyer(id="gevo", name="Gevo")
    config = make_config(buyers=[buyer])
    now = datetime.now()
    bids = {"gevo": Bid("gevo", d("4.75"), now, source=BidSource.MANUAL)}
    statuses = {"gevo": ScrapeStatus("gevo", now, ok=False, error="blocked")}
    html = _dash(config, bids, statuses)
    assert "ScrapeStatus(" not in html
    assert 'pill manual-fallback' in html


def test_render_accepts_prederived_strings():
    buyer = make_buyer(id="gevo", name="Gevo")
    config = make_config(buyers=[buyer])
    bids = {"gevo": Bid("gevo", d("4.75"), datetime.now(), source=BidSource.MANUAL)}
    html = _dash(config, bids, {"gevo": "manual-fallback"})
    assert 'pill manual-fallback' in html
