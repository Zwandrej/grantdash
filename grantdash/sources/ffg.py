from __future__ import annotations

import datetime as dt
import re
import urllib.parse
from html.parser import HTMLParser

from grantdash.utils.http import fetch_text


_FFG_BASE = "https://www.ffg.at"


class _AnchorTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._a_depth = 0
        self._href: str | None = None
        self._text_parts: list[str] = []
        self.links: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        href = None
        for k, v in attrs:
            if k == "href" and v:
                href = v
                break
        self._a_depth += 1
        if self._a_depth == 1:
            self._href = href
            self._text_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag != "a":
            return
        if self._a_depth == 1 and self._href:
            text = " ".join(" ".join(self._text_parts).split())
            if text:
                self.links.append((self._href, text))
        self._a_depth = max(0, self._a_depth - 1)

    def handle_data(self, data: str) -> None:
        if self._a_depth > 0:
            self._text_parts.append(data.strip())


def fetch_ffg_calls(max_pages: int, now_iso: str) -> list[dict]:
    calls: list[dict] = []
    seen_urls: set[str] = set()

    # Best-effort filter: try to request "Geöffnet" only, but fall back to filtering client-side.
    list_urls = [
        f"{_FFG_BASE}/foerderungen?f%5B0%5D=status%3A11&page={{page}}",
        f"{_FFG_BASE}/foerderungen?page={{page}}",
    ]

    page_limit = max_pages if max_pages > 0 else 10_000
    for page in range(page_limit):
        html = None
        errors: list[Exception] = []
        for template in list_urls:
            try:
                html = fetch_text(template.format(page=page))
                if html:
                    break
            except Exception as e:
                errors.append(e)
                continue
        if not html:
            if page == 0 and errors:
                raise RuntimeError(f"FFG fetch failed: {errors[-1]!r}")
            break

        parser = _AnchorTextParser()
        parser.feed(html)

        for href, text in parser.links:
            if "Einreichzeitraum" not in text:
                continue
            if "Förderung" not in text:
                continue

            status = None
            if "Geöffnet" in text or "geöffnet" in text:
                status = "open"
            elif "Geplant" in text or "geplant" in text:
                status = "forthcoming"
            else:
                continue

            url = urllib.parse.urljoin(_FFG_BASE, href)
            if url in seen_urls:
                continue
            seen_urls.add(url)

            title = _extract_title(text)
            deadline_text, deadline_on = _extract_deadline(text)
            max_funding_eur = _extract_max_funding(text)

            calls.append(
                {
                    "id": f"ffg:{url}",
                    "source": "ffg",
                    "title": title or "FFG call",
                    "summary": _extract_summary(text),
                    "url": url,
                    "status": status,
                    "opened_on": None,
                    "deadline_on": deadline_on,
                    "deadline_text": deadline_text,
                    "max_funding_eur": max_funding_eur,
                    "geography": "AT/EU",
                    "funder": "FFG",
                    "programme": None,
                    "raw_json": None,
                    "updated_at": now_iso,
                }
            )

    return calls


def _extract_title(anchor_text: str) -> str | None:
    # Cards typically start with: "<Title> <Subtitle...> Förderung Geöffnet Einreichzeitraum ..."
    parts = anchor_text.split(" Förderung ", 1)
    if len(parts) < 2:
        return None
    left = parts[0].strip()
    # Try to drop repeated subtitle by keeping only first segment before double-spaces.
    return left


def _extract_summary(anchor_text: str) -> str | None:
    if " Einreichzeitraum " not in anchor_text:
        return None
    head, tail = anchor_text.split(" Einreichzeitraum ", 1)
    # Remove title-ish prefix up to the first " Förd" token if present.
    if " Förderung " in head:
        _, head = head.split(" Förderung ", 1)
    head = head.replace("Geöffnet", "").strip()
    if not head:
        return None
    return head[:800]


def _extract_deadline(anchor_text: str) -> tuple[str | None, str | None]:
    m = re.search(r"Einreichzeitraum\s+([0-9]{2}\.[0-9]{2}\.[0-9]{4})\s*-\s*([0-9]{2}\.[0-9]{2}\.[0-9]{4})", anchor_text)
    if not m:
        return None, None
    start_s, end_s = m.group(1), m.group(2)
    deadline_text = f"{start_s} - {end_s}"
    try:
        end_dt = dt.datetime.strptime(end_s, "%d.%m.%Y").date()
        return deadline_text, end_dt.isoformat()
    except ValueError:
        return deadline_text, None


def _extract_max_funding(anchor_text: str) -> float | None:
    # Matches "Max. Förderung pro Projekt 4.300.000"
    m = re.search(r"Max\.\s*Förderung(?:\s+pro\s+Projekt)?\s+([0-9][0-9\.\,]+)", anchor_text)
    if not m:
        return None
    raw = m.group(1).replace(".", "").replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return None
