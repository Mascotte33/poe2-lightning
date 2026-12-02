# CLAUDE.md — poe2-lightning

## Start of every session
1. Read PROJECT_STATUS.md, ROADMAP.md, CHANGELOG.md, TECHNICAL_DECISIONS.md, KNOWN_ISSUES.md, GLOSSARY.md.
2. `git status`, current branch, latest commits, compare with origin.
3. Verify docs against actual code and test results — code and tests win.
4. Continue from the exact next unfinished task. Never restart completed phases.

## End of every session
Run tests → update PROJECT_STATUS, ROADMAP, CHANGELOG, KNOWN_ISSUES → review diff → secret scan → commit on `develop` → push → SESSION REPORT (phase, tasks done, files, tests + results, branch, commit hash, push status, problems, progress %, exact next task).

## Hard rules
- Project name is **poe2-lightning** everywhere.
- **No trade execution or in-game automation** (D-001). Links + copy-whisper only. Never handle the user's POESESSID/cookie or password.
- Never invent market data or endpoints. Label ESTIMATED / SIMULATED / STALE data clearly.
- Every league-dependent row and query carries `league_id`. Cross-league price differences are not arbitrage.
- Public repo: never commit `.env`, DBs, logs, backups, tokens, personal info. User-Agent contains no personal contact details.
- No force-push, history rewrite, or remote branch/repo deletion without explicit user approval.
- `main` = tested stable; work on `develop`. Tag milestones (semver).
- Tests use recorded fixtures, never live API calls.
- Keep modules small; don't scaffold ahead of the phase that needs it.
