# poe2-lightning — Architecture & Phase 1 Technical Report

Status: Phase 1 design. Nothing below is implemented yet unless ROADMAP.md says so.
All endpoints listed were verified live on 2026-12-02.

## 1. Technical report

### Data that IS available

| Source | What | Freshness | Auth | Notes |
|---|---|---|---|---|
| **poe.ninja PoE2 economy API** `poe.ninja/poe2/api/economy/exchange/current/overview?league=&type=` | Aggregated prices for 14 exchange categories: Currency, Fragments, Abyss, Breach, Delirium, Essences, Expedition, Idols, LineageSupportGems, Omens, Ritual, Runes, SoulCores, UncutGems | ~hourly | none | AGGREGATED. Undocumented public API — may change without notice. |
| **poe.ninja unique items** `.../stash/current/item/overview?league=&type=` | Unique prices: UniqueWeapons, UniqueArmours, UniqueAccessories, UniqueFlasks, UniqueCharms, UniqueJewels, UniqueSanctumRelics, UniqueTablets, PrecursorTablets | ~hourly | none | Type names must be plural (singular → 404). |
| **GGG Currency Exchange history** `web.poecdn.com/api/currency-exchange/poe2/{hour_ts}` | Per hour, per league, per currency pair: volume traded, lowest/highest stock, lowest/highest ratio | hourly digest | none | Official GGG data. ~1,790 markets/hour across all leagues, 1.47 MB JSON/hour → ~85 KB/hour normalized (~60 MB/month). HISTORICAL by nature (completed hours). |
| **trade2 leagues** `pathofexile.com/api/trade2/data/leagues` | Active PoE2 trade leagues (6 at time of writing) | on demand | none | Basis for the League Registry. |
| **trade2 search** `POST pathofexile.com/api/trade2/search/poe2/{league}` + fetch | Live listings for a query | live | none (anonymous) | IP rate limits `5:10:60, 15:60:300, 30:300:1800` (+ hourly). We stay at ≤50%. User-triggered + small watchlist only. |

### Data that is NOT available

- **PoE2 public ladder** — `pathofexile.com/api/ladders` serves PoE1 only (PoE2 ids → 404).
- **poe.ninja builds data** — closed to third parties.
- **GGG OAuth API** (`api.pathofexile.com`) — needs a registered application; optional later (Build Tracker).
- **Executable prices / guaranteed fills** — every source is indicative. Listings can be price-fixed or stale.
- **Trade execution** — no permitted trading interface exists. See TECHNICAL_DECISIONS.md D-001.

### Limitations

- poe.ninja is unofficial and undocumented; schema drift must be handled as a source failure, not a crash.
- CX history is hourly and only available for completed hours.
- trade2 rate limits are strict and penalties are long (up to 1h lockout). Limits are read from response headers and respected.
- Build popularity can only come from user-supplied PoB codes / pobb.in / pastebin links (Phase 6), not a ladder.

## 2. Architecture

```
            ┌────────────────────── worker (APScheduler, own process) ──────────────────────┐
 sources ─▶ │ collectors (poe.ninja, CX history, trade2 leagues, trade2 watchlist)          │
            │   → validate (Pydantic) → Data Quality Engine → SQLite (via SQLAlchemy)         │
            │ analytics jobs (trends, opportunity score, alerts) → SQLite                    │
            │ backups, health heartbeat                                                      │
            └────────────────────────────────────────────────────────────────────────────────┘
                                             │ SQLite (WAL mode)
            ┌────────────── dashboard (Streamlit, own process, read-mostly) ────────────────┐
            │ league selector → pages → read queries filtered by league_id                   │
            │ user-triggered trade2 searches → "Open on trade site" + "Copy whisper"         │
            └────────────────────────────────────────────────────────────────────────────────┘
```

- **Two processes** sharing one SQLite file in WAL mode. The dashboard never needs to be open for collection.
- **Package layout:** flat modules in `poe2_lightning/*.py`, one per concern (config, log, db, models, leagues, http, ingest, ninja, cx, market, analytics, builds, signals, portfolio, paper, alerts, worker, dashboard, ui_strings), each added in the phase that needs it; `migrations/`, `tests/`, `data/` (gitignored), `logs/` (gitignored). Subpackages only if a module outgrows one file.
- **Strings** for the UI live in one module so a Polish toggle can be added later.
- **HTTP**: one shared client with User-Agent `poe2-lightning/<version> (+https://github.com/Mascotte33/poe2-lightning)`, per-host rate limiter, exponential backoff.

## 3. League Registry

