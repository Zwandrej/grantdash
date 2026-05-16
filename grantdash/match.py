from __future__ import annotations

import datetime as dt
import math

from grantdash.ai import ollama_api, openai_api
from grantdash.db import get_call_embeddings, get_candidate_calls, upsert_call_embeddings


def match_calls(
    *,
    db_path: str,
    cv_text: str,
    sources: list[str] | None,
    status: str | None,
    candidates_limit: int,
    top_k: int,
    provider: str,
    embedding_model: str,
    explain_model: str | None,
    explain_top_k: int,
) -> list[dict]:
    now = dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
    candidates = get_candidate_calls(
        db_path,
        sources=sources,
        status=status,
        limit=candidates_limit,
    )

    if not candidates:
        return []

    call_ids = [c["id"] for c in candidates if isinstance(c.get("id"), str)]
    existing = get_call_embeddings(db_path, model=embedding_model, call_ids=call_ids)

    missing_ids = [cid for cid in call_ids if cid not in existing]
    if missing_ids:
        id_to_text = {c["id"]: _call_text(c) for c in candidates if c.get("id") in missing_ids}
        vectors = _embed_many(provider, embedding_model, [id_to_text[cid] for cid in missing_ids])
        upsert_call_embeddings(
            db_path,
            model=embedding_model,
            vectors={cid: vec for cid, vec in zip(missing_ids, vectors)},
            now_iso=now,
        )
        existing.update({cid: vec for cid, vec in zip(missing_ids, vectors)})

    cv_vec = _embed_many(provider, embedding_model, [_truncate(cv_text, 20_000)])[0]
    cv_norm = _norm(cv_vec)
    if cv_norm == 0:
        return []

    scored: list[tuple[float, dict]] = []
    for c in candidates:
        cid = c.get("id")
        if not isinstance(cid, str):
            continue
        v = existing.get(cid)
        if not v:
            continue
        score = _cosine(cv_vec, cv_norm, v)
        scored.append((score, c))

    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[: max(1, top_k)]

    items: list[dict] = []
    for score, call in top:
        out = dict(call)
        out["score"] = float(score)
        items.append(out)

    if explain_model:
        for i, item in enumerate(items[: max(0, explain_top_k)]):
            item["reason"] = _explain_one(
                provider=provider,
                model=explain_model,
                cv_text=cv_text,
                call=item,
            )
    return items


def _embed_many(provider: str, model: str, texts: list[str], batch_size: int = 64) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(texts), batch_size):
        batch = [_truncate(t, 20_000) for t in texts[i : i + batch_size]]
        out.extend(_embeddings(provider=provider, model=model, inputs=batch))
    return out


def _call_text(call: dict) -> str:
    parts = []
    for k in ("title", "summary", "programme", "funder", "geography", "status", "deadline_text"):
        v = call.get(k)
        if isinstance(v, str) and v.strip():
            parts.append(f"{k}: {v.strip()}")
    return _truncate("\n".join(parts), 12_000)


def _explain_one(*, provider: str, model: str, cv_text: str, call: dict) -> str:
    prompt = (
        "You are helping match a researcher's CV to a funding call.\n"
        "Return 3 concise bullet points explaining why this call matches the CV, "
        "and 1 bullet for a potential mismatch/risk (if any). Keep it factual.\n\n"
        f"CV (paste):\n{_truncate(cv_text, 6_000)}\n\n"
        "Call:\n"
        f"Title: {call.get('title','')}\n"
        f"Programme: {call.get('programme','')}\n"
        f"Funder: {call.get('funder','')}\n"
        f"Status: {call.get('status','')}\n"
        f"Deadline: {call.get('deadline_text') or call.get('deadline_on') or ''}\n"
        f"Summary: {_truncate(str(call.get('summary') or ''), 1200)}\n"
    )
    return _explain(provider=provider, model=model, prompt=prompt).strip()


def _truncate(s: str, max_chars: int) -> str:
    s = s or ""
    if len(s) <= max_chars:
        return s
    return s[: max_chars - 20] + "\n…(truncated)…"


def _norm(v: list[float]) -> float:
    return math.sqrt(sum((x * x) for x in v))


def _cosine(a: list[float], a_norm: float, b: list[float]) -> float:
    b_norm = _norm(b)
    if a_norm == 0 or b_norm == 0:
        return 0.0
    # assume equal dims
    dot = 0.0
    for x, y in zip(a, b):
        dot += float(x) * float(y)
    return dot / (a_norm * b_norm)


def _embeddings(*, provider: str, model: str, inputs: list[str]) -> list[list[float]]:
    p = (provider or "").strip().lower()
    if p == "ollama":
        return ollama_api.embed(model=model, inputs=inputs)
    if p == "openai":
        return openai_api.embeddings(model=model, inputs=inputs)
    raise ValueError(f"Unknown AI provider: {provider}")


def _explain(*, provider: str, model: str, prompt: str) -> str:
    p = (provider or "").strip().lower()
    if p == "ollama":
        return ollama_api.chat(model=model, messages=[{"role": "user", "content": prompt}])
    if p == "openai":
        return openai_api.response_text(model=model, input_text=prompt)
    raise ValueError(f"Unknown AI provider: {provider}")
