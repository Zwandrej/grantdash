from __future__ import annotations

import datetime as dt
import re
import urllib.parse
from html.parser import HTMLParser

from grantdash.utils.http import fetch_text


_VW_BASE = "https://www.volkswagenstiftung.de"
_VW_LIST = "https://www.volkswagenstiftung.de/de/foerderung/was-wir-foerdern"


class _VWListParser(HTMLParser):
    """
    Tokenizes the VW "Was wir fördern" page into a stream of semantic events.
    We only need enough structure to extract:
      - offer title (h3)
      - short summary (first paragraph after title)
      - link to offer ("Mehr erfahren" or "Website ...")
      - deadline-ish lines immediately before the title
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.events: list[tuple] = []

        self._in_h3 = False
        self._h3_parts: list[str] = []

        self._in_a = False
        self._a_href: str | None = None
        self._a_parts: list[str] = []

        self._in_title = False
        self._in_h2 = False
        self._h2_parts: list[str] = []

        self._text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "h3":
            self._flush_text_line()
            self._in_h3 = True
            self._h3_parts = []
            return

        if tag == "h2":
            self._flush_text_line()
            self._in_h2 = True
            self._h2_parts = []
            return

        if tag == "a":
            href = None
            for k, v in attrs:
                if k == "href" and v:
                    href = v
                    break
            self._in_a = True
            self._a_href = href
            self._a_parts = []
            return

        if tag == "br":
            self._flush_text_line()
            return

    def handle_endtag(self, tag: str) -> None:
        if tag == "h3" and self._in_h3:
            text = _norm(" ".join(self._h3_parts))
            if text:
                self.events.append(("h3", text))
            self._in_h3 = False
            self._h3_parts = []
            return

        if tag == "h2" and self._in_h2:
            text = _norm(" ".join(self._h2_parts))
            if text:
                self.events.append(("h2", text))
            self._in_h2 = False
            self._h2_parts = []
            return

        if tag == "a" and self._in_a:
            text = _norm(" ".join(self._a_parts))
            href = self._a_href
            if text and href:
                self.events.append(("link", href, text))
            self._in_a = False
            self._a_href = None
            self._a_parts = []
            return

        if tag in ("p", "li", "div", "section", "article", "header"):
            self._flush_text_line()
            return

    def handle_data(self, data: str) -> None:
        s = data.strip()
        if not s:
            return
        if self._in_h3:
            self._h3_parts.append(s)
            return
        if self._in_h2:
            self._h2_parts.append(s)
            return
        if self._in_a:
            self._a_parts.append(s)
            return
        self._text_parts.append(s)

    def close(self) -> None:
        self._flush_text_line()
        super().close()

    def _flush_text_line(self) -> None:
        if not self._text_parts:
            return
        text = _norm(" ".join(self._text_parts))
        self._text_parts = []
        if text:
            self.events.append(("text", text))


def fetch_vw_calls(max_pages: int, now_iso: str) -> list[dict]:
    calls: list[dict] = []
    seen_urls: set[str] = set()

    page_limit = max_pages if max_pages > 0 else 10_000
    for page in range(page_limit):
        url = _VW_LIST if page == 0 else _VW_LIST + "?" + urllib.parse.urlencode({"page": str(page)})
        html = fetch_text(url)
        items = _parse_vw_list_page(html, now_iso=now_iso)
        if not items:
            break
        new_count = 0
        for it in items:
            if it["url"] in seen_urls:
                continue
            seen_urls.add(it["url"])
            calls.append(it)
            new_count += 1
        if new_count == 0:
            break

    return calls


def _parse_vw_list_page(html: str, now_iso: str) -> list[dict]:
    parser = _VWListParser()
    parser.feed(html)
    parser.close()

    in_offers = False
    pending_lines: list[str] = []
    current: dict | None = None
    results: list[dict] = []

    def finish() -> None:
        nonlocal current
        if not current:
            return
        if not current.get("url"):
            current = None
            return
        if not current.get("title"):
            current = None
            return
        results.append(current)
        current = None

    for ev in parser.events:
        kind = ev[0]

        if kind == "h2":
            title = ev[1]
            if "Finden Sie hier Ihr Förderangebot" in title:
                in_offers = True
                pending_lines = []
                continue
            if "Hier finden Sie unsere beendeten Förderangebote" in title:
                finish()
                break
            continue

        if not in_offers:
            continue

        if kind == "text":
            t = ev[1]
            if current:
                if not current.get("summary") and t and not _looks_like_deadline_line(t):
                    current["summary"] = t[:800]
            else:
                # Keep a small buffer of lines; these become the "deadline context" for the next offer.
                if len(t) > 0:
                    pending_lines.append(t)
                    if len(pending_lines) > 8:
                        pending_lines = pending_lines[-8:]
            continue

        if kind == "h3":
            finish()
            title = ev[1]
            deadline_text, deadline_on, status = _infer_deadline_and_status(pending_lines)
            programme = None
            if ":" in title:
                prefix = title.split(":", 1)[0].strip()
                if prefix and len(prefix) <= 40:
                    programme = prefix

            current = {
                "id": None,  # filled when URL is known
                "source": "vw",
                "title": title,
                "summary": None,
                "url": None,
                "status": status,
                "opened_on": None,
                "deadline_on": deadline_on,
                "deadline_text": deadline_text,
                "max_funding_eur": None,
                "geography": "DE",
                "funder": "VolkswagenStiftung",
                "programme": programme,
                "raw_json": None,
                "updated_at": now_iso,
            }
            pending_lines = []
            continue

        if kind == "link" and current:
            href, text = ev[1], ev[2]
            if text.lower().startswith("mehr erfahren") or text.lower().startswith("website"):
                abs_url = urllib.parse.urljoin(_VW_BASE, href)
                current["url"] = abs_url
                current["id"] = f"vw:{abs_url}"
            continue

    finish()
    return results


_DE_MONTHS = {
    "januar": 1,
    "februar": 2,
    "märz": 3,
    "maerz": 3,
    "april": 4,
    "mai": 5,
    "juni": 6,
    "juli": 7,
    "august": 8,
    "september": 9,
    "oktober": 10,
    "november": 11,
    "dezember": 12,
}


def _infer_deadline_and_status(lines: list[str]) -> tuple[str | None, str | None, str | None]:
    if not lines:
        return None, None, None

    joined = " / ".join([_norm(x) for x in lines if _norm(x)])
    status = None
    if "Derzeit keine offene Ausschreibung" in joined:
        status = "closed"
    elif "Antragstellung jederzeit möglich" in joined or "jederzeit" in joined.lower():
        status = "open"
    else:
        status = "open"

    dates = _extract_de_dates(joined)
    deadline_on = min(dates).isoformat() if dates else None
    deadline_text = joined[:400] if joined else None
    return deadline_text, deadline_on, status


def _extract_de_dates(text: str) -> list[dt.date]:
    out: list[dt.date] = []
    # e.g. "23. Juni 2026", sometimes "5. Oktober 2026"
    for m in re.finditer(r"(\d{1,2})\.\s*([A-Za-zÄÖÜäöü]+)\s*(\d{4})", text):
        day = int(m.group(1))
        mon_raw = m.group(2).strip().lower()
        mon = _DE_MONTHS.get(mon_raw)
        if not mon and mon_raw in ("mär", "maer"):
            mon = 3
        if not mon:
            continue
        year = int(m.group(3))
        try:
            out.append(dt.date(year, mon, day))
        except ValueError:
            continue
    return out


def _looks_like_deadline_line(text: str) -> bool:
    t = text.lower()
    return ("stichtag" in t) or ("online-sprechstunde" in t) or ("antragstellung" in t)


def _norm(s: str) -> str:
    return " ".join(s.replace("\u00a0", " ").split())
