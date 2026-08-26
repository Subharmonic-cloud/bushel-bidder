"""Modern web dashboard - clean 2020s design, localhost only."""

from __future__ import annotations
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from decimal import Decimal

from .models import Config, ComputeResult
from .storage import load_config, load_bids
from .compute import compute


# --- Clean 2020s CSS ---

DASH_CSS = """
/* Bushel Bidder - Clean Modern Dashboard */
*, *::before, *::after { box-sizing: border-box; }

:root {
  --bg: #fafafa;
  --surface: #ffffff;
  --text: #171717;
  --text-muted: #737373;
  --text-dim: #a3a3a3;
  --border: #e5e5e5;
  --border-subtle: #f0f0f0;
  --accent: #16a34a;
  --accent-soft: #dcfce7;
  --danger: #dc2626;
  --danger-soft: #fef2f2;
  --amber: #d97706;
  --amber-soft: #fffbeb;
  --mono: 'SF Mono', 'Cascadia Code', 'Fira Code', 'JetBrains Mono', ui-monospace, monospace;
  --sans: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif;
  --radius: 8px;
  --radius-lg: 12px;
}

@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0a0a0a;
    --surface: #171717;
    --text: #ededed;
    --text-muted: #a3a3a3;
    --text-dim: #525252;
    --border: #262626;
    --border-subtle: #1f1f1f;
    --accent: #22c55e;
    --accent-soft: #14532d;
    --danger: #ef4444;
    --danger-soft: #450a0a;
    --amber: #f59e0b;
    --amber-soft: #451a03;
  }
}

html { font-size: 16px; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--sans);
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

/* --- Layout --- */
.wrap {
  max-width: 860px;
  margin: 0 auto;
  padding: 48px 24px 96px;
}

/* --- Header --- */
header {
  margin-bottom: 40px;
}
header h1 {
  margin: 0;
  font-size: 1.5rem;
  font-weight: 600;
  letter-spacing: -0.025em;
  color: var(--text);
}
header .sub {
  color: var(--text-muted);
  font-size: 0.8125rem;
  margin-top: 4px;
  font-family: var(--mono);
}

/* --- Disclaimer --- */
.disc {
  background: var(--amber-soft);
  border: 1px solid var(--amber);
  border-radius: var(--radius);
  padding: 12px 16px;
  font-size: 0.8125rem;
  line-height: 1.6;
  color: var(--text);
  margin-bottom: 32px;
}
.disc strong { font-weight: 600; }

/* --- Hero / Breakeven --- */
.hero {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 32px;
  margin-bottom: 32px;
}
.hero-label {
  font-size: 0.6875rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--text-muted);
  margin-bottom: 8px;
}
.hero-value {
  font-size: 3.5rem;
  font-weight: 700;
  line-height: 1;
  letter-spacing: -0.03em;
  font-variant-numeric: tabular-nums;
}
.hero-value .unit {
  font-size: 1.25rem;
  font-weight: 500;
  color: var(--text-muted);
  margin-left: 2px;
}
.hero-meta {
  margin-top: 16px;
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
  font-size: 0.8125rem;
  color: var(--text-muted);
  font-family: var(--mono);
}
.hero-meta span {
  display: flex;
  align-items: center;
  gap: 6px;
}
.hero-meta .dot {
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: var(--text-dim);
}

/* --- Section Headers --- */
.section-head {
  font-size: 0.75rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--text-muted);
  margin-bottom: 12px;
}

/* --- Buyer Cards --- */
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 1px;
  background: var(--border);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  overflow: hidden;
  margin-bottom: 32px;
}
.card {
  background: var(--surface);
  padding: 24px;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.buyer-name {
  font-size: 0.9375rem;
  font-weight: 600;
  color: var(--text);
}
.tag {
  font-size: 0.625rem;
  font-weight: 700;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  padding: 3px 8px;
  border-radius: 4px;
  background: var(--border-subtle);
  color: var(--text-muted);
}

/* --- Data Rows --- */
.data-rows {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 16px;
}
.data-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  font-size: 0.8125rem;
}
.data-row .label {
  color: var(--text-muted);
}
.data-row .value {
  font-family: var(--mono);
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}
.data-row .value.muted {
  color: var(--text-dim);
  font-weight: 400;
}

/* --- Net Price --- */
.net-price {
  font-size: 1.75rem;
  font-weight: 700;
  font-family: var(--mono);
  letter-spacing: -0.02em;
  font-variant-numeric: tabular-nums;
  margin: 16px 0 12px;
}
.net-price.above { color: var(--accent); }
.net-price.below { color: var(--danger); }

/* --- Margin Badge --- */
.margin-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 0.8125rem;
  font-weight: 600;
  font-family: var(--mono);
  font-variant-numeric: tabular-nums;
}
.margin-badge.above {
  background: var(--accent-soft);
  color: var(--accent);
}
.margin-badge.below {
  background: var(--danger-soft);
  color: var(--danger);
}

/* --- Range (uncertainty) --- */
.range {
  font-size: 0.75rem;
  color: var(--text-dim);
  font-family: var(--mono);
  margin-top: 8px;
  font-variant-numeric: tabular-nums;
}

/* --- Confidence --- */
.conf {
  margin-top: 8px;
  font-size: 0.75rem;
  font-weight: 500;
}
.conf.ok { color: var(--accent); }
.conf.warn { color: var(--amber); }

/* --- Tier Chips --- */
.tiers {
  margin-top: 12px;
  display: flex;
  gap: 6px;
}
.tier {
  font-size: 0.6875rem;
  font-weight: 600;
  padding: 4px 10px;
  border-radius: 4px;
  background: var(--border-subtle);
  color: var(--text-dim);
  font-family: var(--mono);
}
.tier.on {
  background: var(--accent);
  color: #fff;
}

/* --- No Bid --- */
.no-bid {
  color: var(--text-dim);
  font-size: 0.875rem;
  font-style: italic;
}

/* --- Bid Form --- */
.form-section {
  margin-bottom: 32px;
}
.form-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 24px;
}
.form-card h2 {
  margin: 0 0 20px;
  font-size: 0.9375rem;
  font-weight: 600;
}
.form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 16px;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.field label {
  font-size: 0.75rem;
  font-weight: 500;
  color: var(--text-muted);
}
.field .mode {
  font-weight: 400;
  color: var(--text-dim);
}
.field input {
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 0.9375rem;
  font-family: var(--mono);
  background: var(--bg);
  color: var(--text);
  transition: border-color 0.15s;
}
.field input:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.field input::placeholder { color: var(--text-dim); }
.btn {
  grid-column: 1 / -1;
  justify-self: start;
  padding: 10px 20px;
  background: var(--text);
  color: var(--bg);
  border: none;
  border-radius: 6px;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
  transition: opacity 0.15s;
  margin-top: 4px;
}
.btn:hover { opacity: 0.85; }
.btn:active { transform: scale(0.98); }

/* --- Footer --- */
.foot {
  color: var(--text-dim);
  font-size: 0.75rem;
  margin-top: 48px;
  text-align: center;
}

/* --- Responsive --- */
@media (max-width: 640px) {
  .wrap { padding: 32px 16px 64px; }
  .hero { padding: 24px; }
  .hero-value { font-size: 2.5rem; }
  .card { padding: 20px; }
  .form-card { padding: 20px; }
  .grid { gap: 1px; }
}
"""


