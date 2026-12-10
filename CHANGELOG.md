# Changelog

## [Unreleased] — 2026-12-10 — Build tracker: poe.ninja-style character page
- **Files:** poe2_lightning/builds.py, dashboard.py, ui_strings.py; tests/test_phase6.py, test_dashboard.py; KNOWN_ISSUES.md, ROADMAP.md, PROJECT_STATUS.md, CHANGELOG.md.
- **Changes:** an imported build now looks like a poe.ninja character page. Equipment is on the left. On the right is a stat panel: Character, Defensive, Recovery, and the main skill's DPS, hit rate and crits. Skills are shown as one card per socket group, main skill first, with gem level/quality. All of it comes from the PoB code: `builds.parse` now also returns `groups`, `stats` (PoB's own `PlayerStat` calcs) and `main` (from `mainSocketGroup`). Old saved builds without these still show item tables and gem names.
- **Tests executed:** full suite; checked in the app on Standard with pobb.in/bVP8zkO37UC4.
- **Test results:** 159 passed.

## [Unreleased] — 2026-12-10 — League picker lists only active leagues
- **Files:** poe2_lightning/dashboard.py, ui_strings.py; tests/test_dashboard.py; KNOWN_ISSUES.md, CHANGELOG.md.
- **Changes:** ended leagues can no longer be selected. Their poe.ninja history stays in the DB, but the picker lists only active leagues (today Standard and Hardcore). This replaces the ended-league notes from the two entries below: the `_tradeable` check, `TRADE_ENDED` and `ENDED_SUFFIX` are gone.
- **Tests executed:** full suite; checked the picker in the app.
- **Test results:** 159 passed.

## [Unreleased] — 2026-12-10 — Ended leagues: build tracker hint and note
- **Files:** poe2_lightning/dashboard.py, ui_strings.py; tests/test_dashboard.py; CHANGELOG.md.
- **Changes:** in an ended league the build tracker no longer points at trade actions it cannot run. The caption shows the ended-league note in place of the "pick a rare and search" hint, Buy cells show only Wiki (no "price all items for trade links"), and the item search picker is hidden.
- **Tests executed:** full suite; checked in the app on Runes of Aldur.
- **Test results:** 159 passed.

## [Unreleased] — 2026-12-10 — No trade searches in ended leagues
- **Files:** poe2_lightning/dashboard.py, ui_strings.py; tests/test_dashboard.py; KNOWN_ISSUES.md, CHANGELOG.md.
- **Changes:** trade2 searches only active leagues. Ended leagues (poe.ninja history, such as Forbidden Rites and Runes of Aldur) answered every search with HTTP 400 "Invalid query", so price-all listed every item as failed. In an ended league the live search now shows a note instead of a button, and price-all is disabled with the same note. Found while checking price-all live: trade2 currently lists only Standard and Hardcore.
- **Tests executed:** full suite.
- **Test results:** 159 passed.

## [Unreleased] — 2026-12-10 — Faster price-all for market-priced items
- **Files:** poe2_lightning/trade.py, dashboard.py; tests/test_trade.py, test_dashboard.py; KNOWN_ISSUES.md, CHANGELOG.md.
- **Changes:** `trade.listings(..., fetch=False)` makes only the search call and returns the total and the Trade/Live links with no listings. Price-all uses it for items that already have a poe.ninja price, which halves their calls. Unpriced items still fetch listings for the ESTIMATED price.
- **Tests executed:** full suite.
- **Test results:** 158 passed.

## [Unreleased] — 2026-12-10 — Build tracker: poe.ninja-style slot groups, Buy column, price-all
- **Files:** poe2_lightning/builds.py, dashboard.py, ui_strings.py; tests/test_dashboard.py; KNOWN_ISSUES.md, ROADMAP.md, PROJECT_STATUS.md.
- **Changes:** Build items keep their PoB slot and are shown in bordered groups in poe.ninja order: Weapons, Armour, Jewellery, Flasks & charms, Jewels & other. The last column is now "Buy": Wiki · Trade (current offers) · Live (live search). "Price all items + trade links" makes one trade2 search per item not searched yet, with a progress bar, and fills the Trade/Live links plus ESTIMATED prices for unpriced items; failures are listed in one warning. Links are kept per league on the build (saved builds keep them). Checked in the running app on Standard with pobb.in/bVP8zkO37UC4.
- **Tests executed:** full suite.
- **Test results:** 157 passed.

