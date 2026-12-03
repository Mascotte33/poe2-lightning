# Changelog

## [0.7.0] — 2026-12-03 — Phase 8: Dashboard
- **Files:** poe2_lightning/dashboard.py, ui_strings.py, .streamlit/config.toml, tests/test_dashboard.py, requirements.txt + pyproject.toml (streamlit 1.68.0, plotly 7.2.0), version bump, docs.
- **Features:** Streamlit dashboard (`python -m streamlit run poe2_lightning/dashboard.py` from the repo root), dark theme. The sidebar league selector (default league preselected) is always visible, and every league-dependent page reads with its `league_id` through the existing read functions. 14 pages: Overview (source freshness, asset catalog), Market snapshot, Price history (Plotly line + table), Currency Exchange, Scanner, Forecast (ESTIMATED banner), Demand signals, Arbitrage (same league only), Build tracker (PoB code/link import → priced uniques), Portfolio (create, record entries, Divine/Exalted totals), Paper trading (SIMULATED banner, run + stored sessions), League comparison (informational, "not arbitrage"), System health (source status per league), Settings (backup now, read-only thresholds and resource settings; the Discord webhook is never shown). Paginated tables, `status` column explained on data pages, all UI strings in `ui_strings.py`. A DB without migrations or leagues shows a hint instead of failing. No trade execution (D-001).
- **Deferred:** watchlists and threshold editing (Phase 9); "Open on trade site" / "Copy whisper" (need trade2 listing data). See KNOWN_ISSUES.
- **Bugs fixed:** —
- **Tests executed:** 23 new (Streamlit AppTest on a fixture DB: each of 14 pages loads, the empty-DB hint, the default league preselected, the selected league filters snapshot/history/scanner/CX, ESTIMATED and SIMULATED banners, build import from the recorded PoB code, portfolio create/record scoped to the league, paper run listing a session, backup button). Recorded fixtures and temp DBs only.
- **Test results:** 123 passed.

## [0.6.0] — 2026-12-03 — Phase 7: Portfolio and Paper Trading
- **Files:** poe2_lightning/portfolio.py, paper.py, models.py (5 tables), migrations/versions/0002_portfolio_and_paper_trading.py, tests/test_phase7.py, tests/test_foundation.py (table list), version bump, docs (ARCHITECTURE package layout now describes the flat modules).
- **Features:** `portfolio`: league-scoped portfolios, manual `record` entries (+/- quantity, balance can't go below zero, portfolio must be in the league), `divine_rates` (newest poe.ninja value converted through the Divine line of the same reference currency, else the newest CX pair against Divine; STALE/ESTIMATED inputs carried through), `balances` in Divine with an Exalted view and flags (STALE, ESTIMATED, UNPRICED, NO_EXALTED_RATE). `paper`: `simulate` (strategy sees only points up to now, order fills at the next point's price moved by half the spread + slippage), `trend_strategy`, `performance` (return %, max drawdown %, win rate; `unvalidated` under 5 round trips or 24 points), `run_paper` stores a SIMULATED session and its fills, `paper_balances` values virtual cash + holdings. Schema: portfolio, portfolio_balances, transactions, paper_trading_sessions, simulated_transactions; children use composite FKs (parent_id, league_id) so the DB rejects cross-league links; paper tables CHECK quality_status = 'SIMULATED'. Migration 0002 (upgrade/downgrade/upgrade verified).
- **Bugs fixed:** —
- **Tests executed:** 9 new (manual entries + Divine/Exalted valuation, CX fallback with STALE/UNPRICED, flag arithmetic, no look-ahead, P&L arithmetic with costs, drawdown/win rate, stored SIMULATED run + balances ignoring rows after `now`, league isolation incl. DB-level composite FK rejection, SIMULATED CHECK). Fixtures and temp DBs only.
- **Test results:** 100 passed.

