# AI matching

GrantDash can rank funding calls against pasted CV text.

## What “matching” does

1) Build a text representation of each call (title/summary/programme/funder/status/deadline).
2) Compute an embedding vector for:
   - the CV paste
   - each call (cached in SQLite in `call_embeddings`)
3) Rank calls by cosine similarity.
4) Optional: generate short explanations for the top N results (“Explain matches”).

## Providers

### Ollama (local)

Pros:
- no cloud dependency
- data stays on your machine (CV is sent only to `localhost`)

Requirements:
- Ollama running locally at `http://localhost:11434`
- an embeddings model (default: `embeddinggemma`)
- optional chat model for explanations (default: `gemma3`)

Environment variables:
- `GRANTDASH_AI_PROVIDER=ollama`
- `GRANTDASH_OLLAMA_HOST` (default `http://localhost:11434`)
- `GRANTDASH_OLLAMA_EMBED_MODEL` (default `embeddinggemma`)
- `GRANTDASH_OLLAMA_CHAT_MODEL` (default `gemma3`)

### OpenAI (cloud)

Pros:
- often faster on large workloads
- higher quality explanations depending on model

Requirements:
- `OPENAI_API_KEY` (or `GRANTDASH_OPENAI_API_KEY`) set in the shell running the server

Environment variables:
- `GRANTDASH_AI_PROVIDER=openai`
- `GRANTDASH_EMBED_MODEL` (default `text-embedding-3-small`)
- `GRANTDASH_EXPLAIN_MODEL` (default `gpt-4.1-mini`)

## Privacy notes

- The CV text is only sent when the user clicks **Find matches**.
- For Ollama: CV text stays local (sent to `localhost`).
- For OpenAI: CV text is transmitted to OpenAI over HTTPS; do not include secrets.

## Performance tips

- Disable “Explain matches” for fastest results.
- Reduce the number of sources or candidates if needed.
- Embeddings are cached per call, so subsequent matches are faster.

