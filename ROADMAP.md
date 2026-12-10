# Roadmap

Statuses: `[ ]` not started · `[~]` in progress · `[x]` done (implemented, integrated, tested, documented) · `[!]` blocked · `[?]` needs investigation

Quality gate before closing any phase: relevant unit/integration tests, league isolation, missing/stale/duplicate data, error handling, logging, backup/recovery and performance tests where relevant.

## Phase 1 — Research and Architecture  → v0.1.0
Depends on: —
- [x] Inspect the environment
- [x] Research official PoE2 data sources
- [x] Identify available market data
- [x] Document API limitations
- [x] Design the architecture (docs/ARCHITECTURE.md)
- [x] Define the database schema (docs/ARCHITECTURE.md §4)
- [x] Define the League Registry (docs/ARCHITECTURE.md §3)
- [x] Create the tracking documents
- [x] Produce a short technical report (docs/ARCHITECTURE.md §1)
- [x] Create the Git repository and publish it
Acceptance: docs exist and match verified sources. Tests: none (no code).

## Phase 2 — Project Foundation  → v0.1.x
Depends on: Phase 1
- [x] pyproject.toml / requirements.txt, .venv on Python 3.13
- [x] Configuration management (.env via pydantic-settings)
- [x] Logging to logs/ with rotation
- [x] SQLite (WAL) + SQLAlchemy models for core tables
- [x] Alembic initial migration; backup before migrations
- [x] Basic tests
Acceptance: `pytest` green; DB created from migration; duplicate inserts rejected; league_id NOT NULL enforced.

## Phase 3 — Multi-League Engine  → v0.2.0
Depends on: Phase 2
- [x] League Registry fed by trade2 leagues list
- [x] Detect new/ended leagues (never delete)
- [x] Default-league rule
- [x] League-scoped query helpers (league_id required)
- [x] League isolation tests
Acceptance: isolation tests prove no query returns another league's rows.

## Phase 4 — Data Source Integrations  → v0.3.0
Depends on: Phase 3
- [x] Shared HTTP client (also fetches the trade2 leagues list for `sync_leagues`): User-Agent, per-host rate limiter, backoff, header-driven trade2 limits
- [x] poe.ninja exchange + unique collectors
- [x] GGG CX hourly history collector + 30-day backfill
- [x] Pydantic validation of all external payloads; malformed → source error, not crash
- [x] Data Quality Engine (statuses, freshness thresholds, duplicate detection)
- [x] Source status monitoring
- [x] Document unavailable data in KNOWN_ISSUES.md
Acceptance: source-failure, malformed-payload, stale and duplicate tests pass; recorded fixtures, no live calls in tests.

## Phase 5 — Market Scanner and Analytics  → v0.4.0
Depends on: Phase 4
- [x] Asset categories backed by real sources
- [x] Market snapshots and price history queries (paginated)
- [x] Currency analysis (CX ratios, spreads, volume)
- [x] Trend detection
- [x] Opportunity Score 0–100 with confidence; reduced by missing/stale data
- [x] Price predictions marked ESTIMATED, with confidence
Acceptance: trend and score tests reproducible on fixed fixtures.

## Phase 6 — Build Tracker and Arbitrage  → v0.5.0
Depends on: Phase 5
- [x] Verify PoB code / pobb.in / pastebin formats
- [x] Build import from pasted codes/links
- [x] Demand signals (price up while listings down)
- [x] Same-league arbitrage (e.g. CX ratio vs poe.ninja)
- [x] Confidence indicators
Acceptance: arbitrage never compares across leagues (test).

## Phase 7 — Portfolio and Paper Trading  → v0.6.0
Depends on: Phase 5
- [x] Portfolio manager (manual entries)
- [x] Virtual balances in Divine (Exalted secondary)
- [x] Simulated transactions
- [x] Strategy simulator with no look-ahead, slippage/spread estimates
- [x] Performance analytics (return, drawdown, win rate, …); unvalidated when data is insufficient
Acceptance: look-ahead test; P&L arithmetic tests.

## Phase 8 — Dashboard  → v0.7.0
Depends on: Phases 5–7
- [x] Pages + System Health; dark theme; league selector always visible — 14 pages, each backed by an existing module; pages without data behind them were not built (KNOWN_ISSUES)
- [x] Charts and tables (Plotly), pagination
- [x] Freshness / source / estimated / simulated indicators
- [x] Settings: backups (button), thresholds and resource settings (read-only) — watchlists added in Phase 9
- [x] Trade actions: "Open on trade site" + "Copy whisper" (D-001, D-012) — done in v1.1.0: on-demand trade2 listings on the History page
- [x] UI strings in one module
Acceptance: pages load against a fixture DB; selected league filters all league-dependent pages.

