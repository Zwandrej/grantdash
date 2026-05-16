from __future__ import annotations

import json
import os
import urllib.request
from typing import Any


class OllamaError(RuntimeError):
    pass


def embed(*, model: str, inputs: list[str]) -> list[list[float]]:
    """
    Calls Ollama POST /api/embed. Returns embeddings in input order.
    """
    host = os.environ.get("GRANTDASH_OLLAMA_HOST") or os.environ.get("OLLAMA_HOST") or "http://localhost:11434"
    url = host.rstrip("/") + "/api/embed"
    payload = {"model": model, "input": inputs}
    data = _post_json(url, payload)
    embs = data.get("embeddings")
    if not isinstance(embs, list):
        raise OllamaError(f"Unexpected /api/embed response: {data!r}")
    out: list[list[float]] = []
    for e in embs:
        if not isinstance(e, list):
            raise OllamaError(f"Unexpected embedding item: {e!r}")
        out.append([float(x) for x in e])
    if len(out) != len(inputs):
        raise OllamaError(f"Embedding count mismatch: got {len(out)} for {len(inputs)} inputs")
    return out


def chat(*, model: str, messages: list[dict[str, str]]) -> str:
    """
    Calls Ollama POST /api/chat with stream=false and returns assistant message content.
    """
    host = os.environ.get("GRANTDASH_OLLAMA_HOST") or os.environ.get("OLLAMA_HOST") or "http://localhost:11434"
    url = host.rstrip("/") + "/api/chat"
    payload = {"model": model, "messages": messages, "stream": False}
    data = _post_json(url, payload, timeout_s=180)
    msg = data.get("message")
    if isinstance(msg, dict) and isinstance(msg.get("content"), str):
        return msg["content"]
    raise OllamaError(f"Unexpected /api/chat response: {data!r}")


def _post_json(url: str, payload: dict[str, Any], timeout_s: int = 60) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        method="POST",
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read()
            text = raw.decode("utf-8", errors="replace")
            return json.loads(text)
    except urllib.error.HTTPError as e:  # type: ignore[attr-defined]
        raw = e.read() if hasattr(e, "read") else b""
        msg = raw.decode("utf-8", errors="replace")
        raise OllamaError(f"Ollama HTTP {e.code}: {msg}") from e
    except Exception as e:
        raise OllamaError(f"Ollama request failed: {e!r}") from e
