"""Modern web dashboard - clean 2020s design, localhost only."""

from __future__ import annotations
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from decimal import Decimal

from .models import Config, ComputeResult, Bid, BidSource
from .storage import (
    load_config, load_bids, save_bids,
    load_scrape_status,
)
from .market import refresh_all_bids, bid_status
from .compute import compute


# --- Farm-native warm CSS ---

DASH_CSS = """
*, *::before, *::after { box-sizing: border-box; }

:root {
  --bg: #faf6ef;
  --surface: #fffdf8;
  --surface-2: #f4eddd;
  --text: #2b261d;
  --text-muted: #7a705d;
  --text-dim: #a89e8a;
  --border: #e3dac6;
  --primary: #2f6b3a;
  --primary-soft: #e3efe4;
  --accent: #b45309;
  --accent-soft: #fdeed3;
  --danger: #b91c1c;
  --danger-soft: #fdeaea;
  --info: #475569;
  --info-soft: #e7ecf2;
  --shadow: 0 1px 3px rgba(60,50,30,.08), 0 4px 14px rgba(60,50,30,.06);
  --mono: ui-monospace, 'SF Mono', 'Cascadia Code', monospace;
  --sans: -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif;
  --radius: 10px;
  --radius-lg: 16px;
}

@media (prefers-color-scheme: dark) {
  :root {
    --bg: #141210;
    --surface: #1e1b16;
    --surface-2: #27231c;
    --text: #ede7da;
    --text-muted: #a89e8a;
    --text-dim: #6e6552;
    --border: #352f24;
    --primary: #6fbf7c;
    --primary-soft: #1d3322;
    --accent: #e8a04b;
    --accent-soft: #3c2a12;
    --danger: #ef6b6b;
    --danger-soft: #3d1717;
    --info: #9db2cc;
    --info-soft: #232b36;
    --shadow: 0 1px 3px rgba(0,0,0,.4), 0 4px 14px rgba(0,0,0,.3);
  }
}

html { font-size: 16px; }
body {
  margin: 0; background: var(--bg); color: var(--text);
  font-family: var(--sans); line-height: 1.5;
  -webkit-font-smoothing: antialiased;
}

/* --- Sticky top bar --- */
.topbar {
  position: sticky; top: 0; z-index: 10;
  display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
  padding: 12px 20px;
  background: var(--primary);
  color: #fff;
  box-shadow: var(--shadow);
}
.topbar .wordmark { font-size: 1.125rem; font-weight: 700; letter-spacing: -0.01em; }
.topbar .spacer { flex: 1; }
.chip {
  font-family: var(--mono); font-size: 0.75rem;
  background: rgba(255,255,255,.15); border-radius: 999px;
  padding: 5px 12px; white-space: nowrap;
}
.btn-refresh {
  padding: 8px 16px; min-height: 40px;
  background: var(--surface);
  color: var(--primary);
  border: 1px solid rgba(0,0,0,.12);
  border-radius: 8px;
  font-size: 0.8125rem; font-weight: 700; cursor: pointer;
  box-shadow: 0 1px 2px rgba(0,0,0,.15);
}
.btn-refresh:hover { filter: brightness(.97); }
.btn-refresh:active { transform: scale(0.98); }

/* --- Flash banner --- */
.flash {
  max-width: 1060px; margin: 20px auto -8px; padding: 0 20px;
}
.flash .inner {
  background: var(--accent-soft); border: 1px solid var(--accent);
  border-radius: var(--radius); padding: 12px 16px;
  font-size: 0.875rem;
}

/* --- Layout --- */
.wrap { max-width: 1060px; margin: 0 auto; padding: 28px 20px 96px; }

/* --- Stat strip --- */
.stats {
  display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px;
  margin-bottom: 32px;
}
.stat {
  background: var(--surface); border: 1px solid var(--border);
  border-radius: var(--radius-lg); box-shadow: var(--shadow);
  padding: 18px 20px;
}
.stat .label {
  font-size: 0.6875rem; font-weight: 600; text-transform: uppercase;
  letter-spacing: 0.08em; color: var(--text-muted); margin-bottom: 6px;
}
.stat .value {
  font-size: 1.625rem; font-weight: 700; letter-spacing: -0.02em;
  font-family: var(--mono); font-variant-numeric: tabular-nums;
}
.stat.hero-stat .value { font-size: 2.25rem; color: var(--primary); }
.stat .sub { font-size: 0.75rem; color: var(--text-dim); margin-top: 4px; font-family: var(--mono); }

/* --- Disclaimer --- */
.disc {
  background: var(--accent-soft); border: 1px solid var(--accent);
  border-radius: var(--radius); padding: 12px 16px;
  font-size: 0.8125rem; line-height: 1.6; margin-bottom: 28px;
}

/* --- Section heads --- */
.section-head {
  display: flex; align-items: baseline; justify-content: space-between;
  font-size: 0.75rem; font-weight: 700; text-transform: uppercase;
  letter-spacing: 0.08em; color: var(--text-muted); margin-bottom: 12px;
}

/* --- Status pills --- */
.pill {
  display: inline-block; font-size: 0.625rem; font-weight: 700;
  letter-spacing: 0.05em; text-transform: uppercase;
  padding: 3px 9px; border-radius: 999px; vertical-align: middle;
}
.pill.fresh { background: var(--primary-soft); color: var(--primary); }
.pill.stale { background: var(--accent-soft); color: var(--accent); }
.pill.manual-fallback, .pill.manual { background: var(--info-soft); color: var(--info); }
.pill.none { background: transparent; border: 1px dashed var(--border); color: var(--text-dim); }
.tag-est {
  font-size: 0.5625rem; font-weight: 700; letter-spacing: 0.05em;
  text-transform: uppercase; padding: 2px 6px; border-radius: 4px;
  background: var(--surface-2); color: var(--text-muted);
}

/* --- Buyer table (desktop) --- */
.buyer-table-wrap {
  background: var(--surface); border: 1px solid var(--border);
  border-radius: var(--radius-lg); box-shadow: var(--shadow);
  overflow-x: auto; margin-bottom: 36px;
}
table.buyer-table { width: 100%; border-collapse: collapse; font-size: 0.875rem; }
.buyer-table th {
  text-align: left; font-size: 0.6875rem; text-transform: uppercase;
  letter-spacing: 0.06em; color: var(--text-muted);
  padding: 14px 16px; border-bottom: 1px solid var(--border);
}
.buyer-table td { padding: 14px 16px; border-bottom: 1px solid var(--border); }
.buyer-table tr:last-child td { border-bottom: none; }
.buyer-table .num { font-family: var(--mono); font-variant-numeric: tabular-nums; white-space: nowrap; }
.buyer-table .buyer-cell { font-weight: 600; }
.buyer-table .net-pos { color: var(--primary); font-weight: 700; }
.buyer-table .net-neg { color: var(--danger); font-weight: 700; }
.tiers { display: flex; gap: 4px; flex-wrap: wrap; align-items: center; }
.tier {
  font-size: 0.6875rem; font-weight: 600; padding: 3px 8px;
  border-radius: 4px; background: var(--surface-2); color: var(--text-dim);
  font-family: var(--mono); border: 1px solid var(--border);
}
.tier.on {
  background: var(--primary); color: #fff;
  border-color: var(--primary); font-weight: 700;
}
.updated-cell { color: var(--text-dim); font-size: 0.75rem; font-family: var(--mono); white-space: nowrap; }
.updated-cell.stale { opacity: 0.55; }

/* --- Buyer cards (mobile) --- */
.buyer-cards { display: none; }
.bcard {
  background: var(--surface); border: 1px solid var(--border);
  border-radius: var(--radius-lg); box-shadow: var(--shadow);
  padding: 18px; margin-bottom: 12px;
}
.bcard-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 10px; }
.bcard-name { font-weight: 600; font-size: 0.9375rem; }
.bcard .net-price { font-size: 1.625rem; font-weight: 700; font-family: var(--mono); margin: 6px 0; }
.bcard .net-price.pos { color: var(--primary); }
.bcard .net-price.neg { color: var(--danger); }
.brow { display: flex; justify-content: space-between; font-size: 0.8125rem; padding: 3px 0; }
.brow .label { color: var(--text-muted); }
.brow .val { font-family: var(--mono); font-variant-numeric: tabular-nums; }

/* --- Bid form --- */
.form-card {
  background: var(--surface); border: 1px solid var(--border);
  border-radius: var(--radius-lg); box-shadow: var(--shadow);
  overflow: hidden; margin-bottom: 36px;
}
.form-row {
  display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
  padding: 14px 20px; border-bottom: 1px solid var(--border);
}
.form-row:last-of-type { border-bottom: none; }
.form-row .fname { flex: 1 1 180px; font-weight: 600; font-size: 0.875rem; }
.form-row input[type="number"] {
  width: 130px; padding: 11px 12px; min-height: 44px;
  border: 1px solid var(--border); border-radius: 8px;
  font-size: 1rem; font-family: var(--mono);
  background: var(--bg); color: var(--text);
}
.form-row input:focus { outline: none; border-color: var(--primary); box-shadow: 0 0 0 3px var(--primary-soft); }
.clear-label {
  display: inline-flex; align-items: center; gap: 6px;
  font-size: 0.75rem; color: var(--text-muted); cursor: pointer;
}
.clear-label input { accent-color: var(--danger); width: 16px; height: 16px; }
.form-actions { padding: 16px 20px 20px; }
.btn-save {
  padding: 12px 24px; min-height: 44px;
  background: var(--primary); color: #fff;
  border: none; border-radius: 8px;
  font-size: 0.875rem; font-weight: 700; cursor: pointer;
}
.btn-save:hover { filter: brightness(1.08); }
.form-hint { font-size: 0.75rem; color: var(--text-dim); margin-top: 8px; }

/* --- Footer --- */
.foot {
  color: var(--text-dim); font-size: 0.75rem;
  margin-top: 48px; text-align: center; line-height: 1.7;
}

/* --- Responsive --- */
@media (max-width: 900px) {
  .stats { grid-template-columns: repeat(2, 1fr); }
}
@media (max-width: 767px) {
  table.buyer-table { display: none; }
  .buyer-cards { display: block; }
}
@media (min-width: 768px) {
  .buyer-cards { display: none; }
}
@media (max-width: 480px) {
  .wrap { padding: 20px 14px 72px; }
  .stats { grid-template-columns: 1fr; gap: 10px; }
  .topbar { padding: 10px 14px; }
  .form-row { padding: 12px 14px; }
}
"""


