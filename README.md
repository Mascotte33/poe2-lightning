# poe2-lightning

A free, local Path of Exile 2 market-analysis assistant: collects public market data, tracks prices per league, flags opportunities, and lets you paper-trade strategies.

> **Status:** Phase 1 (research & architecture) done. No runnable application yet — see [PROJECT_STATUS.md](PROJECT_STATUS.md) and [ROADMAP.md](ROADMAP.md).

## What it will do
- Track prices and Currency Exchange ratios for every PoE2 league, strictly separated per league.
- Detect trends and score opportunities (0–100, with confidence).
- Same-league arbitrage, build-demand signals, alerts (optional Discord), paper trading and a strategy simulator.
- Open the exact trade-site search and copy the whisper — **you** make every trade. No auto-buying or in-game automation (see [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) D-001).

## Data sources
- [poe.ninja](https://poe.ninja/poe2) PoE2 economy data (unofficial public API, hourly)
- GGG Currency Exchange hourly history (official, public)
- pathofexile.com trade2 league list and anonymous searches, within rate limits

Details and limitations: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [KNOWN_ISSUES.md](KNOWN_ISSUES.md).

## Install / run
Not available yet. Planned: Python 3.13, `.venv`, `start_all.bat` on Windows (Phase 9).

## Disclaimer
Not affiliated with Grinding Gear Games or poe.ninja. Prices are indicative; nothing here is a guarantee of profit.
