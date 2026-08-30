"""Screenshot + OCR fallback for JS/image-rendered cash-bids pages.

Uses Playwright to render the page (JS included, robots.txt ignored),
screenshots it, then runs Tesseract OCR to pull prices that never appear
in static HTML.  Falls back gracefully when playwright/tesseract aren't available.
"""
from __future__ import annotations

import os
import re
import tempfile
from decimal import Decimal
from pathlib import Path

# Tesseract data lives in /tmp/tessdata after our manual download (no sudo).
# Force to /tmp/tessdata when eng is there, even if env already set (server started before download).
if Path("/tmp/tessdata/eng.traineddata").exists():
    os.environ["TESSDATA_PREFIX"] = "/tmp/tessdata"
else:
    for _cand in ("/usr/share/tessdata", "/usr/share/tesseract-ocr/5/tessdata"):
        if Path(_cand, "eng.traineddata").exists():
            os.environ.setdefault("TESSDATA_PREFIX", _cand)
            break

PRICE_MIN = Decimal("1.00")
PRICE_MAX = Decimal("15.00")
_NUM_RE = re.compile(r"([0-9]{1,2}\.[0-9]{2})")


def _ensure_tessdata() -> bool:
    """Ensure eng.traineddata is reachable; download to /tmp/tessdata if needed."""
    for cand in ("/tmp/tessdata/eng.traineddata", "/usr/share/tessdata/eng.traineddata"):
        if Path(cand).exists():
            return True
    # try to fetch
    try:
        import urllib.request
        dest = Path("/tmp/tessdata/eng.traineddata")
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = "https://github.com/tesseract-ocr/tessdata/raw/main/eng.traineddata"
        # best effort, may fail offline
        import ssl
        ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(url, context=ctx, timeout=20) as r:
            dest.write_bytes(r.read())
        return dest.exists()
    except Exception:
        return False


def _ocr_image(path: str) -> str:
    try:
        from PIL import Image
        import pytesseract
    except ImportError:
        return ""
    try:
        img = Image.open(path)
        return pytesseract.image_to_string(img, config="--psm 6 --oem 1")
    except Exception:
        return ""


def screenshot_text(url: str, timeout: int = 15000) -> str:
    """Render url with Playwright, return OCR text. Empty string on failure."""
    # On Vercel, skip heavy OCR (no browsers, 10s limit)
    if os.environ.get("VERCEL"):
        return ""
    # timeout is ms; normalize if caller passed seconds
    if timeout < 1000:
        timeout = timeout * 1000
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return ""
    _ensure_tessdata()
    tmp = tempfile.mktemp(suffix=".png")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(url, wait_until="networkidle", timeout=timeout)
            # give JS widgets extra time; wait for any price-like text if possible
            try:
                page.wait_for_selector("text=/[0-9]\\.[0-9]{2}/", timeout=6000)
                page.wait_for_timeout(1000)
            except Exception:
                page.wait_for_timeout(5000)
            page.screenshot(path=tmp, full_page=True)
            # keep a copy for debugging / user snip
            try:
                import shutil
                # stash last screenshot where the user can see it
                Path("/tmp/bushel_last_snip.png").write_bytes(Path(tmp).read_bytes())
            except Exception:
                pass
            # also grab inner_text as fast path - often cleaner than OCR
            try:
                dom = page.inner_text("body")
                if dom and any(c.isdigit() for c in dom):
                    # if DOM already has a price-like number near corn, use it directly
                    # caller will regex it; we return DOM + OCR combined
                    ocr = _ocr_image(tmp)
                    return dom + "\n" + ocr
            except Exception:
                pass
            browser.close()
        return _ocr_image(tmp)
    except Exception:
        return ""
    finally:
        try:
            Path(tmp).unlink(missing_ok=True)
        except Exception:
            pass


def extract_price_ocr(url: str, timeout: int = 15000) -> Decimal | None:
    """Screenshot + OCR then pick the first plausible cash-corn price."""
    text = screenshot_text(url, timeout=timeout)
    if not text:
        return None
    for m in _NUM_RE.finditer(text):
        try:
            price = Decimal(m.group(1))
        except Exception:
            continue
        if PRICE_MIN <= price <= PRICE_MAX:
            return price.quantize(Decimal("0.01"))
    return None