## [0.5.0] — 2026-12-03 — Phase 6: Build Tracker and Arbitrage
- **Files:** poe2_lightning/builds.py, signals.py, market.py (shared `_freshness` helper, `_series_by_asset` name filter), tests/test_phase6.py, tests/fixtures/pob_pobbin_bVP8zkO37UC4.txt (a real build code fetched once from pobb.in), version bump, docs.
- **Format verification:** PoB (PoE2) code = URL-safe base64 of zlib-deflated XML, root `<PathOfBuilding2>` (PathOfBuilding-PoE2 ImportTab.lua). Raw-code URLs from PoB's BuildSiteTools.lua: `https://pobb.in/pob/<id>` (verified with a real fetch) and `https://pastebin.com/raw/<id>` (from PoB source only).
- **Features:** `builds.import_build` takes a pasted code or a pobb.in/pastebin link (fetched read-only via the shared HTTP client) → class, ascendancy, level, enabled skill gems, items, unique names; rejects bad base64/zlib, PoE1 roots, broken XML, DOCTYPE/ENTITY, oversized codes and inflate bombs, and unsupported links. `signals` (one league per call, all reads via `league_select`): `demand_signals` (price trend UP while listing-count trend DOWN), `build_watch` (latest price + demand for an imported build's uniques, NO_PRICE for unpriced ones), `arbitrage` (CX mid ratio vs the ratio implied by the same league's poe.ninja values, edge %), each with a 0–1 confidence and flags (FEW_POINTS, WIDE_SPREAD, LOW_VOLUME, STALE, UNAVAILABLE, ESTIMATED; STALE/UNAVAILABLE/ESTIMATED inputs cap it at 0.5). No schema change, no migration.
- **Bugs fixed:** —
- **Tests executed:** 20 new (real pobb.in decode, 4 link → raw-URL fetches, 11 rejections, demand in one league incl. FEW_POINTS/STALE, build watch incl. other-league isolation, arbitrage values/freshness/WIDE_SPREAD/LOW_VOLUME, acceptance: arbitrage never compares across leagues, confidence caps). Recorded fixtures and temp DBs only.
- **Test results:** 91 passed.

## [0.4.0] — 2026-12-03 — Phase 5: Market Scanner and Analytics
- **Files:** poe2_lightning/analytics.py, market.py, ingest.py (`source_freshness` fix), tests/test_analytics.py, version bump, docs.
- **Features:** `analytics` (pure, no DB/clock): least-squares `trend` (UP/DOWN/FLAT/UNKNOWN, % of mean per day, r²); `opportunity_score` 0–100 with confidence — equal-weight momentum, consistency, liquidity (D-007), multiplied down for STALE/UNAVAILABLE sources, liquidity 0 and lower confidence without volume, confidence capped at 0.5 for STALE/ESTIMATED/SIMULATED inputs; `predict` linear forecast always labelled ESTIMATED with a confidence. `market` (every read via `league_select`): `categories` tied to their real source, paginated `price_history` and latest-per-asset `market_snapshot` with read-time STALE status, `currency_analysis` of CX pairs (latest low/high ratio, mid, spread %, summed volume), `scan` (ranked Opportunity Scores), `forecast`. Analytics are computed at read time, not stored. No schema change, no migration.
- **Bugs fixed:** `source_freshness` created a `source_status` row as a side effect of a read; it is now read-only.
- **Tests executed:** 11 new (fixed-series trend/score/forecast values and reproducibility, stale/missing-volume/estimated penalties, score bounds, price-history pagination + league isolation, snapshot latest-per-asset, categories from the recorded ninja fixture, CX spread/volume/dead pairs/STALE from the recorded CX hour, scan ranking/freshness/league isolation, estimated-input confidence cap, forecast, read-only freshness). Recorded fixtures and temp DBs only.
- **Test results:** 71 passed.

