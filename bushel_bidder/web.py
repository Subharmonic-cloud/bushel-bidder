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

/* --- Info buttons + tooltips --- */
.info-btn {
  display: inline-flex; align-items: center; justify-content: center;
  width: 22px; height: 22px; border-radius: 50%;
  border: 1px solid var(--border); background: var(--surface-2);
  color: var(--text-muted); font-size: 0.75rem; font-weight: 700;
  cursor: pointer; flex-shrink: 0;
}
.info-btn:hover { border-color: var(--primary); color: var(--primary); }
.tooltip { position: relative; display: inline-flex; }
.tooltip .tip {
  display: none; position: absolute; left: 50%; bottom: calc(100% + 8px);
  transform: translateX(-50%); width: 260px; padding: 10px 12px;
  background: var(--text); color: var(--surface); font-size: 0.75rem;
  line-height: 1.45; border-radius: 8px; box-shadow: var(--shadow);
  z-index: 20; text-transform: none; letter-spacing: 0; font-weight: 400;
}
.tooltip:hover .tip, .tooltip:focus-within .tip { display: block; }
.tooltip .tip::after {
  content: ""; position: absolute; top: 100%; left: 50%; transform: translateX(-50%);
  border: 6px solid transparent; border-top-color: var(--text);
}

/* --- Farm grid --- */
.farm-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 0; }
@media (max-width: 600px) { .farm-grid { grid-template-columns: 1fr; } }
.farm-grid .form-row { flex-direction: column; align-items: stretch; }
.farm-grid .form-row .fname { flex: none; }

/* --- Guide modal --- */
.guide-backdrop {
  display: none; position: fixed; inset: 0; background: rgba(0,0,0,.45);
  z-index: 100; align-items: center; justify-content: center; padding: 20px;
}
.guide-backdrop:target { display: flex; }
.guide-card {
  background: var(--surface); border-radius: var(--radius-lg);
  max-width: 640px; width: 100%; max-height: 85vh; overflow-y: auto;
  padding: 28px; box-shadow: 0 12px 40px rgba(0,0,0,.2);
}
.guide-card h2 { margin: 0 0 8px; font-size: 1.25rem; }
.guide-card h3 { margin: 20px 0 6px; font-size: 0.875rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--primary); }
.guide-card p, .guide-card li { font-size: 0.875rem; color: var(--text-muted); line-height: 1.6; }
.guide-card ol, .guide-card ul { padding-left: 20px; }
.guide-close {
  float: right; width: 32px; height: 32px; border-radius: 50%;
  border: 1px solid var(--border); background: var(--surface-2);
  font-size: 1.1rem; cursor: pointer; line-height: 1;
}

/* --- Flash --- */
.flash { background: var(--primary-soft); border-bottom: 1px solid var(--border); padding: 12px 20px; text-align: center; font-size: 0.875rem; color: var(--primary); }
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
        f'<a href="#alerts" class="tier {"on" if t in cleared else ""}" style="text-decoration:none;cursor:pointer" title="Click to edit thresholds">+{t}%</a>'
        for t in thresholds
    )