## Phase 9 — Background Worker and Alerts  → v0.8.0
Depends on: Phase 4 (worker), Phase 5 (alerts)
- [x] Independent APScheduler worker, per-source intervals, graceful shutdown, heartbeat
- [x] Restart/recovery, duplicate-collection prevention
- [x] Alerts: dedupe, cooldowns, priority, retry, history, delivery status
- [x] Optional Discord webhook
- [x] Scheduled backups with integrity check, retention, tested restore (restore is a CLI command)
- [x] System Health monitor
- [x] Watchlists + threshold editing in Settings (deferred from Phase 8) — per-watch price thresholds are editable; analytics constants stay read-only (KNOWN_ISSUES)
- [x] start_dashboard.bat / start_worker.bat / start_all.bat
Acceptance: worker crash/restart tests; restore test; failed delivery never reported as delivered.

## Phase 10 — Final Testing and Documentation  → v1.0.0
Depends on: all
- [x] Full test run, bug fixes
- [x] Verify league separation, sources, recovery, Windows scripts
- [x] Performance measurements (CPU, RAM, DB growth)
- [x] FINAL_TEST_REPORT.md
- [x] Docs synchronised with implementation

## v1.1.0 — Gap fixes
- [x] Retention job (`POE2L_RETENTION_DAYS`, default 90)
- [x] Alert retry backoff (5 min, doubling)
- [x] Editable analytics thresholds + source freshness in Settings
- [x] Restore a backup from System Health
- [x] Live trade listings + copy-whisper + trade-site link (D-012)
- [x] First live smoke run on a scratch DB (FINAL_TEST_REPORT §6)

## v1.1.1 — Bug fix
- [x] poe.ninja empty payload without `core` reported as "no data", not a ValidationError

## v1.2.0 — Known-issue fixes
- [x] Private leagues from `POE2L_PRIVATE_LEAGUES` (CX data only)
- [x] Pinned default league (`POE2L_DEFAULT_LEAGUE`)
- [x] Hourly stored Opportunity Scores + Score history chart
- [x] Unique liquidity from listings; CX-derived pairs; watchlist CX fallback
- [x] Dashboard logging

## Unreleased — Market page redesign
- [x] Dark theme, top bar with league picker and page tabs
- [x] Market page: category sidebar with icons, item table with sparklines and 7d change, row → chart + listings
- [x] Unique prices + icons from poe2scout (every league it covers)
- [x] Past leagues from poe.ninja as historical data

## Unreleased — Tab consolidation and readability
- [x] 10 pages; Snapshot, Price history, Paper trading, League comparison removed; CX into Arbitrage; Overview into System health
- [x] KPI strip on every page (newest data, demand spikes, arbitrage edges, alerts 24 h)
- [x] Demand spikes (sudden rise vs 48 h baseline median)
- [x] Market listings: official trade-site link, no copy-whisper

## Unreleased — Live search and readability
- [x] Live search page with price-capped official live-search links (replaces Scanner)
- [x] Forecast and Demand columns in Market; Forecast, Demand and Portfolio pages removed
- [x] Arbitrage table with plain verdicts; suspect pairs flagged
- [x] Verify the price-filter shape against the real trade API (live call 2026-12-09)
- [x] Confirm the `/live` page URL by hand (opened in a normal browser 2026-12-09; a real Necromantle listing appeared live)
- [x] Icons in Live search and Arbitrage; Build tracker item table + item search
- [x] Build tracker: live search for any build item (uniques by name, others by base); poe.ninja links explain to paste the PoB code
- [x] Build tracker: rares searchable by picked mods (trade2 stat filters, min 80% of roll)
- [x] Build tracker: editable from/to range per picked mod (0 = any)
- [x] Build tracker: trade-site-style stat filter table (tick, mod, min, max; blank = any)
- [x] Build tracker: item icons for rares/magic/bases from poe2wiki (Cargo inventory_icon)
- [x] Build tracker: ESTIMATED rare price from the cheapest matching listing + build total in Divine (unpriced items named)
- [x] Build tracker: estimate = median of 5 cheapest listings (count shown); flask/charm icons; saved builds per league with budget alerts
- [x] Build tracker: poe.ninja-style slot groups, Buy column (Wiki · Trade · Live), price all items in one click
- [x] Build tracker: poe.ninja-style character page (PoB stat panel, skill-group cards with gem level/quality)
- [x] Fix CX↔poe.ninja mapping behind the "suspect" arbitrage pairs (tier icons; remaining suspects are thin CX hours)
- [x] Arbitrage: CX mid from the window median, not the last hour
