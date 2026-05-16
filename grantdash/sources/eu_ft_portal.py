from __future__ import annotations

import datetime as dt
import json
import urllib.parse

from grantdash.utils.http import fetch_multipart_json


_EU_SEARCH_ENDPOINT = "https://api.tech.ec.europa.eu/search-api/prod/rest/search"


def fetch_eu_calls(api_key: str, max_pages: int, now_iso: str) -> list[dict]:
    calls: list[dict] = []

    # Minimal filters: grant (1) + cascade calls (8), open + forthcoming.
    # Status codes used by the portal search backend (commonly observed):
    # - forthcoming: 31094501
    # - open: 31094502
    query = {
        "bool": {
            "must": [
                {"terms": {"type": ["1", "8"]}},
                {"terms": {"status": ["31094501", "31094502"]}},
            ]
        }
    }

    languages = ["en"]
    sort = {"field": "sortStatus", "order": "ASC"}

    page_limit = max_pages if max_pages > 0 else 10_000
    for page in range(1, page_limit + 1):
        params = {
            "apiKey": api_key,
            "text": "*",
            "pageSize": "50",
            "pageNumber": str(page),
        }
        try:
            data = fetch_multipart_json(
                url=_EU_SEARCH_ENDPOINT,
                params=params,
                parts={
                    "query": json.dumps(query).encode("utf-8"),
                    "languages": json.dumps(languages).encode("utf-8"),
                    "sort": json.dumps(sort).encode("utf-8"),
                },
            )
        except Exception as e:
            if page == 1:
                raise RuntimeError(f"EU fetch failed: {e!r}") from e
            break

        results = data.get("results") or []
        for r in results:
            item = _map_result(r, now_iso=now_iso)
            if item:
                calls.append(item)

        if len(results) < int(params["pageSize"]):
            break

    return calls


def _map_result(result: dict, now_iso: str) -> dict | None:
    url = result.get("url")
    if not isinstance(url, str) or not url:
        return None
    title = result.get("content") if isinstance(result.get("content"), str) else None
    meta = result.get("metadata") if isinstance(result.get("metadata"), dict) else {}

    status = _normalize_status(meta.get("status"))
    deadline_on, deadline_text = _extract_deadline(meta)
    programme = _first_str(meta.get("frameworkProgrammeTitle")) or _first_str(meta.get("frameworkProgramme"))  # best-effort
    funder = _first_str(meta.get("organisationName")) or "EU"

    summary = None
    # Some results include "description" in metadata for certain types; keep best-effort.
    for key in ("description", "topic", "callTitle", "keywords"):
        v = meta.get(key)
        if isinstance(v, str) and v.strip():
            summary = v.strip()
            break
        if isinstance(v, list) and v and isinstance(v[0], str):
            summary = ", ".join([x for x in v if isinstance(x, str)])[:800]
            break

    return {
        "id": f"eu:{url}",
        "source": "eu",
        "title": title or "EU call",
        "summary": summary,
        "url": url,
        "status": status,
        "opened_on": None,
        "deadline_on": deadline_on,
        "deadline_text": deadline_text,
        "max_funding_eur": None,
        "geography": "EU",
        "funder": funder,
        "programme": programme,
        "raw_json": json.dumps(result, ensure_ascii=False),
        "updated_at": now_iso,
    }


def _normalize_status(status_meta: object) -> str | None:
    if isinstance(status_meta, list) and status_meta and isinstance(status_meta[0], str):
        status_meta = status_meta[0]
    if isinstance(status_meta, str):
        # Sometimes numeric codes; sometimes titles.
        if status_meta == "31094502":
            return "open"
        if status_meta == "31094501":
            return "forthcoming"
        return status_meta.strip().lower()
    return None


def _extract_deadline(meta: dict) -> tuple[str | None, str | None]:
    # Portal metadata varies; try a few common keys (dates are often ISO-ish).
    for key in ("deadlineDate", "deadline", "dateEnd", "closingDate"):
        v = meta.get(key)
        if isinstance(v, list) and v and isinstance(v[0], str):
            v = v[0]
        if isinstance(v, str) and v.strip():
            iso = _to_date_iso(v.strip())
            return iso, v.strip()
    return None, None


def _to_date_iso(value: str) -> str | None:
    # Accept YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS...
    try:
        if len(value) >= 10 and value[4] == "-" and value[7] == "-":
            return value[:10]
    except Exception:
        pass
    # Also accept DD/MM/YYYY or DD.MM.YYYY (best-effort).
    for fmt in ("%d/%m/%Y", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(value[:10], fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _first_str(v: object) -> str | None:
    if isinstance(v, str) and v.strip():
        return v.strip()
    if isinstance(v, list):
        for x in v:
            if isinstance(x, str) and x.strip():
                return x.strip()
    return None
