# Final Test Report — poe2-lightning v1.0.0, updated for v1.1.1

Date: 2026-12-03 · Branch: `develop` · Python 3.13 · Windows 11.
Every test uses recorded fixtures and temporary SQLite DBs. The only live calls are the v1.1.0 smoke run (§6), made by a script outside the repo on a scratch DB.

## 1. Full test run
- v1.1.0: `python -m pytest`: **143 passed** in about 22 s (7 new: retention, backoff, thresholds, restore UI, trade listings).
- v1.1.1: `python -m pytest`: **144 passed** (1 new case: poe.ninja empty payload without `core`).
- v1.0.0: `python -m pytest`: **136 passed** in about 20 s. The suite covers foundation, leagues, collectors, analytics, phases 6, 7 and 9, the dashboard, and end-to-end.
- New in Phase 10: `tests/test_e2e.py`. It runs the whole flow on one DB:
  - `alembic upgrade head` on a fresh temp DB.
  - `worker.build` registers every job plus the heartbeat.
  - The leagues, ninja, CX, alerts and backup jobs run once each with a fake client that serves the recorded fixtures.
  - Every dashboard page (14) then loads in Streamlit AppTest against that DB without an exception.

## 2. Verification
| Area | Result | Evidence |
|---|---|---|
| League separation | PASS | E2E: poe.ninja answers only for *Runes of Aldur*, so `price_history` holds rows for that league alone. The default league (*Forbidden Rites*) gets none. The dashboard preselects the default league. Earlier suites cover `league_select` isolation, composite FKs, and arbitrage never crossing leagues. |
| Sources | PASS | E2E: requests for other leagues, types and hours 404. These are recorded in `source_status` (`consecutive_failures > 0`), and every job still returns success. Collector tests cover payload validation, empty `lines` and rate limits. |
| Recovery | PASS | Existing tests: restore round trip, corrupt backup rejected with the live DB untouched, a crashed job contained, a duplicate worker refused until the heartbeat is stale or stopped. E2E: one integrity-checked backup is written, and the worker ends in state STOPPED. |
| Windows scripts | PASS after fix | Reviewed statically; they were not run, because running them would make live calls against the real `data/` DB. Bug fixed in `start_all.bat` (see §4). `start_worker.bat`: alembic, then a restart loop (exit 0 stops it, exit 3 means another worker, anything else restarts after 30 s). `start_dashboard.bat`: alembic, then streamlit. |

## 3. Performance (fixtures, one process, this PC)
| Measure | Value |
|---|---|
| First worker cycle, CPU / wall | leagues 0.02 / 0.01 s · ninja 0.14 / 0.29 s · cx (720-hour backfill, all but 1 hour 404) 0.55 / 1.49 s · alerts 0.00 s · backup 0.02 s |
| One hourly ninja cycle, CPU | ≈ 0.13 s (24 cycles: 3.19 s) |
| Peak RAM (working set) | 78 MB after imports, 82 MB after 25 cycles |
| Dashboard | 14 pages in AppTest in under 4 s on top of the worker run. The slowest single page is about 0.65 s. |
| DB size | 216 KiB right after migrations. Each new hourly ninja cycle adds 1.8 KiB for 5 price rows plus 2 snapshots, about 0.27 KiB per row including indexes. Identical payloads add nothing (`raw_hash` dedupe). |
| DB growth, live (**ESTIMATED**) | 6 active leagues × 23 poe.ninja types × ~50 lines (assumed) × 0.27 KiB ≈ 1.8 MB per hour, so roughly **40 MB per day**. CX hourly rates add a little more. Since v1.1.0, a daily retention job prunes price history older than `POE2L_RETENTION_DAYS` (default 90). |

The figures were measured with a script (stdlib `time.process_time` and Win32 `GetProcessMemoryInfo`). The script is not part of the repo. Live load (real payload sizes, network latency) was not measured.

## 4. Bugs fixed in Phase 10
- `start_all.bat` opened both windows with `cmd /c`. A window closed as soon as its script ended, so "Another worker is already running" and alembic errors vanished unread. Both scripts also ran `alembic upgrade` at the same time, which races on a pending migration. Now it migrates once (pausing on error) and opens both windows with `cmd /k`.
- Docs drift: ARCHITECTURE listed tables that were never built and missed four modules. README promised trade-site links and copy-whisper, which are not built. Both are corrected.

## 5. Deferred / not covered
- The live run was a single smoke pass (§6), not sustained load. Real-world DB growth past one cycle is still ESTIMATED.
- The `.bat` scripts were reviewed, not executed.
- Private leagues are not registered (KNOWN_ISSUES).

## 6. Live smoke run (v1.1.0)
2026-12-03, default league *Forbidden Rites*. Scratch DB and dirs in a temp folder (not `data/`), Discord webhook disabled. The script lives outside the repo.

| Step | Result |
|---|---|
| alembic upgrade head | OK |
| Leagues (trade2) | OK, 0.2 s |
| poe.ninja, all 23 types, one league | 22 types returned rows; Omens answered "no data for league", recorded as a source failure, nothing raised. 1305 price rows in 22.1 s |
| GGG CX, one hour | 1856 rates in 0.7 s |
| DB size after one cycle | 1152 KiB after a WAL checkpoint, about 0.8 KiB per stored row |
| Trade listings | **Bug found and fixed.** A `name` query for a non-unique (*Expedition Tablet*) returned HTTP 400. Non-uniques now query by base `type`. Re-run: tablet 146 listed, currency 43, both returning 10 rows with whispers; uniques by name: *Grand Spectrum* 3, *Mageblood* 6. One 429 from trade2 was absorbed by the client's retry. |
