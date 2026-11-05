"""ENTSO-E ingestion Lambda (Bronze).

Fetches day-ahead prices, total load and actual generation per production
type from the ENTSO-E Transparency Platform and stores each API response
unchanged in S3:

    raw/entsoe/dataset=<prices|load|generation>/zone=<ZONE>/ingest_date=YYYY-MM-DD/
        <periodStart>_<periodEnd>_<ingestStamp>.xml

Parsing to tabular form happens in the Silver step
(transformations/bronze_to_silver.py), not here.

Environment variables
---------------------
ENTSOE_TOKEN   ENTSO-E security token (required)
BUCKET         target S3 bucket (required)
ZONES          optional JSON {"CH": "10YCH-SWISSGRIDZ", ...} for price zones
LOAD_GEN_ZONE  optional EIC code for load and generation (default Switzerland)

Event (all optional)
--------------------
{"start": "2026-10-01", "end": "2026-11-01",
 "datasets": ["prices", "load", "generation"],
 "zones": {"DE_AT_LU": "10Y1001A1001A63L"}}

Without start/end the window is yesterday 00:00 UTC to the day after
tomorrow 00:00 UTC: yesterday's actuals plus tomorrow's day-ahead prices.
Note that ENTSO-E answers with whole CET delivery days, so responses can
extend beyond the requested window; Silver deduplicates.
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

import ingest_utils as iu

LOG = iu.LOG
API_URL = "https://web-api.tp.entsoe.eu/api"

# Day-ahead price bidding zones (EIC codes).
DEFAULT_ZONES = {
    "CH": "10YCH-SWISSGRIDZ",
    "DE_LU": "10Y1001A1001A82H",   # exists from 2018-10-01; before: DE_AT_LU
    "FR": "10YFR-RTE------C",
    "IT_NORD": "10Y1001A1001A73I",
}
SWISS_AREA = "10YCH-SWISSGRIDZ"
REQUEST_PAUSE_S = 1.0  # far below the 400 requests/minute limit


def fmt_entsoe(ts: datetime) -> str:
    """ENTSO-E expects yyyyMMddHHmm in UTC."""
    return ts.astimezone(timezone.utc).strftime("%Y%m%d%H%M")


def build_requests(start: datetime, end: datetime, datasets: list[str],
                   zones: dict) -> list[dict]:
    area = os.environ.get("LOAD_GEN_ZONE", SWISS_AREA)
    period = {"periodStart": fmt_entsoe(start), "periodEnd": fmt_entsoe(end)}
    reqs = []
    if "prices" in datasets:
        for name, eic in zones.items():
            reqs.append({"dataset": "prices", "zone": name,
                         "params": {"documentType": "A44", "in_Domain": eic,
                                    "out_Domain": eic, **period}})
    if "load" in datasets:
        reqs.append({"dataset": "load", "zone": "CH",
                     "params": {"documentType": "A65", "processType": "A16",
                                "outBiddingZone_Domain": area, **period}})
    if "generation" in datasets:
        reqs.append({"dataset": "generation", "zone": "CH",
                     "params": {"documentType": "A75", "processType": "A16",
                                "in_Domain": area, **period}})
    return reqs


def fetch(params: dict) -> str:
    """Call the API. 'No matching data' (HTTP 400) is returned, not raised."""
    token = os.environ["ENTSOE_TOKEN"]
    query = urllib.parse.urlencode({"securityToken": token, **params})
    try:
        # secret=token masks the token in every log line and error message
        return iu.http_get(f"{API_URL}?{query}", timeout=90, secret=token).decode("utf-8")
    except RuntimeError as err:
        msg = str(err)
        if "HTTP 400" in msg and "No matching data" in msg:
            return "<Acknowledgement_MarketDocument>No matching data</Acknowledgement_MarketDocument>"
        raise


def is_no_data(xml_text: str) -> bool:
    return "Acknowledgement_MarketDocument" in xml_text


def resolve_window(event: dict) -> tuple[datetime, datetime]:
    if event.get("start") and event.get("end"):
        start = datetime.fromisoformat(event["start"]).replace(tzinfo=timezone.utc)
        end = datetime.fromisoformat(event["end"]).replace(tzinfo=timezone.utc)
        return start, end
    today = iu.now_utc().replace(hour=0, minute=0, second=0, microsecond=0)
    return today - timedelta(days=1), today + timedelta(days=2)


def lambda_handler(event, context):
    event = event or {}
    start, end = resolve_window(event)
    datasets = event.get("datasets", ["prices", "load", "generation"])
    zones = event.get("zones") or json.loads(os.environ.get("ZONES", "null")) or DEFAULT_ZONES
    LOG.info("Start: window=%s..%s datasets=%s zones=%s", start, end, datasets, list(zones))

    ingest_ts = iu.now_utc()
    results = []
    for req in build_requests(start, end, datasets, zones):
        item = f"{req['dataset']}/{req['zone']}"
        try:
            xml_text = fetch(req["params"])
            if is_no_data(xml_text):
                LOG.warning("No data for %s %s..%s", item, start.date(), end.date())
                results.append({"item": item, "status": "no_data"})
            else:
                key = (f"raw/entsoe/dataset={req['dataset']}/zone={req['zone']}/"
                       f"{iu.ingest_partition(ingest_ts)}/"
                       f"{fmt_entsoe(start)}_{fmt_entsoe(end)}_{iu.ingest_stamp(ingest_ts)}.xml")
                iu.put_raw(key, xml_text.encode("utf-8"), "application/xml",
                           {"period-start": start.isoformat(), "period-end": end.isoformat()})
                results.append({"item": item, "status": "ok", "bytes": len(xml_text), "key": key})
        except Exception as err:  # keep going with the other requests
            LOG.exception("Failed %s", item)
            results.append({"item": item, "status": "error", "error": str(err)[:300]})
        time.sleep(REQUEST_PAUSE_S)

    summary = iu.finish("entsoe", results)
    summary["window"] = [start.isoformat(), end.isoformat()]
    return summary
