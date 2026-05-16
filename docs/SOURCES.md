# Sources

This document explains how each data source is ingested and what limitations to expect.

General notes:
- Some funders provide no official API for calls, so we scrape public HTML pages.
- Scraping is inherently brittle: site redesigns can break parsers.
- All scrapers should be treated as “best effort” and monitored periodically.

## Source: `eu` (EU Funding & Tenders Portal)

Code: `grantdash/sources/eu_ft_portal.py`

Approach:
- Uses the search backend endpoint `api.tech.ec.europa.eu/search-api/...` with multipart form parameters.
- Fetches “grant” and “cascade” call types and status “open/forthcoming” (best-effort).

Limitations:
- This endpoint is not a clean, officially documented public API and may change.
- Metadata fields can vary between result types; deadline extraction is best-effort.

## Source: `ffg` (FFG)

Code: `grantdash/sources/ffg.py`

Approach:
- Scrapes the public FFG funding listing pages and extracts cards with an “Einreichzeitraum”.
- Classifies status:
  - “Geöffnet” → `open`
  - “Geplant” → `forthcoming`

Limitations:
- No official calls API was used.
- Deadline parsing relies on “DD.MM.YYYY - DD.MM.YYYY” text patterns.

## Source: `fwf` (FWF – calls / open submissions)

Code: `grantdash/sources/fwf.py`

Approach:
- Scrapes the German funding portfolio navigation page.
- Collects links under `/foerdern/foerderportfolio/...`.
- For each program page, finds “Einreichung” and interprets:
  - “Laufend möglich / jederzeit” → open (no deadline)
  - “DD.MM.YYYY” present → open + deadline
  - “Derzeit nicht möglich” → excluded

Limitations:
- FWF’s documented “Open API” is for funded projects/outputs, not calls; we do not use it here.
- The portfolio listing UX may be partially JS-driven; link discovery relies on the navigation page HTML.

## Source: `vw` (VolkswagenStiftung)

Code: `grantdash/sources/vw.py`

Approach:
- Scrapes the “Was wir fördern” listing pages (supports `?page=...`).
- Extracts offer cards (`h3` titles + “Mehr erfahren” links).
- Attempts to infer deadline/status from nearby text.

Limitations:
- The page structure can change; parser is deliberately conservative.
- Deadline/status logic is best-effort and may misclassify.

## Source: `thyssen` (Fritz Thyssen Stiftung)

Code: `grantdash/sources/thyssen.py`

Approach:
- Lightweight scrape of the homepage section “Nächste Fristen”.
- Creates one “call-like” record per listed deadline item.

Limitations:
- This is not a full call listing; it only captures upcoming deadline entries shown on the homepage.
- Consider extending by scraping detailed funding pages if needed.

## Adding a new source

1) Create `grantdash/sources/<source>.py` with a `fetch_<source>_calls(...)` function returning a list of call dicts.
2) Wire it in `grantdash/refresh.py` (`_fetch_source_calls` switch).
3) Add the checkbox in `static/index.html` + `static/app.js`.
4) Refresh and sanity-check:
   - call count > 0
   - titles/URLs look correct
   - deadline/status populated when possible

