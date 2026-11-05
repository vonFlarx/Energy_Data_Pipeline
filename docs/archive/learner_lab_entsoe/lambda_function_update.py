"""ENTSO-E ingestion Lambda for the HSLU DW & DL project.

Fetches day-ahead prices, total load and actual generation per production
type from the ENTSO-E Transparency Platform and writes them to S3:

* raw/      the XML exactly as received (replayable, never modified)
* clean/    one parsed CSV per dataset, zone and UTC day (Athena-ready)

Only the Python standard library and boto3 are used, so the file can be
pasted directly into the Lambda console without layers or packaging.

Environment variables
---------------------
ENTSOE_TOKEN  ENTSO-E security token (required)
BUCKET        target S3 bucket name (required)
ZONES         optional JSON {"CH": "10YCH-SWISSGRIDZ", ...} for price zones
LOAD_GEN_ZONE optional EIC code for load and generation (default Switzerland)

Event (all optional)
--------------------
{"start": "2026-10-01", "end": "2026-10-08", "datasets": ["prices"]}
Without start/end the function fetches yesterday 00:00 UTC up to the day
after tomorrow 00:00 UTC, which covers yesterday's actuals and tomorrow's
day-ahead prices.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import boto3

LOG = logging.getLogger()
LOG.setLevel(logging.INFO)

API_URL = "https://web-api.tp.entsoe.eu/api"

# Bidding zones (EIC codes) used for day-ahead prices.
DEFAULT_ZONES = {
    "CH": "10YCH-SWISSGRIDZ",
    "DE_LU": "10Y1001A1001A82H",
    "FR": "10YFR-RTE------C",
    "IT_NORD": "10Y1001A1001A73I",
}
SWISS_AREA = "10YCH-SWISSGRIDZ"

REQUEST_PAUSE_S = 1.0     # stay far below the 400 requests/minute limit
MAX_RETRIES = 4
TIMEOUT_S = 60

S3 = boto3.client("s3")


# --------------------------------------------------------------------------
# Request building
# --------------------------------------------------------------------------
def build_requests(start: datetime, end: datetime, datasets: list[str]) -> list[dict]:
    """Return one request description per dataset and zone."""
    zones = json.loads(os.environ.get("ZONES", "null")) or DEFAULT_ZONES
    area = os.environ.get("LOAD_GEN_ZONE", SWISS_AREA)
    period = {"periodStart": fmt_entsoe(start), "periodEnd": fmt_entsoe(end)}
    requests = []
    if "prices" in datasets:
        for name, eic in zones.items():
            requests.append({
                "dataset": "prices", "zone": name,
                "params": {"documentType": "A44", "in_Domain": eic,
                           "out_Domain": eic, **period},
            })
    if "load" in datasets:
        requests.append({
            "dataset": "load", "zone": "CH",
            "params": {"documentType": "A65", "processType": "A16",
                       "outBiddingZone_Domain": area, **period},
        })
    if "generation" in datasets:
        requests.append({
            "dataset": "generation", "zone": "CH",
            "params": {"documentType": "A75", "processType": "A16",
                       "in_Domain": area, **period},
        })
    return requests


def fmt_entsoe(ts: datetime) -> str:
    """ENTSO-E expects yyyyMMddHHmm in UTC."""
    return ts.astimezone(timezone.utc).strftime("%Y%m%d%H%M")


# --------------------------------------------------------------------------
# HTTP with retries
# --------------------------------------------------------------------------
def fetch(params: dict) -> str:
    """Call the API with retries on rate limits and server errors."""
    query = urllib.parse.urlencode(
        {"securityToken": os.environ["ENTSOE_TOKEN"], **params})
    url = f"{API_URL}?{query}"
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with urllib.request.urlopen(url, timeout=TIMEOUT_S) as resp:
                return resp.read().decode("utf-8")
        except urllib.error.HTTPError as err:
            body = err.read().decode("utf-8", errors="replace")
            if err.code == 400 and "No matching data" in body:
                return body  # handled as "no data" by the caller
            if err.code in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES:
                wait = 2 ** attempt * 5
                LOG.warning("HTTP %s, retry %s in %ss", err.code, attempt, wait)
                time.sleep(wait)
                continue
            raise RuntimeError(f"HTTP {err.code}: {body[:300]}") from err
        except urllib.error.URLError as err:
            if attempt < MAX_RETRIES:
                time.sleep(2 ** attempt * 5)
                continue
            raise
    raise RuntimeError("unreachable")


# --------------------------------------------------------------------------
# XML parsing
# --------------------------------------------------------------------------
def local(tag: str) -> str:
    """Strip the XML namespace from a tag name."""
    return tag.rsplit("}", 1)[-1]


def child(elem: ET.Element, name: str) -> ET.Element | None:
    for c in elem:
        if local(c.tag) == name:
            return c
    return None


def child_text(elem: ET.Element, path: list[str]) -> str | None:
    node = elem
    for name in path:
        node = child(node, name) if node is not None else None
    return node.text.strip() if node is not None and node.text else None


def parse_resolution(text: str) -> timedelta:
    """Parse ISO 8601 durations used by ENTSO-E (PT15M, PT30M, PT60M, P1D)."""
    if text.startswith("PT") and text.endswith("M"):
        return timedelta(minutes=int(text[2:-1]))
    if text.startswith("PT") and text.endswith("H"):
        return timedelta(hours=int(text[2:-1]))
    if text == "P1D":
        return timedelta(days=1)
    raise ValueError(f"unsupported resolution {text}")


def parse_time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)


def is_no_data(xml_text: str) -> bool:
    return "Acknowledgement_MarketDocument" in xml_text or "No matching data" in xml_text


def parse_document(xml_text: str, dataset: str, zone: str) -> list[dict]:
    """Turn an ENTSO-E market document into flat rows.

    Handles curve type A03 (ENTSO-E omits positions whose value equals the
    previous one) by forward-filling, so every interval gets a row.
    """
    root = ET.fromstring(xml_text)
    rows = []
    for ts in (e for e in root if local(e.tag) == "TimeSeries"):
        psr = child_text(ts, ["MktPSRType", "psrType"]) or ""
        direction = ""
        if dataset == "generation":
            # Pumped-storage pumping is reported as consumption (out of the zone).
            pumping = child(ts, "outBiddingZone_Domain.mRID") is not None
            direction = "consumption" if pumping else "generation"
        unit = (child_text(ts, ["currency_Unit.name"])
                or child_text(ts, ["quantity_Measure_Unit.name"]) or "")
        curve = child_text(ts, ["curveType"]) or "A01"
        for period in (e for e in ts if local(e.tag) == "Period"):
            start = parse_time(child_text(period, ["timeInterval", "start"]))
            end = parse_time(child_text(period, ["timeInterval", "end"]))
            res_text = child_text(period, ["resolution"])
            res = parse_resolution(res_text)
            values = {}
            for point in (e for e in period if local(e.tag) == "Point"):
                pos = int(child_text(point, ["position"]))
                val = child_text(point, ["price.amount"]) or child_text(point, ["quantity"])
                values[pos] = float(val)
            n_slots = int((end - start) / res)
            last = None
            for pos in range(1, n_slots + 1):
                if pos in values:
                    last = values[pos]
                elif curve != "A03" or last is None:
                    continue  # genuinely missing value: leave the gap visible
                rows.append({
                    "timestamp_utc": (start + (pos - 1) * res).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "bidding_zone": zone,
                    "dataset": dataset,
                    "psr_type": psr,
                    "direction": direction,
                    "resolution": res_text,
                    "value": last,
                    "unit": unit,
                })
    return rows


# --------------------------------------------------------------------------
# S3 writing
# --------------------------------------------------------------------------
def write_raw(bucket: str, req: dict, xml_text: str, start: datetime, end: datetime) -> str:
    key = (f"raw/entsoe/dataset={req['dataset']}/zone={req['zone']}/"
           f"ingest_date={datetime.now(timezone.utc):%Y-%m-%d}/"
           f"{fmt_entsoe(start)}_{fmt_entsoe(end)}.xml")
    S3.put_object(Bucket=bucket, Key=key, Body=xml_text.encode("utf-8"),
                  ContentType="application/xml")
    return key


def write_clean(bucket: str, req: dict, rows: list[dict]) -> int:
    """Write one CSV per UTC day; re-running overwrites, so loads are idempotent."""
    by_day = defaultdict(list)
    for row in rows:
        by_day[row["timestamp_utc"][:10]].append(row)
    fields = ["timestamp_utc", "bidding_zone", "dataset", "psr_type", "direction",
              "resolution", "value", "unit"]
    for day, day_rows in by_day.items():
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fields)
        writer.writeheader()
        writer.writerows(sorted(day_rows, key=lambda r: (r["timestamp_utc"], r["psr_type"])))
        key = (f"clean/entsoe_{req['dataset']}/zone={req['zone']}/"
               f"date={day}/data.csv")
        S3.put_object(Bucket=bucket, Key=key, Body=buf.getvalue().encode("utf-8"),
                      ContentType="text/csv")
    return len(by_day)


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------
def default_window() -> tuple[datetime, datetime]:
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return today - timedelta(days=1), today + timedelta(days=2)


def lambda_handler(event, context):
    event = event or {}
    bucket = os.environ["BUCKET"]
    if event.get("start") and event.get("end"):
        start = datetime.fromisoformat(event["start"]).replace(tzinfo=timezone.utc)
        end = datetime.fromisoformat(event["end"]).replace(tzinfo=timezone.utc)
    else:
        start, end = default_window()
    datasets = event.get("datasets", ["prices", "load", "generation"])

    summary = []
    for req in build_requests(start, end, datasets):
        try:
            xml_text = fetch(req["params"])
            raw_key = write_raw(bucket, req, xml_text, start, end)
            if is_no_data(xml_text):
                LOG.warning("No data for %s %s", req["dataset"], req["zone"])
                summary.append({**strip(req), "status": "no_data", "raw": raw_key})
            else:
                rows = parse_document(xml_text, req["dataset"], req["zone"])
                days = write_clean(bucket, req, rows)
                summary.append({**strip(req), "status": "ok", "rows": len(rows),
                                "days": days, "raw": raw_key})
        except Exception as err:  # keep going with the other requests
            LOG.exception("Failed %s %s", req["dataset"], req["zone"])
            summary.append({**strip(req), "status": "error", "error": str(err)[:300]})
        time.sleep(REQUEST_PAUSE_S)

    LOG.info(json.dumps(summary))
    failed = [s for s in summary if s["status"] == "error"]
    return {"window": [start.isoformat(), end.isoformat()],
            "results": summary, "errors": len(failed)}


def strip(req: dict) -> dict:
    return {"dataset": req["dataset"], "zone": req["zone"]}
