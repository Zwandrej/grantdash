# GrantDash (local grants dashboard)

Local, self-hosted dashboard to search funding calls (Austria/EU mix) from configurable sources.

## Documentation (handover)

Start here:
- `docs/HANDOVER.md`

More:
- `docs/ARCHITECTURE.md`
- `docs/SOURCES.md`
- `docs/OPERATIONS.md`
- `docs/AI_MATCHING.md`

## Quickstart

1. Start the server:
   - `python3 /Users/ajz/Desktop/notes/Work/Coxed/app.py serve`
2. Open the UI:
   - http://127.0.0.1:8765/
3. Pull data (optional; can take a bit):
   - `python3 /Users/ajz/Desktop/notes/Work/Coxed/app.py refresh --source ffg`
   - `python3 /Users/ajz/Desktop/notes/Work/Coxed/app.py refresh --source eu`

## AI matching (cloud first)

The dashboard can rank calls against pasted CV text using OpenAI embeddings (and optionally generate short match explanations).

Setup:
- Set an API key in your shell (server-side only):
  - `export OPENAI_API_KEY="..."`  (or `GRANTDASH_OPENAI_API_KEY`)

Models:
- Embeddings: `text-embedding-3-small` via `POST /v1/embeddings`.
- Explanations: `gpt-4.1-mini` via `POST /v1/responses` (configurable).

Notes:
- Your CV text is only sent when you click **Find matches**.
- Don’t put the API key in any browser code; it must stay in environment variables on the server.

## AI matching (Ollama local)

You can run matching fully locally with Ollama:

1) Install and start Ollama (it runs a local HTTP server on `http://localhost:11434`).
2) Pull models you want to use, e.g.:
   - `ollama pull embeddinggemma` (embeddings)
   - `ollama pull gemma3` (optional explanations)
3) Start GrantDash with Ollama selected:
   - `export GRANTDASH_AI_PROVIDER=ollama`
   - `python3 app.py serve`

Environment variables:
- `GRANTDASH_AI_PROVIDER=ollama|openai` (auto-selects if unset)
- `GRANTDASH_OLLAMA_HOST` (default `http://localhost:11434`)
- `GRANTDASH_OLLAMA_EMBED_MODEL` (default `embeddinggemma`)
- `GRANTDASH_OLLAMA_CHAT_MODEL` (default `gemma3`)

Ollama endpoints used:
- `POST /api/embed` for embeddings
- `POST /api/chat` for optional explanations

## Limits / “why do I only see N results?”

There are two separate limits:

1) **How much you ingest (refresh)**: `refresh` pulls a finite number of pages per source (default `--max-pages 3`).
   - Increase it to ingest more: `python3 app.py refresh --source eu --max-pages 20`
2) **How much the UI shows per request**: the UI paginates results (25/50/100 per page). Use **Load more** to page through.

## Cache update strategy (recommended)

The safe way to avoid missing open/upcoming calls for *scraped* sources is:

- **Fetch “open + forthcoming”** (not just open), and
- **Refresh frequently** (daily/weekly depending on how often the source changes), and
- Use `--max-pages 0` occasionally as a backfill to make sure you’re not capped by paging.

Suggested cadence:
- **EU** (search backend): daily if you cache; otherwise live query + optional small cache for resilience.
- **FFG** (HTML listings): daily/2–3x per week.
- **Other funders without APIs** (HTML/PDF pages): daily/weekly depending on volume.

Backfill example (scan until exhausted):
- `python3 app.py refresh --source eu --max-pages 0`
- `python3 app.py refresh --source ffg --max-pages 0`

This project also tracks `first_seen_at` / `last_seen_at` per call in the DB so you can audit freshness.

## Sources status

Implemented:
- `eu` (EU Funding & Tenders portal-backed search)
- `ffg` (FFG HTML listing scrape)
- `fwf` (FWF portfolio program pages scrape; open submissions only)
- `vw` (VolkswagenStiftung HTML listing scrape)
- `thyssen` (Fritz Thyssen Stiftung “Nächste Fristen” scrape; lightweight)

UI placeholders (checkboxes exist, fetchers not implemented yet):
(none)

## Configuration

Environment variables:
- `GRANTDASH_DB_PATH` (default: `./data/grants.db`)
- `GRANTDASH_PORT` (default: `8765`)
- `GRANTDASH_EU_API_KEY` (default: `SEDIA`)

Notes:
- The EU source uses the same `api.tech.ec.europa.eu/search-api` endpoint that powers the Funding & Tenders Portal search (multipart/form-data). It is not an officially documented public API and may change.
- FFG currently does not advertise a public API for open calls; this project parses the public HTML pages.
