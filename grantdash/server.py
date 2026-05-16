from __future__ import annotations

import datetime as dt
import json
import os
import posixpath
import threading
import time
import urllib.parse
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from grantdash.db import list_profiles, search_calls, upsert_profile
from grantdash.refresh import refresh_one_source_returning
from grantdash.match import match_calls


def run_server(host: str, port: int, db_path: str) -> None:
    static_dir = Path(__file__).resolve().parent.parent / "static"
    static_dir = static_dir.resolve()

    jobs: dict[str, dict] = {}
    jobs_lock = threading.Lock()

    def _start_refresh_job(sources: list[str], max_pages: int) -> str:
        job_id = f"job_{int(time.time() * 1000)}_{threading.get_ident()}"
        with jobs_lock:
            jobs[job_id] = {
                "id": job_id,
                "status": "running",
                "sources": sources,
                "max_pages": max_pages,
                "started_at": int(time.time()),
                "sources_status": {s: {"status": "queued"} for s in sources},
            }

        def runner() -> None:
            try:
                total_upserted = 0
                per_source: dict[str, object] = {}

                for s in sources:
                    with jobs_lock:
                        jobs[job_id]["sources_status"][s] = {"status": "running"}

                    res = refresh_one_source_returning(
                        db_path=db_path,
                        source=s,
                        max_pages=max_pages,
                        now_iso=dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
                    )
                    per_source[s] = res
                    if "upserted" in res and isinstance(res["upserted"], int):
                        total_upserted += int(res["upserted"])

                    with jobs_lock:
                        if "error" in res:
                            jobs[job_id]["sources_status"][s] = {"status": "error", "error": res.get("error")}
                        else:
                            jobs[job_id]["sources_status"][s] = {
                                "status": "done",
                                "fetched": res.get("fetched", 0),
                                "upserted": res.get("upserted", 0),
                            }

                result = {"upserted": total_upserted, "sources": per_source}
                with jobs_lock:
                    jobs[job_id]["status"] = "done"
                    jobs[job_id]["result"] = result
                    jobs[job_id]["finished_at"] = int(time.time())
            except Exception as e:
                with jobs_lock:
                    jobs[job_id]["status"] = "error"
                    jobs[job_id]["error"] = repr(e)
                    jobs[job_id]["finished_at"] = int(time.time())

        t = threading.Thread(target=runner, daemon=True)
        t.start()
        return job_id

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, obj: object, status: int = 200) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, body: bytes, content_type: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            # Local dev: avoid stale UI bundles after code changes.
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/api/health":
                self._send_json({"ok": True})
                return

            if parsed.path == "/api/search":
                qs = urllib.parse.parse_qs(parsed.query)
                q = (qs.get("q", [""])[:1] or [""])[0]
                srcs = (qs.get("source", []) or None)  # multi
                status = (qs.get("status", [None])[:1] or [None])[0]
                limit = _clamp_int((qs.get("limit", ["25"])[:1] or ["25"])[0], 1, 100)
                offset = _clamp_int((qs.get("offset", ["0"])[:1] or ["0"])[0], 0, 10_000)

                total, items = search_calls(
                    db_path=db_path,
                    q=q,
                    sources=srcs,
                    status=status,
                    limit=limit,
                    offset=offset,
                )
                self._send_json({"total": total, "items": items})
                return

            if parsed.path == "/api/refresh/status":
                qs = urllib.parse.parse_qs(parsed.query)
                job_id = (qs.get("id", [""])[:1] or [""])[0]
                with jobs_lock:
                    job = jobs.get(job_id)
                if not job:
                    self._send_json({"error": "unknown_job"}, status=404)
                    return
                self._send_json(job)
                return

            if parsed.path == "/api/profiles":
                self._send_json({"items": list_profiles(db_path)})
                return

            self._serve_static(parsed.path)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/api/refresh":
                length = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except Exception:
                    self._send_json({"error": "invalid_json"}, status=400)
                    return

                sources = payload.get("sources")
                if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
                    sources = ["ffg", "eu"]

                max_pages = payload.get("max_pages", 3)
                try:
                    max_pages = int(max_pages)
                except Exception:
                    max_pages = 3
                max_pages = max(0, min(10_000, max_pages))

                job_id = _start_refresh_job(sources=sources, max_pages=max_pages)
                self._send_json({"job_id": job_id})
                return

            if parsed.path == "/api/profile":
                length = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except Exception:
                    self._send_json({"error": "invalid_json"}, status=400)
                    return

                profile_id = payload.get("id")
                if not isinstance(profile_id, str) or not profile_id.strip():
                    profile_id = str(uuid.uuid4())
                name = payload.get("name")
                if name is not None and not isinstance(name, str):
                    name = None
                cv_text = payload.get("cv_text")
                if not isinstance(cv_text, str) or not cv_text.strip():
                    self._send_json({"error": "missing_cv_text"}, status=400)
                    return

                now = dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
                upsert_profile(db_path, profile_id=profile_id, name=name, cv_text=cv_text, now_iso=now)
                self._send_json({"id": profile_id})
                return

            if parsed.path == "/api/match":
                length = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except Exception:
                    self._send_json({"error": "invalid_json"}, status=400)
                    return

                cv_text = payload.get("cv_text")
                if not isinstance(cv_text, str) or not cv_text.strip():
                    self._send_json({"error": "missing_cv_text"}, status=400)
                    return

                sources = payload.get("sources")
                if isinstance(sources, list) and all(isinstance(s, str) for s in sources):
                    sources_list = sources
                else:
                    sources_list = None

                status = payload.get("status")
                if status is not None and not isinstance(status, str):
                    status = None

                candidates_limit = int(payload.get("candidates_limit", 500))
                candidates_limit = max(50, min(5000, candidates_limit))

                top_k = int(payload.get("top_k", 25))
                top_k = max(5, min(100, top_k))

                embedding_model = str(payload.get("embedding_model", os.environ.get("GRANTDASH_EMBED_MODEL", "text-embedding-3-small")))
                explain = bool(payload.get("explain", True))
                provider = str(payload.get("provider", os.environ.get("GRANTDASH_AI_PROVIDER", "") or "")).strip().lower()
                if not provider:
                    provider = "openai" if (os.environ.get("OPENAI_API_KEY") or os.environ.get("GRANTDASH_OPENAI_API_KEY")) else "ollama"

                if provider == "ollama":
                    embedding_model = str(payload.get("embedding_model", os.environ.get("GRANTDASH_OLLAMA_EMBED_MODEL", "embeddinggemma")))
                    explain_model = os.environ.get("GRANTDASH_OLLAMA_CHAT_MODEL", "gemma3") if explain else None
                else:
                    embedding_model = str(payload.get("embedding_model", os.environ.get("GRANTDASH_EMBED_MODEL", "text-embedding-3-small")))
                    explain_model = os.environ.get("GRANTDASH_EXPLAIN_MODEL", "gpt-4.1-mini") if explain else None
                explain_top_k = int(payload.get("explain_top_k", 5))
                explain_top_k = max(0, min(20, explain_top_k))

                try:
                    items = match_calls(
                        db_path=db_path,
                        cv_text=cv_text,
                        sources=sources_list,
                        status=status,
                        candidates_limit=candidates_limit,
                        top_k=top_k,
                        provider=provider,
                        embedding_model=embedding_model,
                        explain_model=explain_model,
                        explain_top_k=explain_top_k,
                    )
                except Exception as e:
                    msg = repr(e)
                    if "Missing OPENAI_API_KEY" in msg:
                        self._send_json({"error": "missing_openai_api_key", "detail": msg}, status=400)
                        return
                    if "Ollama request failed" in msg or "Ollama HTTP" in msg:
                        self._send_json({"error": "ollama_unavailable", "detail": msg}, status=400)
                        return
                    self._send_json({"error": "match_failed", "detail": msg}, status=500)
                    return

                self._send_json({"provider": provider, "embedding_model": embedding_model, "explain_model": explain_model, "items": items})
                return

            if parsed.path != "/api/refresh":
                self._send_bytes(b"Not found", "text/plain; charset=utf-8", status=404)
                return

        def _serve_static(self, raw_path: str) -> None:
            path = raw_path.split("?", 1)[0].split("#", 1)[0]
            path = posixpath.normpath(urllib.parse.unquote(path))
            if path in ("/", "."):
                path = "/index.html"

            full = (static_dir / path.lstrip("/")).resolve()
            if not str(full).startswith(str(static_dir) + os.sep):
                self._send_bytes(b"Not found", "text/plain; charset=utf-8", status=404)
                return

            if not full.exists() or not full.is_file():
                self._send_bytes(b"Not found", "text/plain; charset=utf-8", status=404)
                return

            content_type = _guess_content_type(full.name)
            self._send_bytes(full.read_bytes(), content_type)

        def log_message(self, fmt: str, *args: object) -> None:  # noqa: A003
            return

    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"GrantDash running on http://{host}:{port}/")
    httpd.serve_forever()


def _guess_content_type(name: str) -> str:
    lower = name.lower()
    if lower.endswith(".html"):
        return "text/html; charset=utf-8"
    if lower.endswith(".css"):
        return "text/css; charset=utf-8"
    if lower.endswith(".js"):
        return "application/javascript; charset=utf-8"
    if lower.endswith(".json"):
        return "application/json; charset=utf-8"
    if lower.endswith(".svg"):
        return "image/svg+xml"
    return "application/octet-stream"


def _clamp_int(value: str, lo: int, hi: int) -> int:
    try:
        n = int(value)
    except ValueError:
        return lo
    return max(lo, min(hi, n))
