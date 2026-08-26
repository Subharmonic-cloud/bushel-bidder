"""Modern CLI with clean output formatting (stdlib only)."""

from __future__ import annotations
import argparse
import sys
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from .models import Config, Farm, Buyer, ComputeResult, ComputedRow
from .storage import load_config, save_config, load_bids, save_bids, upsert_bid
from .compute import compute
from .alerts import check_alerts
from .market import get_futures_price, MarketError


# --- Formatting helpers ---

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
CYAN = "\033[36m"
GRAY = "\033[90m"

def colorize(text: str, color: str) -> str:
    return f"{color}{text}{RESET}"


def money(d: Decimal | None) -> str:
    if d is None:
        return "—"
    return f"${d:,.2f}"


def pct(d: Decimal | None) -> str:
    if d is None:
        return "—"
    return f"{d:.1f}%"


def tier_str(tiers: tuple[int, ...]) -> str:
    return ", ".join(f"+{t}%" for t in tiers) if tiers else "none"


# --- Output formatting ---

def print_header(title: str) -> None:
    print(f"\n{colorize(title, BOLD + CYAN)}")
    print(colorize("─" * len(title), GRAY))


def print_kv(label: str, value: str, indent: int = 2) -> None:
    print(f"{' ' * indent}{colorize(label, BOLD)} {value}")


def print_row(row: ComputedRow, breakeven: Optional[Decimal]) -> None:
    """Print a single buyer row with clean formatting."""
    name = row.buyer.name
    if row.estimated:
        name += colorize(" (est)", YELLOW)

    print(f"\n  {colorize(name, BOLD)}")

    if not row.has_bid:
        print(f"    {colorize('no bid entered', GRAY)}")
        return

    gross_str = money(row.gross)
    if row.uncert > 0:
        gross_str += colorize(f" ±{money(row.uncert)}", GRAY)

    print(f"    Bid:        {gross_str}")
    print(f"    Freight:    −{money(row.buyer.trucking)}")
    
    net_str = money(row.net)
    if row.uncert > 0:
        net_str += colorize(f" ±{money(row.uncert)}", GRAY)
    print(f"    Net:        {colorize(net_str, BOLD)}")

    if row.margin_pct is not None:
        margin_color = GREEN if row.margin and row.margin >= 0 else RED
        sign = "+" if row.margin and row.margin >= 0 else ""
        print(f"    vs Breakeven: {colorize(f'{sign}{pct(row.margin_pct)}', margin_color)}", end="")
        
        if row.uncert > 0 and row.pct_low is not None and row.pct_high is not None:
            print(f" {colorize(f'({pct(row.pct_low)} to {pct(row.pct_high)})', GRAY)}", end="")
        print()

        if row.cleared:
            print(f"    Clears:     {tier_str(row.cleared)}")
        
        if row.uncert > 0:
            note = "✓ confirmed even at low end" if row.confirmed else "⚠ within noise — confirm"
            note_color = GREEN if row.confirmed else YELLOW
            print(f"    {colorize(note, note_color)}")


def print_status(result: ComputeResult, config: Config) -> None:
    """Print full status output."""
    farm = result.farm
    breakeven = farm.breakeven

    print_header("BREAKEVEN SUMMARY")

    if breakeven is None:
        print(colorize("Farm data incomplete — run `setup` first.", RED))
        return

    print_kv("Farm:", farm.name or "Unnamed")
    print_kv("Production:", f"{farm.bushels:,.0f} bu ({farm.acres:,.0f} ac × {farm.yield_per_acre:.1f} bu/ac)")
    if farm.storage > 0:
        print_kv("Storage:", f"{farm.storage:,.0f} bu")
    print_kv("Total Cost:", money(farm.cost))
    print_kv("Breakeven:", colorize(f"{money(breakeven)}/bu", BOLD + GREEN))

    if result.futures_price is not None:
        stale_tag = colorize(" (cached)", GRAY) if result.futures_stale else ""
        print_kv(f"Futures ({result.futures_symbol}):", f"{money(result.futures_price)}/bu{stale_tag}")
    if result.futures_error:
        print_kv("Estimate error:", colorize(result.futures_error, RED))

    print(colorize("\n  " + "─" * 50, GRAY))

    for row in result.rows:
        print_row(row, breakeven)

    print(colorize("\n  " + "─" * 50, GRAY))
    print_kv("Alerts:", f"{colorize(config.alerts.method, BOLD)} | tiers: {tier_str(config.alerts.thresholds)}")


