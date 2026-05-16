from __future__ import annotations

import json
import os
import urllib.request
from typing import Any


_OPENAI_API_BASE = "https://api.openai.com/v1"


class OpenAIError(RuntimeError):
    pass


def embeddings(*, model: str, inputs: list[str]) -> list[list[float]]:
    """
    Calls POST /v1/embeddings and returns embeddings in input order.
    """
    api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("GRANTDASH_OPENAI_API_KEY")
    if not api_key:
        raise OpenAIError("Missing OPENAI_API_KEY (or GRANTDASH_OPENAI_API_KEY).")

    payload = {"model": model, "input": inputs}
    data = _post_json(
        f"{_OPENAI_API_BASE}/embeddings",
        api_key=api_key,
        payload=payload,
    )

    items = data.get("data")
    if not isinstance(items, list):
        raise OpenAIError(f"Unexpected embeddings response: {data!r}")

    out: list[list[float]] = []
    # Response is typically indexed; ensure stable ordering.
    items_sorted = sorted(items, key=lambda x: x.get("index", 0))
    for item in items_sorted:
        emb = item.get("embedding")
        if not isinstance(emb, list):
            raise OpenAIError(f"Unexpected embedding item: {item!r}")
        out.append([float(x) for x in emb])
    if len(out) != len(inputs):
        raise OpenAIError(f"Embedding count mismatch: got {len(out)} for {len(inputs)} inputs")
    return out


def response_text(*, model: str, input_text: str) -> str:
    """
    Calls POST /v1/responses and returns output_text.
    """
    api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("GRANTDASH_OPENAI_API_KEY")
    if not api_key:
        raise OpenAIError("Missing OPENAI_API_KEY (or GRANTDASH_OPENAI_API_KEY).")

    payload = {"model": model, "input": input_text}
    data = _post_json(
        f"{_OPENAI_API_BASE}/responses",
        api_key=api_key,
        payload=payload,
    )
    out = data.get("output_text")
    if isinstance(out, str):
        return out
    # Fallback: some SDKs expose text in output[].content[].text
    return _best_effort_extract_text(data) or ""


def _post_json(url: str, *, api_key: str, payload: dict[str, Any], timeout_s: int = 60) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        method="POST",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read()
            text = raw.decode("utf-8", errors="replace")
            return json.loads(text)
    except urllib.error.HTTPError as e:  # type: ignore[attr-defined]
        raw = e.read() if hasattr(e, "read") else b""
        msg = raw.decode("utf-8", errors="replace")
        raise OpenAIError(f"OpenAI HTTP {e.code}: {msg}") from e
    except Exception as e:
        raise OpenAIError(f"OpenAI request failed: {e!r}") from e


def _best_effort_extract_text(obj: Any) -> str | None:
    if not isinstance(obj, dict):
        return None
    output = obj.get("output")
    if not isinstance(output, list):
        return None
    parts: list[str] = []
    for item in output:
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for c in content:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "output_text" and isinstance(c.get("text"), str):
                parts.append(c["text"])
    if parts:
        return "\n".join(parts).strip()
    return None

