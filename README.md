# The Bushel Bidder

A **local, privacy-first breakeven tracker** for a corn farmer. It tells you,
for three buyers, what each one actually pays you *after trucking* — and alerts
you by text/email/desktop when a net price clears your breakeven by a margin you
choose (e.g. +5%, +10%, +15%).

Everything runs on your own computer. Your farm data (acres, yield, cost,
breakeven) **never leaves the machine**. There is no account, no cloud, no AI
call with your numbers.

---

## Why manual bid entry? (data sourcing)

You asked me to check for a legitimate data path before scraping. I did. The
three buyers publish bids only through protected channels:

| Buyer | Where the bid lives | Legitimate path? |
|-------|---------------------|------------------|
| **Blue Flint** (ethanol, Underwood ND) | Harvestone/Bushel cash-bid page; pricing by phone (701-251-3975) | Bushel customer portal (login) — no public API |
| **Wilton Elevator** | Wilton site, "click to view more cash bids" | Bushel-style portal — no public feed |
| **Red Trail Energy / Gevo** (now Gevo ND) | `gevonorthdakota.gevo.com/cash-bids` ("Data provided by Bushel") | Bushel customer portal (login) — no public API |

Aggregators **DTN** and **Barchart** do carry some of these as individual
cash-grain series, but only behind a **paid subscription** — not a free public
feed. There is **no free, open API, RSS, or CSV** for these local bids.

So, per the privacy/anti-scraping rule, the app uses a **fast manual-entry
flow with reminders** as the fallback instead of defeating site protections.
If you already pay for DTN/Barchart (or have a Bushel portal login and want to
build an official integration), the `source` field on each buyer is the clean
extension point — no scraping required.

---

## Requirements

- **Python 3.10 or newer** (standard library only — no `pip install` needed)

---

## Quick Start

```bash
# Clone and enter
cd bushel-bidder

# Option A: Try with sample data
python -m bushel_bidder sample
python -m bushel_bidder status

# Option B: Set up your farm
python -m bushel_bidder setup
python -m bushel_bidder enter-bids
python -m bushel_bidder status

# Option C: Launch the browser dashboard
python -m bushel_bidder web
# Open http://localhost:8770
```

---

## Commands

| Command | Description |
|---------|-------------|
| `setup` | Guided farm data entry (acres, yield, storage, cost) |
| `buyers` | Edit buyer names and trucking/FOB cost |
| `enter-bids` | Type in today's bids for each buyer |
| `status` | Show breakeven vs each buyer's net price |
| `check` | Status + fire alerts for newly cleared thresholds |
| `config-alerts` | Set alert thresholds and delivery method |
| `sample` | Load example data to try the app |
| `estimate` | Preview futures-based bid estimates |
| `web` | Launch local browser dashboard (localhost only) |

---

## Daily Use

### Browser Dashboard (easiest)

```bash
python -m bushel_bidder web
```

Open **http://localhost:8770** in your browser. Clean, responsive UI showing:
- Your breakeven price (large, prominent)
- Each buyer: gross bid → freight → net price → % vs breakeven
- Color-coded cards (green = above breakeven, red = below)
- Uncertainty bands on estimates with "confirmed" flags
- Alert tier chips showing which thresholds clear
- Form to enter/update bids inline

Stop with `Ctrl+C`. Runs on localhost only — never exposed to the network.

### Terminal

```bash
python -m bushel_bidder enter-bids   # type in today's bids
python -m bushel_bidder status       # breakeven vs each net price
python -m bushel_bidder check        # same + fire alerts
```

---

## Estimate Mode (hands-off, no scraping)

If you don't want to type bids daily, turn on **estimate mode** per buyer:

```
estimated bid = public delayed futures + your local basis
net price     = estimated bid - trucking
```

- **Futures leg** — fetched automatically from **public, delayed market
  source** (default: Yahoo Finance front-month corn `ZC=F`). This is the only
  external call the app makes, and it carries **no farm data** — just a quote.
  Results are cached locally for 15 minutes.
- **Basis leg** — *your own local knowledge*. Basis = what a plant pays over
  futures (e.g. "Blue Flint usually bids +$0.10 over Dec"). Enter it once in
  `buyers`. Don't know a plant's basis? The free **USDA Market News** North
  Dakota report publishes regional average cash corn — basis ≈ that average minus
  the futures price.

Enable it:

```bash
python -m bushel_bidder buyers
# for each buyer choose: estimate
# then enter its basis $/bu (negative if it bids below futures)
```

Preview:

```bash
python -m bushel_bidder estimate
```

Then `status` / `web` / `check` show and alert on estimates automatically
(rows tagged `(est)`). A **manual bid always overrides** an estimate.

> **Accuracy:** This is a "horseshoes and hand grenades" estimate. Real plant
> bids include grade discounts, protein/moisture scales, and intraday moves the
> basis can't capture. Use it to know *roughly* when you're in the money and
> worth a phone call — not as a firm offer. Validate against a real bid before
> you pull the trigger.

