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
