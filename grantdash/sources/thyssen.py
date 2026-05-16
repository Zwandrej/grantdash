from __future__ import annotations

import datetime as dt
import re
from html.parser import HTMLParser

from grantdash.utils.http import fetch_text


_BASE = "https://www.fritz-thyssen-stiftung.de"
_HOME = "https://www.fritz-thyssen-stiftung.de/"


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
        text = " ".join(self._parts).replace("\u00a0", " ")
        text = " ".join(text.split())
        self._parts = []
        if text:
            self.lines.append(text)


def fetch_thyssen_calls(now_iso: str) -> list[dict]:
    html = fetch_text(_HOME)
    p = _TextLines()
    p.feed(html)
    p.close()

    deadlines: list[tuple[str, str]] = []
    in_section = False
    for line in p.lines:
        if "Nächste Fristen" in line:
            in_section = True
            continue
        if in_section:
            if line.lower().startswith("aktuelle information"):
                break
            m = re.match(r"^(.*?):\s*([0-9]{1,2})\.\s*([0-9]{1,2})\.\s*([0-9]{4})$", line)
            if m:
                label = m.group(1).strip()
                day = int(m.group(2))
                month = int(m.group(3))
                year = int(m.group(4))
                try:
                    date_iso = dt.date(year, month, day).isoformat()
                    deadlines.append((label, date_iso))
                except ValueError:
                    continue

    mapping = {
        "Tagungsanträge": f"{_BASE}/foerderung/foerderarten/tagungen/",
        "Projektanträge": f"{_BASE}/foerderung/foerderarten/projektfoerderung/",
        "ThyssenLesezeit": f"{_BASE}/foerderung/foerderarten/thyssenlesezeit/",
    }

    calls: list[dict] = []
    for label, date_iso in deadlines:
        url = mapping.get(label, _HOME)
        title = f"Fritz Thyssen Stiftung: {label}"
        calls.append(
            {
                "id": f"thyssen:{label}",
                "source": "thyssen",
                "title": title,
                "summary": "Deadline as listed under “Nächste Fristen”.",
                "url": url,
                "status": "open",
                "opened_on": None,
                "deadline_on": date_iso,
                "deadline_text": date_iso,
                "max_funding_eur": None,
                "geography": "DE",
                "funder": "Fritz Thyssen Stiftung",
                "programme": None,
                "raw_json": None,
                "updated_at": now_iso,
            }
        )

    return calls

