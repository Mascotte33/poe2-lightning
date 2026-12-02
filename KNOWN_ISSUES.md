# Known Issues

## API limitations
- poe.ninja PoE2 API is unofficial and undocumented; it can change without notice. Item overview types must be plural (`UniqueWeapons`).
- GGG CX history is hourly and covers completed hours only.
- trade2 search: strict IP limits (`5:10:60, 15:60:300, 30:300:1800`, plus hourly); penalties up to 1 hour. App budget ≤50%.
- All prices are indicative; no source guarantees a fill.

## Missing integrations
- PoE2 public ladder: not available (`/api/ladders` is PoE1 only).
- poe.ninja builds data: closed to third parties.
- GGG OAuth API: needs a registered application — not pursued yet.
- Trade execution: intentionally not built (TECHNICAL_DECISIONS D-001).

## Incomplete features
- Everything from Phase 3 onward (see ROADMAP.md).
- Logging setup is per process: the first component to call `setup_logging` names the log file.

- League flags are derived from names (`HC ` prefix, `Standard`/`Hardcore`); the trade2 leagues list carries no flags. Private leagues are never in that list, so they are not registered yet.
- Default league: when two softcore leagues first appear in the same sync, the one GGG lists first wins (both have the same `first_seen`).
- `sync_leagues` takes a payload; fetching it waits for the Phase 4 HTTP client.

## Blocked tasks
- None.

## Needs investigation
- PoB code / pobb.in / pastebin formats for Build Tracker (start of Phase 6).

## Security concerns
- Repository is public: `.env`, `data/`, `logs/`, backups and `*.db` are gitignored. The app never stores the user's session cookie or password.

## Workarounds
- No ladder → Build Tracker uses user-pasted build codes/links plus market demand signals.
