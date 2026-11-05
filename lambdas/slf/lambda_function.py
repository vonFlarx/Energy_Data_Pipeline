"""SLF snow ingestion Lambda (Bronze).

Two sources from the WSL Institute for Snow and Avalanche Research SLF:

kind="recent" (daily schedule) - SLF Measurement API, last N days:
    https://measurement-api.slf.ch/public/api/imis/daily-snow?period_in_days=7
        daily snow depth HS and 24h new snow HN_1D for all ~200 IMIS stations
    .../imis/stations, .../study-plot/stations, .../study-plot/measurements
    stored as JSON under raw/slf/dataset=<name>/ingest_date=.../

kind="historical" (one-off backfill) - SLF file download, full history:
    https://measurement-data.slf.ch/imis/data/daily_snow_values/daily_snow.csv
        (IMIS daily HS/HN_1D since 1990s, ~55 MB)
    https://measurement-data.slf.ch/study-plot/data/all-stations.csv
        (manual study plots, daily, ~90 MB)
    + both stations.csv files
    streamed to raw/slf/dataset=<name>/kind=historical/ingest_date=.../

Overlapping windows are intended: Silver keeps the latest value per
station and day. Terms of use: https://www.slf.ch (cite IMIS DOI
10.16904/envidat.406 for scientific use).

Environment variables: BUCKET (required), PERIOD_DAYS (default 7)
Event (optional): {"kind": "recent" | "historical"}
"""

from __future__ import annotations

import os

import ingest_utils as iu

LOG = iu.LOG
API = "https://measurement-api.slf.ch/public/api"
FILES = "https://measurement-data.slf.ch"


def recent_endpoints(days: int) -> dict[str, str]:
    return {
        "imis_daily_snow": f"{API}/imis/daily-snow?period_in_days={days}",
        "imis_stations": f"{API}/imis/stations",
        "studyplot_measurements": f"{API}/study-plot/measurements",
        "studyplot_stations": f"{API}/study-plot/stations",
    }


HISTORICAL_FILES = {
    "imis_daily_snow": f"{FILES}/imis/data/daily_snow_values/daily_snow.csv",
    "imis_stations": f"{FILES}/imis/stations.csv",
    "studyplot_measurements": f"{FILES}/study-plot/data/all-stations.csv",
    "studyplot_stations": f"{FILES}/study-plot/stations.csv",
}


def lambda_handler(event, context):
    event = event or {}
    kind = event.get("kind", "recent")
    ingest_ts = iu.now_utc()
    part, stamp = iu.ingest_partition(ingest_ts), iu.ingest_stamp(ingest_ts)
    LOG.info("Start: kind=%s", kind)
    results = []

    if kind == "recent":
        days = int(os.environ.get("PERIOD_DAYS", "7"))
        for name, url in recent_endpoints(days).items():
            try:
                body = iu.http_get(url, timeout=90)
                key = f"raw/slf/dataset={name}/kind=recent/{part}/{name}_{stamp}.json"
                iu.put_raw(key, body, "application/json", {"source-url": url})
                results.append({"item": name, "status": "ok", "bytes": len(body)})
            except Exception as err:
                LOG.exception("Failed %s", name)
                results.append({"item": name, "status": "error", "error": str(err)[:200]})
    elif kind == "historical":
        for name, url in HISTORICAL_FILES.items():
            try:
                key = f"raw/slf/dataset={name}/kind=historical/{part}/{name}_{stamp}.csv"
                n = iu.stream_to_s3(url, key, "text/csv", timeout=180)
                results.append({"item": name, "status": "ok", "bytes": n})
            except Exception as err:
                LOG.exception("Failed %s", name)
                results.append({"item": name, "status": "error", "error": str(err)[:200]})
    else:
        raise ValueError(f"kind must be recent or historical, got {kind}")

    return iu.finish("slf", results)
