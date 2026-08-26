"""Tests for buyer-page scraping with clean per-buyer fallback."""

import io
import urllib.error
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from bushel_bidder import market
from bushel_bidder.models import (
    Buyer, Bid, ScrapeStatus, BidSource, d,
)
from bushel_bidder.market import (
    ScrapeOutcome, scrape_buyer, bid_status, _extract_price, _looks_blocked,
)


def make_buyer(**kw):
    defaults = dict(
        id="test", name="Test Buyer", trucking=d("0.05"),
        method="estimate", basis=d("0.10"),
        scrape_url="https://example.com/bids",
        scrape_pattern=r"\$\s?([0-9]{1,2}\.[0-9]{2})",
    )
    defaults.update(kw)
    return Buyer(**defaults)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


FIXTURE_DTN_PAGE = """<html><head><title>Grain Bids</title></head><body>
<div class="dtn-widget"><table>
<tr><td>Corn Cash</td><td>$4.55</td></tr>
<tr><td>Soybeans</td><td>$12.90</td></tr>
</table></div></body></html>"""

FIXTURE_PLAIN = "<html><body><h2>Cash corn bids</h2><p>Today: $4.32/bu</p></body></html>"
FIXTURE_NO_CONTEXT = "<html><body><p>Call us at $9.99 or visit today!</p></body></html>"
FIXTURE_LOGIN = ("<html><head><title>Sign In - Grain Portal</title></head>"
                 "<body>Please log in to view bids.</body></html>")
FIXTURE_NO_PRICE = "<html><head><title>Bids</title></head><body>Cash corn: call us.</body></html>"


# --- Parser ---

def test_extracts_price_from_dtn_widget():
    assert _extract_price(FIXTURE_DTN_PAGE, r"\$\s?([0-9]{1,2}\.[0-9]{2})") == Decimal("4.55")


def test_extracts_plain_price():
    assert _extract_price(FIXTURE_PLAIN, r"\$\s?([0-9]{1,2}\.[0-9]{2})") == Decimal("4.32")


def test_ignores_price_outside_corn_context():
    assert _extract_price(FIXTURE_NO_CONTEXT, r"\$\s?([0-9]{1,2}\.[0-9]{2})") is None


def test_rejects_price_outside_sanity_band():
    html = "<html><body><p>Cash corn $44.00 wow</p></body></html>"
    assert _extract_price(html, r"\$\s?([0-9]{1,2}\.[0-9]{2})") is None


# --- Blocked detection ---

def test_login_page_detected_as_blocked():
    assert _looks_blocked(FIXTURE_LOGIN)


def test_normal_page_not_blocked():
    assert not _looks_blocked(FIXTURE_DTN_PAGE)


# --- scrape_buyer (network mocked) ---


def test_scrape_success(monkeypatch):
    monkeypatch.setattr(market.urllib.request, "urlopen",
                        lambda req, timeout=15: FakeResponse(FIXTURE_DTN_PAGE.encode()))
    out = scrape_buyer(make_buyer())
    assert out.gross == Decimal("4.55")
    assert out.error is None and not out.blocked


def test_scrape_http_403_blocked(monkeypatch):
    def raise_403(req, timeout=15):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", None, None)
    monkeypatch.setattr(market.urllib.request, "urlopen", raise_403)
    out = scrape_buyer(make_buyer())
    assert out.gross is None and out.blocked
    assert "403" in out.error


def test_scrape_timeout_clean_fallback(monkeypatch):
    def raise_timeout(req, timeout=15):
        raise urllib.error.URLError(Exception("timed out"))
    monkeypatch.setattr(market.urllib.request, "urlopen", raise_timeout)
    out = scrape_buyer(make_buyer())
    assert out.gross is None and out.blocked  # never raises


def test_scrape_login_page(monkeypatch):
    monkeypatch.setattr(market.urllib.request, "urlopen",
                        lambda req, timeout=15: FakeResponse(FIXTURE_LOGIN.encode()))
    out = scrape_buyer(make_buyer())
    assert out.gross is None and out.blocked
    assert "login" in out.error


def test_scrape_pattern_not_found_not_blocked(monkeypatch):
    monkeypatch.setattr(market.urllib.request, "urlopen",
                        lambda req, timeout=15: FakeResponse(FIXTURE_NO_PRICE.encode()))
    out = scrape_buyer(make_buyer())
    assert out.gross is None and not out.blocked


def test_scrape_no_url_configured():
    out = scrape_buyer(make_buyer(scrape_url=None))
    assert out.gross is None


# --- bid_status matrix ---

def test_status_fresh():
    now = datetime.now()
    bid = Bid("b", d("4.50"), now - timedelta(hours=1), source=BidSource.SCRAPE)
    st = ScrapeStatus("b", now - timedelta(hours=1), ok=True)
    assert bid_status(bid, st, stale_hours=24, now=now) == "fresh"


def test_status_stale_after_window():
    now = datetime.now()
    bid = Bid("b", d("4.50"), now - timedelta(hours=25), source=BidSource.SCRAPE)
    st = ScrapeStatus("b", now - timedelta(hours=25), ok=True)
    assert bid_status(bid, st, stale_hours=24, now=now) == "stale"


def test_status_stale_when_last_scrape_failed():
    now = datetime.now()
    bid = Bid("b", d("4.50"), now - timedelta(hours=1), source=BidSource.SCRAPE)
    st = ScrapeStatus("b", now - timedelta(hours=1), ok=False, error="HTTP 403")
    assert bid_status(bid, st, stale_hours=24, now=now) == "stale"


def test_status_manual_fallback():
    now = datetime.now()
    bid = Bid("b", d("4.75"), now, source=BidSource.MANUAL)
    st = ScrapeStatus("b", now, ok=False, error="blocked")
    assert bid_status(bid, st, stale_hours=24, now=now) == "manual-fallback"


def test_status_none():
    assert bid_status(None, None, stale_hours=24) == "none"
