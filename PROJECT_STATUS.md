# Project Status — poe2-lightning

- **Current phase:** Phase 7 complete → Phase 8 (Dashboard) next
- **Current task:** none in progress
- **Overall progress:** ~65%
- **Last update:** 2026-12-03

## Completed phases
- Phase 1 — Research and Architecture (v0.1.0)
- Phase 2 — Project Foundation (v0.1.1)
- Phase 3 — Multi-League Engine (v0.2.0)
- Phase 4 — Data Source Integrations (v0.3.0)
- Phase 5 — Market Scanner and Analytics (v0.4.0)
- Phase 6 — Build Tracker and Arbitrage (v0.5.0)
- Phase 7 — Portfolio and Paper Trading (v0.6.0)

## Remaining phases
8 Dashboard · 9 Worker & Alerts · 10 Final Testing

## Completed features
- Verified data sources and limits (docs/ARCHITECTURE.md)
- Architecture, schema and League Registry design
- Config (.env), rotating logs, SQLite (WAL) + core models, Alembic migration with pre-migration backup
- League Registry sync (new/ended, never delete), default-league rule, league-scoped queries with isolation tests
- Shared HTTP client (UA, per-host limits, trade2 header limits at ≤50%, backoff); trade2 leagues fetch
- poe.ninja exchange + unique collectors; GGG CX hourly collector + 30-day backfill
- Pydantic payload validation, Data Quality Engine (duplicates, freshness), source status monitoring
- League-scoped market reads: categories by source, paginated price history and latest snapshot, CX currency analysis (ratios, spread, volume)
- Trend detection, Opportunity Score 0–100 with confidence (lowered by stale/missing/estimated data), ESTIMATED linear forecast
- PoB build import (pasted code, pobb.in, pastebin), build watch of a build's uniques, demand signals, same-league CX vs poe.ninja arbitrage, confidence indicators
- League-scoped portfolio with manual entries, holdings valued in Divine (Exalted view) with STALE/ESTIMATED/UNPRICED flags; paper trading (no look-ahead, next-point fills with ESTIMATED spread/slippage, SIMULATED fills stored), return/drawdown/win rate flagged unvalidated on thin data

## Incomplete features
- Dashboard, worker/scheduler, alerts (Phase 8+)

## Known bugs
- None

## Failed tests
- None (100/100 passing)

## Blocked tasks
- None

## Exact next action
Phase 8: Streamlit dashboard skeleton with an always-visible league selector, reading through `league_select`.