# --- Prompt helpers ---

def prompt(text: str, default: Optional[str] = None, cast: type = str, positive: bool = False) -> any:
    """Prompt user for input with validation."""
    suffix = f" [{default}]" if default is not None else ""
    while True:
        val = input(f"{text}{suffix}: ").strip()
        if val == "" and default is not None:
            val = default
        if val == "":
            print(colorize("  Please enter a value.", RED))
            continue
        try:
            out = cast(val)
        except (ValueError, TypeError):
            print(colorize("  Invalid value. Try again.", RED))
            continue
        if positive and isinstance(out, (int, float, Decimal)) and out <= 0:
            print(colorize("  Please enter a number greater than zero.", RED))
            continue
        return out


def confirm(text: str, default: bool = True) -> bool:
    """Yes/no confirmation."""
    suffix = " [Y/n]" if default else " [y/N]"
    while True:
        val = input(f"{text}{suffix}: ").strip().lower()
        if val == "":
            return default
        if val in ("y", "yes"):
            return True
        if val in ("n", "no"):
            return False
        print(colorize("  Please enter y or n.", RED))


# --- Commands ---

def cmd_setup(args) -> None:
    config = load_config()
    print_header("FARM SETUP")
    print("Your data is stored locally in config.json. It never leaves this machine.\n")

    farm = config.farm
    name = input(f"Farm name [{farm.name}]: ").strip()
    if name:
        farm = Farm(name=name, acres=farm.acres, yield_per_acre=farm.yield_per_acre,
                    storage=farm.storage, cost=farm.cost)

    farm = Farm(
        name=farm.name,
        acres=Decimal(str(prompt("Acres planted", str(farm.acres), cast=float, positive=True))),
        yield_per_acre=Decimal(str(prompt("Projected yield (bu/acre)", str(farm.yield_per_acre), cast=float, positive=True))),
        storage=Decimal(str(prompt("On-farm storage (bu, 0 if none)", str(farm.storage), cast=float))),
        cost=Decimal(str(prompt("Total cost of production ($)", str(farm.cost), cast=float, positive=True))),
    )

    bushels = farm.bushels
    be = farm.breakeven
    print(f"\n  Calculated: {bushels:,.0f} bu → breakeven {money(be)}/bu")

    print_header("BUYER TRUCKING / FOB COST")
    print("Cost to haul a bushel TO each buyer (subtracted from bid).\n")
    
    buyers = []
    for b in config.buyers:
        trucking = Decimal(str(prompt(f"  {b.name} trucking $/bu", str(b.trucking), cast=float)))
        buyers.append(Buyer(
            id=b.id, name=b.name, trucking=trucking,
            source=b.source, method=b.method, basis=b.basis, uncert=b.uncert
        ))

    config = Config(
        farm=farm,
        buyers=tuple(buyers),
        alerts=config.alerts,
        bids_stale_hours=config.bids_stale_hours,
        market=config.market,
    )
    save_config(config)
    print(colorize("\n✓ Saved to config.json", GREEN))
    print("Next: enter bids with `enter-bids` or launch dashboard with `web`.")


def cmd_buyers(args) -> None:
    config = load_config()
    print_header("EDIT BUYERS")

    buyers = []
    for b in config.buyers:
        print(f"\n{colorize(b.name, BOLD)} (id={b.id})")
        name = input(f"  Display name [{b.name}]: ").strip() or b.name
        trucking = Decimal(str(prompt("  Trucking $/bu", str(b.trucking), cast=float)))
        
        mode = input("  Bid entry: manual or estimate? (manual/estimate) [manual]: ").strip() or "manual"
        method = "estimate" if mode.startswith("e") else "manual"
        
        basis = b.basis
        uncert = b.uncert
        if method == "estimate":
            basis = Decimal(str(prompt("  Basis $/bu (cash - futures, e.g. 0.10)", str(b.basis), cast=float)))
            print("  → estimated bid = delayed futures + this basis (public data only)")

        buyers.append(Buyer(
            id=b.id, name=name, trucking=trucking,
            source=b.source, method=method, basis=basis, uncert=uncert
        ))

    config = Config(
        farm=config.farm,
        buyers=tuple(buyers),
        alerts=config.alerts,
        bids_stale_hours=config.bids_stale_hours,
        market=config.market,
    )
    save_config(config)
    print(colorize("\n✓ Buyers updated", GREEN))
    print("Run `estimate` to preview, or `status` to see live.")


