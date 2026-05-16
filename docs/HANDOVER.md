# GrantDash handover (student assistant)

This file is the “start here” guide for maintaining and extending GrantDash after initial MVP delivery.

## What this project is

GrantDash is a local web app that:
- fetches funding calls from multiple sources (some via APIs, some via HTML scraping),
- stores them in a local SQLite DB (`./data/grants.db`),
- provides keyword search + filters in a browser UI,
- optionally ranks calls against pasted CV text using embeddings (Ollama local or OpenAI cloud).

## Day-1 checklist

1) Make sure the app runs
- `cd /Users/ajz/Desktop/notes/Work/Coxed`
- `python3 app.py serve`
- Open `http://127.0.0.1:8765/`

2) Make sure refresh works
- In the UI, select one source (e.g. `FFG`) and click **Update database**
- Confirm the per-source status bar reaches **done**

3) Make sure AI matching works (optional)
- Paste CV text and click **Find matches**
- If using Ollama, ensure `ollama` is running locally.

## Common workflows

### Refresh / update the cache
UI:
- Select sources → click **Update database**
- Use **Refresh depth** to control how deep the scraper scans:
  - `3 pages`: fast, good for frequent updates
  - `10 pages`: deeper backfill
  - `All pages`: full scan (slow)

CLI:
- Refresh everything: `python3 app.py refresh`
- Refresh a single source: `python3 app.py refresh --source ffg`
- Backfill scan: `python3 app.py refresh --source eu --max-pages 0`

### Keyword search
- Use the search box + checkboxes and status filter.
- Results are served from SQLite + FTS (full-text search).

### “Match my CV to calls”
- Paste CV text → click **Find matches**
- Choose provider:
  - `Ollama (local)`: no cloud dependency
  - `OpenAI (cloud)`: faster, requires `OPENAI_API_KEY`
- Turn off **Explain matches** to speed it up.

## Where things live (code map)

- CLI entry: `app.py`
- Web server (API + static): `grantdash/server.py`
- Database schema + queries: `grantdash/db.py`
- Refresh orchestration: `grantdash/refresh.py`
- Sources:
  - EU: `grantdash/sources/eu_ft_portal.py`
  - FFG: `grantdash/sources/ffg.py`
  - FWF: `grantdash/sources/fwf.py`
  - VolkswagenStiftung: `grantdash/sources/vw.py`
  - Thyssen: `grantdash/sources/thyssen.py`
- AI:
  - Matching logic: `grantdash/match.py`
  - OpenAI HTTP client: `grantdash/ai/openai_api.py`
  - Ollama HTTP client: `grantdash/ai/ollama_api.py`
- Frontend:
  - HTML: `static/index.html`
  - CSS: `static/styles.css`
  - JS: `static/app.js`

## Troubleshooting quick hits

### “Update database” stays queued forever
- Restart the server (stop with `Ctrl+C`, then `python3 app.py serve`).
- Hard-reload the browser tab.

### Refresh fails with network/DNS errors
- The scrapers require internet access.
- Check you can open the relevant site in your normal browser.
- Try reducing sources and refreshing one source at a time.

### AI matching is slow
- Turn off **Explain matches**.
- Reduce sources temporarily (e.g. EU only).
- For Ollama: confirm the server is running: `curl http://localhost:11434/api/version`

### AI matching errors
- OpenAI: set `OPENAI_API_KEY` (server-side environment variable).
- Ollama: start Ollama + pull models; then set `GRANTDASH_AI_PROVIDER=ollama`.

## When adding or fixing a source

1) Start with the source module in `grantdash/sources/`.
2) Prefer parsing the *listing page* first (title/link/deadline/status).
3) Only scrape detail pages if you need extra fields.
4) Ensure every call has a stable `id` prefix, e.g. `ffg:<url>`, `vw:<url>`.
5) Use `updated_at`, `first_seen_at`, `last_seen_at` consistently (refresh code sets these).

See `docs/SOURCES.md` for per-source details and known limitations.

