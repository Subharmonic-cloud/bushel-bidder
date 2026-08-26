# Plan: Dashboard Redesign + Bid Scraping with Manual Fallback

Session adw_id: `84425760`
Request: `requests/ui-scrape-manual.md`

## Current State (verified by reading the code)

- **Stack**: Pure-stdlib Python 3.10+ app (only dev dep is pytest). No requests/bs4/playwright — **scraping must stay stdlib** (`urllib.request` + `html.parser`/regex). No build step; the dashboard is one inline-CSS string in `web.py`.
- `bushel_bidder/web.py` (656 lines): `ThreadingHTTPServer` on port 8770. `render_dashboard()` builds HTML from f-strings. Routes: `GET /` (dashboard), `GET /bids`→redirect, `POST /bids` (save numeric inputs per buyer).
- `bushel_bidder/market.py`: fetches ZC=F futures from Yahoo with a JSON file cache (`market_cache.json`) and stale-fallback. No buyer-page scraping exists.
- `bushel_bidder/storage.py`: atomic JSON persistence. `bids.json` maps `buyer_id -> {bid, updated}`. `Bid` model has NO source field.
- `bushel_bidder/models.py`: frozen dataclasses. `Buyer(source, method, basis, uncert)`; `method == "estimate"` means futures+basis fallback in `compute.py`. Serialization helpers are hand-written per model.
- `bushel_bidder/compute.py`: any bid present in `bids[buyer_id]` feeds net/margin/tier math identically regardless of origin — **so scraped and manual bids automatically satisfy "feed net-price and breakeven-alert computation exactly like fetched ones"** once they land in `load_bids()`.
- `config.json`: three buyers (`blue_flint`, `wilton`, `gevo`), all `source: "manual"`, `method: "estimate"` today.
- `tests/test_compute.py` is the only test file (pure-function tests of compute/models).
- `cli.py` `web` subcommand calls `web.run_server(port=8770)`.

## Design Decisions

1. **Scraping = best-effort HTML fetch + price-pattern extraction, per buyer, fully isolated.** Each buyer gets its own URL + regex pattern in `config.json`. A failure (timeout, 403/bot-block, login redirect, pattern not found) never touches the other buyers. This satisfies "falling back cleanly per buyer" without any anti-bot circumvention — out of scope explicitly forbids defeating logins/paywalls.
2. **Bid provenance**: extend `Bid` with `source: str` ∈ `"manual" | "scrape"` (legacy rows without the field load as `"manual"`). Status shown in UI is derived, not stored: **fresh** = scrape succeeded within the stale window; **stale** = last good scrape older than `bids_stale_hours` (value still used); **manual-fallback** = scrape failed/unavailable and a farmer-entered bid is in effect; **none** = no bid.
3. **Precedence**: newest write wins. A manual entry overwrites a scraped bid (becomes the bid of record); the next *successful* scrape overwrites a manual bid. Document this in the UI microcopy.
4. **No network on page render.** The dashboard renders from disk state instantly. Scraping happens only on an explicit **Refresh bids** action (`POST /scrape`), which runs all three scrapers synchronously (each in its own try/except, ~15 s timeout cap) then redirects home showing updated statuses.
5. **Scrape results persist** into `bids.json` (with `source: "scrape"`); scrape *attempts* persist into a new `scrape_status.json` (last attempt ts, ok/error, error message) so status pills survive restarts without re-hitting the sites.
6. **Redesign direction — visibly different, mobile-first, farm-native.** Replace the current neutral gray-minimal single column with: a sticky top bar (farm name + futures ticker chip), a horizontal stat strip (Breakeven / Projected bushels / Cost / Best net), and a **buyer comparison table** on desktop that collapses to stacked cards on mobile. Warm agricultural palette (deep green primary, amber accents, cream surface, dark-mode variant), heavier type hierarchy, soft card shadows, colored status pills (green FRESH / amber STALE / blue MANUAL / gray NONE). Keep the existing dark-mode `prefers-color-scheme` pattern. All CSS stays inline in `web.py` (no toolchain).

## Changes by File

### 1. `bushel_bidder/models.py`
- `Bid`: add `source: str = "manual"`. Update `bid_to_dict` to emit it; `bid_from_dict` to read with `.get("source", "manual")` (backward compatible with existing `bids.json`).
- `Buyer`: add optional scrape config — either flatten (`scrape_url: Optional[str] = None`, `scrape_pattern: Optional[str] = None`) or nest a small `ScrapeConfig` dataclass. Prefer flattening to minimize serializer churn. Update `buyer_to_dict`/`buyer_from_dict`.
- Add `BidSource` string constants (`MANUAL = "manual"`, `SCRAPE = "scrape"`).