def cmd_enter_bids(args) -> None:
    config = load_config()
    bids = load_bids()
    print_header("ENTER TODAY'S BIDS")

    for b in config.buyers:
        cur = bids.get(b.id)
        default = str(cur.gross) if cur else None
        val = prompt(f"  {b.name} bid $/bu", default, cast=float)
        bids[b.id] = upsert_bid(bids, b.id, val)

    save_bids(bids)
    print(colorize("\n✓ Bids saved", GREEN))
    print("Run `status` to see breakeven vs each net price.")


def cmd_status(args) -> None:
    config = load_config()
    bids = load_bids()
    result = compute(config, bids)
    print_status(result, config)


def cmd_check(args) -> None:
    config = load_config()
    bids = load_bids()
    result = compute(config, bids)
    print_status(result, config)

    if result.breakeven is None:
        return

    fired = check_alerts(config, result)
    if fired:
        print(colorize(f"\n✓ {len(fired)} alert(s) sent", GREEN))
    else:
        print(colorize("\nNo new threshold crossings.", GRAY))


def cmd_config_alerts(args) -> None:
    config = load_config()
    a = config.alerts
    print_header("ALERT CONFIGURATION")

    raw = input(f"Threshold tiers % (comma separated) [{tier_str(a.thresholds)}]: ").strip()
    if raw:
        try:
            thresholds = tuple(sorted(set(int(x.strip()) for x in raw.split(",") if x.strip())))
        except ValueError:
            print(colorize("Thresholds must be whole numbers like 5,10,15", RED))
            return
    else:
        thresholds = a.thresholds

    print("Method: desktop (local), email, or sms")
    method = input(f"Alert method [{a.method}]: ").strip() or a.method
    cooldown = int(prompt("Re-alert cooldown (hours)", a.cooldown_hours, cast=int))

    email = a.email
    sms = a.sms
    if method == "email":
        email = email.__class__(
            smtp_host=input(f"SMTP host [{email.smtp_host}]: ").strip() or email.smtp_host,
            smtp_port=int(prompt("SMTP port", email.smtp_port, cast=int)),
            username=input(f"SMTP username [{email.username}]: ").strip() or email.username,
            password=input("SMTP password/app-password (hidden): ").strip() or email.password,
            from_addr=input(f"From address [{email.from_addr}]: ").strip() or email.from_addr,
            to_addr=input(f"To address [{email.to_addr}]: ").strip() or email.to_addr,
        )
    elif method == "sms":
        sms = sms.__class__(
            account_sid=input(f"Twilio Account SID [{sms.account_sid}]: ").strip() or sms.account_sid,
            auth_token=input("Twilio Auth Token (hidden): ").strip() or sms.auth_token,
            from_num=input(f"From number (Twilio) [{sms.from_num}]: ").strip() or sms.from_num,
            to_num=input(f"To number [{sms.to_num}]: ").strip() or sms.to_num,
        )
        print(colorize("\nPrivacy note: SMS sends alert text through Twilio.", YELLOW))
        print(colorize("Desktop is fully on-device. Choose what you're comfortable with.", YELLOW))

    from .models import AlertConfig
    alerts = AlertConfig(
        thresholds=thresholds,
        method=method,
        cooldown_hours=cooldown,
        email=email,
        sms=sms,
    )

    config = Config(
        farm=config.farm,
        buyers=config.buyers,
        alerts=alerts,
        bids_stale_hours=config.bids_stale_hours,
        market=config.market,
    )
    save_config(config)
    print(colorize("\n✓ Alert config saved", GREEN))


