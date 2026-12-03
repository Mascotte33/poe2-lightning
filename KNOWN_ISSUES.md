# Known Issues

## API limitations
- poe.ninja PoE2 API is unofficial and undocumented; it can change without notice. Item overview types must be plural (`UniqueWeapons`).
- GGG CX history is hourly and covers completed hours only. Requesting an hour that is not finished returns 404 and the CDN caches that 404 for about a year, so the collector only asks for hours that ended ≥10 min ago (`cx.GRACE_S`).
- CX zero-volume markets report ratios of 0; these are stored as no price (NULL), not as 0.
- CX history includes private leagues; rows for leagues not in the League Registry are skipped and counted (private leagues are not auto-registered yet).
- poe.ninja returns HTTP 200 with empty `lines` for an unknown league name; the collector treats that as a source error.
- The trade2 leagues endpoint is Cloudflare-cached and sends no `X-Rate-Limit-*` headers; the client falls back to the documented seed limits.
- trade2 search: strict IP limits (`5:10:60, 15:60:300, 30:300:1800`, plus hourly); penalties up to 1 hour. App budget ≤50%.
- All prices are indicative; no source guarantees a fill.

## Missing integrations
- PoE2 public ladder: not available (`/api/ladders` is PoE1 only).
- poe.ninja builds data: closed to third parties.
- GGG OAuth API: needs a registered application — not pursued yet.
- Trade execution: intentionally not built (TECHNICAL_DECISIONS D-001).

## Incomplete features
- Everything from Phase 9 onward (see ROADMAP.md).
- Dashboard: 14 pages, not the 19 the spec lists; only pages backed by existing modules were built. Watchlists, alerts and threshold editing wait for Phase 9 (no tables yet); Settings shows thresholds and resource settings read-only (resources are set via `POE2L_*` env / `.env`).
- Dashboard trade actions ("Open on trade site", "Copy whisper") are not built: they need trade2 listing data (listing ids, seller, price), which nothing collects yet. No URL or whisper format is guessed.
- Dashboard League comparison is informational only; cross-league price differences are not arbitrage.
- Dashboard Build tracker fetches pobb.in/pastebin links live when a link (not a code) is pasted.
- Logging setup is per process: the first component to call `setup_logging` names the log file.
- League flags are derived from names (`HC ` prefix, `Standard`/`Hardcore`); the trade2 leagues list carries no flags. Private leagues are never in that list, so they are not registered yet.
- Default league: when two softcore leagues first appear in the same sync, the one GGG lists first wins (both have the same `first_seen`).
- Collectors run only when called; scheduling arrives with the worker (Phase 9).
- Trend signals and Opportunity Scores are computed at read time and not stored (no history of past scores yet); add tables when alerts or the dashboard need score history.
- Opportunity Score liquidity uses one absolute volume scale (10 000 in the reference currency) for every category; uniques may rank low on liquidity (`ponytail:` in analytics.py).
- Trend and forecast are a straight-line fit over the window; they do not model league-start decay or patches. Forecasts are ESTIMATED only.
- `currency_analysis` and `scan` aggregate in Python before paginating; fine for hundreds of assets per league.
- CX currency analysis reports ratios in the pair's own base/quote; Divine values come from `portfolio.divine_rates` (poe.ninja first, else the newest CX pair against Divine). Assets with neither are listed UNPRICED, never guessed.
- Paper trading replays only poe.ninja rows already in Divine (`reference_currency = divine`, `ponytail:` in paper.py); one asset per run, all-in/all-out trend strategy. Spread 2% and slippage 0.5% are ESTIMATED defaults, not measured. Results with < 5 round trips or < 24 points are `unvalidated`.
- Portfolio balances are what the user records; nothing reconciles them with the game (D-001).
- Build import: pastebin raw URL comes from PoB's source and is not verified live; other build sites (poe.ninja, maxroll, …) are rejected — paste the PoB code instead. Builds are parsed, not stored.
- Demand signals need listing counts, so only poe.ninja unique categories qualify; exchange currency rows carry volume, not listings.
- Arbitrage is indicative: both sides are hourly aggregates, not a live order book. CX↔poe.ninja mapping covers 4 currencies (divine, exalted, chaos, alch; `ponytail:` in signals.py); WIDE_SPREAD (>10%) and LOW_VOLUME (<10) thresholds are fixed for every pair.
- CX backfill re-requests hours that held no rows for registered leagues (cheap, CDN-cached; noted as `ponytail:` in cx.py).

## Blocked tasks
- None.

## Needs investigation
- None.

## Security concerns
- Repository is public: `.env`, `data/`, `logs/`, backups and `*.db` are gitignored. The app never stores the user's session cookie or password.

## Workarounds
- No ladder → Build Tracker uses user-pasted build codes/links plus market demand signals.