- Source of truth: trade2 leagues list, refreshed every few hours; leagues seen in poe.ninja or CX data are registered too.
- Implemented in `poe2_lightning/leagues.py` (Phase 3). Response shape: `{"result": [{"id", "realm", "text"}]}`, no flags. `is_hardcore` = name is `Hardcore` or starts with `HC `; `is_permanent` = `Standard`/`Hardcore`; the list is public leagues only, so `is_private` = false. An empty list is rejected as an outage. "Newest" = latest `first_seen`, ties broken by API list order.
- Reads of league-dependent tables go through `league_select(model, league_id)`.
- A league is **never deleted**. Leagues that disappear from the list become `ended` and keep all their history.
- Fields: `id`, `name` (exact API name), `realm` (poe2), `is_hardcore`, `is_permanent` (Standard/Hardcore), `is_private`, `status` (active/ended), `first_seen`, `last_seen`.
- Default dashboard league = newest active, softcore, non-permanent, non-private league.
- Every league-dependent row carries `league_id`. Every league-dependent query takes `league_id` as a required argument; there is no "all leagues" query outside the League Comparison page, which is read-only and informational.

## 4. Database schema (v1 target — built in Phase 2/3 via Alembic)

All timestamps UTC. `league_id` NOT NULL on every league-dependent table.

| Table | Key columns | Notes |
|---|---|---|
| leagues | id, name UNIQUE, realm, is_hardcore, is_permanent, is_private, status, first_seen, last_seen | registry |
| data_sources | id, name, kind, base_url, freshness_threshold_s | static catalog |
| source_status | source_id, league_id NULL, last_attempt, last_success, consecutive_failures, last_error, rate_limited_until | health per source |
| assets | id, source_key, name, category, details_id | league-independent identity |
| price_history | league_id, asset_id, ts, value, reference_currency, volume, listing_count, source_id, quality_status | UNIQUE(league_id, asset_id, ts, source_id) |
| currency_rates | league_id, ts, base_asset_id, quote_asset_id, ratio_low, ratio_high, volume, stock_low, stock_high, source_id, quality_status | from CX history; UNIQUE(league_id, ts, base, quote, source) |
| market_snapshots | id, league_id, ts, source_id, record_count, raw_hash | one per collection run; raw_hash prevents duplicate ingestion |
| trend_signals | league_id, asset_id, ts, kind, value, confidence | |
| opportunity_scores | league_id, asset_id, ts, score, components JSON, confidence | |
| build_statistics | league_id, build_key, asset_id, ts, count, source | Phase 6 |
| watchlists | id, league_id, asset_id or trade2 query JSON, thresholds | |
| alerts | id, league_id, asset_id, ts, condition, priority, source_id, data_age_s, delivery_status, dedupe_key | cooldown via dedupe_key + ts |
| portfolio, portfolio_balances, transactions | league_id on every row; children reference (portfolio_id, league_id) | manual entries by the user; UNIQUE(league_id, name), UNIQUE(portfolio_id, asset_id) on balances (Phase 7) |
| paper_trading_sessions, simulated_transactions | league_id, session_id, ts, asset_id, quantity, price_divine, cost_divine | CHECK quality_status = 'SIMULATED'; fills reference (session_id, league_id) (Phase 7) |
| system_logs | ts, level, component, message | |

Built in v1.0.0: leagues, data_sources, source_status, assets, price_history, currency_rates, market_snapshots, portfolio tables, paper trading tables, `watchlist` (asset_id + above/below thresholds, no trade2 query), alerts, `heartbeat` (worker lock). Not built: trend_signals, opportunity_scores (computed at read time), build_statistics (builds are parsed, not stored), system_logs (logs go to rotating files).

Indexes: league_id; asset_id; ts; (league_id, asset_id, ts); opportunity_scores(league_id, score); alerts(ts).

## 5. Data quality statuses

Each stored observation carries one of: RECENT OBSERVATION, HISTORICAL, AGGREGATED, ESTIMATED, SIMULATED. STALE and UNAVAILABLE are computed at read time from source freshness thresholds (data never gets rewritten as stale). Analytics refuse high-confidence output from STALE/ESTIMATED inputs.

## 6. First implementation tasks (Phase 2)

1. `pyproject.toml` + `requirements.txt` with pinned minimal deps; `.venv` on Python 3.13.
2. `poe2_lightning/config.py` (pydantic-settings, reads `.env`), `poe2_lightning/log.py`.
3. SQLAlchemy models for `leagues`, `data_sources`, `source_status`, `assets`, `price_history`, `currency_rates`, `market_snapshots` + Alembic initial migration.
4. Tests: models create on an in-memory DB, UNIQUE constraints reject duplicates, `league_id` NOT NULL enforced.
