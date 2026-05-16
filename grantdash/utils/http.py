from __future__ import annotations

import json
import mimetypes
import os
import random
import string
import urllib.parse
import urllib.request
from typing import Mapping


_UA = "GrantDash/0.1 (+local; research funding dashboard)"


def fetch_text(url: str, timeout_s: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "text/html,*/*"})
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read()
        charset = _charset_from_content_type(resp.headers.get("Content-Type"))
        return raw.decode(charset, errors="replace")


def fetch_multipart_json(
    url: str,
    params: Mapping[str, str],
    parts: Mapping[str, bytes],
    timeout_s: int = 30,
) -> dict:
    boundary = "----GrantDash" + "".join(random.choice(string.ascii_letters + string.digits) for _ in range(16))
    body = _encode_multipart(boundary, parts)

    full_url = url + "?" + urllib.parse.urlencode(dict(params))
    req = urllib.request.Request(
        full_url,
        method="POST",
        data=body,
        headers={
            "User-Agent": _UA,
            "Accept": "application/json",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Content-Length": str(len(body)),
        },
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read()
        charset = _charset_from_content_type(resp.headers.get("Content-Type"))
        text = raw.decode(charset, errors="replace")
        return json.loads(text)


def _encode_multipart(boundary: str, parts: Mapping[str, bytes]) -> bytes:
    # Each part is sent as: name="<key>", Content-Type: application/json
    crlf = b"\r\n"
    out = bytearray()
    for name, payload in parts.items():
        out.extend(b"--" + boundary.encode("ascii") + crlf)
        out.extend(b'Content-Disposition: form-data; name="' + name.encode("utf-8") + b'"' + crlf)
        out.extend(b"Content-Type: application/json" + crlf)
        out.extend(crlf)
        out.extend(payload)
        out.extend(crlf)
    out.extend(b"--" + boundary.encode("ascii") + b"--" + crlf)
    return bytes(out)


def _charset_from_content_type(ct: str | None) -> str:
    if not ct:
        return "utf-8"
    parts = ct.split(";")
    for p in parts[1:]:
        p = p.strip()
        if p.lower().startswith("charset="):
            return p.split("=", 1)[1].strip() or "utf-8"
    return "utf-8"