## [0.3.0] — 2026-12-03 — Phase 4: Data Source Integrations
- **Files:** poe2_lightning/http.py, ingest.py, ninja.py, cx.py, leagues.py (`fetch_leagues`), tests/test_http.py, tests/test_collectors.py, tests/fixtures/{cx_hour,cx_hour_incomplete,ninja_exchange_currency,ninja_unique_jewels}.json (recorded once from the live endpoints), version bump, docs.
- **Features:** shared stdlib HTTP client (User-Agent from config, 1 s per-host floor, trade2 `X-Rate-Limit-*` parsing using ≤50% of each rule, penalty blocking, backoff + Retry-After on 429/5xx/network errors, 4xx not retried, malformed JSON → `SourceError`); `fetch_leagues` wires trade2 leagues into `sync_leagues`; poe.ninja exchange (14 types) and unique (9 types) collectors → `price_history` (AGGREGATED); GGG CX hourly collector → `currency_rates` (HISTORICAL, low/high ratio, volume, stock) with a 30-day backfill that never requests an incomplete hour; Pydantic validation on every payload; Data Quality Engine (payload-hash duplicate skip, row-level UNIQUE skip, FRESH/STALE/UNAVAILABLE computed at read time from per-source thresholds); source status monitoring per source and league (last attempt/success, consecutive failures, last error, rate-limited-until). No schema change, no migration.
- **Bugs fixed:** —
- **Tests executed:** 28 new (11 HTTP client, 17 collectors: source failure/recovery, 3 malformed payloads, empty data, duplicate payload, same-hour re-collect, stale/freshness, CX league filtering and zero-volume ratios, incomplete-hour guard, CX 404/empty, backfill skip). All on recorded fixtures with a fake transport/client; no live calls.
- **Test results:** 60 passed.

## [0.2.0] — 2026-12-02 — Phase 3: Multi-League Engine
- **Files:** poe2_lightning/leagues.py, tests/test_leagues.py, tests/fixtures/trade2_leagues.json (recorded once from the live trade2 leagues endpoint), version bump, docs.
- **Features:** `sync_leagues` upserts the League Registry from a trade2 leagues payload (validated with Pydantic), reports new and newly ended leagues, never deletes, re-activates a league that returns, rejects an empty list; `default_league` (newest active softcore non-permanent public league); `league_select(model, league_id)` scoped SELECT that refuses non-league tables and non-int league ids. No schema change, no migration.
- **Bugs fixed:** —
- **Tests executed:** 21 new (registration + flags, idempotent resync / last_seen, end + return, new league, 4 bad payloads, default-league rule, isolation on price_history / currency_rates / market_snapshots, composed query, league_id type checks, non-league tables rejected). All on recorded fixtures and temp DBs.
- **Test results:** 32 passed.

## [0.1.1] — 2026-12-02 — Phase 2: Project Foundation
- **Files:** pyproject.toml, requirements.txt, alembic.ini, migrations/ (env.py, script.py.mako, versions/0001_core_tables.py), poe2_lightning/config.py, log.py, db.py, models.py, tests/test_foundation.py
- **Features:** `.env` settings (pydantic-settings, `POE2L_` prefix); rotating logs in `logs/`; SQLite with WAL, foreign keys and busy timeout; SQLAlchemy models for leagues, data_sources, source_status, assets, price_history, currency_rates, market_snapshots; Alembic initial migration with a verified backup (integrity check + retention) of an existing DB before each migration.
- **Bugs fixed:** —
- **Tests executed:** 11 (config defaults, User-Agent has no contact info, pragmas, duplicate rejection ×3, league_id NOT NULL, FK enforcement, quality_status CHECK, Alembic upgrade + backup, backup retention/integrity, logging). All on temp DBs.
- **Test results:** 11 passed.

## [0.1.0] — 2026-12-02 — Phase 1: Research and Architecture
- **Files:** README.md, CLAUDE.md, PROJECT_STATUS.md, ROADMAP.md, CHANGELOG.md, TECHNICAL_DECISIONS.md, KNOWN_ISSUES.md, GLOSSARY.md, docs/ARCHITECTURE.md, .gitignore, .env.example, poe2_lightning/__init__.py
- **Features:** verified PoE2 data sources (poe.ninja economy API, GGG Currency Exchange history, trade2 leagues/search); architecture, database schema and League Registry design; project tracking documents.
- **Bugs fixed:** —
- **Tests executed:** none (no application code yet); repository secret scan before publishing.
- **Test results:** secret scan clean.
