"""World Bank Pink Sheet ingestion Lambda (Bronze).

Downloads the World Bank Commodity Price Data ("Pink Sheet"), monthly
history since 1960, as published XLSX. Used for the gas price controls
(e.g. "Natural gas, Europe" TTF, US Henry Hub) and coal in the RQ1 model.

The file is a full snapshot, updated in the first days of each month, so
no backfill is needed. Stored unchanged as
    raw/worldbank/dataset=pink_sheet_monthly/ingest_date=YYYY-MM-DD/
        CMO-Historical-Data-Monthly_<ingestStamp>.xlsx

Environment variables: BUCKET (required), PINK_SHEET_URL (optional override)
"""

from __future__ import annotations

import os

import ingest_utils as iu

LOG = iu.LOG
DEFAULT_URL = ("https://thedocs.worldbank.org/en/doc/5d903e848db1d1b83e0ec8f744e55570-"
               "0350012021/related/CMO-Historical-Data-Monthly.xlsx")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def lambda_handler(event, context):
    url = os.environ.get("PINK_SHEET_URL", DEFAULT_URL)
    LOG.info("Start: %s", url)
    results = []
    try:
        body = iu.http_get(url, timeout=120)
        if not body.startswith(b"PK"):  # XLSX files are zip archives
            raise RuntimeError(f"Response is not an XLSX file (first bytes {body[:20]!r})")
        key = (f"raw/worldbank/dataset=pink_sheet_monthly/{iu.ingest_partition()}/"
               f"CMO-Historical-Data-Monthly_{iu.ingest_stamp()}.xlsx")
        iu.put_raw(key, body, XLSX, {"source-url": url})
        results.append({"item": "pink_sheet_monthly", "status": "ok", "bytes": len(body)})
    except Exception as err:
        LOG.exception("Failed pink_sheet_monthly")
        results.append({"item": "pink_sheet_monthly", "status": "error", "error": str(err)[:200]})
    return iu.finish("worldbank", results)