# --- HTML Generation ---

def _money(d_: Decimal | None) -> str:
    if d_ is None:
        return "—"
    return f"${d_:,.2f}"


def _money_compact(d_: Decimal | None) -> str:
    """Compact money for tight KPI sub-lines: $950k, $1.2m."""
    if d_ is None:
        return "—"
    if abs(d_) >= 1_000_000:
        return f"${d_ / 1_000_000:.2g}m"
    if abs(d_) >= 1_000:
        return f"${d_ / 1_000:.0f}k"
    return f"${d_:,.0f}"


def _pct(d_: Decimal | None) -> str:
    if d_ is None:
        return "—"
    return f"{d_:.1f}%"


PILL_LABELS = {
    "fresh": "Fresh",
    "stale": "Stale",
    "manual-fallback": "Manual",
    "manual": "Manual",
    "none": "No bid",
}


def _pill(status: str) -> str:
    label = PILL_LABELS.get(status, status)
    return f'<span class="pill {status}">{label}</span>'


def _tier_chips(thresholds, cleared) -> str:
    return "".join(
        f'<span class="tier {"on" if t in cleared else ""}">+{t}%</span>'
        for t in thresholds
    )


def _buyer_data(row, config: Config, status: str) -> dict:
    """One source of truth per buyer for both table and card markup."""
    above = row.margin is not None and row.margin >= 0
    gross = _money(row.gross)
    if row.has_bid and row.uncert > 0:
        gross += f" ±{_money(row.uncert)}"
    return {
        "name": row.buyer.name,
        "estimated": row.estimated,
        "status": status,
        "pill": _pill(status),
        "gross": gross if row.has_bid else "—",
        "freight": "-" + _money(row.buyer.trucking),
        "net": _money(row.net),
        "net_cls": "pos" if above else "neg",
        "margin": f"{'+' if above else ''}{_pct(row.margin_pct)}",
        "tiers": _tier_chips(config.alerts.thresholds, row.cleared),
        "updated": (row.updated or "")[:16].replace("T", " "),
    }