## [Unreleased] — 2026-12-10 — Build tracker: median-of-5 estimates, flask/charm icons, saved builds and budget alerts
- **Files:** poe2_lightning/budget.py (new), alerts.py, models.py, builds.py, dashboard.py, ui_strings.py; migrations/versions/0006_saved_builds.py (new); tests/test_phase9.py, test_phase6.py, test_dashboard.py, test_foundation.py; KNOWN_ISSUES.md, TECHNICAL_DECISIONS.md, ROADMAP.md, PROJECT_STATUS.md.
- **Changes:** A rare's ESTIMATED price is now the median of its 5 cheapest matching listings, shown with the listing count. Flasks and charms get icons via their poe2wiki names. Builds can be saved per league, with a name and an optional budget in Divine, then loaded or deleted. Migration 0006 adds `saved_builds` and `alerts.build_id`. The worker's alert pass raises a priority-2 alert when a saved build's total drops below its budget. It only fires when every item has a price, because a partial total always looks cheap. Alerts are deduped for 1 h and deleted along with their build. The "UNVERIFIED" trade-link labels are gone, after the links were opened by hand on 2026-12-09. Checked in the running app on Standard: saved "Amazon" with budget 1000; the toast, the paused-budget note (19 unpriced items), the saved-builds picker and Load all worked.
- **Tests executed:** full suite.
- **Test results:** 156 passed.

## [Unreleased] — 2026-12-09 — Build tracker: ESTIMATED rare prices and build total
- **Files:** poe2_lightning/dashboard.py, ui_strings.py; tests/test_dashboard.py; KNOWN_ISSUES.md, ROADMAP.md, PROJECT_STATUS.md, CHANGELOG.md.
- **Changes:** After a search for an unpriced build item (a rare), its row shows the cheapest matching listing, labelled ESTIMATED. It is kept per league for the browser session. Under the table, "Build ≈ X divine" adds up the market prices plus those estimates, in Divine through `portfolio.divine_rates`. It says how many items are ESTIMATED and names every item it could not count. Checked in the running app on Standard: Loath Horn with +Life ticked showed "1 exalted ESTIMATED", and the total went from 0 to 0.000577 divine, with 18 items not counted.
- **Tests executed:** full suite.
- **Test results:** 153 passed.

## [Unreleased] — 2026-12-09 — Build tracker: icons for every item
- **Files:** poe2_lightning/builds.py, dashboard.py; tests/test_phase6.py, tests/test_dashboard.py, tests/fixtures/wiki_icons.json (new); KNOWN_ISSUES.md, ROADMAP.md, PROJECT_STATUS.md.
- **Changes:** poe.ninja only has art for uniques, so the build import now makes one read-only poe2wiki Cargo query for the inventory icon of each item name and base. Rares, magic items and jewels get their base art; poe.ninja art still wins where both exist. Images use the wiki's direct `/images/<md5>/` path, because its bot shield blocks browsers on the Special:FilePath redirect. A failed lookup is logged and never blocks the import. Checked in the running app: all 15 icons of pobb.in/bVP8zkO37UC4 load, rare Foe Blast included (Twin Bow → Dualstring Bow art).
- **Tests executed:** full suite (the wiki answer comes from the recorded fixture).
- **Test results:** 152 passed.