# --- HTML Generation ---

def _money(d: Decimal | None) -> str:
    if d is None:
        return "—"
    return f"${d:,.2f}"


def _pct(d: Decimal | None) -> str:
    if d is None:
        return "—"
    return f"{d:.1f}%"


def _build_cards(result: ComputeResult, config: Config) -> str:
    cards = []
    breakeven = result.breakeven
    
    for row in result.rows:
        name = row.buyer.name
        est = " <span class='tag'>EST</span>" if row.estimated else ""

        if not row.has_bid or breakeven is None:
            cards.append(f"""
<div class="card">
  <div class="card-header">
    <span class="buyer-name">{name}</span>
  </div>
  <div class="no-bid">No bid entered</div>
</div>""")
            continue

        u = row.uncert
        above = row.margin is not None and row.margin >= 0

        # Bid display
        gross = _money(row.gross)
        if u > 0:
            gross += f' <span class="value muted">±{_money(u)}</span>'

        # Net display
        net = _money(row.net)
        if u > 0:
            net += f' <span class="value muted">±{_money(u)}</span>'
        net_cls = "above" if above else "below"

        # Margin badge
        margin_pct = row.margin_pct or Decimal("0")
        margin_sign = "+" if above else ""
        badge_cls = "above" if above else "below"

        # Range
        range_html = ""
        if u > 0 and row.pct_low is not None and row.pct_high is not None:
            range_html = f'<div class="range">{_pct(row.pct_low)} to {_pct(row.pct_high)} vs breakeven</div>'

        # Confidence
        conf_html = ""
        if u > 0:
            if row.confirmed:
                conf_html = '<div class="conf ok">Confirmed even at low end</div>'
            else:
                conf_html = '<div class="conf warn">Within noise — confirm with plant</div>'

        # Tiers
        tiers = "".join(
            f'<span class="tier {"on" if t in row.cleared else ""}">+{t}%</span>'
            for t in config.alerts.thresholds
        )

        cards.append(f"""
<div class="card">
  <div class="card-header">
    <span class="buyer-name">{name}{est}</span>
    <span class="margin-badge {badge_cls}">{margin_sign}{_pct(margin_pct)}</span>
  </div>
  <div class="net-price {net_cls}">{net}</div>
  <div class="data-rows">
    <div class="data-row">
      <span class="label">Gross bid</span>
      <span class="value">{gross}</span>
    </div>
    <div class="data-row">
      <span class="label">Freight</span>
      <span class="value muted">-{_money(row.buyer.trucking)}</span>
    </div>
  </div>
  {range_html}
  {conf_html}
  <div class="tiers">{tiers}</div>
</div>""")
    
    return "".join(cards)


