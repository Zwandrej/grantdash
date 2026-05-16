# Architecture

GrantDash is intentionally “small”:
- no external Python dependencies (stdlib only),
- a single-process Python web server,
- local SQLite database with FTS5 for keyword search,
- optional AI matching via HTTP calls (Ollama or OpenAI).

## Components

1) **Web UI** (`static/`)
- `static/index.html`: layout and copy
- `static/styles.css`: styling
- `static/app.js`: calls the backend API for search/refresh/match

2) **Backend server** (`grantdash/server.py`)
- Serves static files from `static/`
- Implements JSON API endpoints:
  - `GET /api/health`
  - `GET /api/search`
  - `POST /api/refresh`
  - `GET /api/refresh/status?id=...`
  - `POST /api/match`
  - `GET /api/profiles` (currently minimal)

3) **Database** (`grantdash/db.py`)
- `calls` table: canonical store for funding calls
- `calls_fts` (FTS5): keyword search across `title` + `summary`
- `call_embeddings` table: cached embedding vectors per call (provider-specific via `model`)
- `profiles` table: saved CV text profiles (optional)

4) **Refresh pipeline** (`grantdash/refresh.py`)
- Pulls calls from sources
- Normalizes into the `calls` schema
- Upserts into SQLite

5) **Sources** (`grantdash/sources/*.py`)
- Each source module returns a list of dicts matching the `calls` schema fields.

6) **AI matching** (`grantdash/match.py`)
- Chooses provider (`ollama` or `openai`)
- Computes embeddings for CV + calls (caches call embeddings in SQLite)
- Ranks calls using cosine similarity
- Optionally generates short explanations via chat/responses

## API contracts (high level)

### `GET /api/search`
Query params:
- `q`: keyword query (optional)
- `source`: repeatable, e.g. `source=ffg&source=eu`
- `status`: optional (`open`, `forthcoming`, …)
- `limit`: 1–100
- `offset`: >= 0

Returns:
```json
{ "total": 123, "items": [ { "id": "...", "title": "...", ... } ] }
```

### `POST /api/refresh`
Body:
```json
{ "sources": ["ffg","eu"], "max_pages": 3 }
```
Returns:
```json
{ "job_id": "job_..." }
```

### `GET /api/refresh/status?id=...`
Returns job status + per-source status:
```json
{
  "status": "running|done|error",
  "sources_status": { "ffg": { "status": "running|done|error", ... } }
}
```

### `POST /api/match`
Body:
```json
{
  "cv_text": "...",
  "sources": ["ffg","eu"],
  "status": "open",
  "provider": "ollama|openai|\"\"",
  "top_k": 25,
  "candidates_limit": 800,
  "explain": true,
  "explain_top_k": 5
}
```
Returns:
```json
{ "provider": "ollama", "items": [ { "id":"...", "score":0.42, "reason":"..." } ] }
```

## Data model (calls table)

Key columns:
- `id` (primary key): stable per source (`<source>:<url-or-key>`)
- `source`: `ffg|eu|fwf|vw|thyssen|...`
- `title`, `summary`
- `url`
- `status`: `open|forthcoming|closed|...` (best-effort)
- `deadline_on` (ISO date), `deadline_text` (raw string)
- freshness: `first_seen_at`, `last_seen_at`, `updated_at`

Notes:
- Not all sources provide all fields; missing fields are stored as `NULL`.

