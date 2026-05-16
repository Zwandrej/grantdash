from __future__ import annotations

import datetime as dt
import json
import os
from typing import Iterable

from grantdash.db import upsert_calls
from grantdash.sources.eu_ft_portal import fetch_eu_calls
from grantdash.sources.ffg import fetch_ffg_calls
from grantdash.sources.fwf import fetch_fwf_calls
from grantdash.sources.thyssen import fetch_thyssen_calls
from grantdash.sources.vw import fetch_vw_calls


def refresh_sources(db_path: str, sources: Iterable[str], max_pages: int) -> None:
    now = dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
    total = 0
    per_source: dict[str, object] = {}

    for src in sources:
        result = refresh_one_source_returning(db_path=db_path, source=src, max_pages=max_pages, now_iso=now)
        per_source[src] = result
        if "upserted" in result and isinstance(result["upserted"], int):
            total += int(result["upserted"])

    print(json.dumps({"upserted": total, "sources": per_source}, indent=2))


def refresh_sources_returning(
    *,
    db_path: str,
    sources: Iterable[str],
    max_pages: int,
) -> dict:
    """
    Same as refresh_sources(), but returns a JSON-serializable dict (for the web UI).
    """
    now = dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
    total = 0
    per_source: dict[str, object] = {}

    for src in sources:
        result = refresh_one_source_returning(db_path=db_path, source=src, max_pages=max_pages, now_iso=now)
        per_source[src] = result
        if "upserted" in result and isinstance(result["upserted"], int):
            total += int(result["upserted"])

    return {"upserted": total, "sources": per_source}


def refresh_one_source_returning(*, db_path: str, source: str, max_pages: int, now_iso: str) -> dict:
    try:
        calls = _fetch_source_calls(source=source, max_pages=max_pages, now_iso=now_iso)
        for c in calls:
            c.setdefault("first_seen_at", now_iso)
            c["last_seen_at"] = now_iso
        up = upsert_calls(db_path, calls)
        return {"fetched": len(calls), "upserted": int(up)}
    except Exception as e:
        return {"error": repr(e)}


def _fetch_source_calls(*, source: str, max_pages: int, now_iso: str) -> list[dict]:
    if source == "ffg":
        return fetch_ffg_calls(max_pages=max_pages, now_iso=now_iso)
    if source == "eu":
        api_key = os.environ.get("GRANTDASH_EU_API_KEY", "SEDIA")
        return fetch_eu_calls(api_key=api_key, max_pages=max_pages, now_iso=now_iso)
    if source == "fwf":
        return fetch_fwf_calls(max_pages=max_pages, now_iso=now_iso)
    if source == "vw":
        return fetch_vw_calls(max_pages=max_pages, now_iso=now_iso)
    if source == "thyssen":
        # Very lightweight ingest based on publicly listed "next deadlines"
        return fetch_thyssen_calls(now_iso=now_iso)
    raise ValueError(f"Unknown source: {source}")
