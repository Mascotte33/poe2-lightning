# Technical Decisions

Settled decisions. Do not reopen without a clear new reason.

## D-001 — No trade execution or in-game automation
- **Decision:** The app automates everything up to the trade: data collection, scanning, scoring, alerts, and links that open the exact trade-site search, plus "Copy whisper". It does **not** auto-buy, auto-whisper, press "Direct whisper"/"Travel to hideout", send in-game input, or use the user's session cookie.
- **Reason:** No permitted trading interface exists; automating trades or game input breaks GGG's Terms of Use and risks the user's account being banned. Spec §13 allows an execution module only if an explicitly permitted interface exists.
- **Alternatives:** auto-buy via trade2 session cookie (rejected: ToS, account risk, credential handling); in-game input macros (rejected: ToS).
- **Consequences:** The user clicks every trade. Paper trading covers strategy testing.
- **Files:** future `poe2_lightning/dashboard/` trade-action buttons.

## D-002 — Data sources
- **Decision:** poe.ninja PoE2 economy API (hourly aggregates), GGG Currency Exchange hourly history (official), trade2 leagues list (registry), anonymous trade2 search for user-triggered searches and a small watchlist on one chosen league.
- **Reason:** Only free, no-login sources that were verified to work. PoE2 ladder and poe.ninja builds are not available.
- **Alternatives:** scraping poe.ninja builds (rejected: closed to third parties); GGG OAuth (deferred: needs registered app).
- **Consequences:** No live order book; all prices indicative. Build Tracker relies on user-pasted PoB/pobb.in/pastebin links.
- **Files:** docs/ARCHITECTURE.md §1.

## D-003 — trade2 rate budget at ≤50% of GGG limits, no login
- **Reason:** Penalties reach 1 hour; the app shares the user's IP with their own browsing of the trade site.
- **Consequences:** Watchlist size is capped; searches are queued.

## D-004 — Collect all leagues, isolate strictly
- **Decision:** Every league is collected; every league-dependent row and query carries `league_id`. Cross-league views are informational only.
- **Consequences:** Isolation tests are a quality gate from Phase 3.

## D-005 — Backfill last 30 days of CX history only
- **Reason:** ~60 MB/month normalized; older data adds little for an active league.

## D-006 — Stack
- Python 3.13 venv, Streamlit + Plotly (dark), SQLite (WAL) + SQLAlchemy + Alembic, APScheduler worker as its own process, Pydantic, Pytest. No Docker, no paid services.

## D-007 — Defaults
- Opportunity Score: equal weights. poe.ninja polled hourly. Daily backups, keep 7. Discord off until a webhook URL is set in local `.env`. Paper trading valued in Divine (Exalted as secondary view). UI in English with strings in one module for a later Polish toggle.

## D-008 — Naming and publishing
- Project, package and User-Agent named **poe2-lightning** (overrides the spec's `poe2-trading-assistant`). Public GitHub repo `Mascotte33/poe2-lightning`, branches `main` (stable) and `develop`. Semantic versioning starting at 0.1.0.
- User-Agent: `poe2-lightning/<version> (+https://github.com/Mascotte33/poe2-lightning)` — no personal contact details.

## D-009 — League isolation in the DB for portfolio and paper tables
- **Decision:** Child rows (balances, transactions, simulated fills) reference their parent by (parent_id, league_id); paper tables CHECK quality_status = 'SIMULATED'.
- **Reason:** A child can't point at another league's portfolio or session even if app code has a bug; paper rows can't be mistaken for real data.
- **Files:** poe2_lightning/models.py, migrations/versions/0002_portfolio_and_paper_trading.py.

## D-010 — Paper fills at the next point
- **Decision:** A strategy decides on points up to i; its order fills at point i+1's price, worsened by half the spread plus slippage (ESTIMATED 2% / 0.5% defaults).
- **Reason:** No look-ahead and no free fills at the price that triggered the signal.
- **Files:** poe2_lightning/paper.py.

## D-011 — One worker, delivery status from the response
- **Decision:** A heartbeat row is the worker lock (a new worker refuses while it is fresh, takes over when stale or cleanly stopped). An alert is DELIVERED only after a 2xx webhook response; anything else counts as an attempt and ends FAILED after 3.
- **Reason:** No duplicate collection from two workers; the alert history never claims a delivery that did not happen.
- **Files:** poe2_lightning/worker.py, poe2_lightning/alerts.py.

## D-012 — Trade listings on demand, whisper copied by the user
- **Decision:** Live trade2 listings are fetched only when the user clicks "Find listings" on the History page (anonymous search + fetch, cheapest 10, online sellers). Each listing's `whisper` string from GGG is shown in a code block whose copy button copies it; the user pastes it in game. Nothing is sent, bought or automated (D-001). The trade-site search link was first labelled UNVERIFIED (the page sits behind a browser check); the search and /live URLs were opened by hand on 2026-12-09, so the label was dropped.
- **Reason:** No scheduled trade2 polling (tight limits, penalties up to 1 h, shared IP with the user's own browsing); the whisper text comes from GGG, so no format is guessed.
- **Files:** poe2_lightning/trade.py, poe2_lightning/http.py (POST + per-endpoint trade2 buckets), poe2_lightning/dashboard.py.
- **Amended 2026-12-09:** copy-whisper removed; the user whispers or travels to hideout with the official site's own buttons.

## D-013 — Live search via the official site, not in-app polling
- **Decision:** The Live search page (replacing Scanner) builds an anonymous trade2 search with a price cap (buy-below % of the stored market price) on a user click and links to that search's live page. The app does not stream or poll listings. Portfolio is removed from the dashboard (no game connection without OAuth); its tables stay.
- **Reason:** Hourly data cannot catch a cheap listing that is gone in seconds. The official live search runs in the user's logged-in browser, so it needs no cookie from us (D-001) and no background polling (D-012).
- **Files:** poe2_lightning/trade.py, poe2_lightning/dashboard.py.