def _build_table_rows(rows, config: Config, statuses: dict) -> str:
    trs = []
    for row in rows:
        b = _buyer_data(row, config, statuses.get(row.buyer.id, "none"))
        if not row.has_bid:
            trs.append(f"""
<tr>
  <td class="buyer-cell">{b['name']} <span class="tag-est">{'EST' if b['estimated'] else ''}</span> {b['pill']}</td>
  <td class="num muted">—</td><td class="num">-{_money(row.buyer.trucking)}</td>
  <td class="num">—</td><td class="num">—</td><td></td><td class="updated-cell"></td>
</tr>""")
            continue
        margin_cell = "—"
        if row.margin is not None:
            margin_cell = f'<span class="net-{b["net_cls"]}">{b["margin"]}</span>'
        trs.append(f"""
<tr>
  <td class="buyer-cell">{b['name']}{' <span class="tag-est">est</span>' if b['estimated'] else ''} {b['pill']}</td>
  <td class="num">{b['gross']}</td>
  <td class="num">{b['freight']}</td>
  <td class="num">{b['net']}</td>
  <td class="num">{margin_cell}</td>
  <td><div class="tiers">{b['tiers']}</div></td>
  <td class="updated-cell{' stale' if b['status'] == 'stale' else ''}">{b['updated']}</td>
</tr>""")
    return "".join(trs)