## [Unreleased] — 2026-12-09 — Build tracker: trade-style stat filter table
- **Files:** poe2_lightning/dashboard.py, ui_strings.py; tests/test_dashboard.py; KNOWN_ISSUES.md, ROADMAP.md, PROJECT_STATUS.md.
- **Changes:** The mod multiselect and per-mod from/to boxes are replaced by one editable table, laid out like the trade site's stat filters: a tick box, the mod, Min and Max. Min starts at 80% of the roll; a blank Min or Max means any. Checked in the running app: Foe Gyre's 7 mods listed, +90 Life ticked with Min 72.
- **Tests executed:** full suite (the test fakes the table edit, since AppTest can't edit a data_editor).
- **Test results:** 151 passed.

## [Unreleased] — 2026-12-09 — Build tracker: from/to range per mod
- **Files:** poe2_lightning/dashboard.py, ui_strings.py; tests/test_dashboard.py; KNOWN_ISSUES.md, ROADMAP.md, PROJECT_STATUS.md.
- **Changes:** Each picked rare mod gets "from" and "to" boxes. "From" starts at 80% of the item's roll and "to" starts at 0. A 0 means any, so that bound is left out of the trade2 stat filter; with both at 0 the filter only requires the mod. Checked in the running app: Foe Gyre's +90 Life showed from 72, and "to" was set to 100.
- **Whole numbers:** the boxes take integers, and the default "from" rounds 80% of the roll down (Adds 12 to 20: mean 16 → 12). trade.py, tests/test_trade.py.
- **Tests executed:** full suite.
- **Test results:** 151 passed.

## [Unreleased] — 2026-12-09 — Build tracker: search rares by their mods
- **Files:** poe2_lightning/builds.py, trade.py, dashboard.py, ui_strings.py; tests/test_trade.py, tests/test_dashboard.py, tests/fixtures/trade2_stats.json; KNOWN_ISSUES.md, PROJECT_STATUS.md, ROADMAP.md.
- **Changes:** Build items now keep their mod lines. For a rare, "Must have these mods (rares)" lists its mods. Each picked mod becomes a trade2 stat filter with min = 80% of the roll; ids come from the verified `/api/trade2/data/stats` endpoint, cached for a day. Mods with no exact match are listed as "Not searchable on trade". Checked live on Standard: Foe Gyre with +86 to maximum Life found 714 listings, against 6765 for its base type alone.
- **Tests executed:** full suite.
- **Test results:** 151 passed.

## [Unreleased] — 2026-12-09 — Build tracker: live search per build item
- **Files:** poe2_lightning/dashboard.py, builds.py, ui_strings.py; tests/test_dashboard.py, tests/test_phase6.py; KNOWN_ISSUES.md, PROJECT_STATUS.md, ROADMAP.md.
- **Changes:** Under the build's item table, "Set up a live search" picks any item and creates a trade2 search with "Open live search" / "Open search" links. Uniques are searched by name; other items by base type. The max price defaults to 70% of the item's price. A poe.ninja link now says to paste its "Import code for Path of Building", because poe.ninja blocks app fetches. Checked in the running app: Soul Hope gave a `/live` link (1711 listings).
- **Tests executed:** full suite.
- **Test results:** 150 passed.

## [Unreleased] — 2026-12-09 — Live search: real live hit seen
- **Files:** KNOWN_ISSUES.md, ROADMAP.md, CHANGELOG.md.
- **Changes:** An uncapped Necromantle `/live` tab was left open in a normal browser. A new Necromantle listed at 18:23 UTC for 1 exalted showed up in the tab ("Showing 1 result", "listed 2 minutes ago"), matching the trade API's newest listing. The price cap was checked through the API only. No code changed.
- **Tests executed:** full suite.
- **Test results:** 148 passed.

## [Unreleased] — 2026-12-09 — Live search: `/live` page confirmed by hand
- **Files:** poe2_lightning/trade.py (comments); ROADMAP.md, KNOWN_ISSUES.md, CHANGELOG.md.
- **Changes:** The generated `/live` link opened in a normal logged-in browser and showed "Live Search: Searching…" for PoE2 Standard. The search id is a gzip+base64 copy of the query (name Bramblejack, online, price max 5 exalted). The item box on the page stays empty for a name-only unique query. No code behaviour changed.
- **Tests executed:** full suite.
- **Test results:** 148 passed.

## [Unreleased] — 2026-12-09 — Live search: price filter verified against the real trade API
- **Files:** poe2_lightning/trade.py (docstrings); ROADMAP.md, KNOWN_ISSUES.md.
- **Changes:** One anonymous trade2 search (Standard, Bramblejack) with `trade_filters.price.max = 5`, option `exalted`. The API accepted it and narrowed 163 listings to 60. The search and `/live` page could not be opened by an automated browser because of a Cloudflare bot check. That page URL stays UNVERIFIED until someone opens it by hand. No code behaviour changed.
- **Tests executed:** full suite.
- **Test results:** 148 passed.

## [Unreleased] — 2026-12-09 — Arbitrage: 0%-spread pairs that match poe.ninja read "No"
- **Files:** poe2_lightning/dashboard.py; tests/test_dashboard.py; KNOWN_ISSUES.md, PROJECT_STATUS.md.
- **Changes:** A pair whose CX prints one price per hour (0% spread) and lands within 15% of poe.ninja now shows "No: CX matches poe.ninja" in the main table instead of under suspect pairs. Further off, it stays suspect, so single trades never become Buy/Sell signals.
- **Tests executed:** full suite; verdict test covers both 0%-spread cases. Real-DB re-count.
- **Test results:** 148 passed. Suspect pairs 37 → 32 of 71.

## [Unreleased] — 2026-12-09 — Arbitrage: CX price from the window median
- **Files:** poe2_lightning/market.py; tests/test_analytics.py; KNOWN_ISSUES.md, ROADMAP.md, PROJECT_STATUS.md.
- **Changes:** `currency_analysis` now sets a CX pair's mid and spread % from the median of the priced hours over the window, not from the last hour. One junk hour (e.g. low 0.01 / high 1000) no longer sets the price. The low/high columns still show the latest hour.
- **Tests executed:** full suite; new test showing a junk last hour leaves the median mid and spread unchanged. Real-DB re-count of suspect pairs.
- **Test results:** 148 passed. Suspect arbitrage pairs went from 43 of 72 to 37 of 71; most of those left have a 0% median spread (see KNOWN_ISSUES).

## [Unreleased] — 2026-12-09 — CX↔poe.ninja mapping fix
- **Files:** poe2_lightning/signals.py; tests/test_gapfix2.py; KNOWN_ISSUES.md, ROADMAP.md.
- **Changes:** On poe.ninja, tiers and levels share one icon (Orb of Augmentation, Greater…, Perfect…), so CX "CurrencyAddModToMagic" was paired with whichever tier came last, e.g. Perfect Orb of Augmentation. A derived pair now needs a basename that is unique on both sides. The base tiers of aug, regal and transmute are pinned by hand; transmute→divine now matches poe.ninja exactly (gap 0%, volume 29k).
- **Tests executed:** full suite; the cx_to_ninja test now covers a poe.ninja tier name shared by two items. Real-DB re-count of suspect pairs.
- **Test results:** 147 passed. The remaining suspect pairs come from thin or junk CX hours (see KNOWN_ISSUES).

## [Unreleased] — 2026-12-09 — Icons in Live search, Arbitrage and Build tracker
- **Files:** poe2_lightning/dashboard.py, market.py, ui_strings.py; tests/test_dashboard.py.
- **Changes:**
  - Live search: item icons, and prices show the currency icon instead of its id.
  - Arbitrage: pairs show icon + poe.ninja name ("Omen of Bartering → Chaos Orb") instead of raw CX ids, rates show currency icons, tradeable rows sort first by gap size, and suspect pairs are moved to a folded "N pairs hidden" section.
  - Build tracker (poe.ninja style): the imported build stays on screen. It shows class/ascendancy and level, an item table (icon, name coloured by rarity, base, price or "no price", wiki link) and a skills line with gem icons. A new "Find an item" box searches every priced item in the league, like PoB's item search.
- **Tests executed:** full suite; new test for the build tracker item search. Real-DB render of Live search, Arbitrage and Build tracker: no exceptions.
- **Test results:** 147 passed.

## [Unreleased] — 2026-12-09 — Live search, forecast/demand columns, readable arbitrage
- **Files:** poe2_lightning/dashboard.py, market.py, trade.py, ui_strings.py; tests/test_dashboard.py, test_trade.py.
- **Changes:**
  - New **Live search** page (replaces Scanner): pick a category and a "buy below" % of market price. It lists the top-scored items with a buy-at price, and a picked item gets two buttons: open the official trade **live search** with that price cap, or open a normal search.
  - Market items get the same "max price" field and live-search button.
  - Market table: new **Forecast (24 h)** column (ESTIMATED; grey "weak" when confidence < 0.3) and **Demand** column (▲ % for a sudden price rise).
  - Arbitrage: one row per pair with CX rate, poe.ninja rate, gap, CX spread, volume and a plain verdict ("Sell X on CX", "No: gap smaller than the CX spread", "Suspect data: thin or mismatched pair"). Raw CX analysis sits in a folded section. Suspect rows (0% spread or a gap above 100%) are not counted as edges.
  - Removed pages: Scanner, Forecast, Demand (both now Market columns), Portfolio (cannot connect to the game; tables and migration kept).
- **Tests executed:** full suite; new tests for the forecast/demand columns, live-search price cap and links, and the arbitrage verdict. Agent-API walk on the real DB.
- **Test results:** 146 passed.

## [Unreleased] — 2026-12-09 — Tab consolidation and readability
- **Files:** poe2_lightning/dashboard.py, signals.py, tuning.py, ui_strings.py, paper.py (removed); tests/test_dashboard.py, test_e2e.py, test_phase6.py, test_phase7.py.
- **Changes:**
  - 10 pages instead of 14, with navigation as a segmented control. Snapshot, Price history, Paper trading and League comparison are removed. Currency Exchange is merged into Arbitrage, and Overview into System health, which shows exact source times ("2026-12-09 14:03 UTC · 41 min ago") instead of FRESH.
  - KPI strip on every page: newest data, demand spikes, arbitrage edges, alerts in 24 h.
  - Demand spikes: `signals.demand_spikes` flags items whose latest price is ≥20% above their 48 h baseline median. They are listed first on the Demand page.
  - Market listings: one link to the official trade search plus a price/seller table. Copy-whisper is removed.
  - Scanner caption explains why it has no live scan.
- **Tests executed:** demand spike detection (league-scoped); KPI strip; market listings link without whispers; league filter across Market/Scanner/Arbitrage; all 10 pages render. Agent-API walk of every page: no exceptions, no server warnings.
- **Test results:** 148 passed.

## [Unreleased] — 2026-12-09 — Market table in the poe2scout style
- **Files:** poe2_lightning/dashboard.py, ui_strings.py, .streamlit/config.toml, tests/test_dashboard.py.
- **Changes:**
  - The Market item table is now a static `st.table` in a bordered dark card. It has no resize handle, toolbar or grid, and uses uppercase grey headers with inline icons and sparklines.
  - An "Item details" picker below the table replaces row selection. It opens the price chart and live listings.
  - Readable prices: thousands separators, 3 significant digits, and no exponent notation for tiny values.
  - Darker background (`#0b0c0e` / `#14161b`).
- **Test results:** 158 passed.

## [Unreleased] — 2026-12-09 — Static read-only tables
- **Files:** poe2_lightning/dashboard.py, .streamlit/config.toml, tests/test_dashboard.py.
- **Changes:**
  - Overview, Settings and all list tables now use `st.table`: static, with no toolbar, sort, search or fullscreen.
  - The Market item table stays `st.dataframe`, because row selection drives the detail panel.
  - CSV download and copy are disabled app-wide (`client.disableDataExport`).

## [Unreleased] — 2026-12-09 — Market page redesign
- **Files:** poe2_lightning/dashboard.py, market.py, models.py, ninja.py, ui_strings.py, .streamlit/config.toml, migrations/versions/0005_asset_icon_url.py (new), tests/test_analytics.py, test_dashboard.py, test_e2e.py, test_gapfix2.py.
- **Features:**
  - New dark theme and top bar: brand, league picker and page tabs.
  - New Market page (the default page):
    - category list in the sidebar, with item icons
    - dense item table: icon, name, price with a currency icon, 7-day sparkline, coloured 7d change, volume, listings, Wiki link and status
    - selecting a row shows its price chart and live trade listings
  - Item icons come from poe.ninja (`assets.icon_url`, migration 0005).
- **Bugs fixed:** icons and CX names now fill from a poe.ninja payload that was already ingested. Before this, the duplicate check returned first, so an existing DB never got icons.
- **Tests executed:** `market_board` (series, change, league isolation, 7-day window); icon fill for exchange and unique payloads, including a repeat payload; dashboard and e2e tests on the new widget keys. Recorded fixtures only.
- **Test results:** 155 passed.

## [Unreleased] — 2026-12-09 — poe2scout uniques and past leagues
- **Files:** poe2_lightning/scout.py (new), ingest.py, leagues.py, market.py, ninja.py, signals.py, worker.py, dashboard.py, ui_strings.py; tests/test_collectors.py, test_e2e.py, test_gapfix2.py, test_leagues.py, test_analytics.py, test_phase6.py; fixtures scout_uniques_sanctum.json and ninja_index_state.json (new), ninja_unique_jewels.json (removed).
- **Features:**
  - Unique prices and icons now come from poe2scout (`api.poe2scout.com`, source `scout_unique`). poe.ninja has no PoE2 unique data. Prices are in divine, with listing count = poe2scout quantity.
  - Ended leagues listed by poe.ninja (`index-state`) are added to the league picker as "(ended, historical prices)". The worker collects them once, until they have price rows.
  - The Market caption names the real source of each category (poe.ninja or poe2scout).
- **Tests executed:** scout rows, paging and icons; past-league sync; e2e route for scout. Recorded fixtures only.
- **Test results:** 157 passed.

## [1.2.0] — 2026-12-09 — Known-issue fixes
- **Files:** poe2_lightning/alerts.py, analytics.py, config.py, cx.py, dashboard.py, leagues.py, market.py, models.py, ninja.py, portfolio.py, signals.py, tuning.py, ui_strings.py, worker.py, migrations/versions/0004_cx_name_and_scores.py (new), tests/test_gapfix2.py (new), tests/test_analytics.py, test_dashboard.py, test_leagues.py, test_phase9.py, docs.
- **Features:**
  - Private leagues: names in `POE2L_PRIVATE_LEAGUES` are registered from CX history (flagged private, never ended by a sync).
  - `POE2L_DEFAULT_LEAGUE` pins the dashboard's default league.
  - Score history: an hourly worker job stores Opportunity Scores (`opportunity_scores`); the Scanner page charts them per asset.
  - Arbitrage and portfolio pair CX and poe.ninja assets automatically from poe.ninja image names (`assets.cx_name`), beyond the 4 hand-checked currencies.
  - Watchlists on CX-only assets use the newest CX rate against Divine.
  - Liquidity for uniques uses listing count instead of volume.
  - Retention also prunes scores and VACUUMs the DB afterwards.
  - The dashboard writes its own log file (`logs/dashboard.log`).
- **Tests executed:** new tests for private-league registration, sync not ending private leagues, `cx_name` from poe.ninja images, derived pairs (ambiguous basenames skipped), score job → Scanner chart, CX watch fallback, default-league pin, unique liquidity. Recorded fixtures and temp DBs only. Migration 0004 round-trips and matches the models (no drift).
- **Test results:** 152 passed.

## [1.1.1] — 2026-12-07 — poe.ninja empty-payload fix
- **Files:** poe2_lightning/ninja.py, tests/test_collectors.py.
- **Bugs fixed:** poe.ninja sends `{"lines": []}` with no `core` for leagues that have no data in a category (e.g. uniques in Standard/Hardcore). The empty check ran after validation, so this was logged as a ValidationError. It now records the clean "no data for league" source error. Found in the 2026-12-07 live verification run.
- **Tests executed:** the empty-lines test now also covers the payload with no `core`.
- **Test results:** 144 passed.

## [1.1.0] — 2026-12-03 — Gap fixes
- **Files:** poe2_lightning/trade.py (new), tuning.py (new), http.py, alerts.py, worker.py, config.py, dashboard.py, ui_strings.py, tests/test_trade.py (new), tests/fixtures/trade2_search.json and trade2_fetch.json (new, anonymized), tests/test_http.py, test_collectors.py, test_dashboard.py, test_phase9.py, version bump, docs (README, ROADMAP, KNOWN_ISSUES, TECHNICAL_DECISIONS D-012, FINAL_TEST_REPORT, PROJECT_STATUS).
- **Features:**
  - Trade listings on the Price history page. On a click, the app runs a trade2 search and fetch in the selected league: the cheapest 10 online listings, each with price, seller, listing time and a ready-made whisper. The whisper sits in a code block with a copy button, and the user pastes it in game themselves. There is also a link to the trade site, marked UNVERIFIED. No trade execution, login or POESESSID is involved (D-001, D-012).
  - The HTTP client supports POST and keeps separate trade2 rate-limit buckets for each endpoint.
  - Retention: a daily worker job prunes price history older than `POE2L_RETENTION_DAYS` (default 90; 0 keeps everything).
  - Analytics thresholds are editable in Settings. Overrides are stored in `data/thresholds.json`, and per-source freshness is stored in the DB.
  - Alert delivery retries use exponential backoff (5, then 10 minutes).
  - Restore from System Health, which is refused while the worker runs.
- **Bugs fixed:** trade2 returns 400 for a `name` query on a non-unique item. Found in the live smoke run; non-uniques are now searched by base `type`.
- **Tests executed:** 7 new (retention prune, backoff schedule, thresholds save/load/reject, restore from the dashboard, trade search→fetch on recorded responses, non-unique queried by type, listings shown with whispers in the dashboard). Fixtures and temp DBs only; plus one live smoke run outside the suite (FINAL_TEST_REPORT §6).
- **Test results:** 143 passed.

## [1.0.0] — 2026-12-03 — Phase 10: Final Testing
- **Files:** tests/test_e2e.py, start_all.bat, FINAL_TEST_REPORT.md, README.md, docs/ARCHITECTURE.md, KNOWN_ISSUES.md, ROADMAP.md, PROJECT_STATUS.md, version bump (pyproject.toml, poe2_lightning/__init__.py).
- **Features:** end-to-end check on one fixture DB (alembic head → `worker.build` → leagues/ninja/CX/alerts/backup jobs with a fake client → all 14 dashboard pages). Verified league separation, source failure handling, recovery and the Windows scripts. Measured CPU, RAM and DB growth (FINAL_TEST_REPORT.md; live growth ESTIMATED). Docs synchronised with the code.
- **Deferred:** price-history retention, trade-site link + copy-whisper, editable thresholds, retry backoff, restore from the dashboard. See KNOWN_ISSUES.
- **Bugs fixed:** `start_all.bat` closed its windows on exit (`cmd /c`), hiding "another worker is running" and migration errors, and ran two concurrent `alembic upgrade`s; it now migrates once and keeps both windows open (`cmd /k`). Docs: ARCHITECTURE listed unbuilt tables and missed modules; README promised unbuilt trade-site links.
- **Tests executed:** 1 new (E2E worker → dashboard on a migrated fixture DB: league separation, source failures recorded, local alert, backup written, worker STOPPED, every page loads with the default league selected). Full suite on recorded fixtures and temp DBs only.
- **Test results:** 136 passed.

## [0.8.0] — 2026-12-03 — Phase 9: Background Worker and Alerts
- **Files:** poe2_lightning/worker.py, alerts.py, db.py (`restore_db` + restore CLI), models.py (watchlist, alerts, heartbeat), config.py (`DISCORD_WEBHOOK_URL` as a secret), dashboard.py, ui_strings.py, migrations/versions/0003_worker_and_alerts.py, start_dashboard.bat, start_worker.bat, start_all.bat, tests/test_phase9.py, tests/test_foundation.py (table list), requirements.txt + pyproject.toml (APScheduler 3.11.3), version bump, docs.
- **Features:** APScheduler worker (`python -m poe2_lightning.worker`) runs the existing collectors: leagues 6 h, poe.ninja 1 h, CX 1 h, alerts 5 min, backup daily. Every job is max_instances=1 and coalesced; a job crash is logged and contained; heartbeat every 60 s on its own thread; SIGINT/SIGTERM stop cleanly. One worker at a time: a second start exits (code 3) while the heartbeat is fresh, and takes over once it is stale (>3 min) or the last worker stopped cleanly. Watchlists per league (above/below price threshold, priority, cooldown) checked against the latest poe.ninja value; alerts dedupe on watch + condition within the cooldown, carry priority, attempts, last error and status (local/pending/delivered/failed), and keep history. Optional Discord webhook from `.env`: an alert is DELIVERED only on a 2xx response; errors are retried on the next run, up to 3 attempts, then FAILED; the URL is never logged, shown or stored in errors. Backups: integrity-checked copy with retention (existing `backup_db`), scheduled daily; `restore_db` / `python -m poe2_lightning.db restore <file>` checks the backup's integrity before replacing the DB and backs up the current DB first. Dashboard: Alerts page, watchlist editor in Settings, worker state and latest backup on System Health. Migration 0003. No trade execution (D-001).
- **Deferred:** editable analytics thresholds; retry backoff; restore from the dashboard. See KNOWN_ISSUES.
- **Bugs fixed:** —
- **Tests executed:** 11 new (threshold dedupe + cooldown, untriggered watch and league isolation, failed delivery never DELIVERED and webhook not in the error, retry then delivered / no webhook is LOCAL, delete watch removes its alerts, duplicate worker refused until stale or stopped, job crash contained, collector outage recorded, alerts job, every job max_instances=1 + coalesce, restore round-trip and corrupt backup rejected with the live DB untouched). Fixtures and temp DBs only.
- **Test results:** 135 passed.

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
