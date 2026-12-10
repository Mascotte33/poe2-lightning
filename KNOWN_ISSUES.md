# Known Issues

## API limitations
- poe.ninja PoE2 API is unofficial and undocumented; it can change without notice. Item overview types must be plural (`UniqueWeapons`).
- GGG CX history is hourly and covers completed hours only. Requesting an hour that is not finished returns 404 and the CDN caches that 404 for about a year, so the collector only asks for hours that ended ≥10 min ago (`cx.GRACE_S`).
- CX zero-volume markets report ratios of 0; these are stored as no price (NULL), not as 0.
- CX history includes private leagues; rows for leagues not in the League Registry are skipped and counted. Private leagues named in `POE2L_PRIVATE_LEAGUES` are registered from CX (CX only: poe.ninja and trade2 do not cover them; the worker's ninja/alerts/score jobs skip them).
- poe.ninja returns HTTP 200 with empty `lines` for an unknown league name; the collector treats that as a source error.
- The trade2 leagues endpoint is Cloudflare-cached and sends no `X-Rate-Limit-*` headers; the client falls back to the documented seed limits.
- trade2 search: strict IP limits (`5:10:60, 15:60:300, 30:300:1800`, plus hourly); penalties up to 1 hour. App budget ≤50%.
- All prices are indicative; no source guarantees a fill.

- Market page: the 7-day sparkline and change come from this app's own stored history, so they stay empty for an item until the worker has collected it at least twice. Item icons appear after the worker's first collection run; categories with no data (e.g. Omens in some leagues) show no icon and an empty table.
- poe2scout (unique prices) is unofficial and undocumented. It returns no items for Standard, Hardcore or any HC league, so uniques there stay empty and `scout_unique` shows as failing for those leagues. Leagues poe2scout knows but poe.ninja does not list (e.g. Fate of the Vaal) are not added.
- Past leagues are collected once; their prices are a final snapshot, not live.

## Missing integrations
- PoE2 public ladder: not available (`/api/ladders` is PoE1 only).
- poe.ninja builds data: closed to third parties.
- GGG OAuth API: needs a registered application — not pursued yet.
- Trade execution: intentionally not built (TECHNICAL_DECISIONS D-001).

## Incomplete features
- Dashboard: 10 pages (Overview folded into System health; Snapshot, Price history, Paper trading and League comparison removed; CX merged into Arbitrage). Phase 9 added an Alerts page and watchlists in Settings. Analytics thresholds (arbitrage, demand spike %, score liquidity and freshness factors) and per-source freshness are editable in Settings; overrides live in `data/thresholds.json` (dashboard only; the worker uses source freshness from the DB). Resource settings are read-only (resources are set via `POE2L_*` env / `.env`).
- Trade listings: uniques are searched by name, everything else by base type (trade2 returns 400 for a `name` query on a non-unique); stat filters only for build rares (see Build import), cheapest 10, online sellers. A unique with no online listing shows 0. Search and /live links were opened by hand on 2026-12-09. Every click makes two trade2 calls under the shared rate limiter.
- No live scan inside the app: data is hourly. Real-time cheap listings are caught only by the official trade site's live search in the user's own logged-in browser; streaming it ourselves would need POESESSID (D-001) and polling is ruled out (D-012). The Live search page builds a pre-filtered search (price cap = buy-below % of market) and links to its `/live` page. The `trade_filters.price.max` filter shape was verified live on 2026-12-09. The `/live` page was opened by hand on 2026-12-09: it loads the search in live mode for the right league. With a name-only unique query the site's item box stays empty (filters are collapsed); the query itself carries the name and price cap. A real hit was seen on 2026-12-09: a Necromantle listed at 18:23 UTC for 1 exalted appeared in the `/live` tab within about 2 minutes ("Showing 1 result"). The price cap was checked through the API only; no capped live hit was watched.
- Market listings link to the official trade search (URL format checked by hand 2026-12-09); in-game Whisper / Travel to hideout are buttons on that site, not something the app triggers (D-001).
- Demand spikes: latest point vs the median of ≥3 points older than 6 h within 48 h; threshold 20% (`SPIKE_PCT`, editable). Hourly data, so a spike shows up to an hour late.
- Dashboard Build tracker fetches pobb.in/pastebin links live when a link (not a code) is pasted.
- trade2 searches active leagues only, so the league picker lists only active leagues. Ended-league history from poe.ninja stays in the DB but is not viewable in the dashboard.
- League flags are derived from names (`HC ` prefix, `Standard`/`Hardcore`); the trade2 leagues list carries no flags. Private leagues are never in that list; they come from `POE2L_PRIVATE_LEAGUES` and are never marked ended by a sync.
- Default league: when two softcore leagues first appear in the same sync, the one GGG lists first wins (both have the same `first_seen`); pin one with `POE2L_DEFAULT_LEAGUE`.
- Worker: one at a time via a heartbeat row; a crashed worker blocks a new one for up to 3 min (`STALE_AFTER`). `start_worker.bat` restarts it after 30 s. Restore (System Health or CLI) refuses while the worker is running.
- Alerts are price-level checks every 5 min on hourly data: good for "item X crossed Y", useless for sniping a single cheap listing (use Live search for that).
- Alerts retry with exponential backoff (5, 10, 20, 40 min), up to 5 attempts; after that the alert is FAILED and kept in history. Without a webhook alerts are LOCAL (dashboard only).
- Watchlists compare the latest poe.ninja value; assets with no poe.ninja price fall back to the newest CX rate against Divine. The watchlist form itself has no dashboard test; the Settings and Alerts pages are covered by page-load tests.
- Opportunity Scores are stored hourly by the worker (`opportunity_scores`, pruned with the other price rows) and rank the Live search list; trend signals are still computed at read time.
- Opportunity Score liquidity: exchange categories use volume (10 000 in the reference currency = fully liquid), uniques use listing count (100 = fully liquid). Both scales are fixed guesses.
- Trend and forecast are a straight-line fit over the window; they do not model league-start decay or patches. Forecasts are ESTIMATED only.
- `currency_analysis` and `scan` aggregate in Python before paginating; fine for hundreds of assets per league.
- CX currency analysis reports ratios in the pair's own base/quote; Divine values come from `portfolio.divine_rates` (poe.ninja first, else the newest CX pair against Divine). Assets with neither are listed UNPRICED, never guessed.
- Paper trading was removed from the dashboard; its tables and migration stay so existing DBs keep working.
- Portfolio page removed: it could not connect to the game (stash reading needs GGG OAuth with a registered app, PoE2 support unverified; POESESSID is never used). Its tables and migration stay.
- Build page stats are Path of Building's calcs saved in the code at export time, not recomputed; the code carries DPS for the main skill only. The passive tree and keystones are not shown (the code holds node ids only). poe.ninja character links still need the pasted PoB code.
- Build import: pastebin raw URL comes from PoB's source and is not verified live; poe.ninja blocks app fetches (Cloudflare), so its links get a "paste the Import code for Path of Building" message; other build sites (maxroll, …) are rejected — paste the PoB code instead. A build item's live search goes by name for uniques and by base type for everything else. For rares a trade-site-style stat filter table lists the mods: tick one to require it, min starts at 80% of the roll (whole numbers), blank min/max = any; mods are matched to trade stat ids by exact text, so a few (e.g. "Has 3 Charm Slots") show as "Not searchable on trade". Picking many mods often finds 0 listings, so none are picked by default. Builds are kept for the browser session unless saved (per league, with an optional Divine budget). Only uniques and currency have a market price. A rare gets an ESTIMATED price (the median of the 5 cheapest listings matching the ticked mods, with the listing count) once you search for it; a saved build freezes those estimates. A budget alert only fires when every item is priced, so builds with unsearched rares stay paused. "Price all items + trade links" runs one trade2 search per item under the shared rate limiter, two calls per unpriced item and one per market-priced item, at half the trade2 budget (15 calls per 5 min), so a 19-item build with no market prices takes about 10–15 minutes; Trade/Live links exist only for searched items, because direct `?q=` trade URLs are not verified. The build total counts market prices plus these estimates and names every item it leaves out. Icons for non-uniques come from poe2wiki (one Cargo query per import); magic flasks and charms are matched to their base by name.
- Demand signals need listing counts, so only unique categories (poe2scout) qualify; exchange currency rows carry volume, not listings.
- Arbitrage is indicative: both sides are hourly aggregates, not a live order book. CX↔poe.ninja pairs: 7 hand-checked currencies (divine, exalted, chaos, alch, and the base tiers of aug, regal and transmute) plus every pair derived from a poe.ninja image name that exactly one CX path and exactly one poe.ninja item share. Tiers and levels share one icon on poe.ninja (Orb of Augmentation / Greater / Perfect, uncut gem levels, Flux levels), so those are not guessed; WIDE_SPREAD (>10%) and LOW_VOLUME (<10) thresholds are fixed for every pair. CX mid and spread are the medians of the hourly values over 24 h, so one junk hour (e.g. low 0.01 / high 10) no longer sets the price. On the real DB 37 of 71 pairs are still "Suspect data" (not counted as edges): 28 have a 0% median spread (the CX mostly prints one price per hour for them, so there is no spread to compare the gap with), and 22 show a gap above 100% (real CX-vs-poe.ninja disagreements in thin markets); some pairs are both. A 0%-spread pair within 15% of poe.ninja (`MATCH_PCT`) is shown as "No: CX matches poe.ninja" (5 pairs), leaving 32 of 71 suspect; a 0%-spread pair further off stays suspect, so single trades never become Buy/Sell signals.
- Retention deletes `price_history`/`currency_rates`/`market_snapshots` rows older than `POE2L_RETENTION_DAYS` (default 90) (plus `opportunity_scores`) daily, then VACUUMs (skipped and retried next day if the DB is busy). Old leagues are kept.
- Performance was measured on recorded fixtures plus one live smoke run on a scratch DB (FINAL_TEST_REPORT §6), not under sustained live load.
- CX backfill re-requests hours that held no rows for registered leagues (cheap, CDN-cached; noted as `ponytail:` in cx.py).

## Blocked tasks
- None.

## Needs investigation
- None.

## Security concerns
- Repository is public: `.env`, `data/`, `logs/`, backups and `*.db` are gitignored. The app never stores the user's session cookie or password.

## Workarounds
- No ladder → Build Tracker uses user-pasted build codes/links plus market demand signals.
