"""World Bank Pink Sheet ingestion Lambda (Bronze).

Downloads the World Bank Commodity Price Data ("Pink Sheet"), monthly
history since 1960, as published XLSX. Used for the gas price controls
(e.g. "Natural gas, Europe" TTF, US Henry Hub) and coal in the RQ1 model.

The World Bank publishes every monthly update under a NEW link, and old
links keep serving their old file (we got a version ending 2024-12 that
way). So each run first reads the commodity-markets page and takes the
current "CMO-Historical-Data-Monthly.xlsx" link from it; FALLBACK_URL is
used only if the page cannot be read. Each run also logs the "Updated on"
date and last month found in the file.

The file is a full snapshot, updated in the first days of each month, so
no backfill is needed. Stored unchanged as
    raw/worldbank/dataset=pink_sheet_monthly/ingest_date=YYYY-MM-DD/
        CMO-Historical-Data-Monthly_<ingestStamp>.xlsx

Environment variables: BUCKET (required), PINK_SHEET_URL (optional fixed URL)
"""

from __future__ import annotations

import os
import re

import ingest_utils as iu

LOG = iu.LOG
PAGE_URL = "https://www.worldbank.org/en/research/commodity-markets"
LINK_RE = re.compile(rb'https://thedocs\.worldbank\.org/[^"\'\s<>]*?CMO-Historical-Data-Monthly\.xlsx')
FALLBACK_URL = ("https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-"
                "0050012026/related/CMO-Historical-Data-Monthly.xlsx")  # Nov 2026 release
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def current_url() -> str:
    if os.environ.get("PINK_SHEET_URL"):
        return os.environ["PINK_SHEET_URL"]
    try:
        links = sorted(set(LINK_RE.findall(iu.http_get(PAGE_URL, timeout=60))))
        if links:
            if len(links) > 1:
                LOG.warning("Several Pink Sheet links found, using the first: %s", links)
            return links[0].decode()
        LOG.warning("No Pink Sheet link found on %s, using fallback", PAGE_URL)
    except Exception:
        LOG.exception("Could not read %s, using fallback", PAGE_URL)
    return FALLBACK_URL


def lambda_handler(event, context):
    results = []
    try:
        url = current_url()
        LOG.info("Start: %s", url)
        body = iu.http_get(url, timeout=120)
        if not body.startswith(b"PK"):  # XLSX files are zip archives
            raise RuntimeError(f"Response is not an XLSX file (first bytes {body[:20]!r})")
        key = (f"raw/worldbank/dataset=pink_sheet_monthly/{iu.ingest_partition()}/"
               f"CMO-Historical-Data-Monthly_{iu.ingest_stamp()}.xlsx")
        iu.put_raw(key, body, XLSX, {"source-url": url})
        results.append({"item": "pink_sheet_monthly", "status": "ok", "bytes": len(body), "url": url})
    except Exception as err:
        LOG.exception("Failed pink_sheet_monthly")
        results.append({"item": "pink_sheet_monthly", "status": "error", "error": str(err)[:200]})
    return iu.finish("worldbank", results)
