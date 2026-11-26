"""SFOE / BFE reservoir level ingestion Lambda (Bronze).

Downloads the weekly reservoir statistics of the Swiss Federal Office of
Energy (opendata.swiss dataset ogd17, "Füllungsgrad der Speicherseen").
The CSV always contains the full history since 2000 (one row per week,
Sunday 24:00), split into the regions Wallis, Graubünden, Tessin and
übrige Schweiz, as stored energy and maximum capacity in GWh.

Because each download is a complete snapshot, no backfill is needed.
Stored unchanged as
    raw/sfoe/dataset=reservoir_levels/ingest_date=YYYY-MM-DD/
        ogd17_fuellungsgrad_speicherseen_<ingestStamp>.csv

Environment variables: BUCKET (required), SFOE_URL (optional override)
"""

from __future__ import annotations

import os
from datetime import date

import ingest_utils as iu

STALE_AFTER_DAYS = 21  # weekly statistic: warn when the newest week is > 3 weeks old

LOG = iu.LOG
# BFE moved the file in autumn 2026; the old uvek-gis.admin.ch copy stopped at 2026-09-28.
DEFAULT_URL = "https://www.bfe-ogd.ch/ogd17/ogd17_fuellungsgrad_speicherseen.csv"


def lambda_handler(event, context):
    url = os.environ.get("SFOE_URL", DEFAULT_URL)
    LOG.info("Start: %s", url)
    results = []
    try:
        body = iu.http_get(url)
        lines = body.decode("utf-8", errors="replace").strip().splitlines()
        last_week = lines[-1].split(",")[0] if len(lines) > 1 else None
        key = (f"raw/sfoe/dataset=reservoir_levels/{iu.ingest_partition()}/"
               f"ogd17_fuellungsgrad_speicherseen_{iu.ingest_stamp()}.csv")
        iu.put_raw(key, body, "text/csv", {"source-url": url, "last-week": last_week})
        age_days = None
        try:
            age_days = (iu.now_utc().date() - date.fromisoformat(last_week)).days
            if age_days > STALE_AFTER_DAYS:
                LOG.warning("SFOE data is stale: last week %s is %d days old "
                            "(source not updated; check BFE/opendata.swiss)", last_week, age_days)
        except (TypeError, ValueError):
            LOG.warning("Could not read the last week from the file: %r", last_week)
        results.append({"item": "reservoir_levels", "status": "ok", "rows": len(lines) - 1,
                        "last_week": last_week, "age_days": age_days})
    except Exception as err:
        LOG.exception("Failed reservoir_levels")
        results.append({"item": "reservoir_levels", "status": "error", "error": str(err)[:200]})
    return iu.finish("sfoe", results)