def _build_cards_html(rows, config: Config, statuses: dict) -> str:
    cards = []
    for row in rows:
        b = _buyer_data(row, config, statuses.get(row.buyer.id, "none"))
        est_tag = ' <span class="tag-est">est</span>' if b["estimated"] else ""
        if not row.has_bid:
            cards.append(f"""
<div class="bcard">
  <div class="bcard-head"><span class="bcard-name">{b['name']}{est_tag}</span>{b['pill']}</div>
  <div class="brow"><span class="label">Net</span><span class="val">No bid entered</span></div>
</div>""")
            continue
        cards.append(f"""
<div class="bcard">
  <div class="bcard-head"><span class="bcard-name">{b['name']}{est_tag}</span>{b['pill']}</div>
  <div class="net-price {b['net_cls']}">{b['net']}</div>
  <div class="brow"><span class="label">Gross bid</span><span class="val">{b['gross']}</span></div>
  <div class="brow"><span class="label">Freight</span><span class="val">{b['freight']}</span></div>
  <div class="brow"><span class="label">Margin vs breakeven</span><span class="val">{b['margin']}</span></div>
  <div class="brow"><span class="label">Updated</span><span class="val">{b['updated']}</span></div>
  <div class="tiers" style="margin-top:8px">{b['tiers']}</div>
</div>""")
    return "".join(cards)


def _build_form_rows(config: Config, bids: dict) -> str:
    rows = []
    for b in config.buyers:
        bid = bids.get(b.id)
        val = bid.gross if bid else ""
        src = ""
        rows.append(f"""
<div class="form-row">
  <span class="fname">{b.name} {src}</span>
  <input name="{b.id}" type="number" step="0.01" min="0" inputmode="decimal"
         placeholder="0.00" value="{val}" aria-label="{b.name} cash bid">
  <label class="clear-label"><input type="checkbox" name="{b.id}_clear" value="1"> Clear</label>
</div>""")
    return "".join(rows)


def _build_futures_line(result: ComputeResult, config: Config) -> str:
    if result.futures_price is None:
        return ""
    stale = " · cached" if result.futures_stale else ""
    uncert = config.market.estimate_uncert
    return (f"{result.futures_symbol} {_money(result.futures_price)}/bu "
            f"&plusmn;{_money(uncert)}{stale}")


def _build_disc(config: Config, result: ComputeResult) -> str:
    if not any(r.estimated for r in result.rows):
        return ""
    return f"""<div class="disc">
<strong>Estimates are approximate.</strong> Built from public delayed futures + your basis,
with a &plusmn;{_money(config.market.estimate_uncert)}/bu band for quote delay, basis drift, and no live plant API.
Confirm with the plant before selling.
</div>"""


def render_dashboard(config: Config, bids: dict, statuses: dict | None = None,
                     flash: str | None = None) -> str:
    statuses = statuses or {}
    # Derive per-buyer status strings (fresh/stale/manual-fallback/none) from
    # ScrapeStatus objects via market.bid_status(). Accepts either already-
    # derived strings or raw ScrapeStatus values.
    now = datetime.now()
    status_strs = {
        buyer.id: bid_status(bids.get(buyer.id), statuses.get(buyer.id),
                             config.bids_stale_hours, now)
        if not isinstance(statuses.get(buyer.id), str)
        else statuses[buyer.id]
        for buyer in config.buyers
    }
    statuses = status_strs
    result = compute(config, bids)
    breakeven = result.breakeven
    be_display = _money(breakeven) if breakeven else "not set"

    fut_line = _build_futures_line(result, config)
    disc = _build_disc(config, result)
    table_rows = _build_table_rows(result.rows, config, statuses)
    cards_html = _build_cards_html(result.rows, config, statuses)
    form_rows = _build_form_rows(config, bids)

    best_net = None
    nets = [r.net for r in result.rows if r.net is not None]
    if nets:
        best_net = max(nets)

    bushels = result.bushels
    cost = result.farm.cost

    flash_html = f'<div class="flash"><div class="inner">{flash}</div></div>' if flash else ""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bushel Bidder — {config.farm.name}</title>
