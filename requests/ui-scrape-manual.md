Redesign the web dashboard UI — the farmer says it looks like crap — and add two bid-sourcing paths: attempt to visually scrape current cash corn bids from the three buyers' public pages (Blue Flint / Harvestone, Wilton Elevator, Red Trail Energy / Gevo cash-bids page), falling back cleanly per buyer when a site blocks scraping or hides bids behind its login portal, and let the farmer enter custom bids manually for any buyer.

Where: bushel_bidder/web.py (dashboard + routes), bushel_bidder/market.py (bid fetching/scraping), bushel_bidder/storage.py, config.json (buyers + bids data), tests/

Done means: `python -m bushel_bidder web` serves a visibly restyled, responsive dashboard at http://localhost:8770; a scrape attempt runs against each buyer's URL with per-buyer status shown (fresh / stale / manual-fallback); the farmer can add and edit custom bids in the UI, and those bids feed net-price and breakeven-alert computation exactly like fetched ones; all existing tests pass and new tests cover the scrape-fallback path and manual entry.

Out of scope: defeating logins or paywalls (no credential stuffing, no CAPTCHA solving), paid DTN/Barchart feeds, changes to the SMS/email alert delivery providers.
