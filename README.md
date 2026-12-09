# poe2-lightning

A free, local Path of Exile 2 market-analysis assistant: collects public market data, tracks prices per league, flags opportunities, and lets you paper-trade strategies.

> **Status:** v1.2.0 — all 10 phases done plus the v1.1 gap fixes, a v1.1.1 bug fix and the v1.2.0 known-issue fixes; final test results in [FINAL_TEST_REPORT.md](FINAL_TEST_REPORT.md) — see [PROJECT_STATUS.md](PROJECT_STATUS.md) and [ROADMAP.md](ROADMAP.md).

## What it does
- Track prices and Currency Exchange ratios for every PoE2 league, strictly separated per league.
- Detect trends and score opportunities (0–100, with confidence).
- Same-league arbitrage, build-demand signals, alerts (optional Discord), paper trading and a strategy simulator.
- **You** make every trade: the History page finds live trade listings on demand and shows each seller's whisper with a copy button, plus a link to the trade-site search. No auto-buying or in-game automation (see [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) D-001).

## Data sources
- [poe.ninja](https://poe.ninja/poe2) PoE2 economy data (unofficial public API, hourly)
- GGG Currency Exchange hourly history (official, public)
- pathofexile.com trade2 league list and anonymous searches, within rate limits

Details and limitations: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Install / run
Requires Python 3.13. From the project folder (PowerShell):

```powershell
py -3.13 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\alembic upgrade head   # creates data/poe2_lightning.db
.venv\Scripts\python -m pytest
.venv\Scripts\python -m streamlit run poe2_lightning/dashboard.py   # dashboard
```

Optional settings: copy `.env.example` to `.env`. Set `DISCORD_WEBHOOK_URL` there to get alerts in Discord (optional; never shown or logged). `POE2L_DEFAULT_LEAGUE` pins the league selected at start; `POE2L_PRIVATE_LEAGUES` (comma-separated names) adds private leagues — they get Currency Exchange data only.

Windows one-click: `start_all.bat` runs `alembic upgrade head` once, then opens the dashboard and the background worker in windows that stay open (`start_dashboard.bat` / `start_worker.bat` also work alone and migrate first). The worker collects poe.ninja and CX hourly, leagues every 6 h, checks watchlists every 5 min, stores Opportunity Scores hourly (Scanner → Score history), backs up the DB daily and prunes price rows older than `POE2L_RETENTION_DAYS` (default 90; 0 keeps everything).

Restore a backup from System Health in the dashboard, or from the CLI (stop the worker first; the current DB is backed up before it is replaced):

```powershell
.venv\Scripts\python -m poe2_lightning.db restore backups\<file>.db
```

## Disclaimer
Not affiliated with Grinding Gear Games or poe.ninja. Prices are indicative; nothing here is a guarantee of profit.