def _build_bid_form(config: Config, bids: dict) -> str:
    bid_vals = {b.id: (bids.get(b.id).gross if bids.get(b.id) else "") for b in config.buyers}
    
    fields = []
    for b in config.buyers:
        mode = "est" if b.method == "estimate" else "manual"
        val = bid_vals.get(b.id, "")
        fields.append(f"""
<div class="field">
  <label>{b.name} <span class="mode">{mode}</span></label>
  <input name="{b.id}" type="number" step="0.01" min="0" placeholder="0.00" value="{val}">
</div>""")
    
    return "".join(fields)


def _build_futures_line(result: ComputeResult, config: Config) -> str:
    if result.futures_price is None:
        return ""
    
    uncert = config.market.estimate_uncert
    stale = " (cached)" if result.futures_stale else ""
    return (f"Futures {result.futures_symbol}: "
            f"{_money(result.futures_price)}/bu{stale} "
            f"&plusmn;{_money(uncert)}")


def _build_disc(config: Config, result: ComputeResult) -> str:
    any_est = any(r.estimated for r in result.rows)
    if not any_est:
        return ""
    
    uncert = config.market.estimate_uncert
    return f"""<div class="disc">
<strong>Estimates are approximate.</strong> Built from public delayed futures + your basis, 
with a &plusmn;{_money(uncert)}/bu band for quote delay, basis drift, and no live plant API. 
Confirm with the plant before selling.
</div>"""


def render_dashboard(config: Config, bids: dict) -> str:
    result = compute(config, bids)
    breakeven = result.breakeven
    be_display = _money(breakeven) if breakeven else "not set"
    
    fut_line = _build_futures_line(result, config)
    disc = _build_disc(config, result)
    cards = _build_cards(result, config)
    form = _build_bid_form(config, bids)
    
    bushels = result.bushels
    cost = result.farm.cost
    acres = result.farm.acres
    yld = result.farm.yield_per_acre
    thresh = ", ".join(f"+{t}%" for t in config.alerts.thresholds)
    
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bushel Bidder</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>{DASH_CSS}</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>Bushel Bidder</h1>
    <div class="sub">{fut_line}</div>
  </header>
  {disc}
  <div class="hero">
    <div class="hero-label">Breakeven price</div>
    <div class="hero-value">{be_display}<span class="unit">/bu</span></div>
    <div class="hero-meta">
      <span>{acres:,.0f} ac &times; {yld:.0f} bu/ac</span>
      <span><span class="dot"></span></span>
      <span>{bushels:,.0f} bu projected</span>
      <span><span class="dot"></span></span>
      <span>Cost {_money(cost)}</span>
      <span><span class="dot"></span></span>
      <span>Tiers {thresh}</span>
    </div>
  </div>
  <div class="section-head">Buyers</div>
  <div class="grid">{cards}</div>
  <div class="form-section">
    <div class="section-head">Update bids</div>
    <div class="form-card">
      <form method="post" action="/bids" class="form-grid">
        {form}
        <button type="submit" class="btn">Save bids</button>
      </form>
    </div>
  </div>
  <div class="foot">Local &middot; Private &middot; Alerts: {config.alerts.method} &middot; Farm data never leaves this machine</div>
</div>
</body>
</html>"""
    return html


# --- HTTP Handler ---

class DashboardHandler(BaseHTTPRequestHandler):
    def _config(self) -> Config:
        return load_config()

    def do_GET(self) -> None:
        if self.path.startswith("/bids"):
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()
            return

        html = render_dashboard(self._config(), load_bids())
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html.encode())

    def do_POST(self) -> None:
        if not self.path.startswith("/bids"):
            self.send_response(404)
            self.end_headers()
            return

        length = int(self.headers.get("Content-Length", 0))
        body = urllib.parse.parse_qs(self.rfile.read(length).decode())
        
        config = self._config()
        bids = load_bids()
        
        for buyer in config.buyers:
            if buyer.id in body:
                val = body[buyer.id][0].strip()
                if val:
                    try:
                        from .storage import upsert_bid
                        bids[buyer.id] = upsert_bid(bids, buyer.id, float(val))
                    except ValueError:
                        pass
        
        from .storage import save_bids
        save_bids(bids)
        
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def log_message(self, *args) -> None:
        pass


# --- Server ---

def run_server(port: int = 8770) -> None:
    """Run the dashboard server."""
    httpd = ThreadingHTTPServer(("127.0.0.1", port), DashboardHandler)
    print(f"Bushel Bidder dashboard running at http://localhost:{port}")
    print("Open that link in your browser. Press Ctrl+C to stop. (Localhost only.)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")