def cmd_estimate(args) -> None:
    """Preview futures-based estimates."""
    config = load_config()
    print_header("ESTIMATE PREVIEW")

    try:
        price, stale, err = get_futures_price(config.market)
    except MarketError as e:
        print(colorize(f"Error: {e}", RED))
        return

    flag = colorize(" (cached)", GRAY) if stale else ""
    print(f"Delayed futures ({config.market.futures_symbol}): {colorize(money(price), BOLD)}/bu{flag}")
    if err:
        print(colorize(f"  (warning: {err})", YELLOW))

    any_est = False
    for b in config.buyers:
        if b.method != "estimate":
            print(f"  {b.name}: {colorize('manual entry', GRAY)}")
            continue
        any_est = True
        uncert = b.uncert if b.uncert is not None else config.market.estimate_uncert
        gross = (price + b.basis).quantize(Decimal("0.01"))
        net = (gross - b.trucking).quantize(Decimal("0.01"))
        print(f"  {b.name}: est bid {money(gross)} ±{money(uncert)} "
              f"(basis {money(b.basis)}), net {money(net)} ±{money(uncert)}")

    if not any_est:
        print(colorize("  No buyers in estimate mode. Run `buyers` and choose 'estimate'.", GRAY))


def cmd_sample(args) -> None:
    """Load example data."""
    from decimal import Decimal
    from .models import Farm, Buyer, AlertConfig, MarketConfig, Config
    
    farm = Farm(
        name="Example Corn Farm",
        acres=Decimal("1200"),
        yield_per_acre=Decimal("165"),
        storage=Decimal("200000"),
        cost=Decimal("950000"),
    )
    
    buyers = (
        Buyer(id="blue_flint", name="Blue Flint (ethanol)", trucking=Decimal("0.10"),
              method="estimate", basis=Decimal("0.10")),
        Buyer(id="wilton", name="Wilton Elevator", trucking=Decimal("0.05"),
              method="estimate", basis=Decimal("0.02")),
        Buyer(id="gevo", name="Red Trail Energy / Gevo", trucking=Decimal("0.08"),
              method="estimate", basis=Decimal("0.15")),
    )

    config = Config(
        farm=farm,
        buyers=buyers,
        alerts=AlertConfig(),
        bids_stale_hours=24,
        market=MarketConfig(),
    )
    save_config(config)

    bids = {
        "blue_flint": upsert_bid({}, "blue_flint", "4.05"),
        "wilton": upsert_bid({}, "wilton", "3.98"),
        "gevo": upsert_bid({}, "gevo", "4.12"),
    }
    save_bids(bids)

    print(colorize("✓ Sample farm + bids loaded", GREEN))
    print("Run `status` or `web`.")


# --- Main ---

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="bushel-bidder",
        description="Local corn breakeven + bid tracker (privacy-first, stdlib only)",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("setup", help="Guided farm data entry (acres, yield, cost).")
    sub.add_parser("buyers", help="Edit buyer names and trucking/FOB cost.")
    sub.add_parser("enter-bids", help="Type in today's bids for each buyer.")
    sub.add_parser("status", help="Show breakeven vs each buyer's net price.")
    sub.add_parser("check", help="Status + fire alerts for newly cleared thresholds.")
    sub.add_parser("config-alerts", help="Set alert thresholds and delivery method.")
    sub.add_parser("sample", help="Load example data to try the app.")
    sub.add_parser("estimate", help="Preview futures-based bid estimates.")

    pw = sub.add_parser("web", help="Launch local browser dashboard (localhost only).")
    pw.add_argument("--port", type=int, default=8770)

    return p


COMMANDS = {
    "setup": cmd_setup,
    "buyers": cmd_buyers,
    "enter-bids": cmd_enter_bids,
    "status": cmd_status,
    "check": cmd_check,
    "config-alerts": cmd_config_alerts,
    "sample": cmd_sample,
    "estimate": cmd_estimate,
}


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    # Handle web command separately (needs server)
    if args.cmd == "web":
        from .web import run_server
        run_server(args.port)
        return

    cmd = COMMANDS.get(args.cmd)
    if cmd:
        try:
            cmd(args)
        except KeyboardInterrupt:
            print("\n" + colorize("Cancelled.", YELLOW))
            sys.exit(1)
        except Exception as e:
            print(colorize(f"\nError: {e}", RED))
            sys.exit(1)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()