"""Vercel entrypoint — Bushel Bidder dashboard.

No login screen — public, local-first. All data stays in Supabase when
configured, otherwise ephemeral /tmp on Vercel.

Delegates to bushel_bidder.web.DashboardHandler (single source of truth).
"""
import os
import sys

# Ensure project root is on sys.path for `bushel_bidder` import
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bushel_bidder.web import DashboardHandler  # noqa: E402


class handler(DashboardHandler):
    """Vercel expects a top-level `handler` subclassing BaseHTTPRequestHandler."""
    pass