### 2. `config.json`
- Top level: add `"scrape": {"enabled": true, "cache_minutes": 30, "timeout_seconds": 15}`.
- Each buyer: add `"scrape_url"` and `"scrape_pattern"` with best-effort public URLs:
  - Blue Flint / Harvestone: `https://www.harvestone.com/locations/blue-flint/` (cash bids section)
  - Wilton Elevator: `https://www.wiltonelevator.com/` (cash bids on home/grain page)
  - Red Trail Energy / Gevo: `https://www.redtrailenergy.com/cash-bids` (Gevo-era page)
  These are **configuration, not gospel** — pages move; the builder should sanity-check them with one curl each during build and note corrections, but the code must treat them purely as data. Default pattern: `\$\s?([0-9]{1,2}\.[0-9]{2})` (nearby-text filtering happens in code, see below).
- Bump nothing else; alerts/sms/email untouched (out of scope).

### 3. `bushel_bidder/storage.py`
- Add `SCRAPE_STATUS_FILE = APP_DIR / "scrape_status.json"` plus `load_scrape_status() -> dict[str, ScrapeStatus]` / `save_scrape_status()` (reuse `_atomic_write`). Define `ScrapeStatus` frozen dataclass here or in `models.py`: `{buyer_id, last_attempt: str ISO, ok: bool, error: str | None}`.
- Extend `upsert_bid(bids, buyer_id, gross, source="manual")` to stamp source.
- Legacy compat: existing `bids.json` files must load unchanged (covered by `bid_from_dict` default).

### 4. `bushel_bidder/market.py`
Add scraping alongside futures (keep existing futures code intact):

```python
@dataclass(frozen=True)
class ScrapeOutcome:
    buyer_id: str
    gross: Decimal | None   # None = failed
    error: str | None       # human-readable reason
    blocked: bool           # True when HTTP error / bot-block / login-looking page

def scrape_buyer(buyer: Buyer, timeout: int = 15) -> ScrapeOutcome
def refresh_all_bids(config: Config) -> list[ScrapeOutcome]   # loop, never raises
def bid_status(bid: Bid | None, status: ScrapeStatus | None,
               stale_hours: int, now: datetime) -> str        # "fresh"|"stale"|"manual-fallback"|"none"
```

Implementation notes:
- Fetch with `urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 ..."})`, 15 s timeout, decode as UTF-8 with `errors="replace"`.
- Treat these as **blocked/failed** (clean fallback): any `URLError`/`HTTPError`/timeout; response that looks like a login/captcha/Cloudflare challenge (heuristic: title contains "login", "sign in", "captcha", "attention required"); page fetched OK but no price matching the pattern within N chars of corn-context keywords ("corn", "cash", "bu", "bushel").
- Extraction: find keyword context windows in lowercased text, apply the buyer's compiled regex inside those windows, take the first plausible cash-corn price ($2–$12 range sanity check to reject phone numbers/dates). No JS execution — if a site renders bids client-side, extraction finds nothing → clean fallback. That's acceptable per the request.
- `refresh_all_bids`: for each buyer with a `scrape_url`, call `scrape_buyer`; on success `upsert_bid(..., source="scrape")` and `save_bids`; always update `scrape_status.json`; return outcomes for the flash message.

### 5. `bushel_bidder/web.py` — routes + testable refactor
- **Refactor for testability first**: pull the body of `do_POST /bids` into `apply_bid_form(config, bids, form: dict) -> dict[str, Bid]` (pure function, returns new bids dict) and put the scrape-refresh orchestration in market.py. The HTTP handler stays a thin shell. This is what makes the new paths unit-testable without sockets.
- Routes:
  - `POST /bids` — same as today, but now stamps `source="manual"`; support per-row **Clear** checkbox (`<buyer_id>_clear`) that deletes that buyer's bid entry entirely.
  - `POST /scrape` — calls `refresh_all_bids(config)`, stores a one-shot flash message (module-level dict keyed by... simplest: pass outcomes through a query param is ugly; store `last_scrape_summary` in memory on the server object — ThreadingHTTPServer persists between requests — acceptable for localhost single-user) then 303 → `/`.
- Dashboard render additions:
  - Status pill per buyer card derived from `bid_status(...)`.
  - Flash banner after scrape: "2 of 3 buyers refreshed · Wilton blocked (showing your manual bid)".
  - Refresh button in header posting to `/scrape`.