<style>{DASH_CSS}</style>
</head>
<body>
<nav class="topbar">
  <span class="wordmark">🌾 {config.farm.name or "Bushel Bidder"}</span>
  <span class="spacer"></span>
  {f'<span class="chip">{fut_line}</span>' if fut_line else ''}
  <form method="post" action="/scrape" style="display:inline;margin:0">
    <button type="submit" class="btn-refresh">⟳ Refresh bids</button>
  </form>
</nav>
{flash_html}
<div class="wrap">
  <div class="stats">
    <div class="stat hero-stat">
      <div class="label">Breakeven price</div>
      <div class="value">{be_display}<span style="font-size:1rem;color:var(--text-muted)">/bu</span></div>
      <div class="sub">{_money_compact(cost)} total cost</div>
    </div>
    <div class="stat">
      <div class="label">Projected crop</div>
      <div class="value">{bushels:,.0f}</div>
      <div class="sub">bu &middot; {config.farm.acres:,.0f} ac &times; {config.farm.yield_per_acre:.0f}</div>
    </div>
    <div class="stat">
      <div class="label">Best net bid</div>
      <div class="value">{_money(best_net)}</div>
      <div class="sub">after trucking</div>
    </div>
    <div class="stat">
      <div class="label">Alert tiers</div>
      <div style="margin-top:10px"><div class="tiers">{_tier_chips(config.alerts.thresholds, ())}</div></div>
      <div class="sub" style="margin-top:10px">{config.alerts.method} alerts</div>
    </div>
  </div>
  {disc}
  <div class="section-head"><span>Buyers</span><span>Refresh to update scraped prices</span></div>
  <div class="buyer-table-wrap">
    <table class="buyer-table">
      <thead><tr>
        <th>Buyer / status</th><th>Gross</th><th>Freight</th><th>Net</th>
        <th>Margin</th><th>Tiers cleared</th><th>Updated</th>
      </tr></thead>
      <tbody>{table_rows}</tbody>
    </table>
  </div>
  <div class="buyer-cards">{cards_html}</div>
  <div class="section-head"><span>Your bids</span></div>
  <div class="form-card">
    <form method="post" action="/bids">
      {form_rows}
      <div class="form-actions">
        <button type="submit" class="btn-save">Save bids</button>
        <div class="form-hint">Manual entries overwrite scraped ones until the next successful refresh.</div>
      </div>
    </form>
  </div>
  <div class="foot">Local &middot; Private &middot; Alerts: {config.alerts.method} &middot; Farm data never leaves this machine</div>
</div>
</body>
</html>"""
    return html


# --- Form logic (pure, testable) ---

def apply_bid_form(config: Config, bids: dict, form: dict) -> dict[str, Bid]:
    """Apply posted form values to the bids dict. Pure: returns new dict."""
    from .storage import upsert_bid

    out = dict(bids)
    for buyer in config.buyers:
        clear = form.get(f"{buyer.id}_clear")
        if clear and clear[0] in ("1", "on", "true"):
            out.pop(buyer.id, None)
            continue
        if buyer.id not in form:
            continue
        val = form[buyer.id][0].strip()
        if not val:
            continue
        try:
            float(val)
        except ValueError:
            continue
        out[buyer.id] = upsert_bid(out, buyer.id, val, source=BidSource.MANUAL)
    return out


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

        html = render_dashboard(self._config(), load_bids(),
                                load_scrape_status(), self.server.last_flash)
        self.server.last_flash = None
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html.encode())

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", 0))
        body = urllib.parse.parse_qs(self.rfile.read(length).decode())

        if self.path.startswith("/scrape"):
            config = self._config()
            outcomes = refresh_all_bids(config)
            ok = [o for o in outcomes if o.gross is not None]
            blocked = [o for o in outcomes if o.blocked]
            parts = []
            if ok:
                parts.append(f"{len(ok)} of {len(outcomes)} buyers refreshed")
            else:
                parts.append("no buyers refreshed")
            notes = [f"{o.buyer_id}: {o.error}" for o in outcomes if o.gross is None and o.error]
            if notes:
                parts.append("; ".join(notes))
            self.server.last_flash = " ⟷ ".join(parts) if parts else ""
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()
            return

        if not self.path.startswith("/bids"):
            self.send_response(404)
            self.end_headers()
            return

        save_bids(apply_bid_form(self._config(), load_bids(), body))
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def log_message(self, *args) -> None:
        pass


# --- Server ---

def run_server(port: int = 8770) -> None:
    """Run the dashboard server."""
    httpd = ThreadingHTTPServer(("127.0.0.1", port), DashboardHandler)
    httpd.last_flash = None
    print(f"Bushel Bidder dashboard running at http://localhost:{port}")
    print("Open that link in your browser. Press Ctrl+C to stop. (Localhost only.)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