### The uncertainty band (±)

Because the estimate leans on a **delayed** quote, an **assumed basis**, and has
**no live plant API**, every estimate carries a band so you don't mistake noise
for signal:

```
estimated net  = (futures + basis) − freight   ±  estimate_uncert
```

- The band (`market.estimate_uncert`, default **$0.10/bu**) is shown two ways:
  **±$** and the equivalent **±%** vs breakeven.
- Dashboard and `status` show the **range** (e.g. *+2.4% to +6.6% vs breakeven*)
  and a flag:
  - **✓ confirmed even at low end** — the worst case still beats the threshold.
  - **⚠ within noise — confirm** — the midpoint clears but the low end doesn't.
- **Alerts** fire on the best estimate but the message includes the band and
  tells you to confirm with the plant.

---

## Alerts

### Thresholds

```bash
python -m bushel_bidder config-alerts
```

- **Threshold tiers %** — e.g. `5,10,15`. Alerts when a buyer's *net*
  price is that far **above breakeven**. Alerts once when you cross into a
  tier and again only if price climbs to the next tier (or drops and re-climbs).
- **Re-alert cooldown (hours)** — extra safety throttle.

### Delivery method

| Method | Sends where | Privacy |
|--------|-------------|---------|
| `desktop` *(default)* | Popup on this computer + `alerts.log` | **Fully on-device.** Nothing leaves. |
| `email` | Your SMTP server (Gmail app-password, etc.) | Alert text sent via your mail server |
| `sms` | Twilio text to your phone | Alert text sent via Twilio |

> **Privacy note:** `desktop` keeps everything on your machine. `email`/`sms`
> necessarily carry the alert text (which includes your breakeven margin) through
> a third party to reach you. That's your choice — both use *your own* credentials,
> and your farm data is never used for any cloud/AI processing.

Example alert: *"Blue Flint (ethanol): net price $4.71 is 12.0% above breakeven
($4.20). Cleared +10% threshold."*

All alerts are also written to **`alerts.log`** on disk.

---

## Scheduling (so you don't forget to check)

Run `check` on a timer:

**macOS / Linux — cron** (every day at 9am):
```bash
crontab -e
# add:
0 9 * * * cd /path/to/bushel-bidder && python -m bushel_bidder check
```

**Linux — systemd timer** (optional):
```ini
# ~/.config/systemd/user/bushel-bidder.timer
[Unit] Description=Bushel Bidder daily check
[Timer] OnCalendar=*-*-* 09:00:00
[Install] WantedBy=timers.target

# ~/.config/systemd/user/bushel-bidder.service
[Unit] Description=Bushel Bidder check
[Service] Type=oneshot
ExecStart=/usr/bin/python3 -m bushel_bidder /path/to/bushel-bidder check
```
```bash
systemctl --user daemon-reload
systemctl --user enable --now bushel-bidder.timer
```

The app also reminds you inside `status`/`check` when a bid is older than your
`bids_stale_hours` setting (default 24h).

---

## Files

| File | What it is |
|------|-----------|
| `bushel_bidder/` | Package with modular code |
| `config.json` | Your farm data + buyers + alert settings (private) |
| `bids.json` | Today's bids you enter |
| `alert_state.json` | Remembers which tiers already alerted (prevents spam) |
| `alerts.log` | On-device record of every alert sent |
| `market_cache.json` | Cached futures price (15 min TTL) |

---

## Project Structure

```
bushel-bidder/
├── bushel_bidder/
│   ├── __init__.py
│   ├── __main__.py          # Entry point
│   ├── models.py            # Typed dataclasses (Farm, Buyer, Config, etc.)
│   ├── storage.py           # JSON persistence with atomic writes
│   ├── market.py            # Futures price fetching (Yahoo, cached)
│   ├── compute.py           # Pure computation engine
│   ├── alerts.py            # Alert delivery (desktop/email/SMS)
│   ├── cli.py               # Modern CLI with colored output
│   └── web.py               # Local dashboard server
├── tests/
│   └── test_compute.py      # Unit tests for core logic
├── config.json              # Your config (generated)
├── bids.json                # Your bids (generated)
├── pyproject.toml           # Project metadata
└── README.md                # This file
```

---

## Testing

```bash
python -m pytest tests/ -v
```

---

## Design Principles

- **Privacy first** — Farm data never leaves your machine
- **Stdlib only** — Zero dependencies, runs anywhere Python runs
- **Clean architecture** — Separation of concerns: models, storage, compute, I/O
- **Type safe** — Full type hints, dataclasses with slots
- **Modern UX** — Clean 2020s design, responsive, accessible
- **No surprises** — Explicit manual entry, uncertainty bands, deduped alerts

---

## License

MIT — use freely, modify, share.