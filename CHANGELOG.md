# Changelog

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
