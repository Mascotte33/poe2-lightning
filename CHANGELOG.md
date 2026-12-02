# Changelog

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
