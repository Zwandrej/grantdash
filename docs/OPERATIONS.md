# Operations (refreshing, scheduling, DB care)

## Refresh strategy

Two knobs affect “how much data you have locally”:

1) Refresh frequency (how often you run it)
2) Refresh depth (`max_pages` / UI “Refresh depth”)

Recommended pattern:
- Run a small refresh daily (fast): `max_pages=3`
- Run a deeper backfill weekly/monthly: `max_pages=10` or `0` (“all pages”)

If you worry about missing upcoming calls:
- ensure the scraper includes both `open` and `forthcoming` where possible (FFG does),
- increase refresh frequency,
- do occasional full backfills.

## Running refresh

UI:
- Select sources → **Update database**
- Watch per-source progress bars

CLI:
- Everything: `python3 app.py refresh`
- Single source: `python3 app.py refresh --source vw`
- Backfill: `python3 app.py refresh --source eu --max-pages 0`

## Scheduling (optional)

If you want this to run without manual clicks:
- Use macOS `launchd` or cron-equivalent.
- Keep schedules conservative; scraping too aggressively may trigger rate limiting.

## Database location and backups

- Default DB path: `./data/grants.db` (configurable via `GRANTDASH_DB_PATH`)
- Backups: copy the file while the server is stopped (best) or use SQLite online backup tooling.

Simple manual backup:
- Stop server (`Ctrl+C`)
- Copy DB: `cp ./data/grants.db ./data/grants.db.bak`

## Logs

The server intentionally logs very little (quiet by default).
If debugging is needed, add print statements near refresh/match code paths and reproduce.