### 6. `bushel_bidder/web.py` — visual redesign
Rewrite `DASH_CSS` and the layout in `render_dashboard()`:
- Sticky header: left "🌾 {farm.name}" wordmark, right a futures chip (`ZC=F $4.52 ±$0.10 · cached`) and the Refresh button.
- Stat strip under header: Breakeven (hero number), projected bushels, total cost, best net bid — four tiles, grid → wraps to 2×2 on tablet, single column on phones.
- Buyers as a semantic `<table>` on ≥768 px (columns: Buyer+status pill, Gross, Freight, Net, Margin %, Tiers cleared, Updated) collapsing to cards below that width (CSS only, duplicated compact markup hidden/shown via media query, or a definition-list card layout that reads fine as a table alternative — builder's choice, keep one source of truth in Python f-strings).
- Palette: `--bg #faf6ef` (warm cream), `--surface #fffdf8`, `--primary #2f6b3a` (field green), `--accent #d97706` (harvest amber), dark mode `#141210 / #1e1b16` variants. System font stack is fine; drop the Google Fonts `<link>` (offline-friendly for a farm machine) — this alone visibly changes the look.
- Status pill styles: `.pill.fresh` green, `.pill.stale` amber, `.pill.manual` blue-gray, `.pill.none` gray outline.
- Manual-entry form redesigned as one row per buyer: name + current value + source badge + input + clear button; submit saves all. Numeric keyboard on mobile (`inputmode="decimal"`).
- Responsive breakpoints at 480/768 px; touch targets ≥44 px; keep `-webkit-font-smoothing` etc.
- Keep the estimates disclaimer and the privacy footer line.

### 7. `bushel_bidder/cli.py` (small, optional-but-cheap)
- In `print_status`, show bid source next to each row (e.g., `$4.51 [scraped]` / `[manual]`) so CLI and dashboard agree. Do not restructure anything else.

### 8. `tests/`
New files, following existing style (plain functions, `make_*` helpers):

- `tests/test_market_scrape.py`
  - Parser extracts `$4.55` from realistic fixture HTML (embedded string constants, incl. one resembling a DTN-widget page).
  - Ignores prices outside corn context and outside $2–$12 sanity band.
  - `urlopen` raising `HTTPError(403)` → outcome with `blocked=True`, `gross=None`, no exception escapes.
  - Login-looking page (title "Sign In") → blocked, clean fallback.
  - Pattern-not-found page → failed, not blocked.
  - Timeout (`URLError` wrapping socket.timeout) → clean fallback.
  - Monkeypatch `urllib.request.urlopen` with fake response objects; **no test hits the network**.
  - `bid_status()` matrix: fresh/stale boundary around `stale_hours`, manual-fallback when scrape errored and manual bid exists, none when neither.
- `tests/test_storage_bids.py`
  - `upsert_bid` stamps source; round-trip `save_bids`/`load_bids` preserves `source`.
  - Legacy `bids.json` payload without `source` loads as `"manual"` (write temp file or patch path constant).
- `tests/test_web_logic.py`
  - `apply_bid_form`: valid values saved as manual; blank ignored; invalid float ignored; clear checkbox removes the bid.
  - `render_dashboard(config, bids, statuses...)` output contains status pill classes, refresh form action `/scrape`, and pre-filled input values.
  - End-to-end purity check: a manual bid for `gevo` produces the same `net`/`margin_pct` from `compute()` as an identical-value scraped bid (proves "exactly like fetched ones").

## Out of Scope (do not touch)

- Defeating logins/paywalls, credential stuffing, CAPTCHA solving, headless browsers.
- Paid DTN/Barchart feeds.
- SMS/email alert delivery providers (`alerts.py` delivery paths unchanged; alert *inputs* come from compute and are unaffected).

## Build Order

1. Models + storage: `Bid.source`, buyer scrape fields, serializers, `ScrapeStatus`, upsert signature. Run `pytest` (existing tests must stay green).
2. `market.py`: `scrape_buyer`, `refresh_all_bids`, `bid_status` + tests (fixture-driven).
3. `config.json`: scrape keys + URLs (curl-check each URL once; adjust if a page 404s, noting the correction).
4. `web.py` refactor: extract `apply_bid_form`; add `/scrape` route; wire statuses + flash.
5. `web.py` redesign: new CSS + layout.
6. `cli.py` source badge (5-line change).
7. Web-logic tests.
8. Verify end-to-end (below).

## Verification

1. `.venv/bin/python -m pytest` (or `uv run pytest`) — all existing + new tests pass.
2. `.venv/bin/python -m bushel_bidder web` serves at http://localhost:8770 — curl it: 200, HTML contains new palette variables, status pills, `/scrape` form.
3. `curl -X POST -d "gevo=4.75" http://localhost:8770/bids` → 303; reload shows GEVO manual pill + recomputed net/margin; `bids.json` has `"source": "manual"`.
4. `curl -X POST http://localhost:8770/scrape` → 303; page shows per-buyer outcomes; with network available some buyer may go `fresh`; a blocked buyer shows `manual-fallback`/`stale` without breaking others.
5. Kill network dependence check: temporarily set a bogus `scrape_url` for one buyer in config.json, re-run scrape → that buyer falls back cleanly, others unaffected, server does not crash.
6. Resize check at 375 px width (or narrow window): table collapses, form usable, no horizontal scroll.

## Risks / Notes for Builder

- The three target sites frequently serve cash bids via JS widgets (DTN/Farm Futures) or behind portal logins. Expect 0–3 of the scrapers to succeed on any given day — **that's fine and is the designed behavior**; the fallback path is the feature. Don't chase JS rendering.
- Keep everything stdlib. Adding `requests`/`bs4` violates project convention (stdlib-only runtime).
- `ThreadingHTTPServer` + module-level state: guard the flash-message slot trivially (single user, localhost — a plain attribute is acceptable).
- Don't break `compute()`'s estimate fallback: a scraped/manual bid suppresses the futures+basis estimate for that buyer (already correct since presence in `bids` gates it).
