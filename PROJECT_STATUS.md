# Project Status — poe2-lightning

- **Current phase:** v1.2.0 released (all phases done)
- **Current task:** build tracker poe.ninja-style character page (PoB stat panel + skill-group cards) done on `develop` (unreleased); next: see ROADMAP
- **Overall progress:** 100%
- **Last update:** 2026-12-10

## Completed phases
- Phase 1 — Research and Architecture (v0.1.0)
- Phase 2 — Project Foundation (v0.1.1)
- Phase 3 — Multi-League Engine (v0.2.0)
- Phase 4 — Data Source Integrations (v0.3.0)
- Phase 5 — Market Scanner and Analytics (v0.4.0)
- Phase 6 — Build Tracker and Arbitrage (v0.5.0)
- Phase 7 — Portfolio and Paper Trading (v0.6.0)
- Phase 8 — Dashboard (v0.7.0)
- Phase 9 — Background Worker and Alerts (v0.8.0)
- Phase 10 — Final Testing (v1.0.0)
- Gap fixes (v1.1.0)
- poe.ninja empty-payload fix (v1.1.1)
- Known-issue fixes (v1.2.0)

## Remaining phases
None

## Completed features
- Verified data sources and limits (docs/ARCHITECTURE.md)
- Architecture, schema and League Registry design
- Config (.env), rotating logs, SQLite (WAL) + core models, Alembic migration with pre-migration backup
- League Registry sync (new/ended, never delete), default-league rule, league-scoped queries with isolation tests
- Shared HTTP client (UA, per-host limits, trade2 header limits at ≤50%, backoff); trade2 leagues fetch
- poe.ninja exchange collector, poe2scout unique collector (prices + icons), past leagues as historical data; GGG CX hourly collector + 30-day backfill
- Pydantic payload validation, Data Quality Engine (duplicates, freshness), source status monitoring
- League-scoped market reads: categories by source, paginated price history and latest snapshot, CX currency analysis (ratios, spread, volume)
- Trend detection, Opportunity Score 0–100 with confidence (lowered by stale/missing/estimated data), ESTIMATED linear forecast
- PoB build import (pasted code, pobb.in, pastebin), build watch of a build's uniques, demand signals, same-league CX vs poe.ninja arbitrage, confidence indicators
- League-scoped portfolio with manual entries, holdings valued in Divine (Exalted view) with STALE/ESTIMATED/UNPRICED flags
- Streamlit dashboard (dark theme): top-bar league selector drives 7 pages — market (with ESTIMATED 24 h forecast and demand-spike columns), live search (pre-filtered official trade live-search links), arbitrage (icon pairs with a plain verdict, suspect pairs and CX table folded), build tracker (item icons for every item via poe2wiki, prices, gems, item search, live search per item; rares by a trade-style stat filter table (tick, min, max), ESTIMATED rare prices from the median of the 5 cheapest listings, build total in Divine, saved builds with budget alerts, poe.ninja-style slot groups with a Buy column (Wiki · Trade · Live) and price-all, PoB stat panel and skill-group cards), alerts, system health (exact source times), settings; a KPI strip (newest data, spikes, edges, alerts) sits on every page
- Background worker (APScheduler): leagues 6h, poe.ninja 1h, CX 1h, alerts 5 min, backup daily; one worker at a time (heartbeat lock, stale takeover after 3 min), crashed jobs contained, graceful stop; start_dashboard/start_worker/start_all.bat
- Watchlists (per-league price thresholds, priority, cooldown) and alerts with dedupe, retry (3 attempts), history and delivery status (local/pending/delivered/failed); optional Discord webhook from `.env`, never shown or logged
- Final testing: end-to-end test (migrations → worker jobs → all 14 pages), performance measurements, FINAL_TEST_REPORT.md
- Scheduled backups with integrity check and retention; restore CLI (`python -m poe2_lightning.db restore <file>`) keeps the replaced DB
- System Health shows worker state and latest backup; Alerts page
- v1.1.0: trade listings with copy-whisper and a trade-site link (on demand, read-only); daily price-history retention; editable analytics and freshness thresholds; alert retry backoff; restore from System Health; first live smoke run (FINAL_TEST_REPORT §6)
- v1.2.0: private leagues (`POE2L_PRIVATE_LEAGUES`, CX only), pinned default league (`POE2L_DEFAULT_LEAGUE`), hourly stored Opportunity Scores with a Score history chart, unique liquidity from listings, CX-derived pairs and watchlist CX fallback, logging set up in the dashboard

## Incomplete features
- None. Remaining limits are listed in KNOWN_ISSUES (private leagues are CX-only, stat filters only for build rares, no ladder/build data).

## Known bugs
- None

## Failed tests
- None (148/148 passing)

## Blocked tasks
- None

## Exact next action
Merge v1.2.0 from `develop` into `main` and tag `v1.2.0` once the user approves the release. The Market redesign and tab consolidation are on `develop` after v1.2.0. Release it with v1.2.0 or as v1.3.0, whichever the user chooses.
