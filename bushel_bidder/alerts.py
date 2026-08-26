"""Alert delivery system - desktop, email, SMS."""

from __future__ import annotations
import base64
import smtplib
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from email.mime.text import MIMEText
from decimal import Decimal

from .models import Config, ComputedRow, AlertState
from .storage import load_alert_state, save_alert_state, log_alert


def _format_money(d: Decimal) -> str:
    return f"${d:,.2f}"


def _format_pct(d: Decimal) -> str:
    return f"{d:.1f}%"


def _build_alert_message(row: ComputedRow, breakeven: Decimal, tier: int, is_estimate: bool) -> str:
    """Build alert message for a tier crossing."""
    name = row.buyer.name
    if is_estimate:
        return (
            f"{name} (est): net ~{_format_money(row.net)} ±{_format_money(row.uncert)} "
            f"({_format_pct(row.pct_low)} to {_format_pct(row.pct_high)} vs breakeven) "
            f"clears +{tier}%. Confirm with the plant before selling."
        )
    else:
        return (
            f"{name}: net price {_format_money(row.net)} is {_format_pct(row.margin_pct)} "
            f"above breakeven ({_format_money(breakeven)}). Cleared +{tier}% threshold."
        )


def _build_stale_reminder(names: list[str], stale_hours: int) -> str:
    return (
        f"Reminder: these bids are stale (over {stale_hours} hrs old): "
        f"{', '.join(names)}. Please re-check."
    )


# --- Delivery methods ---

def _deliver_desktop(message: str) -> bool:
    """Send desktop notification."""
    title = "Bushel Bidder"
    try:
        if sys.platform.startswith("linux"):
            subprocess.run(["notify-send", title, message], check=False)
        elif sys.platform == "darwin":
            subprocess.run([
                "osascript", "-e",
                f'display notification "{message}" with title "{title}"'
            ], check=False)
        else:
            print(f"[ALERT] {message}")
    except Exception:
        print(f"[ALERT] {message}")
    return True


def _deliver_email(message: str, email_cfg) -> bool:
    """Send email alert."""
    if not email_cfg.is_configured():
        print("Email not fully configured; logged only.")
        return False
    try:
        msg = MIMEText(message)
        msg["From"] = email_cfg.from_addr or email_cfg.username
        msg["To"] = email_cfg.to_addr
        msg["Subject"] = "Bushel Bidder alert"
        with smtplib.SMTP(email_cfg.smtp_host, email_cfg.smtp_port) as server:
            server.starttls()
            if email_cfg.username:
                server.login(email_cfg.username, email_cfg.password)
            server.sendmail(msg["From"], [msg["To"]], msg.as_string())
        return True
    except Exception as ex:
        print(f"Email failed ({ex}); logged only.")
        return False


def _deliver_sms(message: str, sms_cfg) -> bool:
    """Send SMS via Twilio."""
    if not sms_cfg.is_configured():
        print("SMS not fully configured; logged only.")
        return False
    try:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{sms_cfg.account_sid}/Messages.json"
        data = urllib.parse.urlencode({
            "From": sms_cfg.from_num,
            "To": sms_cfg.to_num,
            "Body": message,
        }).encode()
        req = urllib.request.Request(url, data=data, method="POST")
        cred = base64.b64encode(f"{sms_cfg.account_sid}:{sms_cfg.auth_token}".encode()).decode()
        req.add_header("Authorization", f"Basic {cred}")
        urllib.request.urlopen(req, timeout=15)
        return True
    except Exception as ex:
        print(f"SMS failed ({ex}); logged only.")
        return False


def deliver(message: str, config: Config, ts: datetime, state: AlertState | None) -> bool:
    """Deliver alert via configured method, always log locally."""
    log_alert(message, ts)

    method = config.alerts.method
    if method == "desktop":
        return _deliver_desktop(message)
    elif method == "email":
        return _deliver_email(message, config.alerts.email)
    elif method == "sms":
        return _deliver_sms(message, config.alerts.sms)
    else:
        # Unknown method - fall back to desktop
        return _deliver_desktop(message)


# --- Alert checking ---

def check_alerts(config: Config, result: "ComputeResult") -> list[str]:
    """Check for new threshold crossings and deliver alerts. Returns list of fired messages."""
    from .models import ComputeResult
    
    if result.breakeven is None:
        return []

    state = load_alert_state()
    now = datetime.now()
    fired = []
    thresholds = config.alerts.thresholds

    # Check each buyer for tier crossings
    for row in result.rows:
        if not row.has_bid:
            continue

        st = state.setdefault(row.buyer.id, AlertState())
        current_tier = row.best_tier
        prev_tier = st.last_tier

        if current_tier > prev_tier:
            # Crossed into new tier(s) - alert for each
            for tier in (t for t in thresholds if prev_tier < t <= current_tier):
                msg = _build_alert_message(row, result.breakeven, tier, row.estimated)
                if deliver(msg, config, now, st):
                    fired.append(msg)
            st.last_tier = current_tier
            st.last_alerted = now.isoformat(timespec="seconds")
        elif current_tier < prev_tier:
            # Dropped below - reset so we can re-alert
            st.last_tier = current_tier

    # Stale bid reminder (once per day)
    stale_names = [
        r.buyer.name for r in result.rows
        if r.has_bid and r.updated and
        (now - datetime.fromisoformat(r.updated)).total_seconds() > config.bids_stale_hours * 3600
    ]
    reminder_state = state.setdefault("_reminder", AlertState())
    last_rem = datetime.fromisoformat(reminder_state.last_alerted) if reminder_state.last_alerted else None
    
    if stale_names and (last_rem is None or (now - last_rem).total_seconds() > 24 * 3600):
        msg = _build_stale_reminder(stale_names, config.bids_stale_hours)
        if deliver(msg, config, now, None):
            reminder_state.last_alerted = now.isoformat(timespec="seconds")
            fired.append(msg)

    save_alert_state(state)
    return fired