from __future__ import annotations

import datetime as dt
import re
import urllib.parse
from html.parser import HTMLParser

from grantdash.utils.http import fetch_text


_BASE = "https://www.fwf.ac.at"
_INDEX = "https://www.fwf.ac.at/foerdern/foerderportfolio"


class _HrefCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        for k, v in attrs:
            if k == "href" and v:
                self.hrefs.append(v)
                return


class _H1FirstPParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.h1: str | None = None
        self.p: str | None = None

        self._in_h1 = False
        self._h1_parts: list[str] = []

        self._after_h1 = False
        self._in_p = False
        self._p_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "h1" and self.h1 is None:
            self._in_h1 = True
            self._h1_parts = []
            return

        if tag == "p" and self._after_h1 and self.p is None:
            self._in_p = True
            self._p_parts = []
            return

        if tag == "br" and self._in_p:
            self._p_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "h1" and self._in_h1:
            self._in_h1 = False
            self.h1 = _norm(" ".join(self._h1_parts))
            self._after_h1 = True
            return

        if tag == "p" and self._in_p:
            self._in_p = False
            text = _norm(" ".join(self._p_parts))
            if text:
                self.p = text
            return

    def handle_data(self, data: str) -> None:
        s = data.strip()
        if not s:
            return
        if self._in_h1:
            self._h1_parts.append(s)
        elif self._in_p:
            self._p_parts.append(s)


class _TextLines(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("br",):
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        if tag in ("p", "li", "div", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6"):
            self._flush()

    def handle_data(self, data: str) -> None:
        s = data.strip()
        if s:
            self._parts.append(s)

    def close(self) -> None:
        self._flush()
        super().close()

    def _flush(self) -> None:
        if not self._parts:
            return
        text = _norm(" ".join(self._parts))
        self._parts = []
        if text:
            self.lines.append(text)


def fetch_fwf_calls(max_pages: int, now_iso: str) -> list[dict]:
    """
    Scrapes the FWF funding portfolio program pages and returns those with
    submissions currently possible (open calls / open for submissions).

    Notes:
    - The "portfolio" listing pages appear to be JS-rendered; this approach relies on
      the German portfolio navigation page, which contains stable links to program pages.
    - `max_pages` is interpreted as a budget for how many program pages to inspect:
      `max_pages * 20`. Use 0 to inspect all discovered program links.
    """

    index_html = fetch_text(_INDEX)
    hrefs = _collect_program_links(index_html)

    # Inspect a bounded number of program pages to avoid huge refresh runs.
    limit = len(hrefs) if max_pages == 0 else max_pages * 20
    calls: list[dict] = []

    for url in hrefs[:limit]:
        try:
            call = _scrape_program_page(url, now_iso=now_iso)
        except Exception:
            continue
        if call:
            calls.append(call)

    return calls


def _collect_program_links(index_html: str) -> list[str]:
    p = _HrefCollector()
    p.feed(index_html)
    p.close()

    urls: set[str] = set()
    for href in p.hrefs:
        if not href or href.startswith("#"):
            continue
        abs_url = urllib.parse.urljoin(_BASE, href)

        if "/foerdern/foerderportfolio/" not in abs_url:
            continue
        if abs_url.startswith("https://") is False:
            continue
        if abs_url.startswith(_BASE) is False:
            continue
        if abs_url.endswith("/foerdern/foerderportfolio"):
            continue
        if any(abs_url.lower().endswith(ext) for ext in (".pdf", ".doc", ".docx", ".xls", ".xlsx")):
            continue
        if "/fileadmin/" in abs_url:
            continue

        urls.add(abs_url.split("#", 1)[0])

    return sorted(urls)


def _scrape_program_page(url: str, now_iso: str) -> dict | None:
    html = fetch_text(url)

    tp = _H1FirstPParser()
    tp.feed(html)
    tp.close()

    title = tp.h1 or "FWF call"
    summary = tp.p

    lines_parser = _TextLines()
    lines_parser.feed(html)
    lines_parser.close()

    submission_text = _extract_submission_text(lines_parser.lines)
    if not submission_text:
        return None

    status, deadline_on, deadline_text = _classify_submission(submission_text)
    if status != "open" and status != "forthcoming":
        return None

    programme = _programme_from_url(url)

    return {
        "id": f"fwf:{url}",
        "source": "fwf",
        "title": title,
        "summary": summary,
        "url": url,
        "status": status,
        "opened_on": None,
        "deadline_on": deadline_on,
        "deadline_text": deadline_text,
        "max_funding_eur": None,
        "geography": "AT",
        "funder": "FWF",
        "programme": programme,
        "raw_json": None,
        "updated_at": now_iso,
    }


def _programme_from_url(url: str) -> str | None:
    try:
        path = urllib.parse.urlparse(url).path.strip("/")
        parts = path.split("/")
        # /foerdern/foerderportfolio/<channel>/<slug>
        if len(parts) >= 4 and parts[0] == "foerdern" and parts[1] == "foerderportfolio":
            return parts[2]
    except Exception:
        return None
    return None


def _extract_submission_text(lines: list[str]) -> str | None:
    # The program pages usually contain a heading "Einreichung" followed by a short value line.
    for i, line in enumerate(lines):
        if line.strip().lower() == "einreichung":
            # Find the next non-empty line
            for j in range(i + 1, min(i + 6, len(lines))):
                v = lines[j].strip()
                if v:
                    return v
    return None


_DATE_RE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")


def _classify_submission(submission_text: str) -> tuple[str | None, str | None, str | None]:
    t = submission_text.strip()
    lower = t.lower()

    if "derzeit nicht möglich" in lower or "nicht möglich" in lower:
        return "closed", None, t
    if "laufend" in lower or "jederzeit" in lower:
        return "open", None, t

    dates = []
    for m in _DATE_RE.finditer(t):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            dates.append(dt.date(y, mo, d))
        except ValueError:
            continue

    if dates:
        today = dt.date.today()
        future = [d for d in dates if d >= today]
        if future:
            deadline_on = min(future).isoformat()
            return "open", deadline_on, t
        return "closed", max(dates).isoformat(), t

    # Unknown wording; treat as open rather than dropping.
    return "open", None, t


def _norm(s: str) -> str:
    return " ".join(s.replace("\u00a0", " ").split())