def _buyer_data(row, config: Config, status: str) -> dict:
    """One source of truth per buyer for both table and card markup."""
    above = row.margin is not None and row.margin >= 0
    gross = _money(row.gross)
    if row.has_bid and row.uncert > 0:
        gross += f" ±{_money(row.uncert)}"
    # freight with mileage tooltip
    from decimal import Decimal as _D
    if row.buyer.miles > 0:
        eff = (row.buyer.miles * config.farm.freight_per_mile / _D("1000")).quantize(_D("0.01"))
        freight_disp = f"-{_money(eff)} <span class=\"tooltip\"><button type=\"button\" class=\"info-btn\" style=\"width:16px;height:16px;font-size:0.6rem\" aria-label=\"Freight info\">ⓘ</button><span class=\"tip\">{row.buyer.miles}mi × ${config.farm.freight_per_mile}/mi ÷ 1000 = { _money(eff) }/bu</span></span>"
    else:
        freight_disp = "-" + _money(row.buyer.trucking)
    return {
        "name": row.buyer.name,
        "estimated": row.estimated,
        "status": status,
        "pill": _pill(status),
        "gross": gross if row.has_bid else "—",
        "freight": freight_disp,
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
        eff = (b.miles * config.farm.freight_per_mile / __import__('decimal').Decimal("1000")).quantize(__import__('decimal').Decimal("0.01")) if b.miles > 0 else b.trucking
        tip = f"Trucking ${eff}/bu &middot; basis ${b.basis}/bu ({b.miles}mi × ${config.farm.freight_per_mile}/mi)"
        rows.append(f"""
<div class="form-row">
  <span class="fname">{b.name} <span class="tooltip"><button type="button" class="info-btn" aria-label="Info">ⓘ</button><span class="tip">{tip}. Enter the cash bid you were quoted. Leave blank if no bid.</span></span></span>
  <input name="{b.id}" type="number" step="0.01" min="0" inputmode="decimal"
         placeholder="0.00" value="{val}" aria-label="{b.name} cash bid">
  <input name="{b.id}_miles" type="number" step="1" min="0" placeholder="mi" value="{b.miles if b.miles else ''}" style="width:80px" aria-label="{b.name} miles">
  <label class="clear-label"><input type="checkbox" name="{b.id}_clear" value="1"> Clear</label>
</div>""")
    return "".join(rows)


def _build_farm_rows(config: Config) -> str:
    f = config.farm
    return f"""
<div class="farm-grid">
  <div class="form-row"><span class="fname">Farm name</span>
    <input name="farm_name" type="text" value="{f.name}" placeholder="My Farm" style="width:100%">
  </div>
  <div class="form-row"><span class="fname">Acres</span>
    <input name="farm_acres" type="number" step="1" min="0" value="{f.acres}" placeholder="1200">
  </div>
  <div class="form-row"><span class="fname">Yield (bu/ac)</span>
    <input name="farm_yield" type="number" step="1" min="0" value="{f.yield_per_acre}" placeholder="165">
  </div>
  <div class="form-row"><span class="fname">Total cost ($)</span>
    <input name="farm_cost" type="number" step="1000" min="0" value="{f.cost}" placeholder="950000">
  </div>
  <div class="form-row"><span class="fname">On-farm storage (bu)</span>
    <input name="farm_storage" type="number" step="1000" min="0" value="{f.storage}" placeholder="200000">
  </div>
  <div class="form-row"><span class="fname">Fuel freight $/mile <span class="tooltip"><button type="button" class="info-btn" aria-label="Freight info">ⓘ</button><span class="tip">Trucking $/bu = miles × $/mile ÷ 1000 bu/load. Default $2.05.</span></span></span>
    <input name="farm_freight" type="number" step="0.01" min="0" value="{f.freight_per_mile}" placeholder="2.05">
  </div>
</div>"""


def _build_alert_rows(config: Config) -> str:
    a = config.alerts
    thresh = ",".join(str(t) for t in a.thresholds)
    # hide passwords/tokens in UI
    def _masked(v: str) -> str:
        return "••••" if v else ""
    return f"""
<div class="farm-grid">
  <div class="form-row"><span class="fname">Thresholds % (comma)</span>
    <input name="alert_thresholds" type="text" value="{thresh}" placeholder="5,10,15">
  </div>
  <div class="form-row"><span class="fname">Method</span>
    <select name="alert_method" style="width:100%;padding:11px;border:1px solid var(--border);border-radius:8px;background:var(--surface);color:var(--text)">
      <option value="desktop" {"selected" if a.method=="desktop" else ""}>Desktop</option>
      <option value="email" {"selected" if a.method=="email" else ""}>Email</option>
      <option value="sms" {"selected" if a.method=="sms" else ""}>SMS</option>
    </select>
  </div>
  <div class="form-row"><span class="fname">Cooldown hrs</span>
    <input name="alert_cooldown" type="number" min="1" value="{a.cooldown_hours}">
  </div>
</div>
<div style="margin-top:12px;padding:0 20px;font-size:0.75rem;font-weight:700;color:var(--text-muted);text-transform:uppercase;letter-spacing:0.06em">Email (if method=email)</div>
<div class="farm-grid">
  <div class="form-row"><span class="fname">SMTP host</span><input name="email_host" type="text" value="{a.email.smtp_host}" placeholder="smtp.gmail.com"></div>
  <div class="form-row"><span class="fname">SMTP port</span><input name="email_port" type="number" value="{a.email.smtp_port}"></div>
  <div class="form-row"><span class="fname">Username</span><input name="email_user" type="text" value="{a.email.username}" placeholder="you@gmail.com"></div>
  <div class="form-row"><span class="fname">Password/app-pw</span><input name="email_pass" type="password" value="" placeholder="{_masked(a.email.password)}"></div>
  <div class="form-row"><span class="fname">From</span><input name="email_from" type="text" value="{a.email.from_addr}" placeholder="you@gmail.com"></div>
  <div class="form-row"><span class="fname">To</span><input name="email_to" type="text" value="{a.email.to_addr}" placeholder="you@farm.com"></div>
</div>
<div style="margin-top:12px;padding:0 20px;font-size:0.75rem;font-weight:700;color:var(--text-muted);text-transform:uppercase;letter-spacing:0.06em">SMS via Twilio (if method=sms)</div>
<div class="farm-grid">
  <div class="form-row"><span class="fname">Account SID</span><input name="sms_sid" type="text" value="{a.sms.account_sid}" placeholder="AC..."></div>
  <div class="form-row"><span class="fname">Auth token</span><input name="sms_token" type="password" value="" placeholder="{_masked(a.sms.auth_token)}"></div>
  <div class="form-row"><span class="fname">From #</span><input name="sms_from" type="text" value="{a.sms.from_num}" placeholder="+1..."></div>
  <div class="form-row"><span class="fname">To #</span><input name="sms_to" type="text" value="{a.sms.to_num}" placeholder="+1..."></div>
</div>"""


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
    farm_rows = _build_farm_rows(config)
    alert_rows = _build_alert_rows(config)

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
  <a href="#guide" style="display:inline-flex;align-items:center;justify-content:center;width:36px;height:36px;border-radius:50%;background:rgba(255,255,255,.15);color:#fff;text-decoration:none;font-weight:700" title="User guide">?</a>
  <form method="post" action="/scrape" style="display:inline;margin:0">
    <button type="submit" class="btn-refresh">⟳ Refresh bids</button>
  </form>
</nav>
{flash_html}
<div class="wrap">
  <div class="stats">
    <div class="stat hero-stat">
      <div class="label">Breakeven price <span class="tooltip"><button type="button" class="info-btn" aria-label="Breakeven info">ⓘ</button><span class="tip">Total cost ÷ projected bushels. Drop decimal: shown as $/bu to 2 decimals; bushels shown as integer (no decimals).</span></span></div>
      <div class="value">{be_display}<span style="font-size:1rem;color:var(--text-muted)">/bu</span></div>
      <div class="sub">{_money_compact(cost)} total cost</div>
    </div>
    <div class="stat">
      <div class="label">Projected crop <span class="tooltip"><button type="button" class="info-btn" aria-label="Crop info">ⓘ</button><span class="tip">Bushels = acres × yield. Displayed as integer (drop decimal = true). # behind price is miles for freight calc.</span></span></div>
      <div class="value">{bushels:,.0f}</div>
      <div class="sub">bu &middot; {config.farm.acres:,.0f} ac &times; {config.farm.yield_per_acre:.0f}</div>
    </div>
    <div class="stat">
      <div class="label">Best net bid <span class="tooltip"><button type="button" class="info-btn" aria-label="Net info">ⓘ</button><span class="tip">Net = gross − freight. Freight = miles × ${config.farm.freight_per_mile}/mi ÷ 1000 bu/load.</span></span></div>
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
  <div class="section-head"><span>Buyers</span><span class="tooltip"><button type="button" class="info-btn" aria-label="Buyers info">ⓘ</button><span class="tip">Net = cash bid minus trucking. Margin compares net to your breakeven. Tiers show which profit targets you clear.</span></span><span>Refresh to update scraped prices</span></div>
  <div class="buyer-table-wrap">
    <table class="buyer-table">
      <thead><tr>
        <th>Buyer / status <span class="tooltip"><button type="button" class="info-btn" style="width:16px;height:16px;font-size:0.6rem" aria-label="Buyer info">ⓘ</button><span class="tip">Buyer name + status pill. Fresh=scraped today.</span></span></th>
        <th>Gross <span class="tooltip"><button type="button" class="info-btn" style="width:16px;height:16px;font-size:0.6rem">ⓘ</button><span class="tip">Cash bid at plant, $/bu</span></span></th>
        <th>Freight <span class="tooltip"><button type="button" class="info-btn" style="width:16px;height:16px;font-size:0.6rem">ⓘ</button><span class="tip">Trucking cost: miles × $/mi ÷ 1000. Click mileage to edit.</span></span></th>
        <th>Net <span class="tooltip"><button type="button" class="info-btn" style="width:16px;height:16px;font-size:0.6rem">ⓘ</button><span class="tip">Gross − freight. Hover freight for miles breakdown.</span></span></th>
        <th>Margin <span class="tooltip"><button type="button" class="info-btn" style="width:16px;height:16px;font-size:0.6rem">ⓘ</button><span class="tip">(Net − breakeven) ÷ breakeven</span></span></th>
        <th>Tiers cleared <span class="tooltip"><button type="button" class="info-btn" style="width:16px;height:16px;font-size:0.6rem">ⓘ</button><span class="tip">Click tier to edit thresholds</span></span></th>
        <th>Updated <span class="tooltip"><button type="button" class="info-btn" style="width:16px;height:16px;font-size:0.6rem">ⓘ</button><span class="tip">Last bid update time</span></span></th>
      </tr></thead>
      <tbody>{table_rows}</tbody>
    </table>
  </div>
  <div class="buyer-cards">{cards_html}</div>
  <div class="section-head"><span>Your farm</span> <span class="tooltip"><button type="button" class="info-btn" aria-label="Farm info">ⓘ</button><span class="tip">Your farm cost ÷ total bushels = breakeven. Storage is your on-farm capacity.</span></span></div>
  <div class="form-card">
    <form method="post" action="/farm">
      {farm_rows}
      <div class="form-actions">
        <button type="submit" class="btn-save">Save farm</button>
        <div class="form-hint">Updates breakeven instantly. Stored in config.json on this machine.</div>
      </div>
    </form>
  </div>
  <div class="section-head"><span>Your bids</span> <span class="tooltip"><button type="button" class="info-btn" aria-label="Bids info">ⓘ</button><span class="tip">Enter the cash price each buyer quoted you. Manual entries win until the next successful scrape.</span></span></div>
  <div class="form-card">
    <form method="post" action="/bids">
      {form_rows}
      <div class="form-actions">
        <button type="submit" class="btn-save">Save bids</button>
        <div class="form-hint">Manual entries overwrite scraped ones until the next successful refresh.</div>
      </div>
    </form>
  </div>
  <div class="section-head"><span>Add elevator</span> <span class="tooltip"><button type="button" class="info-btn" aria-label="Add info">ⓘ</button><span class="tip">Manual elevators are always editable. No scraping — just enter the bid.</span></span></div>
  <div class="form-card">
    <form method="post" action="/buyers/add">
      <div class="farm-grid">
        <div class="form-row"><span class="fname">Name</span><input name="new_name" type="text" placeholder="e.g. Jamestown Elevator" style="width:100%"></div>
        <div class="form-row"><span class="fname">Trucking $/bu</span><input name="new_trucking" type="number" step="0.01" min="0" placeholder="0.07"></div>
        <div class="form-row"><span class="fname">Miles</span><input name="new_miles" type="number" step="1" min="0" placeholder="30"></div>
      </div>
      <div class="form-actions"><button type="submit" class="btn-save">Add manual elevator</button><div class="form-hint">Added to config.json as manual — shows immediately in table & bids.</div></div>
    </form>
  </div>
  <div class="section-head" id="alerts"><span>Alerts</span> <span class="tooltip"><button type="button" class="info-btn" aria-label="Alerts info">ⓘ</button><span class="tip">Set profit thresholds and how you want to be notified. Test sends a sample.</span></span></div>
  <div class="form-card">
    <form method="post" action="/alerts">
      {alert_rows}
      <div class="form-actions">
        <button type="submit" class="btn-save">Save alerts</button>
        <button type="submit" formaction="/alerts/test" formmethod="post" style="margin-left:8px;padding:11px 16px;min-height:44px;background:var(--surface-2);border:1px solid var(--border);border-radius:8px;cursor:pointer;font-weight:600">Send test</button>
        <div class="form-hint">Thresholds vs breakeven; cooldown avoids spam. Test uses current best net.</div>
      </div>
    </form>
  </div>
  <div class="foot">Local &middot; Private &middot; Alerts: {config.alerts.method} &middot; Farm data never leaves this machine</div>
</div>
<div id="guide" class="guide-backdrop"><div class="guide-card">
  <a href="#" class="guide-close" style="display:flex;align-items:center;justify-content:center;text-decoration:none;color:var(--text)">×</a>
  <h2>🌾 Bushel Bidder — User Guide</h2>
  <p>Compare what you'll actually net from each buyer after trucking, against your breakeven.</p>
  <h3>1 · Set your farm</h3>
  <p><strong>Your farm</strong> → enter acres, yield, total input cost, and on-farm storage. Breakeven = cost ÷ (acres × yield). Save — page reloads with new numbers.</p>
  <h3>2 · Get bids</h3>
  <p><strong>⟳ Refresh bids</strong> tries to scrape each buyer's public cash-bids page (Blue Flint is live; others fall back gracefully). A <span class="pill fresh">Fresh</span> pill = scraped today; <span class="pill manual-fallback">Manual</span> = your entry or stale scrape.</p>
  <h3>3 · Enter bids manually</h3>
  <p><strong>Your bids</strong> → type the cash price each elevator quoted. <strong>Save bids</strong> persists to <code>bids.json</code>. Manual bids override scraped ones until the next successful refresh. Tick <em>Clear</em> to remove one.</p>
  <h3>4 · Read the table</h3>
  <ul>
    <li><strong>Gross</strong> = cash bid at the plant</li>
    <li><strong>Freight</strong> = your trucking cost (from config)</li>
    <li><strong>Net</strong> = gross − freight — what lands in your pocket</li>
    <li><strong>Margin</strong> vs breakeven</li>
    <li><strong>Tiers cleared</strong> = which profit targets (+5/+10/+15%) this net hits</li>
  </ul>
  <h3>Tips</h3>
  <ul>
    <li>Hover the ⓘ buttons for quick help on any section.</li>
    <li>All data stays on this machine (<code>config.json</code>, <code>bids.json</code>). Nothing is sent to the cloud.</li>
    <li>If a refresh says "blocked or requires login" — that buyer hides bids behind a portal; use manual entry.</li>
  </ul>
  <p><a href="#" style="display:inline-block;margin-top:12px;padding:10px 16px;background:var(--primary);color:#fff;border-radius:8px;text-decoration:none;font-weight:700">Close guide</a></p>
</div></div>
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


def apply_farm_form(config: Config, form: dict) -> Config:
    """Apply posted farm values to config. Pure; returns new Config (frozen)."""
    import dataclasses
    from decimal import Decimal, InvalidOperation

    def _dec(key: str):
        if key not in form:
            return None
        s = form[key][0].strip().replace(",", "")
        if not s:
            return None
        try:
            v = Decimal(s)
            if v < 0:
                return None
            return v
        except (InvalidOperation, ValueError):
            return None

    farm_kwargs: dict = {}
    if "farm_name" in form:
        name = form["farm_name"][0].strip()
        if name:
            farm_kwargs["name"] = name
    v = _dec("farm_acres")
    if v is not None:
        farm_kwargs["acres"] = v
    v = _dec("farm_yield")
    if v is not None:
        farm_kwargs["yield_per_acre"] = v
    v = _dec("farm_cost")
    if v is not None:
        farm_kwargs["cost"] = v
    v = _dec("farm_storage")
    if v is not None:
        farm_kwargs["storage"] = v
    v = _dec("farm_freight")
    if v is not None:
        farm_kwargs["freight_per_mile"] = v

    if farm_kwargs:
        new_farm = dataclasses.replace(config.farm, **farm_kwargs)
        return dataclasses.replace(config, farm=new_farm)
    return config


def apply_alert_form(config: Config, form: dict) -> Config:
    """Apply posted alert values. Pure; returns new Config (frozen)."""
    import dataclasses
    from decimal import Decimal

    a = config.alerts
    # thresholds: "5,10,15"
    thresh_raw = form.get("alert_thresholds", [",".join(str(t) for t in a.thresholds)])[0]
    try:
        thresh = tuple(sorted(set(int(x.strip()) for x in thresh_raw.split(",") if x.strip())))
        if not thresh:
            thresh = a.thresholds
    except ValueError:
        thresh = a.thresholds
    method = form.get("alert_method", [a.method])[0].strip() or a.method
    if method not in ("desktop", "email", "sms"):
        method = a.method
    try:
        cooldown = int(form.get("alert_cooldown", [str(a.cooldown_hours)])[0])
        if cooldown < 1:
            cooldown = a.cooldown_hours
    except ValueError:
        cooldown = a.cooldown_hours

    # email
    ec = a.email
    email_kwargs = {}
    for k, fkey in [("smtp_host","email_host"),("smtp_port","email_port"),("username","email_user"),
                      ("from_addr","email_from"),("to_addr","email_to")]:
        if fkey in form:
            v = form[fkey][0].strip()
            if fkey == "email_port":
                try:
                    v = int(v) if v else ec.smtp_port
                    email_kwargs[k] = v
                except ValueError:
                    pass
            elif v:
                email_kwargs[k] = v
    # password only if provided (not placeholder)
    if "email_pass" in form and form["email_pass"][0]:
        email_kwargs["password"] = form["email_pass"][0]

    # sms
    sc = a.sms
    sms_kwargs = {}
    for k, fkey in [("account_sid","sms_sid"),("auth_token","sms_token"),("from_num","sms_from"),("to_num","sms_to")]:
        if fkey in form:
            v = form[fkey][0].strip()
            if v:
                # skip placeholder bullets
                if "••••" in v:
                    continue
                sms_kwargs[k] = v

    new_email = dataclasses.replace(ec, **email_kwargs) if email_kwargs else ec
    new_sms = dataclasses.replace(sc, **sms_kwargs) if sms_kwargs else sc
    new_alerts = dataclasses.replace(a, thresholds=thresh, method=method, cooldown_hours=cooldown,
                                     email=new_email, sms=new_sms)
    return dataclasses.replace(config, alerts=new_alerts)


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
                                 load_scrape_status(), getattr(self.server, 'last_flash', None))
        try:
            self.server.last_flash = None
        except Exception:
            pass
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
            try:
                self.server.last_flash = " ⟷ ".join(parts) if parts else ""
            except Exception:
                pass
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()
            return

        if not self.path.startswith("/bids"):
            if self.path.startswith("/farm"):
                cfg = apply_farm_form(self._config(), body)
                from .storage import save_config
                try:
                    save_config(cfg)
                except Exception:
                    pass
                try:
                    self.server.last_flash = "Farm saved ✓"
                except Exception:
                    pass
                self.send_response(303)
                self.send_header("Location", "/")
                self.end_headers()
                return
            if self.path.startswith("/alerts"):
                if self.path.startswith("/alerts/test"):
                    # send test alert via configured method
                    try:
                        from .storage import load_bids
                        from .compute import compute
                        from .alerts import deliver
                        from datetime import datetime as _dt
                        cfg = self._config()
                        result = compute(cfg, load_bids())
                        # pick best row or first with bid
                        msg = None
                        if result.rows and result.breakeven:
                            best = max((r for r in result.rows if r.has_bid), default=None, key=lambda r: r.net or 0)
                            if best:
                                msg = f"TEST — {best.buyer.name}: net {best.net} vs breakeven {result.breakeven} (method={cfg.alerts.method})"
                        if not msg:
                            msg = f"TEST — Bushel Bidder alert test via {cfg.alerts.method}"
                        from .models import AlertState
                        deliver(msg, cfg, _dt.now(), AlertState())
                        flash = f"Test sent via {cfg.alerts.method} ✓"
                    except Exception as e:
                        flash = f"Test failed: {e}"
                    try:
                        self.server.last_flash = flash
                    except Exception:
                        pass
                    self.send_response(303)
                    self.send_header("Location", "/")
                    self.end_headers()
                    return
                # save alert settings
                cfg = apply_alert_form(self._config(), body)
                from .storage import save_config
                try:
                    save_config(cfg)
                except Exception:
                    pass
                try:
                    self.server.last_flash = "Alerts saved ✓"
                except Exception:
                    pass
                self.send_response(303)
                self.send_header("Location", "/")
                self.end_headers()
                return
            if self.path.startswith("/buyers"):
                if self.path.startswith("/buyers/add"):
                    try:
                        import dataclasses, re
                        from decimal import Decimal as _D
                        name = body.get("new_name", [""])[0].strip()
                        if name:
                            bid = name.lower().replace(" ", "_")
                            bid = re.sub(r"[^a-z0-9_]", "", bid)[:20] or "custom"
                            # ensure unique
                            cfg = self._config()
                            existing = {b.id for b in cfg.buyers}
                            orig = bid
                            n = 2
                            while bid in existing:
                                bid = f"{orig}_{n}"
                                n += 1
                            try:
                                trucking = _D(body.get("new_trucking", ["0.07"])[0] or "0.07")
                            except Exception:
                                trucking = _D("0.07")
                            try:
                                miles = _D(body.get("new_miles", ["30"])[0] or "30")
                            except Exception:
                                miles = _D("30")
                            from .models import Buyer
                            new_b = Buyer(id=bid, name=name, trucking=trucking, miles=miles, source="manual", method="manual")
                            new_cfg = dataclasses.replace(cfg, buyers=cfg.buyers + (new_b,))
                            from .storage import save_config
                            save_config(new_cfg)
                            flash = f"Added {name} ✓"
                        else:
                            flash = "Name required"
                    except Exception as e:
                        flash = f"Add failed: {e}"
                    try:
                        self.server.last_flash = flash
                    except Exception:
                        pass
                    self.send_response(303)
                    self.send_header("Location", "/")
                    self.end_headers()
                    return
            self.send_response(404)
            self.end_headers()
            return

        try:
            save_bids(apply_bid_form(self._config(), load_bids(), body))
        except Exception:
            pass
        # handle miles per buyer (freight calc)
        try:
            import dataclasses
            from decimal import Decimal as _D
            cfg = self._config()
            new_buyers = []
            updated = False
            for buyer in cfg.buyers:
                k = f"{buyer.id}_miles"
                if k in body:
                    s = body[k][0].strip()
                    try:
                        nv = _D(s) if s else _D("0")
                        if nv < 0:
                            nv = buyer.miles
                    except Exception:
                        nv = buyer.miles
                    if nv != buyer.miles:
                        new_buyers.append(dataclasses.replace(buyer, miles=nv))
                        updated = True
                    else:
                        new_buyers.append(buyer)
                else:
                    new_buyers.append(buyer)
            if updated:
                from .storage import save_config
                save_config(dataclasses.replace(cfg, buyers=tuple(new_buyers)))
        except Exception:
            pass
        try:
            self.server.last_flash = "Bids saved ✓"
        except Exception:
            pass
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
